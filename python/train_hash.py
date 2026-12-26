from __future__ import annotations

import random
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.linear_model import LogisticRegression

from train_ffi import DocStore, NUM_DENSE, cand_indices_for_docs


def eligible_buckets_min_groups(X: csr_matrix, row_groups: np.ndarray, hash_buckets: int, min_doc_groups: int) -> np.ndarray:
    n_rows = X.shape[0]
    if n_rows == 0:
        return np.zeros(hash_buckets, dtype=bool)
    nnz_per_row = np.diff(X.indptr)
    g_rep = np.repeat(row_groups, nnz_per_row).astype(np.int64)
    cols = X.indices.astype(np.int64)
    keys = (cols << 20) | (g_rep & 0xFFFFF)
    uniq_keys = np.unique(keys)
    uniq_cols = (uniq_keys >> 20).astype(np.int32)
    counts = np.bincount(uniq_cols, minlength=hash_buckets)
    return counts >= min_doc_groups


def adaptive_real_weights(store: DocStore, doc_indices: np.ndarray, syn_neg_wt: float) -> tuple[float, float]:
    is_r = store.is_real[doc_indices]
    is_p = store.is_pos_doc[doc_indices]
    ob_w = np.where(store.is_otpbench[doc_indices], 0.25, 1.0)
    n_rp = int(np.sum(is_r & is_p))
    n_rn = int(np.sum(is_r & (~is_p)))
    n_sp = float(np.sum(ob_w[(~is_r) & is_p]))
    n_sn = float(np.sum(ob_w[(~is_r) & (~is_p)]))
    w_rp = max(2.0, min(16.0, 0.85 * n_sp / max(1, n_rp)))
    w_rn = max(1.5, min(3.5, 1.15 * syn_neg_wt * n_sn / max(1, n_rn)))
    return float(w_rp), float(w_rn)


def train_hash_table_int8(
    store: DocStore,
    doc_indices: np.ndarray,
    min_doc_groups: int = 3,
    c_intent: float = 0.5,
    c_local: float = 0.6,
) -> tuple[np.ndarray, float]:
    hb = store.hash_buckets
    int_docs = doc_indices[store.cand_offsets[doc_indices + 1] > store.cand_offsets[doc_indices]]
    Xi = store.X_intent[int_docs]
    gi = store.group_ids[int_docs]
    elig_i = eligible_buckets_min_groups(Xi, gi, hb, max(min_doc_groups, 4))
    yi = store.is_pos_doc[int_docs].astype(np.int32)
    is_r = store.is_real[int_docs]
    ob_wi = np.where(store.is_otpbench[int_docs], 0.25, 1.0)
    w_rp_i, w_rn_i = adaptive_real_weights(store, int_docs, syn_neg_wt=1.2)
    wi = np.where(is_r, np.where(yi == 1, w_rp_i, w_rn_i), np.where(yi == 1, 1.0, 1.2) * ob_wi)
    if np.any(~elig_i):
        Xi = Xi.copy()
        Xi.data[~elig_i[Xi.indices]] = 0.0
        Xi.eliminate_zeros()
    clf_i = LogisticRegression(C=c_intent, solver="lbfgs", max_iter=80, tol=1e-3, class_weight="balanced")
    clf_i.fit(Xi, yi, sample_weight=wi)
    w_int = clf_i.coef_[0].astype(np.float64)
    w_int[~elig_i] = 0.0

    c_idx = cand_indices_for_docs(store, doc_indices)
    Xl = store.X_local[c_idx]
    gl = store.group_ids[store.cand_doc[c_idx]]
    eff_min_groups = max(min_doc_groups, 4) if np.any(store.is_otpbench[doc_indices]) else min_doc_groups
    elig_l = eligible_buckets_min_groups(Xl, gl, hb, eff_min_groups)
    yl = store.cand_y[c_idx]
    is_rl = store.is_real[store.cand_doc[c_idx]]
    ob_wl = np.where(store.is_otpbench[store.cand_doc[c_idx]], 0.25, 1.0)
    w_rp_l, w_rn_l = adaptive_real_weights(store, int_docs, syn_neg_wt=1.5)
    wl = np.where(is_rl, np.where(yl == 1, w_rp_l, w_rn_l), np.where(yl == 1, 1.0, 1.5) * ob_wl)
    if np.any(~elig_l):
        Xl = Xl.copy()
        Xl.data[~elig_l[Xl.indices]] = 0.0
        Xl.eliminate_zeros()
    clf_l = LogisticRegression(C=c_local, solver="lbfgs", max_iter=80, tol=1e-3, class_weight="balanced")
    clf_l.fit(Xl, yl, sample_weight=wl)
    w_loc = clf_l.coef_[0].astype(np.float64)
    w_loc[~elig_l] = 0.0

    max_int = float(np.max(np.abs(w_int))) if np.any(w_int) else 1.0
    max_loc = float(np.max(np.abs(w_loc))) if np.any(w_loc) else 1.0
    if max_int > 1e-8 and max_loc > 1e-8:
        w_int = w_int * (max_loc / max_int)
    w = w_loc + w_int

    max_abs = float(np.max(np.abs(w))) if np.any(w) else 1.0
    if max_abs < 1e-8:
        return np.zeros(hb, dtype=np.int8), 1.0
    scale = max_abs / 127.0
    q = np.clip(np.rint(w / scale), -127, 127).astype(np.int8)
    q[np.abs(q) <= 1] = 0
    return q, float(scale)


def compute_features_for_docs(
    store: DocStore,
    doc_indices: np.ndarray,
    q_weights: np.ndarray,
    scale: float,
    out_X: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    c_idx = cand_indices_for_docs(store, doc_indices)
    if len(c_idx) == 0:
        return c_idx, np.zeros((0, NUM_DENSE), dtype=np.float32)

    wf = q_weights.astype(np.float32) * np.float32(scale)
    h_int_doc = np.asarray(store.X_intent[doc_indices] @ wf, dtype=np.float32).ravel()
    doc_map = np.full(store.n_docs, -1, dtype=np.int32)
    doc_map[doc_indices] = np.arange(len(doc_indices), dtype=np.int32)

    X = store.struct_X[c_idx].copy() if out_X is None else out_X
    h0 = np.asarray(store.X_ch[0][c_idx] @ wf, dtype=np.float32).ravel()
    h1 = h_int_doc[doc_map[store.cand_doc[c_idx]]]
    h2 = np.asarray(store.X_ch[2][c_idx] @ wf, dtype=np.float32).ravel()
    h3 = np.asarray(store.X_ch[3][c_idx] @ wf, dtype=np.float32).ravel()
    h4 = np.asarray(store.X_ch[4][c_idx] @ wf, dtype=np.float32).ravel()
    h5 = np.asarray(store.X_ch[5][c_idx] @ wf, dtype=np.float32).ravel()
    lsum = h0 + h2 + h3 + h4 + h5

    X[:, 0] = h0
    X[:, 1] = h1
    X[:, 2] = h2
    X[:, 3] = h3
    X[:, 4] = h4
    X[:, 5] = h5
    X[:, 6] = lsum
    X[:, 7] = lsum + h1

    c_docs = store.cand_doc[c_idx]
    _, starts, counts = np.unique(c_docs, return_index=True, return_counts=True)
    for st, cnt in zip(starts, counts):
        if cnt <= 1:
            X[st, 8] = 1.0
            X[st, 9] = 0.0
            X[st, 10] = 0.0
        else:
            sl = lsum[st:st + cnt]
            mx = float(np.max(sl))
            for j in range(cnt):
                cur = float(sl[j])
                best_other = float(np.max(np.delete(sl, j)))
                better = int(np.sum(sl > cur + 1e-6))
                X[st + j, 8] = 1.0 if cur >= mx - 1e-6 else 0.0
                X[st + j, 9] = float(max(-6.0, min(6.0, cur - best_other)))
                X[st + j, 10] = float(better) / float(cnt - 1)
    return c_idx, X


def build_oof_features(
    store: DocStore,
    doc_indices: np.ndarray,
    folds: int = 5,
    min_doc_groups: int = 3,
    seed: int = 2026,
) -> tuple[np.ndarray, np.ndarray]:
    uniq_g = np.unique(store.group_ids[doc_indices]).tolist()
    rng = random.Random(seed)
    rng.shuffle(uniq_g)
    g2f = {g: i % folds for i, g in enumerate(uniq_g)}
    fold_of = np.array([g2f[int(store.group_ids[d])] for d in doc_indices], dtype=np.int32)

    all_c_idx = cand_indices_for_docs(store, doc_indices)
    X_oof = store.struct_X[all_c_idx].copy()
    c_pos = np.full(store.n_cands, -1, dtype=np.int32)
    c_pos[all_c_idx] = np.arange(len(all_c_idx), dtype=np.int32)

    for f in range(folds):
        tr_d = doc_indices[fold_of != f]
        va_d = doc_indices[fold_of == f]
        if len(va_d) == 0 or len(tr_d) == 0:
            continue
        qh, hs = train_hash_table_int8(store, tr_d, min_doc_groups=min_doc_groups)
        va_c, X_va = compute_features_for_docs(store, va_d, qh, hs)
        if len(va_c) > 0:
            X_oof[c_pos[va_c]] = X_va
    return all_c_idx, X_oof

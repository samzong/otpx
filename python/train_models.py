from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize

from train_ffi import DocStore, MLP_HIDDEN, NUM_DENSE
from train_hash import adaptive_real_weights


def prepare_listwise_packed(
    store: DocStore,
    doc_indices: np.ndarray,
    c_idx: np.ndarray,
    X_cand: np.ndarray,
    *,
    real_positive: float = 1.0,
    real_negative: float = 1.0,
):
    c_pos = np.full(store.n_cands, -1, dtype=np.int32)
    c_pos[c_idx] = np.arange(len(c_idx), dtype=np.int32)
    w_rp, w_rn = adaptive_real_weights(store, doc_indices, syn_neg_wt=2.4)
    w_rp *= real_positive
    w_rn *= real_negative

    x_list = []
    starts = []
    doc_ids = []
    doc_wts = []
    pos_rows = []
    is_neg_doc = []
    off = 0
    d_idx = 0

    for di in doc_indices:
        s = int(store.cand_offsets[di])
        e = int(store.cand_offsets[di + 1])
        if e <= s:
            continue
        ys = store.cand_y[s:e]
        pos_local = np.flatnonzero(ys == 1)
        is_pos = bool(store.is_pos_doc[di])
        if is_pos and len(pos_local) == 0:
            continue
        rows = c_pos[s:e]
        k = e - s
        x_list.append(X_cand[rows].astype(np.float64))
        starts.append(off)
        doc_ids.append(np.full(k, d_idx, dtype=np.int32))
        wt = (w_rp if is_pos else w_rn) if store.is_real[di] else ((1.0 if is_pos else 2.4) * (0.25 if store.is_otpbench[di] else 1.0))
        doc_wts.append(wt)
        if is_pos:
            pos_rows.append(off + int(pos_local[0]))
            is_neg_doc.append(False)
        else:
            is_neg_doc.append(True)
        off += k
        d_idx += 1

    X = np.vstack(x_list)
    starts_arr = np.array(starts, dtype=np.int32)
    doc_id_arr = np.concatenate(doc_ids)
    wts_arr = np.array(doc_wts, dtype=np.float64)
    pos_rows_arr = np.array(pos_rows, dtype=np.int32)
    is_neg_arr = np.array(is_neg_doc, dtype=bool)
    pos_doc_mask = ~is_neg_arr
    return X, starts_arr, doc_id_arr, wts_arr, pos_rows_arr, pos_doc_mask, is_neg_arr


def _cost_adjusted_logits(logits, doc_ids, pos_doc_mask, pos_rows):
    wrong = pos_doc_mask[doc_ids]
    wrong[pos_rows] = False
    return logits + wrong * np.log(4.0)


def _listwise_loss_grad_logits(
    logits: np.ndarray,
    null_logit: float,
    starts: np.ndarray,
    doc_ids: np.ndarray,
    wts: np.ndarray,
    pos_rows: np.ndarray,
    pos_doc_mask: np.ndarray,
    is_neg_arr: np.ndarray,
) -> tuple[float, np.ndarray, float]:
    logits = _cost_adjusted_logits(logits, doc_ids, pos_doc_mask, pos_rows)
    doc_max = np.maximum(null_logit, np.maximum.reduceat(logits, starts))
    exps = np.exp(logits - doc_max[doc_ids])
    exp_n = np.exp(null_logit - doc_max)
    Z = exp_n + np.add.reduceat(exps, starts)
    probs = exps / Z[doc_ids]
    p_null = exp_n / Z

    loss_pos = -np.sum(wts[pos_doc_mask] * np.log(np.maximum(probs[pos_rows], 1e-15)))
    loss_neg = -np.sum(wts[is_neg_arr] * np.log(np.maximum(p_null[is_neg_arr], 1e-15)))
    loss = float(loss_pos + loss_neg)

    d_logits = probs.copy()
    d_logits[pos_rows] -= 1.0
    d_logits *= wts[doc_ids]

    g_null = float(np.sum(wts * (p_null - is_neg_arr.astype(np.float64))))
    return loss, d_logits, g_null


POS_BOUNDED = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 27, 28, 30, 31, 32, 33, 34, 35, 38, 39, 40, 41, 43, 47, 53}
NEG_BOUNDED = {10, 12, 22, 29, 36, 37, 46, 48, 49, 50, 51, 52}


def fit_listwise_linear(store: DocStore, doc_indices: np.ndarray, c_idx: np.ndarray, X_cand: np.ndarray, l2: float = 2.0):
    X, starts, doc_ids, wts, pos_rows, pos_doc_mask, is_neg_arr = prepare_listwise_packed(store, doc_indices, c_idx, X_cand)
    inv_w = 1.0 / max(1.0, float(np.sum(wts)))

    bounds = []
    for i in range(NUM_DENSE):
        if i == 54:
            bounds.append((0.0, 0.0))
        elif i == 18:
            bounds.append((0.0, 1.2))
        elif i == 16:
            bounds.append((-0.75, 0.0))
        elif i in POS_BOUNDED:
            bounds.append((0.0, None))
        elif i in NEG_BOUNDED:
            bounds.append((None, 0.0))
        else:
            bounds.append((None, None))
    bounds.append((None, None))
    bounds.append((None, None))

    def loss_and_grad(params: np.ndarray):
        w = params[:NUM_DENSE]
        b = float(params[NUM_DENSE])
        nl = float(params[NUM_DENSE + 1])
        logits = X @ w + b
        loss, d_logits, gn = _listwise_loss_grad_logits(logits, nl, starts, doc_ids, wts, pos_rows, pos_doc_mask, is_neg_arr)
        gw = X.T @ d_logits
        gb = float(np.sum(d_logits))
        loss = (loss + 0.5 * l2 * float(np.dot(w, w))) * inv_w
        gw = (gw + l2 * w) * inv_w
        return loss, np.concatenate([gw, np.array([gb * inv_w, gn * inv_w])])

    x0 = np.zeros(NUM_DENSE + 2, dtype=np.float64)
    res = minimize(loss_and_grad, x0, method="L-BFGS-B", jac=True, bounds=bounds, options={"maxiter": 300})
    return [float(v) for v in res.x[:NUM_DENSE]], float(res.x[NUM_DENSE]), float(res.x[NUM_DENSE + 1])


def fit_listwise_mlp12(store: DocStore, doc_indices: np.ndarray, c_idx: np.ndarray, X_cand: np.ndarray, l2: float = 4.0, seed: int = 42):
    X, starts, doc_ids, wts, pos_rows, pos_doc_mask, is_neg_arr = prepare_listwise_packed(
        store, doc_indices, c_idx, X_cand, real_positive=16.0, real_negative=6.0
    )
    inv_w = 1.0 / max(1.0, float(np.sum(wts)))
    rng = np.random.default_rng(seed)

    n_w1 = MLP_HIDDEN * NUM_DENSE
    n_b1 = MLP_HIDDEN
    n_w2 = MLP_HIDDEN
    n_tot = n_w1 + n_b1 + n_w2 + 2

    def unpack(p: np.ndarray):
        w1 = p[:n_w1].reshape(MLP_HIDDEN, NUM_DENSE)
        b1 = p[n_w1:n_w1 + n_b1]
        w2 = p[n_w1 + n_b1:n_w1 + n_b1 + n_w2]
        b2 = float(p[n_w1 + n_b1 + n_w2])
        nl = float(p[n_w1 + n_b1 + n_w2 + 1])
        return w1, b1, w2, b2, nl

    def loss_and_grad(p: np.ndarray):
        w1, b1, w2, b2, nl = unpack(p)
        Z = X @ w1.T + b1
        A = np.maximum(Z, 0.0)
        logits = A @ w2 + b2
        loss, d_logits, gnl = _listwise_loss_grad_logits(logits, nl, starts, doc_ids, wts, pos_rows, pos_doc_mask, is_neg_arr)
        gb2 = float(np.sum(d_logits))
        gw2 = d_logits @ A
        dZ = np.outer(d_logits, w2) * (Z > 0.0)
        gb1 = np.sum(dZ, axis=0)
        gw1 = dZ.T @ X
        reg = 0.5 * l2 * (float(np.sum(w1 * w1)) + float(np.sum(w2 * w2)))
        loss = (loss + reg) * inv_w
        gw1 = (gw1 + l2 * w1) * inv_w
        gb1 = gb1 * inv_w
        gw2 = (gw2 + l2 * w2) * inv_w
        gb2 = gb2 * inv_w
        gnl = gnl * inv_w
        return loss, np.concatenate([gw1.ravel(), gb1, gw2, np.array([gb2, gnl])])

    p0 = np.zeros(n_tot, dtype=np.float64)
    p0[:n_w1] = rng.normal(0.0, 0.08, size=n_w1)
    p0[n_w1 + n_b1:n_w1 + n_b1 + n_w2] = rng.normal(0.0, 0.12, size=n_w2)
    increasing = (0.0, None)
    decreasing = (None, 0.0)
    bounds = [(None, None)] * n_tot
    for unit in range(MLP_HIDDEN):
        weight = n_w1 + n_b1 + unit
        up, down = (increasing, decreasing) if p0[weight] > 0 else (decreasing, increasing)
        bounds[weight] = up
        bounds[unit * NUM_DENSE + 54] = (0.0, 0.0)
        for index in POS_BOUNDED:
            bounds[unit * NUM_DENSE + index] = up
        for index in NEG_BOUNDED:
            bounds[unit * NUM_DENSE + index] = down
    res = minimize(loss_and_grad, p0, method="L-BFGS-B", jac=True, bounds=bounds, options={"maxiter": 250})
    w1, b1, w2, b2, nl = unpack(res.x)
    return w1.tolist(), b1.tolist(), w2.tolist(), float(b2), float(nl)


@dataclass
class GBDTTree:
    depth: int
    nodes: list[tuple[int, float]]
    leaves: list[float]


def _best_split_binned(
    X_f32: np.ndarray,
    X_bin: np.ndarray,
    thrs_list: list[np.ndarray],
    gs: np.ndarray,
    hs: np.ndarray,
    idxs: np.ndarray,
    l2: float,
):
    if len(idxs) < 12:
        return None
    sub_g = gs[idxs]
    sub_h = hs[idxs]
    total_g = float(np.sum(sub_g))
    total_h = float(np.sum(sub_h))
    base = (total_g * total_g) / (total_h + l2)
    best_gain = 1e-5
    best_feat = -1
    best_thr = np.float32(0.0)

    for f in range(NUM_DENSE):
        qs = thrs_list[f]
        if len(qs) == 0:
            continue
        bins = X_bin[idxs, f]
        nb = len(qs) + 1
        g_hist = np.bincount(bins, weights=sub_g, minlength=nb)
        h_hist = np.bincount(bins, weights=sub_h, minlength=nb)
        lg = np.cumsum(g_hist)[:-1]
        lh = np.cumsum(h_hist)[:-1]
        rh = total_h - lh
        valid = (lh >= 1.5) & (rh >= 1.5)
        if not np.any(valid):
            continue
        rg = total_g - lg
        gains = (lg * lg) / (lh + l2) + (rg * rg) / (rh + l2) - base
        gains = np.where(valid, gains, -1e30)
        bi = int(np.argmax(gains))
        g_val = float(gains[bi])
        if g_val > best_gain:
            best_gain = g_val
            best_feat = f
            best_thr = qs[bi]
    if best_feat < 0:
        return None
    lm = X_f32[idxs, best_feat] <= best_thr
    li = idxs[lm]
    ri = idxs[~lm]
    if len(li) == 0 or len(ri) == 0:
        return None
    return best_feat, float(best_thr), li, ri


def fit_listwise_gbdt(store: DocStore, doc_indices: np.ndarray, c_idx: np.ndarray, X_cand: np.ndarray, num_trees: int = 32, max_depth: int = 3, lr: float = 0.20, l2: float = 4.0):
    X_all, starts, doc_ids, wts, pos_rows, pos_doc_mask, is_neg_arr = prepare_listwise_packed(store, doc_indices, c_idx, X_cand)
    X_f32 = X_all.astype(np.float32)
    n = len(X_f32)
    thrs_list: list[np.ndarray] = []
    X_bin = np.zeros((n, NUM_DENSE), dtype=np.int32)
    q_grid = np.linspace(0.05, 0.95, 20)
    for f in range(NUM_DENSE):
        col = X_f32[:, f]
        if float(np.max(col)) - float(np.min(col)) < 1e-9:
            thrs_list.append(np.empty(0, dtype=np.float32))
            continue
        qs = np.unique(np.quantile(col, q_grid).astype(np.float32))
        thrs_list.append(qs)
        X_bin[:, f] = np.searchsorted(qs, col, side="left")

    raw = np.zeros(n, dtype=np.float64)
    null_logit = 0.0
    internal = (1 << max_depth) - 1
    leaf_cnt = 1 << max_depth
    trees: list[GBDTTree] = []
    all_idxs = np.arange(n, dtype=np.int32)

    for _ in range(num_trees):
        adjusted = _cost_adjusted_logits(raw, doc_ids, pos_doc_mask, pos_rows)
        doc_max = np.maximum(null_logit, np.maximum.reduceat(adjusted, starts))
        exps = np.exp(adjusted - doc_max[doc_ids])
        exp_n = np.exp(null_logit - doc_max)
        Z = exp_n + np.add.reduceat(exps, starts)
        probs = exps / Z[doc_ids]
        p_null = exp_n / Z

        g_loc = probs.copy()
        g_loc[pos_rows] -= 1.0
        gs = wts[doc_ids] * g_loc
        hs = wts[doc_ids] * np.maximum(1e-4, probs * (1.0 - probs))
        gn = float(np.sum(wts * (p_null - is_neg_arr.astype(np.float64))))
        hn = float(np.sum(wts * np.maximum(1e-4, p_null * (1.0 - p_null))))
        null_logit -= lr * gn / (hn + l2)

        nodes = [(0, 0.0)] * internal
        leaves = [0.0] * leaf_cnt
        bucket_idxs: dict[int, np.ndarray] = {0: all_idxs}
        for node_i in range(internal):
            cur = bucket_idxs.get(node_i, np.empty(0, dtype=np.int32))
            sp = _best_split_binned(X_f32, X_bin, thrs_list, gs, hs, cur, l2)
            if sp is None:
                nodes[node_i] = (0, 1e30)
                bucket_idxs[node_i * 2 + 1] = cur
                bucket_idxs[node_i * 2 + 2] = np.empty(0, dtype=np.int32)
            else:
                feat, thr, li, ri = sp
                nodes[node_i] = (feat, thr)
                bucket_idxs[node_i * 2 + 1] = li
                bucket_idxs[node_i * 2 + 2] = ri
        for li in range(leaf_cnt):
            cur = bucket_idxs.get(internal + li, np.empty(0, dtype=np.int32))
            if len(cur) > 0:
                g = float(np.sum(gs[cur]))
                h = float(np.sum(hs[cur]))
                val = float(np.float32(-lr * g / (h + l2)))
                leaves[li] = val
                raw[cur] += val
        trees.append(GBDTTree(depth=max_depth, nodes=nodes, leaves=leaves))
    return 0.0, trees, float(null_logit)


def score_batch_linear(X: np.ndarray, w: list[float], b: float) -> np.ndarray:
    return (X @ np.array(w, dtype=np.float64)) + b


def score_batch_mlp12(X: np.ndarray, w1, b1, w2, b2) -> np.ndarray:
    Z = np.maximum(X @ np.array(w1, dtype=np.float64).T + np.array(b1, dtype=np.float64), 0.0)
    return Z @ np.array(w2, dtype=np.float64) + b2


def score_batch_gbdt(X: np.ndarray, base: float, trees: list[GBDTTree]) -> np.ndarray:
    X_f32 = X.astype(np.float32)
    n = len(X_f32)
    out = np.full(n, base, dtype=np.float64)
    for t in trees:
        internal = (1 << t.depth) - 1
        nodes = np.zeros(n, dtype=np.int32)
        for _ in range(t.depth):
            for ni in np.unique(nodes):
                m = nodes == ni
                feat, thr = t.nodes[int(ni)]
                go_l = X_f32[m, feat] <= np.float32(thr)
                nxt = np.where(go_l, ni * 2 + 1, ni * 2 + 2)
                nodes[m] = nxt
        leaves_arr = np.array(t.leaves, dtype=np.float64)
        out += leaves_arr[nodes - internal]
    return out

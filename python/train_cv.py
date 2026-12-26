from __future__ import annotations

import random
import time

import numpy as np

from train_eval import (
    calibrate_thresholds_from_preds, compute_doc_predictions, eval_preds,
    prior_precision_and_ci, wilson_ci,
)
from train_ffi import DocStore
from train_hash import build_oof_features, compute_features_for_docs, train_hash_table_int8
from train_models import (
    fit_listwise_gbdt, fit_listwise_linear, fit_listwise_mlp12,
    score_batch_gbdt, score_batch_linear, score_batch_mlp12,
)


def precompute_real_cv_folds(
    store: DocStore,
    real_doc_indices: np.ndarray,
    bg_indices: np.ndarray,
    folds: int = 5,
    seed: int = 2026,
):
    real_groups = sorted({int(store.group_ids[d]) for d in real_doc_indices})
    rng = random.Random(seed)
    rng.shuffle(real_groups)
    g2fold = {g: i % folds for i, g in enumerate(real_groups)}

    fold_data = []
    for f in range(folds):
        val_real = np.array([d for d in real_doc_indices if g2fold[int(store.group_ids[d])] == f], dtype=np.int32)
        tr_real = np.array([d for d in real_doc_indices if g2fold[int(store.group_ids[d])] != f], dtype=np.int32)
        tr_all = np.concatenate([tr_real, bg_indices])
        assert not (set(store.group_ids[val_real].tolist()) & set(store.group_ids[tr_all].tolist()))
        tr_c, X_tr_oof = build_oof_features(store, tr_all, folds=5, min_doc_groups=3, seed=seed + f * 17)
        qh_full, hs_full = train_hash_table_int8(store, tr_all, min_doc_groups=3)
        va_c, X_va = compute_features_for_docs(store, val_real, qh_full, hs_full)
        fold_data.append((f, val_real, tr_all, tr_c, X_tr_oof, va_c, X_va))
    return fold_data


def eval_real_cv_from_folds(
    store: DocStore,
    fold_data,
    model_kind: str,
    seed: int = 2026,
    label: str = "real_cv",
) -> dict:
    t0 = time.time()
    tp = fp_wrong = fp_neg = fn = tn = 0
    pos_docs = neg_docs = 0
    fold_reports = []

    for f, val_real, tr_all, tr_c, X_tr_oof, va_c, X_va in fold_data:
        if model_kind == "mlp12":
            w1, b1, w2, b2, nl = fit_listwise_mlp12(store, tr_all, tr_c, X_tr_oof, l2=10.0, seed=seed + f)
            tr_logits = score_batch_mlp12(X_tr_oof, w1, b1, w2, b2)
            score_fn = lambda X, p=(w1, b1, w2, b2): score_batch_mlp12(X, p[0], p[1], p[2], p[3])
        elif model_kind in ("gbdt", "gbdt32"):
            base, trees, nl = fit_listwise_gbdt(store, tr_all, tr_c, X_tr_oof, num_trees=32, max_depth=3, lr=0.20, l2=4.0)
            tr_logits = score_batch_gbdt(X_tr_oof, base, trees)
            score_fn = lambda X, b=base, ts=trees: score_batch_gbdt(X, b, ts)
        else:
            w, b, nl = fit_listwise_linear(store, tr_all, tr_c, X_tr_oof, l2=2.0)
            tr_logits = score_batch_linear(X_tr_oof, w, b)
            score_fn = lambda X, ww=w, bb=b: score_batch_linear(X, ww, bb)

        tr_preds = compute_doc_predictions(store, tr_all, tr_c, tr_logits, nl)
        pt, mt, _ = calibrate_thresholds_from_preds(tr_preds, store=store, target_prec=0.999, prior=0.02, strict_zero_neg_fp=False)

        va_logits = score_fn(X_va) if len(va_c) > 0 else np.empty(0, dtype=np.float64)
        va_preds = compute_doc_predictions(store, val_real, va_c, va_logits, nl)
        fm = eval_preds(va_preds, pt, mt)
        fold_reports.append({"fold": f, "prob_thr": round(pt, 4), "margin_thr": round(mt, 3), **fm})

        for di, c1, prob, margin, k, is_pos, is_ok in va_preds:
            accepted = (c1 is not None) and (prob >= pt) and (k <= 1 or margin >= mt)
            if is_pos:
                pos_docs += 1
                if not accepted:
                    fn += 1
                elif is_ok:
                    tp += 1
                else:
                    fp_wrong += 1
            else:
                neg_docs += 1
                if accepted:
                    fp_neg += 1
                else:
                    tn += 1

    acc = tp + fp_wrong + fp_neg
    prec = tp / acc if acc > 0 else 0.0
    rec = tp / max(1, pos_docs)
    fpr = fp_neg / max(1, neg_docs)
    p_lo, p_hi = wilson_ci(tp, acc) if acc > 0 else (0.0, 0.0)
    r_lo, r_hi = wilson_ci(tp, pos_docs)
    f_lo, f_hi = wilson_ci(fp_neg, neg_docs)
    p1, _, _ = prior_precision_and_ci(tp, fp_wrong, fp_neg, pos_docs, neg_docs, 0.01)
    p2, p2_lo, p2_hi = prior_precision_and_ci(tp, fp_wrong, fp_neg, pos_docs, neg_docs, 0.02)
    p3, _, _ = prior_precision_and_ci(tp, fp_wrong, fp_neg, pos_docs, neg_docs, 0.03)
    p5, _, _ = prior_precision_and_ci(tp, fp_wrong, fp_neg, pos_docs, neg_docs, 0.05)
    print(
        f"CV[{label}/{model_kind}] ({time.time()-t0:.1f}s) pos={pos_docs} neg={neg_docs} "
        f"tp={tp} fp_w={fp_wrong} fp_n={fp_neg} fn={fn} "
        f"Prec={prec:.4%} CI95=[{p_lo:.4%},{p_hi:.4%}] Rec={rec:.4%} CI95=[{r_lo:.4%},{r_hi:.4%}] "
        f"FPR={fpr:.5%} Prec@2%={p2:.4%} CI95=[{p2_lo:.4%},{p2_hi:.4%}]",
        flush=True,
    )
    return {
        "label": label,
        "model": model_kind,
        "pos_docs": pos_docs,
        "neg_docs": neg_docs,
        "tp": tp,
        "fp_wrong": fp_wrong,
        "fp_neg": fp_neg,
        "fn": fn,
        "precision": round(prec, 5),
        "prec_ci95": [round(p_lo, 5), round(p_hi, 5)],
        "recall": round(rec, 5),
        "recall_ci95": [round(r_lo, 5), round(r_hi, 5)],
        "fpr": round(fpr, 6),
        "fpr_ci95": [round(f_lo, 6), round(f_hi, 6)],
        "prec_1pct": round(p1, 5),
        "prec_2pct": round(p2, 5),
        "prec_2pct_ci95": [round(p2_lo, 5), round(p2_hi, 5)],
        "prec_3pct": round(p3, 5),
        "prec_5pct": round(p5, 5),
        "folds": fold_reports,
    }

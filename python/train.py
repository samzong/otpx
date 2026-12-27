from __future__ import annotations

import argparse
import json
import random
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)

import numpy as np

from bloom_words import build_bloom
from generate_synthetic import HOLDOUT_NEG_FAMILIES, HOLDOUT_POS_FAMILIES, generate_dataset
from train_cv import eval_real_cv_from_folds, precompute_real_cv_folds
from train_eval import (
    calibrate_thresholds_from_preds, compute_doc_predictions, eval_preds,
    pack_gbdt_payload, pack_linear_payload, pack_mlp12_payload,
    serialize_model, write_swift_weights,
)
from train_ffi import (
    MODEL_KIND_GBDT, MODEL_KIND_LINEAR, MODEL_KIND_MLP12,
    MODEL_VERSION, OtpxFFI, build_doc_store, load_otpbench_train, load_real_labeled,
    resolve_default_dylib,
)
from train_hash import build_oof_features, compute_features_for_docs, train_hash_table_int8
from train_models import (
    fit_listwise_gbdt, fit_listwise_linear, fit_listwise_mlp12,
    score_batch_gbdt, score_batch_linear, score_batch_mlp12,
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dylib", default="auto")
    ap.add_argument("--real-raw", default="")
    ap.add_argument("--real-verified", default="")
    ap.add_argument("--otpbench-train", default="bench/data/train.jsonl")
    ap.add_argument("--syn-pos", type=int, default=6800)
    ap.add_argument("--syn-neg", type=int, default=13200)
    ap.add_argument("--buckets", type=int, default=32768)
    ap.add_argument("--out-bin", default="artifacts/otpx.bin")
    ap.add_argument("--out-swift", help="Optional standalone Swift weights file outside the package")
    ap.add_argument("--candidates-dir", default="")
    ap.add_argument("--force-winner", choices=["auto", "linear", "mlp12", "gbdt32"], default="auto")
    args = ap.parse_args()

    bloom = build_bloom()
    ffi = OtpxFFI(resolve_default_dylib(args.dylib))

    syn_samples = generate_dataset(args.syn_pos, args.syn_neg, seed=2026)
    syn_items = [
        {
            "id": s.id, "group": s.group, "family": s.family,
            "subject": s.subject, "sender": s.sender, "body": s.body,
            "is_html": s.is_html, "is_complete": s.is_complete,
            "gold_code": s.gold_code, "is_real": False,
        }
        for s in syn_samples
    ]
    ob_items = load_otpbench_train(Path(args.otpbench_train).expanduser()) if args.otpbench_train else []
    ver_items = load_real_labeled(Path(args.real_verified).expanduser()) if args.real_verified else []
    raw_items = load_real_labeled(Path(args.real_raw).expanduser()) if args.real_raw else []

    all_ver_items = syn_items + ob_items + ver_items
    store = build_doc_store(ffi, all_ver_items, bloom, args.buckets, label="syn+otpbench+real_verified")
    n_syn = len(syn_items)
    n_ob = len(ob_items)

    holdout_fams = HOLDOUT_POS_FAMILIES | HOLDOUT_NEG_FAMILIES
    syn_no_holdout_idx = np.array(
        [i for i in range(n_syn) if store.families[i] not in holdout_fams],
        dtype=np.int32,
    )
    ob_train_idx = np.arange(n_syn, n_syn + n_ob, dtype=np.int32)
    bg_joint_idx = np.concatenate([syn_no_holdout_idx, ob_train_idx])
    real_ver_idx = np.arange(n_syn + n_ob, store.n_docs, dtype=np.int32)

    all_groups = sorted(set(store.groups))
    rng = random.Random(2026)
    rng.shuffle(all_groups)
    n_g = len(all_groups)
    test_g = set(all_groups[:max(1, int(n_g * 0.2))])
    cal_g = set(all_groups[max(1, int(n_g * 0.2)):max(2, int(n_g * 0.36))])
    tr_idx, cal_idx, te_idx, uf_idx = [], [], [], []
    for i in range(store.n_docs):
        if (not store.is_real[i]) and (store.families[i] in holdout_fams):
            uf_idx.append(i)
            te_idx.append(i)
        elif store.groups[i] in test_g:
            te_idx.append(i)
        elif store.groups[i] in cal_g:
            cal_idx.append(i)
        else:
            tr_idx.append(i)
    tr_idx = np.array(tr_idx, dtype=np.int32)
    cal_idx = np.array(cal_idx, dtype=np.int32)
    te_idx = np.array(te_idx, dtype=np.int32)
    uf_idx = np.array(uf_idx, dtype=np.int32)
    print(f"Group+Family split: groups={n_g} train={len(tr_idx)} cal={len(cal_idx)} test={len(te_idx)} unseen_fam={len(uf_idx)}", flush=True)

    tr_c, X_tr_oof = build_oof_features(store, tr_idx, folds=5, min_doc_groups=3, seed=2026)
    qh_tr, hs_tr = train_hash_table_int8(store, tr_idx, min_doc_groups=3)
    cal_c, X_cal = compute_features_for_docs(store, cal_idx, qh_tr, hs_tr)
    te_c, X_te = compute_features_for_docs(store, te_idx, qh_tr, hs_tr)
    uf_c, X_uf = compute_features_for_docs(store, uf_idx, qh_tr, hs_tr)
    print(f"Hash utilization: {int(np.count_nonzero(qh_tr))}/{args.buckets} ({np.count_nonzero(qh_tr)/args.buckets:.2%}) scale={hs_tr:.6f}", flush=True)

    ablations = {}
    cand_scores = {}

    w_lin, b_lin, nl_lin = fit_listwise_linear(store, tr_idx, tr_c, X_tr_oof, l2=2.0)
    cal_p_lin = compute_doc_predictions(store, cal_idx, cal_c, score_batch_linear(X_cal, w_lin, b_lin), nl_lin)
    pt_lin, mt_lin, cal_m_lin = calibrate_thresholds_from_preds(cal_p_lin, store=store)
    te_m_lin = eval_preds(compute_doc_predictions(store, te_idx, te_c, score_batch_linear(X_te, w_lin, b_lin), nl_lin), pt_lin, mt_lin)
    uf_m_lin = eval_preds(compute_doc_predictions(store, uf_idx, uf_c, score_batch_linear(X_uf, w_lin, b_lin), nl_lin), pt_lin, mt_lin)
    ablations["linear"] = {"null_logit": round(nl_lin, 4), "prob_thr": round(pt_lin, 4), "margin_thr": round(mt_lin, 3), "cal": cal_m_lin, "test": te_m_lin, "unseen_fam": uf_m_lin}
    cand_scores["linear"] = (cal_m_lin["prec_2pct"], cal_m_lin["recall"], -cal_m_lin["fp_neg"], -pt_lin)
    print(f"ABLATION linear: nl={nl_lin:.3f} pt={pt_lin:.4f} mt={mt_lin:.2f} cal_rec={cal_m_lin['recall']} test_rec={te_m_lin['recall']} test_fpr={te_m_lin['fpr']} uf_rec={uf_m_lin['recall']} uf_fpr={uf_m_lin['fpr']}", flush=True)

    w1, b1, w2, b2, nl_mlp = fit_listwise_mlp12(store, tr_idx, tr_c, X_tr_oof, l2=10.0, seed=2026)
    cal_p_mlp = compute_doc_predictions(store, cal_idx, cal_c, score_batch_mlp12(X_cal, w1, b1, w2, b2), nl_mlp)
    pt_mlp, mt_mlp, cal_m_mlp = calibrate_thresholds_from_preds(cal_p_mlp, store=store)
    te_m_mlp = eval_preds(compute_doc_predictions(store, te_idx, te_c, score_batch_mlp12(X_te, w1, b1, w2, b2), nl_mlp), pt_mlp, mt_mlp)
    uf_m_mlp = eval_preds(compute_doc_predictions(store, uf_idx, uf_c, score_batch_mlp12(X_uf, w1, b1, w2, b2), nl_mlp), pt_mlp, mt_mlp)
    ablations["mlp12"] = {"null_logit": round(nl_mlp, 4), "prob_thr": round(pt_mlp, 4), "margin_thr": round(mt_mlp, 3), "cal": cal_m_mlp, "test": te_m_mlp, "unseen_fam": uf_m_mlp}
    cand_scores["mlp12"] = (cal_m_mlp["prec_2pct"], cal_m_mlp["recall"], -cal_m_mlp["fp_neg"], -pt_mlp)
    print(f"ABLATION mlp12:  nl={nl_mlp:.3f} pt={pt_mlp:.4f} mt={mt_mlp:.2f} cal_rec={cal_m_mlp['recall']} test_rec={te_m_mlp['recall']} test_fpr={te_m_mlp['fpr']} uf_rec={uf_m_mlp['recall']} uf_fpr={uf_m_mlp['fpr']}", flush=True)

    base_g, trees_g, nl_g = fit_listwise_gbdt(store, tr_idx, tr_c, X_tr_oof, num_trees=32, max_depth=3, lr=0.20, l2=4.0)
    cal_p_g = compute_doc_predictions(store, cal_idx, cal_c, score_batch_gbdt(X_cal, base_g, trees_g), nl_g)
    pt_g, mt_g, cal_m_g = calibrate_thresholds_from_preds(cal_p_g, store=store)
    te_m_g = eval_preds(compute_doc_predictions(store, te_idx, te_c, score_batch_gbdt(X_te, base_g, trees_g), nl_g), pt_g, mt_g)
    uf_m_g = eval_preds(compute_doc_predictions(store, uf_idx, uf_c, score_batch_gbdt(X_uf, base_g, trees_g), nl_g), pt_g, mt_g)
    ablations["gbdt32"] = {"null_logit": round(nl_g, 4), "prob_thr": round(pt_g, 4), "margin_thr": round(mt_g, 3), "cal": cal_m_g, "test": te_m_g, "unseen_fam": uf_m_g}
    cand_scores["gbdt32"] = (cal_m_g["prec_2pct"], cal_m_g["recall"], -cal_m_g["fp_neg"], -pt_g)
    print(f"ABLATION gbdt32: nl={nl_g:.3f} pt={pt_g:.4f} mt={mt_g:.2f} cal_rec={cal_m_g['recall']} test_rec={te_m_g['recall']} test_fpr={te_m_g['fpr']} uf_rec={uf_m_g['recall']} uf_fpr={uf_m_g['fpr']}", flush=True)

    simplicity = {"linear": 2, "mlp12": 1, "gbdt32": 0}
    eligible_cal = [kv for kv in cand_scores.items() if kv[1][0] >= 0.999 and kv[1][2] == 0]
    if not eligible_cal:
        max_p2 = max(kv[1][0] for kv in cand_scores.items())
        eligible_cal = [kv for kv in cand_scores.items() if kv[1][0] >= max_p2 - 1e-4]
    best_cal_rec = max((kv[1][1] for kv in eligible_cal), default=0.0)
    winner = max(
        cand_scores.items(),
        key=lambda kv: (
            kv[1][0] >= 0.999,
            kv[1][2] == 0,
            kv[1][1] >= best_cal_rec - 0.005,
            simplicity[kv[0]],
            kv[1][1],
            kv[1][0],
        ),
    )[0]
    print(f"SELECTED_WINNER (strictly on cal): {winner}", flush=True)

    cv_reports = {}
    if len(real_ver_idx) > 0:
        if n_ob > 0:
            folds_no_ob = precompute_real_cv_folds(store, real_ver_idx, syn_no_holdout_idx, folds=5, seed=2026)
            cv_reports["real_v2_verified_no_otpbench_linear"] = eval_real_cv_from_folds(
                store, folds_no_ob, "linear", seed=2026, label="real_v2_no_otpbench",
            )
            cv_reports["real_v2_verified_no_otpbench_gbdt32"] = eval_real_cv_from_folds(
                store, folds_no_ob, "gbdt32", seed=2026, label="real_v2_no_otpbench",
            )
        folds_joint = precompute_real_cv_folds(store, real_ver_idx, bg_joint_idx, folds=5, seed=2026)
        lbl_j = "real_v2_with_otpbench" if n_ob > 0 else "real_v2_verified"
        cv_reports["real_v2_verified_linear"] = eval_real_cv_from_folds(store, folds_joint, "linear", seed=2026, label=lbl_j)
        cv_reports["real_v2_verified_mlp12"] = eval_real_cv_from_folds(store, folds_joint, "mlp12", seed=2026, label=lbl_j)
        cv_reports["real_v2_verified_gbdt32"] = eval_real_cv_from_folds(store, folds_joint, "gbdt32", seed=2026, label=lbl_j)
    if raw_items:
        store_raw = build_doc_store(ffi, syn_items + ob_items + raw_items, bloom, args.buckets, label="syn+otpbench+real_raw")
        syn_nh_raw = np.array([i for i in range(n_syn) if store_raw.families[i] not in holdout_fams], dtype=np.int32)
        bg_raw_idx = np.concatenate([syn_nh_raw, np.arange(n_syn, n_syn + n_ob, dtype=np.int32)])
        real_raw_idx = np.arange(n_syn + n_ob, store_raw.n_docs, dtype=np.int32)
        folds_raw = precompute_real_cv_folds(store_raw, real_raw_idx, bg_raw_idx, folds=5, seed=2026)
        for mk in ("linear", "mlp12", "gbdt32"):
            cv_reports[f"real_v1_raw_{mk}"] = eval_real_cv_from_folds(store_raw, folds_raw, mk, seed=2026, label="real_v1_raw")

    if args.force_winner != "auto":
        winner = args.force_winner
    elif "real_v2_verified_gbdt32" in cv_reports:
        def rank_family(fam: str):
            cv = cv_reports[f"real_v2_verified_{fam}"]
            ab = ablations[fam]
            return (
                -(cv["fp_neg"] + cv["fp_wrong"]),
                -cv["fp_wrong"],
                round(cv["prec_2pct"], 4),
                round(ab["unseen_fam"]["recall"], 3),
                round(cv["recall"], 4),
                round(ab["cal"]["recall"], 4),
            )
        winner = max(["linear", "mlp12", "gbdt32"], key=rank_family)
    print(f"SELECTED_WINNER: {winner}", flush=True)

    print("Training frozen production candidates on all syn+otpbench+real_verified with 5-fold GroupKFold OOF...", flush=True)
    prod_idx = np.arange(store.n_docs, dtype=np.int32)
    prod_c, X_prod_oof = build_oof_features(store, prod_idx, folds=5, min_doc_groups=3, seed=2026)
    qh_prod, hs_prod = train_hash_table_int8(store, prod_idx, min_doc_groups=3)

    prod_blobs: dict[str, bytes] = {}
    prod_meta: dict[str, dict] = {}
    cand_dir = Path(args.candidates_dir).expanduser() if args.candidates_dir else None
    if cand_dir is not None:
        cand_dir.mkdir(parents=True, exist_ok=True)

    for fam in ("linear", "mlp12", "gbdt32"):
        if fam == "mlp12":
            pw1, pb1, pw2, pb2, pnl_f = fit_listwise_mlp12(store, prod_idx, prod_c, X_prod_oof, l2=10.0, seed=2026)
            logits_f = score_batch_mlp12(X_prod_oof, pw1, pb1, pw2, pb2)
            payload_f = pack_mlp12_payload(pw1, pb1, pw2, pb2)
            kind_f, base_f, nt_f, md_f = MODEL_KIND_MLP12, 0.0, 0, 0
        elif fam == "gbdt32":
            pbase, ptrees, pnl_f = fit_listwise_gbdt(store, prod_idx, prod_c, X_prod_oof, num_trees=32, max_depth=3, lr=0.20, l2=4.0)
            logits_f = score_batch_gbdt(X_prod_oof, pbase, ptrees)
            payload_f = pack_gbdt_payload(ptrees)
            kind_f, base_f, nt_f, md_f = MODEL_KIND_GBDT, pbase, 32, 3
        else:
            pw, pb, pnl_f = fit_listwise_linear(store, prod_idx, prod_c, X_prod_oof, l2=2.0)
            logits_f = score_batch_linear(X_prod_oof, pw, pb)
            payload_f = pack_linear_payload(pw, pb)
            kind_f, base_f, nt_f, md_f = MODEL_KIND_LINEAR, 0.0, 0, 0

        preds_f = compute_doc_predictions(store, prod_idx, prod_c, logits_f, pnl_f)
        pt_f, mt_f, oof_f = calibrate_thresholds_from_preds(preds_f, store=store)
        if pt_f > 1.0:
            print(f"Skipping {fam}: no error-free calibration point")
            continue
        real_oof_f = eval_preds([p for p in preds_f if bool(store.is_real[p[0]])], pt_f, mt_f) if len(real_ver_idx) > 0 else None
        blob_f = serialize_model(
            kind=kind_f, hash_buckets=args.buckets, hash_scale=hs_prod, bloom=bloom, q_hash=qh_prod,
            base_score=base_f, null_logit=pnl_f, prob_thr=pt_f, margin_thr=mt_f,
            payload=payload_f, num_trees=nt_f, max_depth=md_f,
        )
        prod_blobs[fam] = blob_f
        prod_meta[fam] = {
            "model_bytes": len(blob_f),
            "null_logit": round(pnl_f, 5),
            "prob_threshold": round(pt_f, 5),
            "margin_threshold": round(mt_f, 4),
            "prod_oof_cal": oof_f,
            "prod_oof_real_cal": real_oof_f,
        }
        if cand_dir is not None:
            (cand_dir / f"otpx_{fam}.bin").write_bytes(blob_f)
        real_str = (
            f"{real_oof_f['tp']}/{real_oof_f['pos_docs']} fp_n={real_oof_f['fp_neg']}"
            if real_oof_f is not None
            else "n/a"
        )
        print(
            f"CANDIDATE {fam}: bytes={len(blob_f)} ({len(blob_f)/1024:.2f} KB) nl={pnl_f:.3f} "
            f"pt={pt_f:.4f} mt={mt_f:.2f} cal_oof={oof_f['tp']}/{oof_f['pos_docs']} real_oof={real_str}",
            flush=True,
        )

    if winner not in prod_blobs:
        raise ValueError(f"No safe production thresholds for {winner}")
    blob = prod_blobs[winner]
    wm = prod_meta[winner]
    out_bin = Path(args.out_bin)
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    out_bin.write_bytes(blob)
    if args.out_swift:
        write_swift_weights(blob, Path(args.out_swift))

    summary = {
        "version": MODEL_VERSION,
        "winner": winner,
        "model_bytes": len(blob),
        "hash_buckets": args.buckets,
        "hash_nonzero": int(np.count_nonzero(qh_prod)),
        "hash_scale": round(hs_prod, 6),
        "null_logit": wm["null_logit"],
        "prob_threshold": wm["prob_threshold"],
        "margin_threshold": wm["margin_threshold"],
        "otpbench_train_docs": n_ob,
        "prod_oof_cal": wm["prod_oof_cal"],
        "prod_oof_real_cal": wm["prod_oof_real_cal"],
        "prod_candidates": prod_meta,
        "ablations": ablations,
        "real_unseen_domain_cv": cv_reports,
    }
    summary_path = out_bin.with_suffix(".bin.summary.json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"WROTE {out_bin} ({len(blob)} bytes, {len(blob)/1024:.2f} KB) winner={winner} nl={wm['null_logit']:.3f} pt={wm['prob_threshold']:.4f} mt={wm['margin_threshold']:.3f}", flush=True)


if __name__ == "__main__":
    main()

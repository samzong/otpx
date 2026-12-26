from __future__ import annotations

import base64
import math
import struct
from pathlib import Path

import numpy as np

from bloom_words import BLOOM_K
from train_ffi import DocStore, HEADER_SIZE, MLP_HIDDEN, MODEL_VERSION, NUM_DENSE
from train_models import GBDTTree


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def compute_doc_predictions(store: DocStore, doc_indices: np.ndarray, c_idx: np.ndarray, logits: np.ndarray, null_logit: float):
    c_pos = np.full(store.n_cands, -1, dtype=np.int32)
    c_pos[c_idx] = np.arange(len(c_idx), dtype=np.int32)
    preds = []
    for di in doc_indices:
        s = int(store.cand_offsets[di])
        e = int(store.cand_offsets[di + 1])
        is_pos = bool(store.is_pos_doc[di])
        gold = store.gold_codes[di]
        if e <= s:
            preds.append((di, None, 0.0, 0.0, 0, is_pos, False))
            continue
        ls = logits[c_pos[s:e]]
        k = e - s
        bi = int(np.argmax(ls))
        s1 = float(ls[bi])
        s2 = float(np.max(np.delete(ls, bi))) if k > 1 else -1e30
        m = max(null_logit, s1)
        z = math.exp(null_logit - m) + float(np.sum(np.exp(ls - m)))
        prob = math.exp(s1 - m) / z if z > 0.0 else 0.0
        margin = 1e30 if k <= 1 else (s1 - s2)
        c1 = store.cand_codes[s + bi]
        preds.append((di, c1, prob, margin, k, is_pos, is_pos and (c1 == gold)))
    return preds


def prior_precision_and_ci(
    tp: int,
    fp_wrong: int,
    fp_neg: int,
    pos_docs: int,
    neg_docs: int,
    pi: float,
) -> tuple[float, float, float]:
    rec = tp / max(1, pos_docs)
    wrong = fp_wrong / max(1, pos_docs)
    fpr = fp_neg / max(1, neg_docs)
    den = pi * (rec + wrong) + (1.0 - pi) * fpr
    point = (pi * rec / den) if den > 0 else 0.0
    r_lo, r_hi = wilson_ci(tp, pos_docs)
    w_lo, w_hi = wilson_ci(fp_wrong, pos_docs)
    f_lo, f_hi = wilson_ci(fp_neg, neg_docs)
    den_lo = pi * (r_lo + w_hi) + (1.0 - pi) * f_hi
    p_lo = (pi * r_lo / den_lo) if den_lo > 0 else 0.0
    den_hi = pi * (r_hi + w_lo) + (1.0 - pi) * f_lo
    p_hi = (pi * r_hi / den_hi) if den_hi > 0 else 0.0
    return point, p_lo, p_hi


def eval_preds(preds, prob_thr: float, margin_thr: float) -> dict:
    tp = fp_wrong = fp_neg = fn = tn = 0
    pos_docs = neg_docs = 0
    for _, c1, prob, margin, k, is_pos, is_ok in preds:
        accepted = (c1 is not None) and (prob >= prob_thr) and (k <= 1 or margin >= margin_thr)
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
    prec_raw = (tp / acc) if acc > 0 else 0.0
    rec = tp / max(1, pos_docs)
    fpr = fp_neg / max(1, neg_docs)
    p_lo, p_hi = wilson_ci(tp, acc) if acc > 0 else (0.0, 0.0)
    r_lo, r_hi = wilson_ci(tp, pos_docs)
    f_lo, f_hi = wilson_ci(fp_neg, neg_docs)
    pi_prec = {}
    p2_lo = p2_hi = 0.0
    for pi in (0.01, 0.02, 0.03, 0.05):
        val, lo, hi = prior_precision_and_ci(tp, fp_wrong, fp_neg, pos_docs, neg_docs, pi)
        pi_prec[f"prec_{int(pi*100)}pct"] = val
        if pi == 0.02:
            p2_lo, p2_hi = lo, hi
    return {
        "pos_docs": pos_docs,
        "neg_docs": neg_docs,
        "tp": tp,
        "fp_wrong": fp_wrong,
        "fp_neg": fp_neg,
        "fn": fn,
        "prec_raw": round(prec_raw, 5),
        "prec_ci95": [round(p_lo, 5), round(p_hi, 5)],
        "recall": round(rec, 5),
        "recall_ci95": [round(r_lo, 5), round(r_hi, 5)],
        "fpr": round(fpr, 6),
        "fpr_ci95": [round(f_lo, 6), round(f_hi, 6)],
        **{k: round(v, 5) for k, v in pi_prec.items()},
        "prec_2pct_ci95": [round(p2_lo, 5), round(p2_hi, 5)],
    }


def calibrate_thresholds_from_preds(
    preds,
    store: DocStore | None = None,
    target_prec: float = 0.999,
    prior: float = 0.02,
    strict_zero_neg_fp: bool = False,
):
    rows = [
        (prob, margin, k, is_pos, is_ok, bool(store.is_real[di]) if store is not None else False)
        for di, c1, prob, margin, k, is_pos, is_ok in preds
        if c1 is not None
    ]
    n_pos = max(1, sum(1 for r in preds if r[5]))
    n_neg = max(1, sum(1 for r in preds if not r[5]))
    n_real_pos = sum(1 for r in preds if r[5] and store is not None and bool(store.is_real[r[0]]))
    n_real_neg = sum(1 for r in preds if (not r[5]) and store is not None and bool(store.is_real[r[0]]))
    n_syn_neg = max(1, n_neg - n_real_neg)
    use_real_cal = (store is not None) and (n_real_pos > 0) and (n_real_neg > 0)

    neg_probs = [r[0] for r in rows if (not r[4]) and ((not use_real_cal) or r[5])]
    cand_probs = [round(float(x), 4) for x in np.linspace(0.75, 0.90, 31)]
    cand_margins = [0.5, 1.0, 1.5, 2.0]

    def _safety_margin(pt_val: float) -> float:
        below = [p for p in neg_probs if p < pt_val]
        return min(pt_val - (max(below) if below else 0.75), 0.04)

    grid = []
    best_fallback = None
    for pt in cand_probs:
        safety_buf = _safety_margin(pt)
        for mt in cand_margins:
            tp = fp_w = fp_n = tp_r = fp_rw = fp_rn = fp_sn = 0
            for prob, margin, k, is_pos, is_ok, is_r in rows:
                if prob >= pt and (k <= 1 or margin >= mt):
                    if is_ok:
                        tp += 1
                        if is_r:
                            tp_r += 1
                    elif is_pos:
                        fp_w += 1
                        if is_r:
                            fp_rw += 1
                    else:
                        fp_n += 1
                        if is_r:
                            fp_rn += 1
                        else:
                            fp_sn += 1
            if use_real_cal:
                rec = tp_r / n_real_pos
                wrong = fp_rw / n_real_pos
                fpr = fp_rn / n_real_neg
                syn_fpr = fp_sn / n_syn_neg
                syn_ok = syn_fpr <= 0.0025
                fp_gate = fp_rn == 0
            else:
                rec = tp / n_pos
                wrong = fp_w / n_pos
                fpr = fp_n / n_neg
                syn_ok = True
                fp_gate = fp_n == 0
            den = prior * (rec + wrong) + (1.0 - prior) * fpr
            p_cal = (prior * rec / den) if (den > 0 and rec > 0) else 0.0
            grid.append((rec, p_cal, pt, mt, syn_ok, fp_gate, safety_buf))
            if best_fallback is None or (syn_ok, p_cal, rec, -pt) > (best_fallback[4], best_fallback[0], best_fallback[1], -best_fallback[2]):
                best_fallback = (p_cal, rec, pt, mt, syn_ok)

    picked = None
    tiers = [target_prec] + [t for t in (0.995, 0.990, 0.980) if t < target_prec]
    for t_prec in tiers:
        feasible = [
            (rec, p_cal, pt, mt, safety_buf)
            for rec, p_cal, pt, mt, syn_ok, fp_gate, safety_buf in grid
            if rec > 0 and syn_ok and p_cal >= t_prec and (not strict_zero_neg_fp or fp_gate)
        ]
        if feasible:
            max_rec = max(r for r, _, _, _, _ in feasible)
            near_best = [x for x in feasible if x[0] >= max_rec - 0.004]
            _, _, pt, mt, _ = max(
                near_best,
                key=lambda x: (round(x[1], 4), round(x[0], 3), round(x[4], 4), x[3], -x[2]),
            )
            picked = (pt, mt)
            break

    if picked is not None:
        pt, mt = picked
    elif strict_zero_neg_fp:
        return calibrate_thresholds_from_preds(preds, store=store, target_prec=target_prec, prior=prior, strict_zero_neg_fp=False)
    else:
        _, _, pt, mt, _ = best_fallback
    return float(pt), float(mt), eval_preds(preds, pt, mt)


def serialize_model(
    kind: int, hash_buckets: int, hash_scale: float, bloom: bytes, q_hash: np.ndarray,
    base_score: float, null_logit: float, prob_thr: float, margin_thr: float,
    payload: bytes, num_trees: int = 0, max_depth: int = 0,
) -> bytes:
    header = bytearray(HEADER_SIZE)
    header[0:4] = b"OTPX"
    struct.pack_into("<H", header, 4, MODEL_VERSION)
    header[6] = kind
    header[7] = 0
    struct.pack_into("<I", header, 8, hash_buckets)
    struct.pack_into("<I", header, 12, NUM_DENSE)
    struct.pack_into("<H", header, 16, num_trees)
    struct.pack_into("<H", header, 18, max_depth)
    struct.pack_into("<f", header, 20, hash_scale)
    struct.pack_into("<f", header, 24, base_score)
    struct.pack_into("<f", header, 28, null_logit)
    struct.pack_into("<f", header, 32, prob_thr)
    struct.pack_into("<f", header, 36, margin_thr)
    struct.pack_into("<H", header, 40, len(bloom))
    struct.pack_into("<H", header, 42, BLOOM_K)
    return bytes(header) + bloom + q_hash.astype(np.int8).tobytes() + payload


def pack_linear_payload(w: list[float], b: float) -> bytes:
    return struct.pack(f"<{NUM_DENSE + 1}f", *w, b)


def pack_mlp12_payload(w1, b1, w2, b2) -> bytes:
    vals = []
    for h in range(MLP_HIDDEN):
        vals.extend(w1[h])
    vals.extend(b1)
    vals.extend(w2)
    vals.append(b2)
    return struct.pack(f"<{len(vals)}f", *vals)


def pack_gbdt_payload(trees: list[GBDTTree]) -> bytes:
    out = bytearray()
    for t in trees:
        for feat, thr in t.nodes:
            out.extend(struct.pack("<BBf", feat, 0, thr))
        for lv in t.leaves:
            out.extend(struct.pack("<f", lv))
    return bytes(out)


def write_rust_weights(blob: bytes, path: Path) -> None:
    lines = ["pub static DEFAULT_MODEL_BYTES: &[u8] = &["]
    for i in range(0, len(blob), 16):
        chunk = ", ".join(str(b) for b in blob[i:i + 16])
        lines.append(f"    {chunk},")
    lines.append("];")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_swift_weights(blob: bytes, path: Path) -> None:
    b64 = base64.b64encode(blob).decode("ascii")
    lines = [
        "import Foundation",
        "",
        "public enum OTPXWeights {",
        f'    public static let modelBase64 = "{b64}"',
        "    public static let modelBytes: [UInt8] = Array(Data(base64Encoded: modelBase64) ?? Data())",
        "}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

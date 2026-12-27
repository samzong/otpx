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
        leader = store.struct_X[s + bi]
        quantity = leader[13] > 0 and leader[49] > 0 and leader[27] == 0
        c1 = None if quantity else store.cand_codes[s + bi]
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
):
    rows = [
        (prob, margin, k, is_pos, is_ok, bool(store.is_real[di]) if store is not None else False)
        for di, c1, prob, margin, k, is_pos, is_ok in preds
        if c1 is not None
    ]
    n_neg = max(1, sum(1 for r in preds if not r[5]))
    n_real_pos = sum(1 for r in preds if r[5] and store is not None and bool(store.is_real[r[0]]))
    n_real_neg = sum(1 for r in preds if (not r[5]) and store is not None and bool(store.is_real[r[0]]))
    n_syn_neg = max(1, n_neg - n_real_neg)
    use_real_cal = (store is not None) and (n_real_pos > 0) and (n_real_neg > 0)

    neg_probs = [r[0] for r in rows if (not r[4]) and ((not use_real_cal) or r[5])]
    cand_probs = [round(float(x), 4) for x in np.linspace(0.90, 0.94, 9)]
    cand_probs.extend([0.95, 0.98, 0.99, 0.995, 0.999, 0.9999])
    cand_margins = [0.5, 1.0, 1.5, 2.0]

    def _safety_margin(pt_val: float) -> float:
        below = [p for p in neg_probs if p < pt_val]
        return min(pt_val - (max(below) if below else 0.86), 0.04)

    best = None
    for pt in cand_probs:
        safety_buf = _safety_margin(pt)
        for mt in cand_margins:
            correct = background_fp = 0
            for prob, margin, k, is_pos, is_ok, is_real in rows:
                if prob < pt or (k > 1 and margin < mt):
                    continue
                if use_real_cal and not is_real:
                    background_fp += not is_pos
                elif not is_ok:
                    break
                else:
                    correct += 1
            else:
                if correct and background_fp / n_syn_neg <= 0.0025:
                    score = (correct, safety_buf, mt, -pt)
                    if best is None or score > best:
                        best = score

    if best is None:
        pt, mt = 1.01, 2.0
    else:
        _, _, mt, neg_pt = best
        pt = -neg_pt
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

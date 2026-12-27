from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from corpus_collect import ensure_output_writable, write_jsonl_atomic

OTP_CUE_RX = re.compile(
    r"(?i)("
    r"verification\s+code|verify\s+code|security\s+code|login\s+code|sign[- ]in\s+code|"
    r"your\s+\S{1,24}\s+(?:verification|verify|security|login|sign[- ]in|auth(?:entication)?|confirmation|access|one[- ]time)\s+code|"
    r"(?:\b|\s)(?:\d{4,8}|[A-Z0-9]{5,8})\s+is\s+your\s+(?!(?:promo|discount|coupon|voucher|referral|order|booking|tracking)\b)(?:\S+\s+){0,3}code|"
    r"(?:verification|login|security|sign[- ]in|one[- ]time|auth)\s+code\b|"
    r"code\s+expires\s+in|"
    r"one[- ]time\s+(?:code|passcode|password|pin)|(?<!meeting\s)(?<!zoom\s)passcode|confirmation\s+code|"
    r"auth(?:entication)?\s+code|access\s+code|\botp\b|\b2fa\s+code\b|\bmfa\s+code\b|"
    r"use\s+(?:this|the|the\s+following)\s+code(?:\s+below)?|"
    r"enter\s+(?:this|the|the\s+following)\s+code(?:\s+below)?|"
    r"(?:your\s+code\s+is|here\s+is\s+your\s+(?:\S{1,20}\s+)?code|"
    r"your\s+(?!(?:promo|discount|coupon|voucher|referral|invite|postal|zip|area|country|sort|swift|bic|order|booking|tracking)\b)[A-Za-z0-9_-]{2,20}\s+code\s*(?:is\b|:))|"
    r"code\s+(?:below\s+)?(?:to\s+sign\s+in|to\s+log\s+in|to\s+verify|to\s+confirm|expires|is\s+valid)|"
    r"验证码|驗證碼|动态码|動態碼|校验码|校驗碼|安全码|安全碼|动态密码|動態密碼|确认码|確認碼|一次性.{0,4}(?:码|密码)|登录码|登錄碼|"
    r"認証コード|確認コード|セキュリティコード|ワンタイム|パスコード|"
    r"인증\s*번호|인증\s*코드|보안\s*코드|확인\s*코드|일회용\s*(?:코드|번호)|"
    r"bestätigungscode|sicherheitscode|einmalcode|code\s+de\s+(?:vérification|sécurité|connexion)|"
    r"código\s+de\s+(?:verificación|seguridad|acceso|verificação|segurança)|codice\s+di\s+(?:verifica|sicurezza)|"
    r"код\s+(?:подтверждения|безопасности)|doğrulama\s+kodu|mã\s+xác\s+minh|kode\s+verifikasi|"
    r"رمز\s+(?:التحقق|التأكيد|الأمان|الدخول|التسجيل|التفعيل|التوثيق|السري|المؤقت|المرور)|رمز(?:\s+\S+){0,2}\s*:\s*\d{4,8}|सत्यापन\s+कोड"
    r")"
)
NEG_STRONG_RX = re.compile(
    r"(?i)(recovery\s+codes?|backup\s+codes?|two-factor\s+recovery|emergency\s+codes?|"
    r"invoice|receipt|refund|your\s+order|order\s*(?:number|id|#)|bill\s+is\s+ready|payment\s+received|"
    r"booking\s+(?:confirmation|number|reference)|flight\s+confirmation|reservation\s+(?:number|code)|"
    r"tracking\s+(?:number|id|#)|(?:promo|discount|coupon|voucher|referral|invite|postal|zip|area|sort|swift|bic)\s+code|"
    r"meeting\s+id|zoom\s+meeting|join\s+zoom|meeting\s+passcode|teams\s+meeting|"
    r"no\s+code\s+(?:is\s+)?required|无需.{0,8}验证码|不需要.{0,8}验证码|"
    r"账单|发票|退款|订单号|快递单号|运单号|reembolso|factura|rechnung|請求書|領収書|영수증|"
    r"pull\s+request|commit\s+[0-9a-f]{7}|@@\s*-\d+,\d+)"
)
NEG_GUARD_RX = re.compile(
    r"(?i)(?:(?:your\s+.{0,28}\bcode\b|验证码|驗證碼|認証コード|인증번호).{0,200}(?:expire|valid|minutes|分钟|分鐘|分|분)|رمز)"
)
STRIP_HTML_RX = re.compile(
    r"(?is)<(script|style|head|title|noscript|iframe|object|canvas|math|svg|xml)\b[^>]*>.*?</\1>|<!--.*?-->"
)
STRIP_XML_NS_RX = re.compile(r"(?is)<((?!o:p\b)[a-zA-Z][a-zA-Z0-9_-]*:[a-zA-Z0-9_-]+)\b[^>]*>.*?</\1>")
STRIP_INLINE_TAGS_RX = re.compile(r"(?is)</?(?:span|b|strong|i|em|u|font|small|big|mark|sub|sup|code|wbr|a|o:p)\b[^>]*>")
STRIP_TAGS_RX = re.compile(r"(?s)<[^>]+>")
MASK_RXS = (
    re.compile(r"https?://[^\s<>\"']+", re.I),
    re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"(?:\(\d{3}\)\s*\d{3}[-\s]\d{4}|\+\d{1,3}[-\s]?\d{2,4}[-\s]?\d{3,4}[-\s]?\d{3,4})"),
    re.compile(r"\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?|\b\d{1,2}:\d{2}(?::\d{2})?\b|\b(?:19|20)\d{2}\s*[-/]\s*(?:19|20)\d{2}\b"),
    re.compile(r"\b[A-Za-z0-9]+(?:[-.:][A-Za-z0-9]+){2,}\b"),
    re.compile(r"(?:[$€£¥₹₩₽]|USD|EUR|GBP|JPY|CNY|RMB)\s*[\d,]+(?:\.\d+)?|(?<!\d)\d+(?:\.\d+)?%", re.I),
)
CODE_TOKEN_RX = re.compile(
    r"(?<![A-Za-z0-9])(?:G-(\d{6})|(\d{3})[-\s](\d{3})|(\d{4})[-\s](\d{4})|(\d{4,8})|([A-Z0-9]{5,8})|([A-Za-z]{5,8}))(?![A-Za-z0-9])"
)
MAX_CODE_LEN = 12


class OtpxResult(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_ubyte * MAX_CODE_LEN), ("code_len", ctypes.c_uint8),
        ("abstained", ctypes.c_uint8), ("candidate_count", ctypes.c_uint16),
        ("s1", ctypes.c_float), ("s2", ctypes.c_float), ("margin", ctypes.c_float), ("prob", ctypes.c_float),
    ]


def _is_plain_quote_boundary(st: str) -> bool:
    if len(st) >= 10 and all(c in "-_" for c in st[:5]) and all(c in "-_" for c in st[-5:]):
        return True
    if len(st) >= 15 and st[:2].lower() == "on" and st[-6:].lower() == "wrote:":
        mid = st[2:-6]
        return mid[0].isspace() and mid[-1].isspace() and len(mid.strip()) <= 80
    return False


def visible_text(s: str, is_html: bool) -> str:
    if is_html:
        s = STRIP_HTML_RX.sub(" ", s)
        s = STRIP_XML_NS_RX.sub(" ", s)
        s = re.sub(r"(?is)<div[^>]+gmail_quote[^>]*>.*$", " ", s)
        s = re.sub(r"(?is)<blockquote[^>]*>.*?</blockquote>", " ", s)
        s = STRIP_INLINE_TAGS_RX.sub("", s)
        s = STRIP_TAGS_RX.sub(" ", s)
    else:
        kept: list[str] = []
        for ln in s.splitlines():
            st = ln.strip()
            if st.startswith(">"):
                continue
            if _is_plain_quote_boundary(st):
                break
            kept.append(ln)
        s = "\n".join(kept)
    s = s.replace("&nbsp;", " ").replace("&zwnj;", "").replace("\u200c", "")
    s = "".join(chr(ord(c) - 0xFEE0) if 0xFF10 <= ord(c) <= 0xFF19 else c for c in s)
    return re.sub(r"\s+", " ", s)


def extract_code_candidates(vis: str) -> list[tuple[str, str, int]]:
    cleaned = vis
    for rx in MASK_RXS:
        cleaned = rx.sub(lambda m: " " * len(m.group(0)), cleaned)
    out: list[tuple[str, str, int]] = []
    for m in CODE_TOKEN_RX.finditer(cleaned):
        g_six, g3a, g3b, g4a, g4b, pure_d, alnum_u, alpha_m = m.groups()
        if g_six:
            out.append((g_six, "g_digit", m.start()))
        elif g3a and g3b:
            out.append((g3a + g3b, "grp33", m.start()))
        elif g4a and g4b:
            out.append((g4a + g4b, "grp44", m.start()))
        elif pure_d:
            if not (len(pure_d) == 4 and 1990 <= int(pure_d) <= 2035):
                out.append((pure_d, f"d{len(pure_d)}", m.start()))
        elif alnum_u:
            if any(c.isdigit() for c in alnum_u) and any(c.isupper() for c in alnum_u):
                out.append((alnum_u, "alnum", m.start()))
        elif alpha_m:
            has_u = any(c.isupper() for c in alpha_m)
            has_l = any(c.islower() for c in alpha_m)
            is_title = alpha_m[0].isupper() and alpha_m[1:].islower()
            upper_cnt = sum(c.isupper() for c in alpha_m)
            switches = sum(1 for k in range(1, len(alpha_m)) if alpha_m[k].isupper() != alpha_m[k - 1].isupper())
            is_brand_camel = (
                (upper_cnt == 2 and alpha_m[0].isupper() and switches == 3)
                or (upper_cnt == 1 and alpha_m[0].islower() and switches <= 2)
                or (switches <= 2 and upper_cnt >= 2 and alpha_m[-1].isupper())
            )
            if has_u and has_l and not is_title and not is_brand_camel:
                out.append((alpha_m, "mixed_alpha", m.start()))
    return out


def kind_rank(k: str) -> int:
    if k in ("d6", "g_digit", "grp33"):
        return 0
    return 1 if k in ("d4", "d5", "d7", "d8", "grp44") else (2 if k == "alnum" else 3)


def label_record(r: dict[str, Any]) -> dict[str, Any] | None:
    subj = r.get("subject", "")
    plain = r.get("plain", "")
    html = r.get("html", "")
    vis_p = visible_text(plain, False) if plain else ""
    vis_h = visible_text(html, True) if html else ""
    tags = set(r.get("tags", []))
    full_cue = bool(OTP_CUE_RX.search(subj) or OTP_CUE_RX.search(vis_p[:2500]) or OTP_CUE_RX.search(vis_h[:2500]))
    strong_neg = bool(NEG_STRONG_RX.search(subj) or NEG_STRONG_RX.search(vis_p[:1200]) or NEG_STRONG_RX.search(vis_h[:1200]))
    c_subj = extract_code_candidates(subj)
    c_plain = extract_code_candidates(vis_p)
    c_html = extract_code_candidates(vis_h)

    gold: str | None = None
    gold_kind: str | None = None
    if full_cue and not strong_neg:
        subj_vals = {v: k for v, k, _ in c_subj}
        body_pool = c_plain if c_plain else c_html
        body_vals = {v: k for v, k, _ in body_pool}
        shared_non_alpha = [v for v in subj_vals if v in body_vals and body_vals[v] != "mixed_alpha"]
        shared_all = [v for v in subj_vals if v in body_vals]
        if len(shared_non_alpha) == 1:
            gold, gold_kind = shared_non_alpha[0], body_vals[shared_non_alpha[0]]
        elif body_pool:
            src = vis_p if c_plain else vis_h
            best_scored: dict[str, tuple[tuple[int, int, bool, int, int], int, str]] = {}
            for cue_m in OTP_CUE_RX.finditer(src):
                c_start, c_end = cue_m.start(), cue_m.end()
                is_post = bool(re.search(r"(?i)is\s+your", cue_m.group(0)))
                for v, k, p in body_pool:
                    dist = abs(p - c_end) if p >= c_start else abs(c_start - p)
                    if dist > 160:
                        continue
                    score = (1 if k == "mixed_alpha" else 0, 1 if (p < c_start and not is_post) else 0, dist > 55, kind_rank(k), dist)
                    if v not in best_scored or score < best_scored[v][0]:
                        best_scored[v] = (score, dist, k)
            if best_scored:
                ranked = sorted(best_scored.items(), key=lambda kv: kv[1][0])
                if len(ranked) == 1 or ranked[0][1][0][:2] < ranked[1][1][0][:2] or ranked[0][1][1] + 15 < ranked[1][1][1]:
                    gold, gold_kind = ranked[0][0], ranked[0][1][2]
            elif len(shared_all) == 1:
                gold, gold_kind = shared_all[0], body_vals[shared_all[0]]
            elif len(c_subj) == 1:
                gold, gold_kind, _ = c_subj[0]
        elif len(c_subj) == 1:
            gold, gold_kind, _ = c_subj[0]

    if gold is not None:
        h64 = any(v == gold for v, _, _ in c_html)
        use_html = bool(html) and (not plain or h64)
        chosen = html if (use_html and h64) else (plain if plain else html)
        is_html = chosen == html and bool(html)
        split_label, default_family = "pos", "unk"
    elif (
        not full_cue
        and not NEG_GUARD_RX.search(subj + " " + vis_p[:800] + " " + vis_h[:800])
        and (strong_neg or any(t.startswith("neg_") or t in ("bg_inbox", "bg_archive") for t in tags))
    ):
        is_html = (int(hashlib.sha256(r["id"].encode("utf-8")).hexdigest()[:4], 16) % 100) < 65 if (html and plain) else bool(html)
        chosen = html if is_html else plain
        split_label, default_family = "neg", "neg"
    else:
        return None
    complete = bool(r.get("html_complete_64k", True) if is_html else r.get("plain_complete_64k", True))
    return {
        "id": r["id"], "group": r["group"], "family": sorted(tags)[0] if tags else default_family,
        "split_label": split_label, "gold_code": gold, "code_kind": gold_kind,
        "subject": subj, "from": r["from"], "body": chosen, "is_html": is_html, "is_complete": complete,
    }


def run_label(input_path: Path, output_path: Path, overwrite: bool) -> dict[str, Any]:
    ensure_output_writable(output_path, overwrite)
    out: list[dict[str, object]] = []
    counts: Counter[str] = Counter()
    code_types: Counter[str] = Counter()
    with input_path.open("r", encoding="utf-8", newline="\n") as fh:
        for line in fh:
            if not line.strip():
                continue
            rec = label_record(json.loads(line))
            if rec is None:
                counts["ambig"] += 1
            else:
                counts[rec["split_label"]] += 1
                if rec["code_kind"]:
                    code_types[rec["code_kind"]] += 1
                out.append(rec)
    write_jsonl_atomic(output_path, out)
    groups = len({r["group"] for r in out})
    return {"pos": counts["pos"], "neg": counts["neg"], "ambig": counts["ambig"], "groups": groups, "code_types": dict(code_types.most_common())}


def resolve_dylib(spec: str) -> Path:
    if spec != "auto":
        return Path(spec)
    root = Path(__file__).resolve().parents[1]
    for name in ("libotpx_core.dylib", "libotpx_core.so"):
        cand = root / "target" / "release" / name
        if cand.exists():
            return cand
    raise FileNotFoundError("Compiled libotpx_core not found in target/release; run cargo build --release -p otpx-core")


def run_eval(input_path: Path, dylib_spec: str, model_path: Path | None) -> dict[str, Any]:
    lib = ctypes.CDLL(str(resolve_dylib(dylib_spec)))
    lib.otpx_workspace_size.restype = ctypes.c_size_t
    lib.otpx_workspace_init.argtypes = [ctypes.c_void_p]
    lib.otpx_extract.argtypes = [
        ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
        ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
        ctypes.c_uint8, ctypes.c_uint8, ctypes.POINTER(OtpxResult),
    ]
    lib.otpx_extract.restype = ctypes.c_int32
    ws = ctypes.create_string_buffer(lib.otpx_workspace_size())
    lib.otpx_workspace_init(ws)
    model_bytes = model_path.read_bytes() if model_path is not None else None
    if model_bytes == b"":
        raise ValueError(f"Empty model file: {model_path}")
    m_len = len(model_bytes) if model_bytes is not None else 0
    tp = fp_wrong = fp_neg = fn = pos_docs = neg_docs = 0
    ids: dict[str, list[str]] = {"fp_wrong": [], "fp_neg": [], "fn": []}
    res = OtpxResult()
    with input_path.open("r", encoding="utf-8", newline="\n") as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            lbl = r.get("split_label")
            if lbl not in ("pos", "neg"):
                continue
            sb = str(r.get("subject", "")).encode("utf-8", errors="ignore")
            fb = str(r.get("from", "")).encode("utf-8", errors="ignore")
            bb = str(r.get("body", "")).encode("utf-8", errors="ignore")
            rc = lib.otpx_extract(ws, model_bytes, m_len, sb, len(sb), fb, len(fb), bb, len(bb), int(bool(r.get("is_html"))), int(bool(r.get("is_complete", True))), ctypes.byref(res))
            if rc != 0:
                raise RuntimeError(f"otpx_extract failed with status {rc}")
            pred = None if res.abstained else bytes(res.code[:res.code_len]).decode("ascii", errors="ignore")
            if lbl == "pos":
                pos_docs += 1
                if pred is None:
                    fn += 1
                    ids["fn"].append(str(r.get("id", "")))
                elif pred == r.get("gold_code"):
                    tp += 1
                else:
                    fp_wrong += 1
                    ids["fp_wrong"].append(str(r.get("id", "")))
            else:
                neg_docs += 1
                if pred is not None:
                    fp_neg += 1
                    ids["fp_neg"].append(str(r.get("id", "")))
    rec = tp / max(1, pos_docs)
    wrong = fp_wrong / max(1, pos_docs)
    fpr = fp_neg / max(1, neg_docs)
    den = 0.02 * (rec + wrong) + 0.98 * fpr
    return {
        "pos_docs": pos_docs, "neg_docs": neg_docs, "tp": tp, "fp_wrong": fp_wrong, "fp_neg": fp_neg, "fn": fn,
        "recall": round(rec, 5), "fpr": round(fpr, 6), "prec_2pct": round((0.02 * rec / den) if den > 0 else 0.0, 5),
        "fp_wrong_ids": ids["fp_wrong"], "fp_neg_ids": ids["fp_neg"], "fn_ids": ids["fn"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Corpus labeler and read-only inbox evaluator for otpx")
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("label")
    lp.add_argument("--input", type=Path, required=True)
    lp.add_argument("--output", type=Path, required=True)
    lp.add_argument("--overwrite", action="store_true")
    ep = sub.add_parser("eval")
    ep.add_argument("--input", "--corpus", type=Path, required=True)
    ep.add_argument("--dylib", default="auto")
    ep.add_argument("--model", type=Path, default=Path(__file__).resolve().parents[1] / "artifacts" / "otpx.bin")
    args = ap.parse_args(argv)
    if args.cmd == "label":
        print(json.dumps(run_label(args.input, args.output, args.overwrite), sort_keys=True))
    else:
        print(json.dumps(run_eval(args.input, args.dylib, args.model), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

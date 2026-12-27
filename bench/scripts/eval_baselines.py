from __future__ import annotations

import argparse
import ctypes
import html
import json
import math
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

from visibility import extract_visible_text

NAIVE_6DIGIT_RE = re.compile(r"(?<![A-Za-z0-9])([0-9]{6})(?![A-Za-z0-9])")

CAND_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"([0-9]{3}[-\s][0-9]{3}|[0-9]{4}[-\s][0-9]{4}|[0-9]{4,8}|(?=[A-Za-z0-9]{5,8}(?![A-Za-z0-9]))(?:[A-Z0-9]*[A-Z][A-Z0-9]*[0-9][A-Z0-9]*|[A-Z0-9]*[0-9][A-Z0-9]*[A-Z][A-Z0-9]*|[A-Za-z]{5,8}))"
    r"(?![A-Za-z0-9])"
)

URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
EMAIL_RE = re.compile(r"\S+@\S+\.\S+")
DATE_RE = re.compile(r"\b20[0-9]{2}[-/.][01]?[0-9][-/.][0-3]?[0-9]\b")
YEAR_RANGE_RE = re.compile(r"(?:©|copyright|\(c\))\s*(?:19|20)[0-9]{2}(?:\s*-\s*(?:19|20)[0-9]{2})?", re.IGNORECASE)

OTP_KEYWORDS = (
    "verification code", "security code", "one-time", "one time", "passcode",
    "otp", "2fa", "mfa", "login code", "sign-in code", "auth code",
    "confirm your", "verify your", "pin", "code",
    "验证码", "驗證碼", "校验码", "动态码", "確認コード", "認証コード", "ワンタイム",
    "인증번호", "인증 코드", "bestätigungscode", "sicherheitscode", "einmalcode",
    "code de vérification", "code de sécurité", "code à usage unique",
    "código de verificación", "código de seguridad", "código",
    "codice di verifica", "codice", "verificatiecode", "код подтверждения", "код",
    "kod weryfikacyjny", "doğrulama kodu", "رمز التحقق", "קוד אימות", "सत्यापन कोड",
    "mã xác minh", "mã xác thực", "รหัสยืนยัน", "kode verifikasi", "verifieringskod",
    "bekræftelseskode", "bekreftelseskode", "vahvistuskoodi", "ověřovací kód",
    "код підтвердження", "cod de verificare", "ellenőrző kód", "κωδικός επαλήθευσης",
)

COMMON_ALPHA_WORDS = frozenset({
    "email", "hello", "thank", "thanks", "please", "enter", "click", "login",
    "signin", "reset", "below", "using", "valid", "never", "share", "ignore",
    "team", "world", "order", "total", "price", "error", "build", "https",
    "style", "table", "width", "color", "inbox", "reply", "admin", "users",
    "token", "links", "about", "there", "where", "which", "their", "would",
    "could", "should", "after", "other", "first", "hours", "clock", "today",
    "month", "years", "phone", "group", "issue", "merge", "patch", "diffs",
    "files", "lines", "value", "class", "image", "title", "frame", "pixel",
    "align", "right", "space", "media", "print",
})


class OtpxCResult(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_uint8 * 12),
        ("code_len", ctypes.c_uint8),
        ("abstained", ctypes.c_uint8),
        ("candidate_count", ctypes.c_uint16),
        ("s1", ctypes.c_float),
        ("s2", ctypes.c_float),
        ("margin", ctypes.c_float),
        ("prob", ctypes.c_float),
    ]


class OtpxNativeRunner:
    def __init__(self, dylib_path: Path, model_path: Path | None) -> None:
        lib = ctypes.CDLL(str(dylib_path))
        lib.otpx_workspace_size.restype = ctypes.c_size_t
        lib.otpx_workspace_init.argtypes = [ctypes.c_void_p]
        lib.otpx_extract.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_uint8, ctypes.c_uint8,
            ctypes.POINTER(OtpxCResult),
        ]
        lib.otpx_extract.restype = ctypes.c_int32
        lib.otpx_get_candidate.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
        lib.otpx_get_candidate.restype = ctypes.c_int32
        self.lib = lib
        self.ws = ctypes.create_string_buffer(lib.otpx_workspace_size())
        lib.otpx_workspace_init(self.ws)
        if model_path:
            self.model_bytes = model_path.read_bytes()
        else:
            lib.otpx_model_data.restype = ctypes.c_void_p
            lib.otpx_model_size.restype = ctypes.c_size_t
            self.model_bytes = ctypes.string_at(lib.otpx_model_data(), lib.otpx_model_size())
        self.min_prob, self.min_margin = struct.unpack_from("<ff", self.model_bytes, 32)

    def predict(self, subject: str, sender: str, body: str, is_html: bool, is_complete: bool = True) -> str | None:
        sb = subject.encode("utf-8", errors="ignore")
        fb = sender.encode("utf-8", errors="ignore")
        bb = body.encode("utf-8", errors="ignore")
        out = OtpxCResult()
        rc = self.lib.otpx_extract(
            self.ws,
            self.model_bytes,
            len(self.model_bytes),
            sb, len(sb),
            fb, len(fb),
            bb, len(bb),
            1 if is_html else 0,
            1 if is_complete else 0,
            ctypes.byref(out),
        )
        if rc != 0:
            raise RuntimeError(f"otpx_extract failed with status {rc}")
        self.result = out
        if out.abstained != 0 or out.code_len == 0:
            return None
        return bytes(out.code[:out.code_len]).decode("ascii", errors="ignore")

    def miss_reason(self, gold: str, visible: bool) -> str:
        out = self.result
        code = ctypes.create_string_buffer(12)
        for index in range(out.candidate_count):
            length = self.lib.otpx_get_candidate(self.ws, index, code, None)
            if not 1 <= length <= len(code):
                raise RuntimeError(f"Invalid candidate length {length}")
            if code.raw[:length].decode("ascii") == normalize_otp_code(gold):
                break
        else:
            return "candidate_missing" if visible else "outside_visible_prefix"
        if out.prob < self.min_prob:
            return "low_probability"
        if out.candidate_count > 1 and out.margin < self.min_margin:
            return "low_margin"
        return "policy_rejection"

    def evaluate(self, records: list[dict], window: str, limit: int | None) -> dict:
        predictions = {}
        misses = Counter()
        for record in records:
            raw = record["body"].encode()
            complete = limit is None or len(raw) <= limit
            body = record["body"] if complete else raw[:limit].decode(errors="ignore")
            pred = self.predict(record["subject"], record["from"], body, record["is_html"], complete)
            predictions[record["id"]] = pred
            if pred is None and record["label"] == "positive":
                visible = complete or record["truncation"][window + "_visible"]
                misses[self.miss_reason(record["gold_code"], visible)] += 1
        metrics = compute_metrics(records, predictions)
        if misses.total() != metrics["fn"]:
            raise ValueError("Miss counts do not match the number of false negatives")
        metrics["miss_reasons"] = dict(sorted(misses.items()))
        return metrics


def normalize_otp_code(code: str | None) -> str | None:
    if code is None:
        return None
    return code.replace("-", "").replace(" ", "")


def extract_text(subject: str, body: str, is_html: bool) -> str:
    text = extract_visible_text(body, is_html)
    if is_html:
        text = html.unescape(text)
    return f"{subject}\n{text}"


def predict_naive_6digit(subject: str, body: str, is_html: bool) -> str | None:
    text = extract_text(subject, body, is_html)
    m = NAIVE_6DIGIT_RE.search(text)
    return m.group(1) if m else None


def predict_keyword_proximity(subject: str, body: str, is_html: bool) -> str | None:
    text = extract_text(subject, body, is_html)
    cleaned = URL_RE.sub(" ", text)
    cleaned = EMAIL_RE.sub(" ", cleaned)
    cleaned = DATE_RE.sub(" ", cleaned)
    cleaned = YEAR_RANGE_RE.sub(" ", cleaned)
    low = cleaned.lower()

    kw_spans: list[tuple[int, int]] = []
    for kw in OTP_KEYWORDS:
        start = 0
        while True:
            idx = low.find(kw, start)
            if idx < 0:
                break
            kw_spans.append((idx, idx + len(kw)))
            start = idx + max(1, len(kw))
    if not kw_spans:
        return None

    best_score = None
    best_code = None
    for m in CAND_RE.finditer(cleaned):
        tok = m.group(1)
        if tok.isalpha():
            if tok.lower() in COMMON_ALPHA_WORDS:
                continue
            if tok.islower() or tok.istitle() or tok.isupper():
                continue
        if len(tok) == 4 and tok.isdigit():
            val = int(tok)
            if 1990 <= val <= 2035:
                continue
        s, e = m.start(1), m.end(1)
        min_dist = min(
            0 if (ks <= e and s <= ke) else min(abs(s - ke), abs(ks - e))
            for ks, ke in kw_spans
        )
        if min_dist > 80:
            continue
        is_digit6 = 1 if (len(tok) == 6 and tok.isdigit()) else 0
        score = (min_dist, -is_digit6, -len(tok))
        if best_score is None or score < best_score:
            best_score = score
            best_code = tok
    return best_code


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> list[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return [round(max(0.0, center - half), 5), round(min(1.0, center + half), 5)]


def _compute_pass(records: list[dict], preds: dict[str, str | None], prior: float, normalize: bool) -> dict:
    tp = fp_wrong = fp_neg = fn = tn = 0
    pos_docs = neg_docs = 0

    by_lang: dict[str, Counter[str]] = defaultdict(Counter)
    by_trap: dict[str, Counter[str]] = defaultdict(Counter)
    by_kind: dict[str, Counter[str]] = defaultdict(Counter)
    by_proj: dict[str, Counter[str]] = defaultdict(Counter)
    by_trunc_4k: dict[str, Counter[str]] = defaultdict(Counter)
    by_trunc_16k: dict[str, Counter[str]] = defaultdict(Counter)

    for rec in records:
        rid = rec["id"]
        pred = preds.get(rid)
        lang = rec["language"]
        proj = rec["source_project"]
        if rec["label"] == "positive":
            pos_docs += 1
            gold = rec["gold_code"]
            kind = rec["code_kind"]
            t4 = str(rec["truncation"]["imap_4k_visible"])
            t16 = str(rec["truncation"]["imap_16k_visible"])
            by_lang[lang]["pos"] += 1
            by_kind[kind]["pos"] += 1
            by_proj[proj]["pos"] += 1
            by_trunc_4k[t4]["pos"] += 1
            by_trunc_16k[t16]["pos"] += 1
            matched = (normalize_otp_code(pred) == normalize_otp_code(gold)) if normalize else (pred == gold)
            if pred is None:
                fn += 1
                by_lang[lang]["fn"] += 1
                by_kind[kind]["fn"] += 1
                by_proj[proj]["fn"] += 1
                by_trunc_4k[t4]["fn"] += 1
                by_trunc_16k[t16]["fn"] += 1
            elif matched:
                tp += 1
                by_lang[lang]["tp"] += 1
                by_kind[kind]["tp"] += 1
                by_proj[proj]["tp"] += 1
                by_trunc_4k[t4]["tp"] += 1
                by_trunc_16k[t16]["tp"] += 1
            else:
                fp_wrong += 1
                by_lang[lang]["fp_wrong"] += 1
                by_kind[kind]["fp_wrong"] += 1
                by_proj[proj]["fp_wrong"] += 1
                by_trunc_4k[t4]["fp_wrong"] += 1
                by_trunc_16k[t16]["fp_wrong"] += 1
        else:
            neg_docs += 1
            trap = rec["trap_category"]
            by_lang[lang]["neg"] += 1
            by_trap[trap]["neg"] += 1
            by_proj[proj]["neg"] += 1
            if pred is not None:
                fp_neg += 1
                by_lang[lang]["fp_neg"] += 1
                by_trap[trap]["fp_neg"] += 1
                by_proj[proj]["fp_neg"] += 1
            else:
                tn += 1

    acc = tp + fp_wrong + fp_neg
    prec = tp / acc if acc > 0 else 0.0
    rec_rate = tp / max(1, pos_docs)
    fpr = fp_neg / max(1, neg_docs)
    wrong_rate = fp_wrong / max(1, pos_docs)
    denom_pi = prior * (rec_rate + wrong_rate) + (1.0 - prior) * fpr
    prec_2pct = (prior * rec_rate / denom_pi) if denom_pi > 0 else 0.0

    def summarize_pos_neg(table: dict[str, Counter[str]]) -> dict:
        out = {}
        for k in sorted(table):
            c = table[k]
            row = dict(c)
            if c["pos"] > 0:
                row["recall"] = round(c["tp"] / c["pos"], 4)
            if c["neg"] > 0:
                row["fpr"] = round(c["fp_neg"] / c["neg"], 4)
            out[k] = row
        return out

    return {
        "pos_docs": pos_docs,
        "neg_docs": neg_docs,
        "tp": tp,
        "fp_wrong": fp_wrong,
        "fp_neg": fp_neg,
        "fn": fn,
        "tn": tn,
        "precision": round(prec, 5),
        "precision_ci95": wilson_ci(tp, acc),
        "recall": round(rec_rate, 5),
        "recall_ci95": wilson_ci(tp, pos_docs),
        "fpr": round(fpr, 6),
        "fpr_ci95": wilson_ci(fp_neg, neg_docs),
        "wrong_code_rate": round(wrong_rate, 5),
        "precision_at_2pct_prior": round(prec_2pct, 5),
        "by_language": summarize_pos_neg(by_lang),
        "by_trap_category": summarize_pos_neg(by_trap),
        "by_code_kind": summarize_pos_neg(by_kind),
        "by_source_project": summarize_pos_neg(by_proj),
        "by_imap_4k_visible": summarize_pos_neg(by_trunc_4k),
        "by_imap_16k_visible": summarize_pos_neg(by_trunc_16k),
    }


def _compact_summary(m: dict) -> dict:
    keys = (
        "pos_docs", "neg_docs", "tp", "fp_wrong", "fp_neg", "fn", "tn",
        "precision", "precision_ci95", "recall", "recall_ci95",
        "fpr", "fpr_ci95", "wrong_code_rate", "precision_at_2pct_prior",
    )
    return {k: m[k] for k in keys}


def compute_metrics(records: list[dict], preds: dict[str, str | None], prior: float = 0.02) -> dict:
    raw = _compute_pass(records, preds, prior=prior, normalize=False)
    norm = _compute_pass(records, preds, prior=prior, normalize=True)
    raw["exact_raw_match"] = _compact_summary(raw)
    raw["normalized_code_match"] = {
        **_compact_summary(norm),
        "by_code_kind": norm["by_code_kind"],
    }
    return raw


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def resolve_otpx_dylib(spec: str) -> Path:
    if spec and spec != "auto":
        p = Path(spec).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"Shared library not found at explicit path: {p}")
        return p
    repo_root = Path(__file__).resolve().parents[2]
    if sys.platform == "darwin":
        names = ("libotpx_core.dylib", "libotpx_core.so", "otpx_core.dll")
    elif sys.platform == "win32":
        names = ("otpx_core.dll", "libotpx_core.so", "libotpx_core.dylib")
    else:
        names = ("libotpx_core.so", "libotpx_core.dylib", "otpx_core.dll")
    for base in (repo_root / "target" / "release", Path("target/release")):
        for name in names:
            cand = base / name
            if cand.exists():
                return cand
    raise FileNotFoundError(
        f"Could not locate libotpx_core shared library (spec={spec!r}). Run `cargo build --release --workspace` first."
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "test.jsonl")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "reports" / "benchmark_summary.json")
    ap.add_argument("--extra-preds", action="append", default=[])
    ap.add_argument("--otpx-dylib", type=str, default="")
    ap.add_argument("--otpx-model", type=Path, default=None)
    ap.add_argument("--otpx-name", default="otpx_v2_joint")
    args = ap.parse_args()

    records = load_jsonl(args.test)
    results: dict[str, dict] = {}
    imap_ablation: dict[str, dict] = {}

    for name, fn in (
        ("naive_6digit_regex", predict_naive_6digit),
        ("keyword_proximity_heuristic", predict_keyword_proximity),
    ):
        preds = {r["id"]: fn(r["subject"], r["body"], r["is_html"]) for r in records}
        metrics = compute_metrics(records, preds)
        results[name] = metrics
        nm = metrics["normalized_code_match"]
        print(
            f"{name}: exact(Prec={metrics['precision']:.4f} Rec={metrics['recall']:.4f} FPR={metrics['fpr']:.4f} P@2%={metrics['precision_at_2pct_prior']:.4f}) "
            f"norm(Prec={nm['precision']:.4f} Rec={nm['recall']:.4f} P@2%={nm['precision_at_2pct_prior']:.4f})",
            flush=True,
        )

    if args.otpx_dylib:
        runner = OtpxNativeRunner(resolve_otpx_dylib(args.otpx_dylib), args.otpx_model)
        metrics = runner.evaluate(records, "full_body", None)
        results[args.otpx_name] = metrics
        nm = metrics["normalized_code_match"]
        print(
            f"{args.otpx_name}: exact(Prec={metrics['precision']:.4f} Rec={metrics['recall']:.4f} FPR={metrics['fpr']:.4f} P@2%={metrics['precision_at_2pct_prior']:.4f} wrong={metrics['fp_wrong']} fp_neg={metrics['fp_neg']}) "
            f"norm(Prec={nm['precision']:.4f} Rec={nm['recall']:.4f} P@2%={nm['precision_at_2pct_prior']:.4f} wrong={nm['fp_wrong']})",
            flush=True,
        )
        for window, limit in (("imap_4k", 4096), ("imap_16k", 16384), ("full_body", None)):
            wm = runner.evaluate(records, window, limit) if limit else metrics
            label = window + "_bytes" if limit else window
            imap_ablation[label] = {
                "exact_raw_match": wm["exact_raw_match"],
                "normalized_code_match": _compact_summary(wm["normalized_code_match"]),
                "miss_reasons": wm["miss_reasons"],
            }

    for spec in args.extra_preds:
        if "=" not in spec:
            raise ValueError(f"Expected name=path for --extra-preds, got {spec}")
        name, pred_path = spec.split("=", 1)
        preds = {row["id"]: row.get("pred_code") for row in load_jsonl(Path(pred_path))}
        metrics = compute_metrics(records, preds)
        results[name] = metrics

    payload: dict = {
        "test_path": str(args.test.name),
        "test_records": len(records),
        "baselines": results,
    }
    if imap_ablation:
        payload["imap_window_ablation"] = imap_ablation
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

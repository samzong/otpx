from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
from pathlib import Path
from typing import Any

from corpus_imap import (
    AccountCreds, SEXPR_TOK_RE, TextPartInfo, collect_text_parts, decode_body,
    load_mailbell_accounts, open_readonly_imap, parse_headers, parse_sexpr,
)
from corpus_sanitize import (
    HeaderMeta, Sanitizer, extract_domain, extract_safe_role, html_head_style_bytes,
    select_domain_capped, sha_hex, subject_looks_like_otp, subject_skeleton_hash,
)

GMAIL_QUERIES: tuple[tuple[str, str, int], ...] = (
    ("otp_en", "(verification OR verify OR passcode OR otp OR \"security code\" OR \"login code\" OR \"one-time\" OR \"sign-in code\" OR \"confirmation code\" OR \"2FA\" OR \"MFA\" OR \"auth code\" OR \"access code\" OR \"pin code\" OR \"code is\" OR \"single-use\" OR \"temporary code\" OR \"token\")", 8000),
    ("otp_cjk", "(验证码 OR 驗證碼 OR 动态码 OR 動態碼 OR 校验码 OR 校驗碼 OR 安全码 OR 安全碼 OR 动态密码 OR 動態密碼 OR 确认码 OR 確認碼 OR 校验 OR 認証コード OR 確認コード OR ワンタイム OR セキュリティコード OR パスコード OR 인증번호 OR 인증코드 OR 보안코드 OR 확인코드 OR 일회용)", 6000),
    ("otp_eu", "(\"code de vérification\" OR \"code de sécurité\" OR \"code de connexion\" OR \"Bestätigungscode\" OR \"Sicherheitscode\" OR \"Einmalcode\" OR \"código de verificación\" OR \"código de seguridad\" OR \"código de acceso\" OR \"codice di verifica\" OR \"codice di sicurezza\" OR \"código de verificação\" OR \"código de segurança\" OR \"код подтверждения\" OR \"код безопасности\" OR \"doğrulama kodu\" OR \"mã xác minh\" OR \"kode verifikasi\")", 5000),
    ("neg_billing", "(invoice OR receipt OR refund OR order OR billing OR payment OR subscription OR statement OR charge OR 账单 OR 发票 OR 退款 OR 订单 OR 收据 OR 請求書 OR 領収書 OR 영수증 OR factura OR reembolso OR Rechnung)", 6000),
    ("neg_booking_ship", "(reservation OR itinerary OR booking OR flight OR hotel OR tracking OR shipment OR delivered OR package OR \"confirmation number\" OR 预订 OR 机票 OR 酒店 OR 快递 OR 物流 OR 予約 OR 예약)", 5000),
    ("neg_promo", "(discount OR promo OR coupon OR sale OR \"% off\" OR voucher OR cashback OR 优惠 OR 折扣 OR 促销)", 4500),
    ("neg_meeting", "(invitation OR meeting OR calendar OR zoom OR \"google meet\" OR teams OR webinar OR \"meeting id\" OR 会议 OR 邀请 OR 会議 OR 회의)", 4000),
    ("neg_code_dev", "(from:github.com OR \"pull request\" OR \"commit\" OR \"issue\" OR \"pipeline\" OR \"deployment\" OR \"workflow\" OR \"build failed\" OR \"error code\" OR \"status code\" OR \"exit code\" OR \"traceback\" OR \"exception\" OR sentry OR linear OR jira OR gitlab)", 5000),
    ("neg_sec_magic", "(\"magic link\" OR \"confirm your email\" OR \"verify your email\" OR \"activate your account\" OR \"reset your password\" OR \"new sign-in\" OR \"new login\" OR \"security alert\" OR \"recovery code\" OR \"backup code\" OR \"did not request\" OR \"no code required\" OR 无需 OR 登录提醒)", 5000),
)
OTP_TAGS = frozenset({"otp_en", "otp_cjk", "otp_eu"})
UID_RE = re.compile(rb"\bUID\s+(\d+)\b", re.IGNORECASE)
UID_STR_RE = re.compile(r"\bUID\s+(\d+)\b", re.IGNORECASE)
BODY_SEC_RE = re.compile(rb"BODY\[([0-9.]+)\]", re.IGNORECASE)
LITERAL_LEN_RE = re.compile(r"\{\d+\}\s*$")
FETCH_START_RE = re.compile(r"^\s*\d+\s*\(")


def _close_imap(imap: Any) -> None:
    try:
        imap.logout()
    except Exception:
        if hasattr(imap, "shutdown"):
            try:
                imap.shutdown()
            except Exception:
                pass


def _reassemble_fetch_blobs(data: list[Any]) -> list[str]:
    blobs: list[str] = []
    cur = ""
    for item in data:
        if isinstance(item, tuple):
            head = item[0].decode("utf-8", errors="replace")
            lit = item[1].decode("utf-8", errors="replace").replace("\\", "\\\\").replace('"', '\\"')
            piece = LITERAL_LEN_RE.sub(f'"{lit}"', head)
        elif isinstance(item, bytes):
            piece = item.decode("utf-8", errors="replace")
        else:
            continue
        if cur and FETCH_START_RE.match(piece):
            blobs.append(cur)
            cur = piece
        else:
            cur += piece
    if cur:
        blobs.append(cur)
    return blobs


def search_uids(imap: Any, exists: int, bg_target: int) -> dict[int, list[str]]:
    uid_tags: dict[int, set[str]] = {}
    caps = {
        c.decode("ascii", "ignore").upper() if isinstance(c, bytes) else str(c).upper()
        for c in getattr(imap, "capabilities", ())
    }
    if "X-GM-EXT-1" in caps:
        for tag, query, limit in GMAIL_QUERIES:
            imap.literal = query.encode("utf-8")
            typ, data = imap.uid("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW")
            if typ == "OK" and data and data[0]:
                for uid in [int(u) for u in data[0].split() if u.isdigit()][-limit:]:
                    uid_tags.setdefault(uid, set()).add(tag)
    if exists > 0 and bg_target > 0:
        step = max(1, exists // bg_target)
        seqs = list(range(exists, 0, -step))[:bg_target]
        for start in range(0, len(seqs), 200):
            typ, data = imap.fetch(",".join(str(s) for s in seqs[start:start + 200]), "(UID)")
            if typ == "OK" and data:
                for item in data:
                    blob = item[0] if isinstance(item, tuple) else item
                    match = UID_RE.search(blob) if isinstance(blob, bytes) else None
                    if match:
                        uid_tags.setdefault(int(match.group(1)), set()).add("bg_archive")
    return {uid: sorted(tags) for uid, tags in uid_tags.items()}


def fetch_headers(imap: Any, cred: AccountCreds, uid_tags: dict[int, list[str]]) -> list[HeaderMeta]:
    uids = sorted(uid_tags, reverse=True)
    metas: list[HeaderMeta] = []
    for start in range(0, len(uids), 200):
        batch = ",".join(str(u) for u in uids[start:start + 200])
        typ, data = imap.uid("FETCH", batch, "(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
        if typ != "OK" or not data:
            continue
        for idx, item in enumerate(data):
            if not isinstance(item, tuple):
                continue
            m_uid = UID_RE.search(item[0])
            if not m_uid and idx + 1 < len(data) and isinstance(data[idx + 1], bytes):
                m_uid = UID_RE.search(data[idx + 1])
            if not m_uid:
                continue
            uid = int(m_uid.group(1))
            subj, sender = parse_headers(item[1])
            dom = extract_domain(sender)
            tags = tuple(uid_tags.get(uid, ()))
            metas.append(HeaderMeta(
                cred.acct_idx, cred.acct_tag, uid, sha_hex(dom, 12),
                sha_hex(f"{cred.acct_tag}:{uid}:{dom}", 16), extract_safe_role(sender),
                subj, subject_skeleton_hash(subj), tags,
                bool(OTP_TAGS.intersection(tags)) or subject_looks_like_otp(subj),
            ))
    return metas


def collect_account_records(
    imap: Any,
    selected: list[HeaderMeta],
    personal_terms: list[str],
    max_part_bytes: int,
) -> list[dict[str, object]]:
    meta_by_uid = {m.uid: m for m in selected}
    parts_by_uid: dict[int, tuple[TextPartInfo | None, TextPartInfo | None]] = {}
    uids = sorted(meta_by_uid, reverse=True)
    for start in range(0, len(uids), 100):
        batch = ",".join(str(u) for u in uids[start:start + 100])
        typ, data = imap.uid("FETCH", batch, "(UID BODYSTRUCTURE)")
        if typ != "OK" or not data:
            continue
        for text in _reassemble_fetch_blobs(data):
            m_uid = UID_STR_RE.search(text)
            bs_idx = text.upper().find("BODYSTRUCTURE")
            paren = text.find("(", bs_idx) if (m_uid and bs_idx >= 0) else -1
            if paren < 0 or not m_uid:
                continue
            tree, _ = parse_sexpr(SEXPR_TOK_RE.findall(text[paren:]))
            parts: list[TextPartInfo] = []
            collect_text_parts(tree, [], parts)
            plain_p = next((p for p in parts if p.subtype == "PLAIN"), None)
            html_p = next((p for p in parts if p.subtype == "HTML"), None)
            if plain_p or html_p:
                parts_by_uid[int(m_uid.group(1))] = (plain_p, html_p)

    records: list[dict[str, object]] = []
    for uid in uids:
        if uid not in parts_by_uid:
            continue
        plain_p, html_p = parts_by_uid[uid]
        fetch_items = ["UID"] + [
            f"BODY.PEEK[{p.section}]<0.{max_part_bytes}>" for p in (plain_p, html_p) if p
        ]
        typ, data = imap.uid("FETCH", str(uid), f"({' '.join(fetch_items)})")
        if typ != "OK" or not data:
            continue
        raw_sections: dict[str, bytes] = {}
        for item in data:
            if isinstance(item, tuple):
                sec_m = BODY_SEC_RE.search(item[0])
                if sec_m:
                    raw_sections[sec_m.group(1).decode("ascii")] = item[1]
        meta = meta_by_uid[uid]
        san = Sanitizer(meta.msg_salt, personal_terms)
        rec: dict[str, object] = {
            "id": f"{meta.acct_tag}_{meta.uid}",
            "acct": meta.acct_tag,
            "group": meta.group_hash,
            "tags": list(meta.tags),
            "subject": san.sanitize_text_segment(meta.subject_raw),
            "from": f"{meta.safe_role}@d-{meta.group_hash}.example",
            "has_plain": plain_p is not None and plain_p.section in raw_sections,
            "has_html": html_p is not None and html_p.section in raw_sections,
        }
        for prefix, part in (("plain", plain_p), ("html", html_p)):
            if not part or part.section not in raw_sections:
                continue
            raw = raw_sections[part.section]
            text, ok = decode_body(raw, part.encoding, part.charset)
            complete = (part.octets <= 0 or len(raw) >= part.octets) and len(raw) < max_part_bytes and ok
            rec[f"{prefix}_octets"] = part.octets
            rec[f"{prefix}_raw_len"] = len(raw)
            rec[f"{prefix}_encoding"] = part.encoding
            rec[f"{prefix}_charset"] = part.charset
            rec[f"{prefix}_complete_64k"] = complete
            for limit, label in ((4096, "4k"), (16384, "16k"), (32768, "32k")):
                sub = text if len(raw) <= limit else decode_body(raw[:limit], part.encoding, part.charset)[0]
                rec[f"{prefix}_chars_{label}"] = len(sub)
            if prefix == "html":
                rec["html_head_style_bytes"] = html_head_style_bytes(text)
                rec["html"] = san.sanitize_html(text)
            else:
                rec["plain"] = san.sanitize_text_segment(text)
        if "plain" in rec or "html" in rec:
            records.append(rec)
    return records


def ensure_output_writable(out_path: Path, overwrite: bool) -> None:
    if out_path.is_symlink():
        raise ValueError(f"Refusing to write symlink output: {out_path}")
    if out_path.is_dir():
        raise IsADirectoryError(f"Output path is a directory: {out_path}")
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"Output exists: {out_path}. Back it up first or pass --overwrite.")
    created = not out_path.parent.exists()
    out_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if created:
        os.chmod(out_path.parent, 0o700)


def write_jsonl_atomic(out_path: Path, records: list[dict[str, object]]) -> int:
    tmp_path = out_path.parent / f".{out_path.name}.tmp.{os.getpid()}.{secrets.token_hex(4)}"
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, out_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return len(records)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only IMAP corpus collector and sanitizer for otpx")
    ap.add_argument("--output", type=Path, default=Path("~/.local/share/otpx-corpus/sanitized_corpus.jsonl").expanduser())
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--mailbell", action="store_true")
    ap.add_argument("--account", action="append", default=[])
    ap.add_argument("--imap-host", default="imap.gmail.com")
    ap.add_argument("--imap-port", type=int, default=993)
    ap.add_argument("--imap-user", default=os.environ.get("OTPX_IMAP_USER", ""))
    ap.add_argument("--redact-term", action="append", default=[])
    ap.add_argument("--otp-cap", type=int, default=10)
    ap.add_argument("--neg-cap", type=int, default=15)
    ap.add_argument("--bg-target", type=int, default=10000)
    ap.add_argument("--max-part-bytes", type=int, default=65536)
    args = ap.parse_args(argv)

    if args.max_part_bytes <= 0 or args.otp_cap < 0 or args.neg_cap < 0 or args.bg_target < 0:
        raise ValueError("Caps, bg-target, and max-part-bytes must be positive/non-negative")
    ensure_output_writable(args.output, args.overwrite)
    if args.mailbell:
        creds = load_mailbell_accounts({a.lower() for a in args.account})
    else:
        if not args.imap_user:
            raise RuntimeError("Provide --mailbell or --imap-user / OTPX_IMAP_USER")
        creds = [AccountCreds(
            1, "a1", args.imap_user, args.imap_host, args.imap_port,
            os.environ.get("OTPX_IMAP_PASSWORD") or None,
            os.environ.get("OTPX_IMAP_ACCESS_TOKEN") or None,
        )]
    if not creds:
        raise RuntimeError("No matching accounts found")

    all_headers: list[HeaderMeta] = []
    conns: dict[int, Any] = {}
    try:
        for cred in creds:
            imap, _, exists = open_readonly_imap(cred)
            conns[cred.acct_idx] = imap
            uid_tags = search_uids(imap, exists, args.bg_target)
            all_headers.extend(fetch_headers(imap, cred, uid_tags))
        sel_otp, sel_neg, o_cap, n_cap = select_domain_capped(all_headers, args.otp_cap, args.neg_cap)
        selected = sel_otp + sel_neg
        extra_terms = [t.strip() for t in args.redact_term if t.strip()]
        env_terms = [t.strip() for t in os.environ.get("OTPX_REDACT_TERMS", "").split(",") if t.strip()]
        all_records: list[dict[str, object]] = []
        for cred in creds:
            acct_sel = [h for h in selected if h.acct_idx == cred.acct_idx]
            local_part = cred.email.split("@", 1)[0]
            terms = [local_part, local_part.split("+", 1)[0], *extra_terms, *env_terms]
            all_records.extend(collect_account_records(conns[cred.acct_idx], acct_sel, terms, args.max_part_bytes))
        written = write_jsonl_atomic(args.output, all_records)
        print(f"WRITTEN={written} CAPS=({o_cap},{n_cap}) OUTPUT={args.output}")
        return 0
    finally:
        for imap in conns.values():
            _close_imap(imap)


if __name__ == "__main__":
    sys.exit(main())

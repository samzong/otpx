from __future__ import annotations

import hashlib
import itertools
import random
import re
from dataclasses import dataclass

_ROLE_ALIASES: dict[str, str] = {
    "noreply": "noreply no-reply donotreply do-not-reply",
    "verify": "verify verification",
    "security": "security security-noreply account-security-noreply",
    "auth": "auth authentication",
    "login": "login signin sign-in",
    "account": "account accounts",
    "billing": "billing payment payments",
    "invoice": "invoice invoices",
    "orders": "order orders",
    "receipts": "receipt receipts",
    "refunds": "refund refunds",
    "support": "support help",
    "notifications": "notification notifications notify ci bot",
    "alerts": "alert alerts",
    "meeting": "meet meeting meetings",
    "newsletter": "newsletter news digest",
    "promo": "promo promotions",
    "shipping": "shipping delivery",
    "booking": "reservation reservations booking bookings",
}
_IDENTITY_ROLES = ("calendar", "zoom", "marketing", "github", "gitlab")
SAFE_ROLE_MAP: dict[str, str] = {
    **{role: role for role in _IDENTITY_ROLES},
    **{alias: role for role, words in _ROLE_ALIASES.items() for alias in words.split()},
}

OTP_SUBJECT_CUES: tuple[str, ...] = (
    "verification", "verify code", "security code", "login code", "sign-in code", "sign in code",
    "passcode", "one-time", "one time", "otp", "2fa", "mfa", "confirmation code", "access code",
    "auth code", "pin code", "验证码", "驗證碼", "动态码", "動態碼", "校验码", "校驗碼", "安全码",
    "动态密码", "确认码", "認証コード", "確認コード", "ワンタイム", "セキュリティコード",
    "인증번호", "인증코드", "보안코드", "확인코드", "bestätigungscode", "sicherheitscode",
    "code de vérification", "código de verificación", "código de verificação", "codice di verifica",
    "код подтверждения", "doğrulama kodu", "mã xác minh", "kode verifikasi",
)

COMMON_WORDS: frozenset[str] = frozenset(
    """
    the and for with your from this that have has had will would could should code login signin sign
    verify verification confirm confirmation security account email address password reset access enter
    please below above expires expire minutes minute hours hour seconds valid never share anyone request
    requested ignore safely received hello hi dear team thanks thank regards best support help click
    button link browser device location time date welcome start started order invoice receipt refund
    payment amount total subtotal billing price discount promo coupon offer save percent shipping
    delivery tracking number status update updated error failed failure alert warning notice github
    commit pull issue branch merge review comment diff meeting calendar invite invitation google zoom
    teams event join end monday tuesday wednesday thursday friday saturday sunday january february march
    april may june july august september october november december jan feb mar apr jun jul aug sep oct
    nov dec utc gmt pst pdt est edt cst jst kst cet http https www com org net io ai one two three four
    five six seven eight nine zero once only here copy paste use using used new old more info
    information privacy policy terms service rights reserved copyright unsubscribe manage preferences
    settings notification notifications message sent automatically reply noreply automated continue
    complete process attempt passcode otp pin mfa 2fa token magic activate activation auth
    authentication authorize authorized session member workspace project organization company user name
    goodbye footer header view online version mobile desktop app web site money credit card bank charge
    charged paid due balance statement summary details detail item items qty quantity tax fee free plan
    trial monthly annual renew renewal canceled cancelled pending approved success denied invalid
    expired locked blocked suspicious activity unusual action required important
    """.split()
)

_URL_PAT = r"https?://[^\s<>\"')\]}]+"
_EMAIL_PAT = r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
_TEXT_ATTR = r"(?:alt|title|content|aria-label|placeholder|summary|data-[a-z0-9_-]+)\s*=\s*"
LINK_OR_EMAIL_RX = re.compile(rf"(?i)(?P<url>{_URL_PAT})|(?P<email>{_EMAIL_PAT})")
TAG_SCRUB_RX = re.compile(
    rf"(?i)(?<![A-Za-z0-9_:-])(?P<attr>{_TEXT_ATTR})"
    rf"(?:\"(?P<dq>[^\"]*)\"|'(?P<sq>[^']*)'|(?P<uq>[^\s>\"']+))"
    rf"|(?P<mailto>mailto:[^\s<>\"')\]}}]+)|(?P<url>{_URL_PAT})|(?P<email>{_EMAIL_PAT})"
)
CLOSE_HIDDEN_RX = {
    "style": re.compile(r"(?is)</style\b[^>]*>"),
    "script": re.compile(r"(?is)</script\b[^>]*>"),
}
ALNUM_TOK_RX = re.compile(r"[A-Za-z0-9]{2,}")
HEAD_STYLE_RX = re.compile(r"(?is)<(head|style)\b[^>]*>.*?</\1>")
TAG_RE = re.compile(r"(?s)<!--.*?-->|<!--.*$|<[^>]*>")


def sha_hex(text: str, length: int = 10) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def extract_domain(sender: str) -> str:
    if "@" not in sender:
        return "unknown"
    dom = sender.rsplit("@", 1)[1].lower()
    dom = re.split(r"[>\s\"');,]", dom, maxsplit=1)[0].rstrip(".")
    return dom or "unknown"


def extract_safe_role(sender: str) -> str:
    local = sender.rsplit("@", 1)[0] if "@" in sender else ""
    match = re.search(r"[A-Za-z0-9._+-]+$", local)
    return SAFE_ROLE_MAP.get(match.group(0).lower().split("+", 1)[0], "noreply") if match else "noreply"


def subject_skeleton_hash(subject: str) -> str:
    normalized = re.sub(
        r"[a-z0-9]+",
        lambda m: "#" if any("0" <= c <= "9" for c in m.group(0)) else m.group(0),
        subject.lower(),
    )
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return sha_hex(normalized, 8)


def subject_looks_like_otp(subject: str) -> bool:
    lower = subject.lower()
    return any(cue in lower for cue in OTP_SUBJECT_CUES)


def html_head_style_bytes(html_text: str) -> int:
    return sum(len(m.group(0).encode("utf-8")) for m in HEAD_STYLE_RX.finditer(html_text))


@dataclass(frozen=True)
class HeaderMeta:
    acct_idx: int
    acct_tag: str
    uid: int
    group_hash: str
    msg_salt: str
    safe_role: str
    subject_raw: str
    subj_skeleton: str
    tags: tuple[str, ...]
    is_suspect_otp: bool


def select_diverse(items: list[HeaderMeta], cap: int) -> list[HeaderMeta]:
    unique = list({(h.acct_idx, h.uid): h for h in items}.values())
    if len(unique) <= cap:
        return unique
    by_skel: dict[str, list[HeaderMeta]] = {}
    for item in unique:
        by_skel.setdefault(item.subj_skeleton, []).append(item)
    buckets = [
        sorted(by_skel[key], key=lambda h: (h.acct_idx, h.uid))
        for key in sorted(by_skel)
    ]
    buckets.sort(key=lambda b: (-len(b), b[0].subj_skeleton))
    picked = [bucket[-1] for bucket in buckets[:cap]]
    if len(picked) >= cap:
        return picked
    pools = [bucket[-2::-1] for bucket in buckets]
    for cand in itertools.chain.from_iterable(itertools.zip_longest(*pools)):
        if cand is not None:
            picked.append(cand)
            if len(picked) >= cap:
                break
    return picked


def select_domain_capped(
    headers: list[HeaderMeta],
    otp_cap: int = 10,
    neg_cap: int = 15,
    max_otp: int = 5500,
    max_neg: int = 13500,
) -> tuple[list[HeaderMeta], list[HeaderMeta], int, int]:
    otp_by_dom: dict[str, list[HeaderMeta]] = {}
    neg_by_dom: dict[str, list[HeaderMeta]] = {}
    for header in headers:
        target = otp_by_dom if header.is_suspect_otp else neg_by_dom
        target.setdefault(header.group_hash, []).append(header)

    def cap_groups(
        groups: dict[str, list[HeaderMeta]],
        cap: int,
        limit: int,
        steps: tuple[int, ...],
    ) -> tuple[list[HeaderMeta], int]:
        out = [item for dom in sorted(groups) for item in select_diverse(groups[dom], cap)]
        for next_cap in steps:
            if len(out) <= limit or next_cap >= cap:
                continue
            cap = next_cap
            out = [item for dom in sorted(groups) for item in select_diverse(groups[dom], cap)]
        return out, cap

    sel_otp, otp_cap = cap_groups(otp_by_dom, otp_cap, max_otp, (8, 6, 5, 4))
    sel_neg, neg_cap = cap_groups(neg_by_dom, neg_cap, max_neg, (12, 10, 8, 6, 5, 4, 3, 2, 1))
    return sel_otp, sel_neg, otp_cap, neg_cap


class Sanitizer:
    LOWERS = "abcdefghjkmnpqrstuvwxyz"
    UPPERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    DIGITS = "0123456789"

    def __init__(self, salt: str, personal_terms: list[str] | tuple[str, ...] = ()) -> None:
        self.salt = salt
        self.token_map: dict[str, str] = {}
        self.rng = random.Random(salt)
        self.personal_rxs: list[re.Pattern[str]] = []
        for term in sorted((t.strip() for t in personal_terms if t.strip()), key=len, reverse=True):
            if term.isascii() and len(term) >= 3:
                self.personal_rxs.append(
                    re.compile(r"(?i)(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])")
                )
            elif not term.isascii() and len(term) >= 2:
                self.personal_rxs.append(re.compile(re.escape(term), re.IGNORECASE))

    def map_token(self, raw: str) -> str:
        cached = self.token_map.get(raw)
        if cached is not None:
            return cached
        if raw.isdigit() and len(raw) == 4 and 1990 <= int(raw) <= 2035:
            out = str(2015 + self.rng.randrange(12))
        else:
            chars: list[str] = []
            for idx, ch in enumerate(raw):
                if "0" <= ch <= "9":
                    chars.append("0" if idx == 0 and raw[0] == "0" else self.rng.choice(self.DIGITS))
                elif "A" <= ch <= "Z":
                    chars.append(self.rng.choice(self.UPPERS))
                elif "a" <= ch <= "z":
                    chars.append(self.rng.choice(self.LOWERS))
                else:
                    chars.append(ch)
            out = "".join(chars)
        self.token_map[raw] = out
        return out

    def sanitize_url(self, url: str) -> str:
        scheme = "http://" if url.lower().startswith("http://") else "https://"
        if "://" not in url:
            return f"{scheme}d-00000000.example/p/{min(len(url), 80)}"
        after = url.split("://", 1)[1]
        host = re.split(r"[/?#:]", after, maxsplit=1)[0].lower()
        return f"{scheme}d-{sha_hex(host + self.salt, 8)}.example/p/{min(len(after), 120)}"

    def sanitize_email(self, raw: str) -> str:
        parts = raw.split("@", 1)
        dom = sha_hex(parts[1].lower() + self.salt, 8) if len(parts) == 2 else "00000000"
        return f"u{sha_hex(raw.lower() + self.salt, 4)}@d-{dom}.example"

    def _scrub_plain_chunk(self, chunk: str) -> str:
        text = chunk
        for rx in self.personal_rxs:
            text = rx.sub("user", text)

        def replace_token(match: re.Match[str]) -> str:
            tok = match.group(0)
            if any("0" <= c <= "9" for c in tok):
                return tok if len(tok) <= 2 else self.map_token(tok)
            if len(tok) <= 3 or tok.lower() in COMMON_WORDS:
                return tok
            has_upper = any("A" <= c <= "Z" for c in tok)
            has_lower = any("a" <= c <= "z" for c in tok)
            if (has_upper and has_lower and 4 <= len(tok) <= 10) or (has_upper and len(tok) >= 5):
                return self.map_token(tok)
            return tok

        return ALNUM_TOK_RX.sub(replace_token, text)

    def sanitize_text_segment(self, segment: str) -> str:
        parts: list[str] = []
        pos = 0
        for match in LINK_OR_EMAIL_RX.finditer(segment):
            if match.start() > pos:
                parts.append(self._scrub_plain_chunk(segment[pos:match.start()]))
            fn = self.sanitize_url if match.lastgroup == "url" else self.sanitize_email
            parts.append(fn(match.group(0)))
            pos = match.end()
        if pos < len(segment):
            parts.append(self._scrub_plain_chunk(segment[pos:]))
        return "".join(parts)

    def _sanitize_tag(self, tag: str) -> str:
        def replace_part(match: re.Match[str]) -> str:
            attr = match.group("attr")
            if attr is not None:
                for group, quote in (("dq", '"'), ("sq", "'"), ("uq", "")):
                    if match.group(group) is not None:
                        return f"{attr}{quote}{self.sanitize_text_segment(match.group(group))}{quote}"
            if match.group("mailto") is not None:
                return "mailto:u@d-00000000.example"
            if match.group("url") is not None:
                return self.sanitize_url(match.group(0))
            return self.sanitize_email(match.group(0))

        return TAG_SCRUB_RX.sub(replace_part, tag)

    def sanitize_html(self, html_text: str) -> str:
        out: list[str] = []
        pos = 0
        while pos < len(html_text):
            match = TAG_RE.search(html_text, pos)
            if not match:
                out.append(self.sanitize_text_segment(html_text[pos:]))
                break
            if match.start() > pos:
                out.append(self.sanitize_text_segment(html_text[pos:match.start()]))
            tag = match.group(0)
            pos = match.end()
            if tag.startswith("<!--"):
                end = "-->" if (tag.endswith("-->") and len(tag) >= 7) else ""
                out.append("<!--" + " " * max(0, len(tag.encode("utf-8")) - 4 - len(end)) + end)
                continue
            out.append(self._sanitize_tag(tag))
            name_m = re.match(r"<\s*(style|script)\b", tag, re.IGNORECASE)
            if name_m and not tag.rstrip().endswith("/>"):
                close_m = CLOSE_HIDDEN_RX[name_m.group(1).lower()].search(html_text, pos)
                if close_m:
                    out.append(" " * len(html_text[pos:close_m.start()].encode("utf-8")))
                    out.append(self._sanitize_tag(close_m.group(0)))
                    pos = close_m.end()
                else:
                    out.append(" " * len(html_text[pos:].encode("utf-8")))
                    break
        return "".join(out)

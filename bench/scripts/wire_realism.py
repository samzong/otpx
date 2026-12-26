from __future__ import annotations

import random
import re

TRAP_CATEGORIES: tuple[str, ...] = (
    "magic_link_only",
    "negated_security_alert",
    "meeting_passcode",
    "commerce_billing_refund",
    "dev_ci_diff_log",
    "marketing_promo_newsletter",
)

CODE_KIND_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("digits_6", 70),
    ("digits_4", 10),
    ("digits_5_7_8", 5),
    ("grouped", 5),
    ("upper_alnum", 6),
    ("mixed_alpha_alnum", 4),
)

UPPER_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
LOWER_CHARS = "abcdefghijkmnopqrstuvwxyz"
DIGITS = "0123456789"

SAFE_APP_NAMES: tuple[str, ...] = (
    "Acme Cloud", "Northwind Vault", "Contoso Hub", "Harbor Desk",
    "Kestrel Ops", "Pinecone Studio", "Vellum Pay", "Meridian Sync",
    "Bramble ID", "Cinder Mail", "Fjord Grid", "Quartz Ledger",
)

SAFE_SENDERS: tuple[str, ...] = (
    "noreply@auth.example.com",
    "security@id.example.org",
    "notify@app.example.net",
    "no-reply@accounts.example.com",
    "updates@mail.example.org",
    "billing@orders.example.net",
    "ci@dev.example.com",
    "team@service.example.org",
)

STREETS: tuple[str, ...] = (
    "410 Terry Ave N, Suite 300",
    "742 Evergreen Terrace, Floor 4",
    "1600 Amphitheatre Pkwy, Bldg B",
    "221B Baker St, Office 12",
    "88 Market St, Suite 1400",
    "19 Rue de la Paix, 2e etage",
)

CITIES: tuple[str, ...] = (
    "Seattle, WA", "Austin, TX", "Boston, MA", "Denver, CO",
    "Chicago, IL", "Toronto, ON", "Berlin", "Dublin",
)

DEV_FILES: tuple[str, ...] = (
    "src/auth/session.rs",
    "pkg/mailer/render.go",
    "app/services/token.ts",
    "internal/queue/retry.py",
    "crates/parser/html.rs",
)


def pick_code_kind(rng: random.Random) -> str:
    kinds = [k for k, _ in CODE_KIND_WEIGHTS]
    weights = [w for _, w in CODE_KIND_WEIGHTS]
    return rng.choices(kinds, weights=weights, k=1)[0]


def generate_otp_code(rng: random.Random, kind: str) -> str:
    if kind == "digits_6":
        if rng.random() < 0.12:
            return "0" + "".join(rng.choices(DIGITS, k=5))
        return "".join(rng.choices(DIGITS, k=6))
    if kind == "digits_4":
        return "".join(rng.choices(DIGITS, k=4))
    if kind == "digits_5_7_8":
        length = rng.choice((5, 7, 8))
        return "".join(rng.choices(DIGITS, k=length))
    if kind == "grouped":
        sep = rng.choice(("-", " "))
        if rng.random() < 0.8:
            return "".join(rng.choices(DIGITS, k=3)) + sep + "".join(rng.choices(DIGITS, k=3))
        return "".join(rng.choices(DIGITS, k=4)) + sep + "".join(rng.choices(DIGITS, k=4))
    if kind == "upper_alnum":
        chars = [rng.choice(UPPER_CHARS), rng.choice(DIGITS)]
        chars.extend(rng.choices(UPPER_CHARS + DIGITS, k=4))
        rng.shuffle(chars)
        return "".join(chars)
    if rng.random() < 0.55:
        chars = [rng.choice(UPPER_CHARS), rng.choice(LOWER_CHARS)]
        chars.extend(rng.choices(UPPER_CHARS + LOWER_CHARS, k=4))
    else:
        chars = [rng.choice(UPPER_CHARS), rng.choice(LOWER_CHARS), rng.choice(DIGITS)]
        chars.extend(rng.choices(UPPER_CHARS + LOWER_CHARS + DIGITS, k=3))
    rng.shuffle(chars)
    return "".join(chars)


def make_decoy_digits(rng: random.Random, length: int = 6, forbidden: set[str] | None = None) -> str:
    for _ in range(40):
        val = str(rng.randint(10 ** (length - 1), 10 ** length - 1))
        if not forbidden or all(f not in val and val not in f for f in forbidden):
            return val
    return "8" * length


def build_style_css(rng: random.Random, target_bytes: int) -> str:
    blocks = [
        "body,table,td,p,a,li,blockquote{-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%;}",
        "table,td{mso-table-lspace:0pt;mso-table-rspace:0pt;border-collapse:collapse;}",
        "img{-ms-interpolation-mode:bicubic;border:0;height:auto;line-height:100%;outline:none;text-decoration:none;}",
        "a[x-apple-data-detectors]{color:inherit!important;text-decoration:none!important;}",
        "@media only screen and (max-width:600px){\n  .container{width:100%!important;padding:12px!important;}\n  .stack-col{display:block!important;width:100%!important;}\n}",
        "@media (prefers-color-scheme:dark){\n  body,.bg-page{background-color:#0f172a!important;color:#e2e8f0!important;}\n  .card{background-color:#1e293b!important;}\n  .muted{color:#94a3b8!important;}\n}",
    ]
    out = []
    size = 0
    idx = 0
    while size < target_bytes:
        if idx < len(blocks):
            line = blocks[idx]
        else:
            pad = rng.randint(1, 32)
            col = f"#{rng.randint(0, 0xFFFFFF):06x}"
            fs = rng.randint(11, 22)
            lh = fs + rng.randint(4, 10)
            line = f".em-slot-{idx}{{padding:{pad}px {pad+2}px;margin:0;color:{col};font-size:{fs}px;line-height:{lh}px;letter-spacing:0.2px;}}"
        out.append(line)
        size += len(line) + 1
        idx += 1
    css = "\n".join(out)
    return css[:target_bytes] if len(css) > target_bytes + 80 else css


def build_mso_xml() -> str:
    return (
        "<!--[if gte mso 9]><xml>"
        "<o:OfficeDocumentSettings><o:AllowPNG/><o:PixelsPerInch>96</o:PixelsPerInch></o:OfficeDocumentSettings>"
        "</xml><![endif]-->"
        "<!--[if mso]><style>table,td,p,a{font-family:Arial,sans-serif!important;}</style><![endif]-->"
    )


def build_mso_vml_badge(rng: random.Random, label: str) -> str:
    color = rng.choice(("#2563eb", "#0f766e", "#334155", "#7c3aed"))
    return (
        f'<!--[if mso]><v:rect xmlns:v="urn:schemas-microsoft-com:vml" fillcolor="{color}" '
        f'strokecolor="{color}" style="height:40px;width:200px;">'
        f'<w:anchorlock xmlns:w="urn:schemas-microsoft-com:office:word"/>'
        f'<center style="color:#ffffff;font-family:Arial,sans-serif;font-size:14px;">{label}</center>'
        f'</v:rect><![endif]-->'
    )


def build_zero_width_preheader(rng: random.Random, preview: str) -> str:
    repeats = rng.randint(18, 45)
    pad = "&zwnj;&#847;" * repeats
    return (
        '<div data-otpbench-inject="preheader" '
        'style="display:none;max-height:0px;overflow:hidden;opacity:0;font-size:1px;line-height:1px;">'
        f"{preview}{pad}</div>"
    )


def build_tracking_url(rng: random.Random, forbidden: set[str] | None = None) -> str:
    tid = make_decoy_digits(rng, 6, forbidden)
    hex_tok = f"{rng.randint(0x100000, 0xFFFFFF):06x}"
    src = rng.choice(("txmail", "lifecycle", "auth_notice", "digest"))
    return f"https://track.example.com/click?id={tid}&amp;utm_source={src}&amp;utm_medium=email&amp;sig={hex_tok}"


def build_tracking_url_plain(rng: random.Random, forbidden: set[str] | None = None) -> str:
    tid = make_decoy_digits(rng, 6, forbidden)
    hex_tok = f"{rng.randint(0x100000, 0xFFFFFF):06x}"
    src = rng.choice(("txmail", "lifecycle", "auth_notice", "digest"))
    return f"https://track.example.com/click?id={tid}&utm_source={src}&utm_medium=email&sig={hex_tok}"


def build_company_footer_html(rng: random.Random, app: str, forbidden: set[str] | None = None) -> str:
    street = rng.choice(STREETS)
    city = rng.choice(CITIES)
    postal = make_decoy_digits(rng, rng.choice((5, 6)), forbidden)
    phone_tail = make_decoy_digits(rng, 4, forbidden)
    return (
        '<div data-otpbench-inject="footer" style="margin-top:24px;font-size:12px;color:#64748b;border-top:1px solid #e2e8f0;padding-top:12px;">'
        f"<p>&copy; 2026 {app} Inc. &middot; {street}, {city} {postal}</p>"
        f"<p>Support phone: +1-555-0100 ext. {phone_tail} &middot; Unsubscribe preferences updated in account settings.</p>"
        "</div>"
    )


def build_company_footer_text(rng: random.Random, app: str, forbidden: set[str] | None = None) -> str:
    street = rng.choice(STREETS)
    city = rng.choice(CITIES)
    postal = make_decoy_digits(rng, rng.choice((5, 6)), forbidden)
    phone_tail = make_decoy_digits(rng, 4, forbidden)
    return f"\n--\n(c) 2026 {app} Inc. | {street}, {city} {postal} | +1-555-0100 ext. {phone_tail}"


def build_quoted_thread_html(rng: random.Random, forbidden: set[str] | None = None) -> str:
    ticket = make_decoy_digits(rng, 6, forbidden)
    day = rng.randint(10, 24)
    hour = rng.randint(8, 19)
    minute = rng.randint(10, 58)
    return (
        '<div data-otpbench-inject="quote" class="gmail_quote">'
        f'<div class="gmail_attr">On Mon, Dec {day}, 2026 at {hour}:{minute:02d} AM Support &lt;helpdesk@example.org&gt; wrote:</div>'
        '<blockquote class="gmail_quote" style="margin:0 0 0 .8ex;border-left:1px solid #ccc;padding-left:1ex;">'
        f"Previous ticket reference #{ticket} was closed after routine review. Reply above this line if needed."
        "</blockquote></div>"
    )


def build_quoted_thread_text(rng: random.Random, forbidden: set[str] | None = None) -> str:
    ticket = make_decoy_digits(rng, 6, forbidden)
    day = rng.randint(10, 24)
    hour = rng.randint(8, 19)
    minute = rng.randint(10, 58)
    return (
        f"\n\nOn Mon, Dec {day}, 2026 at {hour}:{minute:02d} AM Support <helpdesk@example.org> wrote:\n"
        f"> Previous ticket reference #{ticket} was closed after routine review.\n"
        "> Reply above this line if you have follow-up questions."
    )


def build_dev_diff_block(rng: random.Random, forbidden: set[str] | None = None) -> tuple[str, str]:
    fname = rng.choice(DEV_FILES)
    sha_a = f"{rng.randint(100000, 999999)}"
    sha_b = f"{rng.randint(100000, 999999)}"
    if forbidden:
        sha_a = make_decoy_digits(rng, 6, forbidden)
        sha_b = make_decoy_digits(rng, 6, forbidden)
    line_no = rng.randint(100, 420)
    http_code = rng.choice((200, 404, 502, 503))
    exit_code = rng.choice((0, 1, 2, 137))
    req_id = make_decoy_digits(rng, 6, forbidden)
    raw = (
        f"diff --git a/{fname} b/{fname}\n"
        f"index {sha_a}a1..{sha_b}b2 100644\n"
        f"--- a/{fname}\n"
        f"+++ b/{fname}\n"
        f"@@ -{line_no},4 +{line_no},5 @@\n"
        f" status_code = {http_code}\n"
        f"-retries = 2\n"
        f"+retries = 4\n"
        f" exit_code = {exit_code}\n"
        f'payload = {{"request_id": "{req_id}", "status": "ok", "http": {http_code}}}\n'
        f"Traceback (most recent call last):\n"
        f'  File "{fname}", line {line_no + 2}, in dispatch\n'
        f"    RuntimeError: upstream timeout ({http_code}) after {exit_code + 3}s"
    )
    html_blk = (
        '<pre data-otpbench-inject="devblock" style="background:#0f172a;color:#e2e8f0;padding:12px;overflow-x:auto;font-family:monospace;font-size:12px;">'
        f"<code>{raw}</code></pre>"
    )
    return html_blk, raw


def scrub_placeholders(text: str) -> str:
    text = re.sub(r"\{\{[^{}]*\}\}", "value", text)
    text = text.replace("{{", "(")
    while "}}" in text:
        text = text.replace("}}", "}\n}")
    text = text.replace("${", "(")
    text = text.replace("<%", "").replace("%>", "")
    text = text.replace("%s", "user")
    text = text.replace("{0}", "value")
    text = re.sub(r"\{[0-9]+\}", "item", text)
    text = re.sub(r"%\[\d+\]s", "user", text)
    text = text.replace("%d", "5")
    text = re.sub(r"\*\|[^|*]+\|\*", "Acme Cloud", text)
    text = re.sub(r"\[%[^%]+%\]", "value", text)
    text = re.sub(r"<#[^>]+>", "", text)
    text = re.sub(r"</#[^>]+>", "", text)
    text = re.sub(r"<@[^>]+>", "", text)
    text = re.sub(r"</@[^>]+>", "", text)
    text = re.sub(r"\{%[^%]+%\}", "", text)
    return text

from __future__ import annotations

import json
import random
import string
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Sample:
    id: str
    group: str
    family: str
    lang: str
    kind: str
    subject: str
    sender: str
    body: str
    is_html: bool
    is_complete: bool
    gold_code: str | None


BRANDS = [
    ("Acme", "acme.example"), ("Northstar", "northstar.example"), ("KiteCloud", "kitecloud.example"),
    ("Breeze", "breeze.example"), ("Harbor", "harbor.example"), ("Orbit", "orbit.example"),
    ("Quartz", "quartz.example"), ("Relay", "relay.example"), ("Summit", "summit.example"),
    ("Vector", "vector.example"), ("Ledgerly", "ledgerly.example"), ("Pulse", "pulse.example"),
    ("Cobalt", "cobalt.example"), ("Trellis", "trellis.example"), ("Fjord", "fjord.example"),
    ("Cedar", "cedar.example"), ("Looma", "looma.example"), ("Maple", "maple.example"),
    ("Saffron", "saffron.example"), ("Vertex", "vertex.example"), ("Beacon", "beacon.example"),
    ("Canopy", "canopy.example"), ("Drift", "drift.example"), ("Ember", "ember.example"),
    ("Flint", "flint.example"), ("Granite", "granite.example"), ("Helios", "helios.example"),
    ("Indigo", "indigo.example"), ("Juniper", "juniper.example"), ("Kestrel", "kestrel.example"),
    ("Lumen", "lumen.example"), ("Meridian", "meridian.example"), ("Nimbus", "nimbus.example"),
    ("Opal", "opal.example"), ("Prism", "prism.example"), ("Quarry", "quarry.example"),
    ("Ridge", "ridge.example"), ("Solstice", "solstice.example"), ("Timber", "timber.example"),
    ("Umber", "umber.example"), ("Alder", "alder.example"), ("Birch", "birch.example"),
    ("Cinder", "cinder.example"), ("Delta", "delta.example"), ("Estuary", "estuary.example"),
    ("Fable", "fable.example"), ("Grove", "grove.example"), ("Horizon", "horizon.example"),
]

POS_SENDER_LOCAL = [
    "noreply", "no-reply", "verify", "security", "auth", "login", "account",
    "notifications", "support", "alerts", "identity", "voice-noreply",
]

NOISE_FOOTERS = [
    "© {y1}-{y2} {brand} Inc., 548 Market St, San Francisco, CA {zip5}. All rights reserved.",
    "Order ref: SOP.{d4a}-{d4b}-{d4c}-{d5} · Billing ZIP {zip5}",
    "Support ticket #{d6} · Sent at {ts} · Tel +1 415 555 {d4a}",
    "Unsubscribe: https://{dom}/prefs?uid={d6}&tok={tok8} · © {y2} {brand}",
    "Questions? Contact help{d4a}@{dom}. {y1}-{y2} {brand}. Suite {d4b}, Austin, TX {zip5}.",
    "IP {ip} · {ts} · Request {tok6} · Case {d5}",
    "Sent by {brand}, Shibuya {d4a}, Tokyo {d3}-{d4b}. Ref {tok8}.",
    "Manage preferences: https://{dom}/settings?acct={d6}&r={d5} · Postal {zip5}",
]


def rand_digits(rng: random.Random, n: int, allow_leading_zero: bool = True) -> str:
    if n <= 0:
        return ""
    if allow_leading_zero and rng.random() < 0.16:
        return "0" + "".join(rng.choices(string.digits, k=n - 1))
    return rng.choice("123456789") + "".join(rng.choices(string.digits, k=n - 1))


def rand_alnum_upper(rng: random.Random, n: int) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        s = "".join(rng.choices(alphabet, k=n))
        if any(c.isdigit() for c in s) and any(c.isupper() for c in s):
            return s


def rand_alpha_mixed(rng: random.Random, n: int) -> str:
    while True:
        s = "".join(rng.choices(string.ascii_letters, k=n))
        has_u = any(c.isupper() for c in s)
        has_l = any(c.islower() for c in s)
        is_title = s[0].isupper() and s[1:].islower()
        switches = sum(1 for i in range(1, len(s)) if s[i].isupper() != s[i - 1].isupper())
        if has_u and has_l and not is_title and switches >= 3:
            return s


def rand_code(rng: random.Random) -> tuple[str, str, str]:
    r = rng.random()
    if r < 0.64:
        n = rng.choices([4, 5, 6, 7, 8], weights=[13, 6, 67, 5, 9])[0]
        c = rand_digits(rng, n)
        return c, c, "digit"
    if r < 0.78:
        g = rng.choices([3, 4], weights=[82, 18])[0]
        c = rand_digits(rng, g * 2)
        sep = rng.choice(["-", " "])
        return c, f"{c[:g]}{sep}{c[g:]}", "grouped"
    if r < 0.90:
        n = rng.choices([5, 6, 7, 8], weights=[10, 64, 10, 16])[0]
        c = rand_alnum_upper(rng, n)
        return c, c, "alnum"
    n = rng.choices([5, 6, 7, 8], weights=[12, 66, 12, 10])[0]
    c = rand_alpha_mixed(rng, n)
    return c, c, "mixed_alpha"


def to_fullwidth(s: str) -> str:
    return "".join(chr(ord(ch) + 0xFEE0) if 0x21 <= ord(ch) <= 0x7E else ch for ch in s)


def sha_hex(rng: random.Random, n: int) -> str:
    return "".join(rng.choices("0123456789abcdef", k=n))


def make_noise(rng: random.Random, brand: str, dom: str) -> str:
    y1 = rng.randint(2014, 2021)
    y2 = rng.randint(2024, 2027)
    ts = f"{y2}-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:{rng.randint(0,59):02d}:{rng.randint(0,59):02d} UTC+08:00"
    tpl = rng.choice(NOISE_FOOTERS)
    return tpl.format(
        y1=y1, y2=y2, brand=brand, dom=dom, ts=ts,
        d3=rand_digits(rng, 3, False), d4a=rand_digits(rng, 4, False),
        d4b=rand_digits(rng, 4, False), d4c=rand_digits(rng, 4, False),
        d5=rand_digits(rng, 5, False), d6=rand_digits(rng, 6, False),
        zip5=rand_digits(rng, 5, True),
        tok8=rand_alnum_upper(rng, 8), tok6=rand_alnum_upper(rng, 6),
        ip=f"{rng.randint(10,220)}.{rng.randint(0,255)}.{rng.randint(0,255)}.{rng.randint(1,254)}",
    )


def wrap_html(rng: random.Random, shown: str, prompt: str, extra: str, footer: str, style_variant: int, preamble: str = "") -> str:
    if rng.random() < 0.25:
        n_rules = rng.randint(50, 140)
        pad = "".join(f".c{i}{{color:#1a2b3c;padding:4px 8px;margin:0;line-height:1.4;font-family:Arial}}" for i in range(n_rules))
        head = f"<head><style>{pad}</style></head>"
    else:
        head = "<head><style>body{margin:0;font-family:Arial}</style></head>"
    xml_ns = ""
    if rng.random() < 0.12:
        xml_ns = f"<o:OfficeDocumentSettings><o:PixelsPerInch>{rand_digits(rng, 6, False)}</o:PixelsPerInch></o:OfficeDocumentSettings><v:rect><v:fill color=\"#112233\">{rand_digits(rng, 6, False)}</v:fill></v:rect>"
    preheader = f"<div style=\"display:none;max-height:0;overflow:hidden\">{rand_digits(rng, 6)} {prompt}</div>" if rng.random() < 0.35 else ""
    quote = f"<div class=\"gmail_quote\">Previous code was {rand_digits(rng, 6)}</div>" if rng.random() < 0.15 else ""
    link_distractor = f"<p><a href=\"https://help.example.com/ref\">{rand_digits(rng, 6, False)}</a></p>" if (footer and rng.random() < 0.18) else ""
    op = "<o:p></o:p>" if xml_ns else ""
    pre_html = f"<p>{preamble}</p>" if preamble else ""
    extra_html = f"<p>{extra}</p>" if extra else ""
    footer_html = f"<p style=\"font-size:12px;color:#666666\">{footer}</p>" if footer else ""

    if style_variant == 0:
        code_html = f"<table><tr><td style=\"font-size:28px;letter-spacing:6px;font-weight:700;padding:12px\">{shown}</td></tr></table>"
        body_inner = f"{pre_html}<p>{prompt}{op}</p>{code_html}{extra_html}"
    elif style_variant == 1:
        code_html = f"<div style=\"font-family:monospace;font-size:24px;font-weight:bold\">{shown}</div>"
        body_inner = f"{pre_html}<p>{prompt}</p>{code_html}{extra_html}"
    elif style_variant == 2:
        code_html = f"<h2>{shown}</h2>"
        body_inner = f"{pre_html}<p>{prompt}</p>{code_html}{extra_html}"
    elif style_variant == 3:
        code_html = f"<p><b>{shown}</b></p>"
        body_inner = f"{pre_html}<p>{prompt}</p>{code_html}{extra_html}"
    elif style_variant == 4:
        body_inner = f"{pre_html}<p>{prompt} <code>{shown}</code></p>{extra_html}"
    elif style_variant == 5:
        code_html = f"<h1 style=\"font-size:32px;letter-spacing:8px\">{shown}</h1>"
        body_inner = f"{pre_html}{code_html}<p>{prompt}</p>{extra_html}"
    elif style_variant == 6:
        split_spans = "".join(f"<span>{ch}</span>" for ch in shown)
        body_inner = f"{pre_html}<p>{prompt}</p><div style=\"font-size:28px;font-weight:700\">{split_spans}</div>{extra_html}"
    elif style_variant == 7:
        body_inner = f"{pre_html}<p>{prompt}</p><pre>{shown}</pre>{extra_html}"
    elif style_variant == 8:
        tail = f"\n\n{extra}" if extra else ""
        body_inner = f"{pre_html}<pre>{prompt}\n\n{shown}{tail}</pre>"
    else:
        body_inner = f"{pre_html}<p>{prompt}</p><div>{shown}</div>{extra_html}"

    return f"<!DOCTYPE html><html>{head}{xml_ns}<body>{preheader}{body_inner}{link_distractor}{quote}{footer_html}</body></html>"


HOLDOUT_POS_FAMILIES = {
    "en_f15", "en_f16", "en_f17", "en_f18",
    "zh_f08", "zhtw_f03",
    "ja_f05", "ko_f04", "de_f03", "fr_f03", "es_f03", "pt_f03",
    "it_f03", "ru_f03",
}

HOLDOUT_NEG_FAMILIES = {
    "neg_sms_invoice", "neg_zoom_passcode_long",
    "neg_support_login_code", "neg_2fa_enabled_alert", "neg_magic_with_ref",
}

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from syn_confusers import (
    CONFUSER_NEG_CATS, CONFUSER_NEG_WEIGHTS, build_confuser_negative, make_confuser_positive,
)
from syn_helpers import (
    BRANDS, HOLDOUT_NEG_FAMILIES, HOLDOUT_POS_FAMILIES, Sample,
    make_noise, rand_digits,
)
from syn_negative_a import build_negative_a
from syn_negative_b import build_negative_b
from syn_positive import make_positive, make_special_positive
from syn_templates import POS_TEMPLATES


def make_negative(rng: random.Random, idx: int) -> Sample:
    brand, dom = rng.choice(BRANDS)
    cats = [
        "billing", "refund_multi", "promo", "shipping", "meeting", "github", "error",
        "magic_link", "newsletter", "recovery_multi", "quote_old_otp",
        "truncated_cut", "security_no_code",
        "gh_otp_mention", "sms_invoice", "zoom_passcode", "zoom_passcode_long", "zoom_short_passcode",
        "support_login_code", "helpdesk_case_ref", "2fa_enabled_alert", "magic_with_ref", "one_click_ref",
        "promo_bold_alnum", "promo_multi_styled", "booking_conf", "pr_comment_digits",
        "negated_otp_cue", "gh_issue_otp_repro", "code_dump_fence_json",
    ]
    weights = [
        7, 11, 5, 4, 4, 6, 5,
        5, 4, 4, 4,
        4, 4,
        5, 4, 6, 5, 6,
        4, 6, 4, 4, 6,
        4, 6, 5, 4,
        12, 6, 6,
    ]
    cats += CONFUSER_NEG_CATS
    weights += CONFUSER_NEG_WEIGHTS
    cat = rng.choices(cats, weights=weights)[0]
    y = rng.randint(2024, 2027)
    d4 = rand_digits(rng, 4, False)
    d5 = rand_digits(rng, 5, False)
    d6 = rand_digits(rng, 6, False)
    d6b = rand_digits(rng, 6, False)
    d8 = rand_digits(rng, 8, False)
    amt = f"{rng.randint(9, 2400)}.{rng.randint(0,99):02d}"
    pct = rng.choice([10, 15, 20, 25, 30, 40, 50])
    ts = f"{y}-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:{rng.randint(0,59):02d}:00 UTC"
    footer = make_noise(rng, brand, dom)
    is_html = rng.random() < 0.55
    is_complete = True
    lang = rng.choices(["en", "zh_cn", "ja", "es", "fr", "de", "pt", "ko"], weights=[55, 13, 6, 8, 5, 5, 4, 4])[0]
    sender = f"no-reply@{dom}"

    if cat in CONFUSER_NEG_CATS:
        res = build_confuser_negative(rng, cat, brand, dom, d4, d6, ts, is_html, sender)
    else:
        res = build_negative_a(rng, cat, brand, dom, y, d4, d5, d6, d6b, d8, amt, pct, ts, footer, is_html, is_complete, lang, sender)
    if res is None:
        res = build_negative_b(rng, cat, brand, dom, y, d4, d5, d6, d6b, d8, amt, pct, ts, footer, is_html, is_complete, lang, sender)
    fam, sender, subj, body, is_html, is_complete = res
    return Sample(
        id=f"syn_neg_{idx}", group=dom, family=fam, lang=lang, kind=cat,
        subject=subj, sender=sender, body=body,
        is_html=is_html, is_complete=is_complete, gold_code=None,
    )


def generate_dataset(n_pos: int = 4200, n_neg: int = 8400, seed: int = 2026) -> list[Sample]:
    rng = random.Random(seed)
    items: list[Sample] = []
    for i in range(n_pos):
        items.append(make_confuser_positive(rng, i) if rng.random() < 0.11 else make_positive(rng, i))
    for i in range(n_neg):
        items.append(make_negative(rng, i))
    rng.shuffle(items)
    return items


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pos", type=int, default=4200)
    ap.add_argument("--neg", type=int, default=8400)
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    data = generate_dataset(args.pos, args.neg, args.seed)
    with out.open("w", encoding="utf-8") as f:
        for row in data:
            f.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")
    print(f"WROTE {len(data)} synthetic samples to {out}")


if __name__ == "__main__":
    main()

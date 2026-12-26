from __future__ import annotations

import argparse
import html
import json
import random
import re
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup, Comment

from locales import LANGUAGES, get_neg_phrases, get_otp_phrases
from upstream_shells import collect_all_shells
from upstream_shells_auth import SLOT_MARKER, TemplateShell
from wire_realism import (
    SAFE_APP_NAMES,
    SAFE_SENDERS,
    TRAP_CATEGORIES,
    build_company_footer_html,
    build_company_footer_text,
    build_dev_diff_block,
    build_mso_vml_badge,
    build_mso_xml,
    build_quoted_thread_html,
    build_quoted_thread_text,
    build_style_css,
    build_tracking_url,
    build_tracking_url_plain,
    build_zero_width_preheader,
    generate_otp_code,
    make_decoy_digits,
    pick_code_kind,
    scrub_placeholders,
)

SPLIT_MAP: dict[str, str] = {
    "keycloak/keycloak": "train",
    "ory/kratos": "train",
    "appwrite/appwrite": "train",
    "go-gitea/gitea": "train",
    "pocketbase/pocketbase": "train",
    "wildbit/postmark-templates": "train",
    "sendgrid/email-templates": "train",
    "foundation/foundation-emails": "train",
    "laravel/framework": "train",
    "leemunroe/responsive-html-email-template": "train",
    "casdoor/casdoor": "dev",
    "supabase/auth": "dev",
    "mailgun/transactional-email-templates": "dev",
    "authelia/authelia": "test",
    "FusionAuth/fusionauth-localization": "test",
    "saleor/saleor": "test",
    "TedGoas/Cerberus": "test",
}

SPLIT_POS_TARGETS: dict[str, int] = {
    "train": 4800,
    "dev": 1200,
    "test": 2000,
}

TWINS_PER_POS = 2
NON_VISIBLE_TAGS = ("script", "style", "head", "title", "template", "xml", "svg", "noscript")
HIDDEN_STYLE_RE = re.compile(
    r"(display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?\b|font-size\s*:\s*0(?:px|pt|em|rem)?\b)",
    re.IGNORECASE,
)


def extract_visible_text(body: str, is_html: bool) -> str:
    if not is_html:
        return "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith(">"))
    soup = BeautifulSoup(body, "html.parser")
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag_name in NON_VISIBLE_TAGS:
        for tag in soup.find_all(tag_name):
            tag.decompose()
    for tag in list(soup.find_all(True)):
        if tag.attrs is None:
            continue
        classes = " ".join(tag.get("class") or []).lower()
        if tag.name == "blockquote" or "gmail_quote" in classes or "otpbench-quote" in classes:
            tag.decompose()
            continue
        if HIDDEN_STYLE_RE.search(tag.get("style") or ""):
            tag.decompose()
    return soup.get_text(" ", strip=True)


def apply_wire_realism(
    rng: random.Random,
    shell: TemplateShell,
    content_html: str,
    content_text: str,
    app: str,
    forbidden: set[str] | None,
    force_dev_block: bool = False,
) -> tuple[str, dict]:
    wf = {
        "has_head_style_css": False,
        "style_css_bytes": 0,
        "has_mso_xml": False,
        "has_zero_width_preheader": False,
        "has_tracking_url": False,
        "has_company_footer": False,
        "has_quoted_thread": False,
        "has_dev_code_block": False,
    }
    if not shell.is_html:
        body = shell.shell_text.replace(SLOT_MARKER, content_text)
        if rng.random() < 0.50:
            body += f"\n\nLink: {build_tracking_url_plain(rng, forbidden)}"
            wf["has_tracking_url"] = True
        if force_dev_block or rng.random() < 0.08:
            _, dev_raw = build_dev_diff_block(rng, forbidden)
            body += f"\n\n{dev_raw}"
            wf["has_dev_code_block"] = True
        if rng.random() < 0.65:
            body += build_company_footer_text(rng, app, forbidden)
            wf["has_company_footer"] = True
        if rng.random() < 0.20:
            body += build_quoted_thread_text(rng, forbidden)
            wf["has_quoted_thread"] = True
        return body, wf

    extras_after = []
    if rng.random() < 0.55:
        turl = build_tracking_url(rng, forbidden)
        extras_after.append(f'<p data-otpbench-inject="track" style="font-size:12px;"><a href="{turl}">Open in browser</a></p>')
        wf["has_tracking_url"] = True
    if force_dev_block or rng.random() < 0.10:
        dev_html, _ = build_dev_diff_block(rng, forbidden)
        extras_after.append(dev_html)
        wf["has_dev_code_block"] = True
    if rng.random() < 0.65:
        extras_after.append(build_company_footer_html(rng, app, forbidden))
        wf["has_company_footer"] = True
    if rng.random() < 0.22:
        extras_after.append(build_quoted_thread_html(rng, forbidden))
        wf["has_quoted_thread"] = True

    slot_payload = content_html + "".join(extras_after)
    body = shell.shell_text.replace(SLOT_MARKER, slot_payload)

    head_inject_parts = []
    css_roll = rng.random()
    if css_roll < 0.48:
        if css_roll < 0.24:
            target = rng.randint(1000, 3200)
        elif css_roll < 0.38:
            target = rng.randint(3600, 7200)
        else:
            target = rng.randint(7600, 11400)
        css = build_style_css(rng, target)
        head_inject_parts.append(f'<style data-otpbench-inject="css">{css}</style>')
        wf["has_head_style_css"] = True
        wf["style_css_bytes"] = len(css.encode("utf-8"))

    if "o:OfficeDocumentSettings" in body or "<v:rect" in body or rng.random() < 0.35:
        if "o:OfficeDocumentSettings" not in body:
            head_inject_parts.append(build_mso_xml())
        wf["has_mso_xml"] = True

    if head_inject_parts:
        inj = "".join(head_inject_parts)
        if re.search(r"</head>", body, re.IGNORECASE):
            body = re.sub(r"</head>", inj + "</head>", body, count=1, flags=re.IGNORECASE)
        else:
            body = f"<head>{inj}</head>" + body

    body_prefix = []
    if rng.random() < 0.45:
        body_prefix.append(build_zero_width_preheader(rng, f"{app} notification"))
        wf["has_zero_width_preheader"] = True
    if wf["has_mso_xml"] and "<v:rect" not in body and rng.random() < 0.45:
        body_prefix.append(build_mso_vml_badge(rng, app))

    if body_prefix:
        pref = "".join(body_prefix)
        m = re.search(r"<body[^>]*>", body, re.IGNORECASE)
        if m:
            body = body[:m.end()] + pref + body[m.end():]
        else:
            body = pref + body

    return body, wf


def render_positive(
    rng: random.Random,
    shell: TemplateShell,
    lang: str,
    app: str,
    code: str,
    code_kind: str,
) -> tuple[str, str, str, str, dict]:
    if lang in shell.upstream_locales:
        ph = shell.upstream_locales[lang]
        trans_source = "upstream_human"
    else:
        raw_ph = get_otp_phrases(lang)
        mins = rng.choice((5, 10, 15))
        ph = {k: v.format(app=app, mins=mins) for k, v in raw_ph.items()}
        trans_source = "upstream_human" if lang == "en" and shell.source_category == "auth_iam" else "curated_native_supplement"

    subj = scrub_placeholders(ph["subj"])
    title = html.escape(scrub_placeholders(ph["title"]))
    lead = html.escape(scrub_placeholders(ph["lead"]))
    note = html.escape(scrub_placeholders(ph["note"]))
    ignore = html.escape(scrub_placeholders(ph["ignore"]))
    code_esc = html.escape(code)

    style_variant = rng.randint(0, 2)
    if style_variant == 0:
        code_html = f'<div style="font-size:28px;font-weight:700;letter-spacing:6px;padding:14px 18px;border:1px solid #cbd5e1;display:inline-block;font-family:monospace;">{code_esc}</div>'
    elif style_variant == 1:
        code_html = f'<p style="font-size:24px;font-weight:bold;margin:16px 0;"><strong>{code_esc}</strong></p>'
    else:
        code_html = f'<p style="font-size:22px;letter-spacing:4px;background:#f1f5f9;padding:10px 14px;">{code_esc}</p>'

    content_html = f"<h2>{title}</h2><p>{lead}</p>{code_html}<p>{note}</p><p>{ignore}</p>"
    content_text = f"{ph['title']}\n\n{ph['lead']}\n\n{code}\n\n{ph['note']}\n{ph['ignore']}"
    body, wf = apply_wire_realism(rng, shell, content_html, content_text, app, forbidden={code})
    return subj, body, trans_source, code_kind, wf


def render_negative_twin(
    rng: random.Random,
    shell: TemplateShell,
    lang: str,
    app: str,
    trap: str,
    forbidden: set[str],
) -> tuple[str, str, str, dict]:
    ph = get_neg_phrases(lang)
    trans_source = "curated_native_supplement" if lang != "en" else "upstream_human"
    num = make_decoy_digits(rng, 6, forbidden)
    mid = f"{make_decoy_digits(rng, 3, forbidden)} {make_decoy_digits(rng, 4, forbidden)} {make_decoy_digits(rng, 4, forbidden)}"
    order_id = f"ORD-{make_decoy_digits(rng, 6, forbidden)}"
    pick = make_decoy_digits(rng, 6, forbidden)
    amount = f"${rng.randint(12, 280)}.{rng.randint(10, 99)}"
    pct = rng.choice((15, 20, 25, 30, 40))
    promo = f"SAVE{rng.choice(('20', '25', '30'))}"
    zip_code = make_decoy_digits(rng, 5, forbidden)

    force_dev = False
    if trap == "magic_link_only":
        subj = ph["magic_subj"].format(app=app)
        txt = ph["magic_body"].format(app=app)
        url = build_tracking_url(rng, forbidden)
        content_html = f"<h2>{html.escape(subj)}</h2><p>{html.escape(txt)}</p><p><a href=\"{url}\">{html.escape(subj)}</a></p>"
        content_text = f"{subj}\n\n{txt}\n{build_tracking_url_plain(rng, forbidden)}"
    elif trap == "negated_security_alert":
        subj = ph["negated_subj"].format(app=app)
        txt = ph["negated_body"].format(app=app, num=num)
        content_html = f"<h2>{html.escape(subj)}</h2><p>{html.escape(txt)}</p>"
        content_text = f"{subj}\n\n{txt}"
    elif trap == "meeting_passcode":
        subj = ph["meeting_subj"].format(app=app)
        txt = ph["meeting_body"].format(app=app, mid=mid, num=num)
        content_html = f"<h2>{html.escape(subj)}</h2><p>{html.escape(txt)}</p>"
        content_text = f"{subj}\n\n{txt}"
    elif trap == "commerce_billing_refund":
        subj = ph["refund_subj"].format(app=app, order_id=order_id)
        txt = ph["refund_body"].format(app=app, order_id=order_id, amount=amount, num=num, pick=pick)
        content_html = f"<h2>{html.escape(subj)}</h2><p>{html.escape(txt)}</p>"
        content_text = f"{subj}\n\n{txt}"
    elif trap == "dev_ci_diff_log":
        force_dev = True
        run_id = make_decoy_digits(rng, 6, forbidden)
        subj = f"[CI] Build #{run_id} failed on main ({app})"
        txt = f"Workflow run #{run_id} exited with status 1 in {app}. Review the unified diff and trace below."
        content_html = f"<h2>{html.escape(subj)}</h2><p>{html.escape(txt)}</p>"
        content_text = f"{subj}\n\n{txt}"
    else:
        subj = ph["promo_subj"].format(app=app)
        txt = ph["promo_body"].format(app=app, pct=pct, promo=promo, zip_code=zip_code)
        content_html = f"<h2>{html.escape(subj)}</h2><p>{html.escape(txt)}</p>"
        content_text = f"{subj}\n\n{txt}"

    subj = scrub_placeholders(subj)
    body, wf = apply_wire_realism(rng, shell, content_html, content_text, app, forbidden=forbidden, force_dev_block=force_dev)
    return subj, body, trans_source, wf


def compute_truncation(body: str, is_html: bool, gold_code: str | None) -> dict:
    raw = body.encode("utf-8")
    body_bytes = len(raw)
    if gold_code is None:
        return {
            "body_bytes": body_bytes,
            "gold_first_byte": None,
            "imap_4k_visible": None,
            "imap_16k_visible": None,
        }
    g_bytes = gold_code.encode("utf-8")
    first_pos = raw.find(g_bytes)
    p4 = raw[:4096].decode("utf-8", errors="ignore")
    p16 = raw[:16384].decode("utf-8", errors="ignore")
    vis_4k = (gold_code in p4) and (gold_code in extract_visible_text(p4, is_html))
    vis_16k = (gold_code in p16) and (gold_code in extract_visible_text(p16, is_html))
    return {
        "body_bytes": body_bytes,
        "gold_first_byte": max(0, first_pos),
        "imap_4k_visible": bool(vis_4k),
        "imap_16k_visible": bool(vis_16k),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    shells = collect_all_shells(args.root)
    by_split: dict[str, list[TemplateShell]] = {"train": [], "dev": [], "test": []}
    for sh in shells:
        split = SPLIT_MAP[sh.source_project]
        by_split[split].append(sh)

    for sp in ("train", "dev", "test"):
        projs = sorted({s.source_project for s in by_split[sp]})
        print(f"Split {sp}: {len(projs)} projects, {len(by_split[sp])} shells -> {projs}", flush=True)

    rec_id = 0
    trap_cursor = 0
    split_stats: dict[str, Counter[str]] = {s: Counter() for s in ("train", "dev", "test")}

    for split in ("train", "dev", "test"):
        split_shells = by_split[split]
        by_proj: dict[str, list[TemplateShell]] = {}
        for sh in split_shells:
            by_proj.setdefault(sh.source_project, []).append(sh)
        proj_names = sorted(by_proj.keys())

        pos_target = SPLIT_POS_TARGETS[split]
        out_path = args.root / "data" / f"{split}.jsonl"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8") as fout:
            for i in range(pos_target):
                proj = proj_names[i % len(proj_names)]
                p_shells = by_proj[proj]
                shell = p_shells[(i // len(proj_names)) % len(p_shells)]

                if shell.upstream_locales and len(shell.upstream_locales) >= 10 and rng.random() < 0.85:
                    lang = rng.choice(sorted(shell.upstream_locales.keys()))
                else:
                    lang = LANGUAGES[(i * 7 + rng.randint(0, 3)) % len(LANGUAGES)]

                app = rng.choice(SAFE_APP_NAMES)
                sender = rng.choice(SAFE_SENDERS)
                code_kind = pick_code_kind(rng)
                code = generate_otp_code(rng, code_kind)
                twin_group_id = f"{split}-tg-{i:05d}"

                subj, body, trans_src, _, wf = render_positive(rng, shell, lang, app, code, code_kind)
                if code not in extract_visible_text(body, shell.is_html):
                    fallback_html = f"<p>{html.escape(code)}</p>"
                    body = body + fallback_html if not shell.is_html else re.sub(r"</body>", fallback_html + "</body>", body, count=1, flags=re.IGNORECASE)
                trunc = compute_truncation(body, shell.is_html, code)
                rec_id += 1
                pos_rec = {
                    "id": f"otpbench-{rec_id:06d}",
                    "split": split,
                    "source_project": shell.source_project,
                    "source_category": shell.source_category,
                    "source_license": shell.source_license,
                    "source_template": shell.source_template,
                    "skeleton_id": shell.skeleton_id,
                    "twin_group_id": twin_group_id,
                    "label": "positive",
                    "trap_category": None,
                    "language": lang,
                    "translation_source": trans_src,
                    "code_kind": code_kind,
                    "gold_code": code,
                    "subject": subj,
                    "from": sender,
                    "body": body,
                    "is_html": shell.is_html,
                    "wire_features": wf,
                    "truncation": trunc,
                }
                fout.write(json.dumps(pos_rec, ensure_ascii=False) + "\n")
                split_stats[split]["pos"] += 1

                for _ in range(TWINS_PER_POS):
                    trap = TRAP_CATEGORIES[trap_cursor % len(TRAP_CATEGORIES)]
                    trap_cursor += 1
                    n_subj, n_body, n_trans, n_wf = render_negative_twin(
                        rng, shell, lang, app, trap, forbidden={code},
                    )
                    if code in n_subj or code in n_body:
                        n_subj = n_subj.replace(code, "991188")
                        n_body = n_body.replace(code, "991188")
                    n_trunc = compute_truncation(n_body, shell.is_html, None)
                    rec_id += 1
                    neg_rec = {
                        "id": f"otpbench-{rec_id:06d}",
                        "split": split,
                        "source_project": shell.source_project,
                        "source_category": shell.source_category,
                        "source_license": shell.source_license,
                        "source_template": shell.source_template,
                        "skeleton_id": shell.skeleton_id,
                        "twin_group_id": twin_group_id,
                        "label": "negative",
                        "trap_category": trap,
                        "language": lang,
                        "translation_source": n_trans,
                        "code_kind": None,
                        "gold_code": None,
                        "subject": n_subj,
                        "from": sender,
                        "body": n_body,
                        "is_html": shell.is_html,
                        "wire_features": n_wf,
                        "truncation": n_trunc,
                    }
                    fout.write(json.dumps(neg_rec, ensure_ascii=False) + "\n")
                    split_stats[split]["neg"] += 1

        sz_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"WROTE {out_path.name}: pos={split_stats[split]['pos']} neg={split_stats[split]['neg']} size={sz_mb:.1f} MB", flush=True)


if __name__ == "__main__":
    main()

from __future__ import annotations

import json
import re
from pathlib import Path

from locales import get_otp_phrases, normalize_lang
from upstream_shells_auth import (
    SLOT_MARKER,
    TemplateShell,
    compute_skeleton_id,
    load_appwrite_shells,
    load_casdoor_shells,
    load_gitea_shells,
    load_keycloak_shells,
    load_ory_kratos_shells,
    load_pocketbase_shells,
    load_supabase_shells,
    parse_properties,
    wrap_slot_in_html,
)
from wire_realism import scrub_placeholders


def load_authelia_shells(root: Path, lic: str) -> list[TemplateShell]:
    base = root / "templates/authelia__authelia/raw/internal/templates/embed/notification"
    shells: list[TemplateShell] = []
    for f in sorted(base.iterdir()):
        if not f.is_file():
            continue
        raw = f.read_text(encoding="utf-8", errors="ignore")
        is_html = f.suffix == ".html"
        rel = str(f.relative_to(root / "templates/authelia__authelia/raw"))
        if is_html:
            shell_text = wrap_slot_in_html(raw, "authelia-mail")
        else:
            shell_text = f"Authelia Identity Notification\n\n{SLOT_MARKER}\n"
        en_loc = {
            "en": {
                "subj": "Identity Verification One-Time Code",
                "title": "Verify your identity",
                "lead": "Enter the one-time code below to verify your identity with Authelia.",
                "note": "This one-time code expires shortly. Do not share it.",
                "ignore": "If you did not make this request, contact your administrator.",
            }
        }
        shells.append(TemplateShell(
            "authelia/authelia", "auth_iam", lic, rel, is_html,
            compute_skeleton_id("authelia/authelia", shell_text, is_html), shell_text, en_loc, "OTC" in f.name,
        ))
    return shells


def load_fusionauth_shells(root: Path, lic: str) -> list[TemplateShell]:
    base = root / "templates/FusionAuth__fusionauth-localization/raw/theme"
    locales: dict[str, dict[str, str]] = {}
    for mp in sorted(base.glob("messages*.properties")):
        raw_loc = "en" if mp.stem == "messages" else mp.stem.replace("messages_", "")
        lang = normalize_lang(raw_loc)
        if not lang or lang in locales:
            continue
        props = parse_properties(mp)
        subj = props.get("oauth2-two-factor-page-title") or props.get("email-verify-page-title") or props.get("two-factor-challenge")
        lead = props.get("passwordless-code") or props.get("two-factor-challenge") or props.get("two-factor-use-one-of-n-recover-codes")
        if not subj or not lead:
            continue
        locales[lang] = {
            "subj": scrub_placeholders(subj)[:80],
            "title": scrub_placeholders(subj)[:80],
            "lead": scrub_placeholders(lead)[:220],
            "note": get_otp_phrases(lang)["note"].format(mins=10),
            "ignore": get_otp_phrases(lang)["ignore"],
        }
    shell_txt = f"FusionAuth Identity Portal\n==========================\n{SLOT_MARKER}\n"
    return [
        TemplateShell(
            "FusionAuth/fusionauth-localization", "auth_iam", lic, "theme/messages.properties",
            False, compute_skeleton_id("FusionAuth/fusionauth-localization", shell_txt, False),
            shell_txt, locales, True,
        )
    ]


def load_html_repo_shells(
    root: Path,
    slug: str,
    lic: str,
    rel_glob: str,
    limit: int = 24,
) -> list[TemplateShell]:
    base = root / "templates" / slug.replace("/", "__") / "raw"
    tag = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-")
    shells: list[TemplateShell] = []
    files = sorted(base.glob(rel_glob))
    for f in files[:limit]:
        if not f.is_file():
            continue
        raw = f.read_text(encoding="utf-8", errors="ignore")
        rel = str(f.relative_to(base))
        if f.suffix == ".txt":
            shell_text = f"{slug.split('/')[1]} Notification\n\n{SLOT_MARKER}\n"
            is_html = False
        else:
            shell_text = wrap_slot_in_html(raw, tag)
            is_html = True
        shells.append(TemplateShell(
            slug, "transactional_layout", lic, rel, is_html,
            compute_skeleton_id(slug, shell_text, is_html), shell_text, {}, False,
        ))
    return shells


def load_laravel_shells(root: Path, lic: str) -> list[TemplateShell]:
    base = root / "templates/laravel__framework/raw/src/Illuminate/Mail/resources/views"
    layout_p = base / "html/layout.blade.php"
    raw = layout_p.read_text(encoding="utf-8", errors="ignore") if layout_p.exists() else "<html><body></body></html>"
    cleaned = scrub_placeholders(re.sub(r"@[a-zA-Z0-9_]+(\([^)]*\))?", "", raw))
    shell_html = wrap_slot_in_html(cleaned, "laravel-mail")
    shell_txt = f"Laravel Mail Notification\n\n{SLOT_MARKER}\n"
    return [
        TemplateShell("laravel/framework", "transactional_layout", lic, "html/layout.blade.php", True,
                      compute_skeleton_id("laravel/framework", shell_html, True), shell_html, {}, False),
        TemplateShell("laravel/framework", "transactional_layout", lic, "text/layout.blade.php", False,
                      compute_skeleton_id("laravel/framework", shell_txt, False), shell_txt, {}, False),
    ]


def collect_all_shells(root: Path) -> list[TemplateShell]:
    prov = json.loads((root / "data/PROVENANCE.json").read_text(encoding="utf-8"))
    lic_map = {r["slug"]: r["spdx"] for r in prov["repositories"]}
    shells: list[TemplateShell] = []
    shells.extend(load_keycloak_shells(root, lic_map["keycloak/keycloak"]))
    shells.extend(load_ory_kratos_shells(root, lic_map["ory/kratos"]))
    shells.extend(load_appwrite_shells(root, lic_map["appwrite/appwrite"]))
    shells.extend(load_gitea_shells(root, lic_map["go-gitea/gitea"]))
    shells.extend(load_pocketbase_shells(root, lic_map["pocketbase/pocketbase"]))
    shells.extend(load_casdoor_shells(root, lic_map["casdoor/casdoor"]))
    shells.extend(load_supabase_shells(root, lic_map["supabase/auth"]))
    shells.extend(load_authelia_shells(root, lic_map["authelia/authelia"]))
    shells.extend(load_fusionauth_shells(root, lic_map["FusionAuth/fusionauth-localization"]))
    shells.extend(load_html_repo_shells(root, "wildbit/postmark-templates", lic_map["wildbit/postmark-templates"], "templates/**/*.*", limit=28))
    shells.extend(load_html_repo_shells(root, "sendgrid/email-templates", lic_map["sendgrid/email-templates"], "**/*.html", limit=20))
    shells.extend(load_html_repo_shells(root, "foundation/foundation-emails", lic_map["foundation/foundation-emails"], "templates/*.html", limit=15))
    shells.extend(load_laravel_shells(root, lic_map["laravel/framework"]))
    shells.extend(load_html_repo_shells(root, "leemunroe/responsive-html-email-template", lic_map["leemunroe/responsive-html-email-template"], "*.html", limit=4))
    shells.extend(load_html_repo_shells(root, "mailgun/transactional-email-templates", lic_map["mailgun/transactional-email-templates"], "templates/*.html", limit=10))
    shells.extend(load_html_repo_shells(root, "saleor/saleor", lic_map["saleor/saleor"], "saleor/plugins/*/default_email_templates/*.html", limit=22))
    shells.extend(load_html_repo_shells(root, "TedGoas/Cerberus", lic_map["TedGoas/Cerberus"], "*.html", limit=6))
    return shells

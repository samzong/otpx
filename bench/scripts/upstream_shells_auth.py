from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup, Comment

from locales import get_otp_phrases, normalize_lang
from visibility import font_pixels
from wire_realism import scrub_placeholders

SLOT_MARKER = "__OTPBENCH_CONTENT_SLOT__"


@dataclass
class TemplateShell:
    source_project: str
    source_category: str
    source_license: str
    source_template: str
    is_html: bool
    skeleton_id: str
    shell_text: str
    upstream_locales: dict[str, dict[str, str]]
    is_otp_native: bool = False


def compute_skeleton_id(project: str, shell_text: str, is_html: bool) -> str:
    if not is_html:
        norm = f"{project}|txt|" + re.sub(r"[0-9A-Za-z]+", "W", shell_text)[:400]
        return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
    soup = BeautifulSoup(shell_text, "html.parser")
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for t in ("head", "style", "script", "title", "xml", "svg", "template", "noscript"):
        for node in soup.find_all(t):
            node.decompose()
    tags = [el.name for el in soup.find_all(True)][:400]
    norm = f"{project}|html|" + "/".join(tags)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def decode_java_props_value(raw: str) -> str:
    val = raw.replace("''", "'")
    val = val.replace("\\n", "\n").replace("\\r", "").replace("\\t", "\t")

    def repl_uni(m: re.Match[str]) -> str:
        try:
            return chr(int(m.group(1), 16))
        except ValueError:
            return m.group(0)

    val = re.sub(r"\\u([0-9a-fA-F]{4})", repl_uni, val)
    return val.strip()


def parse_properties(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("!"):
            continue
        if "=" in s:
            k, v = s.split("=", 1)
            out[k.strip()] = decode_java_props_value(v)
    return out


def strip_html_tags(raw: str) -> str:
    return BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)


def sanitize_upstream_shell(raw_html: str) -> str:
    cleaned = scrub_placeholders(raw_html)
    cleaned = re.sub(r"\{\s*\.[A-Za-z0-9_]+\s*\}", "value", cleaned)
    return cleaned


def wrap_slot_in_html(raw_html: str, project_tag: str) -> str:
    cleaned = sanitize_upstream_shell(raw_html)
    soup = BeautifulSoup(cleaned, "html.parser")
    if soup.body is None:
        return (
            f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{project_tag}</title></head>'
            f'<body><div class="{project_tag}-root">{cleaned}<div>{SLOT_MARKER}</div></div></body></html>'
        )
    candidates = soup.body.find_all(["td", "div", "main", "section", "article"])
    best = None
    for el in candidates:
        txt = el.get_text(" ", strip=True)
        if el.name == "td" and len(txt) >= 40 and len(el.find_all("table")) <= 1:
            best = el
            break
    if best is None:
        for el in candidates:
            txt = el.get_text(" ", strip=True)
            if len(txt) >= 30 and not el.find("td"):
                best = el
                break
    if best is not None:
        slot = best
        if font_pixels(best.get("style", ""), 16) < 2:
            slot = next(
                (node for node in best.find_all("div") if font_pixels(node.get("style", ""), 0) >= 2),
                None,
            )
            if slot is None:
                raise ValueError(f"No readable content slot in {project_tag}")
            slot.extract()
            best.clear()
            best.append(slot)
        slot.clear()
        slot.append(SLOT_MARKER)
    else:
        marker_div = soup.new_tag("div")
        marker_div["class"] = f"{project_tag}-main"
        marker_div.string = SLOT_MARKER
        soup.body.clear()
        soup.body.append(marker_div)
    return scrub_placeholders(str(soup))


def load_keycloak_shells(root: Path, lic: str) -> list[TemplateShell]:
    base = root / "templates/keycloak__keycloak/raw"
    msg_dir_list = sorted(base.rglob("messages_*.properties"))
    locales: dict[str, dict[str, str]] = {}
    for mp in msg_dir_list:
        raw_loc = mp.stem.replace("messages_", "")
        lang = normalize_lang(raw_loc)
        if not lang or lang in locales:
            continue
        props = parse_properties(mp)
        subj = props.get("emailVerificationSubject") or props.get("passwordResetSubject")
        lead = props.get("emailVerificationBodyCode") or props.get("emailVerificationBody")
        if not subj or not lead:
            continue
        lead_clean = scrub_placeholders(strip_html_tags(lead)).strip()
        if len(lead_clean) < 12:
            continue
        locales[lang] = {
            "subj": scrub_placeholders(subj)[:80],
            "title": scrub_placeholders(subj)[:60],
            "lead": lead_clean[:240],
            "note": scrub_placeholders(props.get("emailVerificationBodyCodeHtml") and "Code valid for 10 minutes." or "")[:120],
            "ignore": "",
        }
        if lang != "en":
            locales[lang]["note"] = get_otp_phrases(lang)["note"].format(mins=10)
            locales[lang]["ignore"] = get_otp_phrases(lang)["ignore"]
        else:
            locales[lang]["note"] = get_otp_phrases("en")["note"].format(mins=10)
            locales[lang]["ignore"] = get_otp_phrases("en")["ignore"]

    shells: list[TemplateShell] = []
    ftl_html = sorted((base / "themes/src/main/resources/theme/base/email/html").glob("*.ftl"))
    for idx, f in enumerate(ftl_html):
        if f.name == "template.ftl":
            continue
        raw = f.read_text(encoding="utf-8", errors="ignore")
        body_clean = scrub_placeholders(raw)
        shell_html = (
            '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Keycloak</title></head>'
            f'<body><table class="kc-mail-shell-{idx%3}" role="presentation" width="100%"><tr><td>'
            f'<div class="kc-tpl-{f.stem}">{body_clean}</div>'
            f'<div class="kc-slot">{SLOT_MARKER}</div>'
            '</td></tr></table></body></html>'
        )
        skel = compute_skeleton_id("keycloak/keycloak", shell_html, True)
        shells.append(TemplateShell(
            source_project="keycloak/keycloak",
            source_category="auth_iam",
            source_license=lic,
            source_template=str(f.relative_to(base)),
            is_html=True,
            skeleton_id=skel,
            shell_text=shell_html,
            upstream_locales=locales,
            is_otp_native="code" in f.name or "verification" in f.name,
        ))
    ftl_txt = sorted((base / "themes/src/main/resources/theme/base/email/text").glob("*.ftl"))
    for f in ftl_txt[:5]:
        shell_txt = f"Keycloak Account Notice\n\n{SLOT_MARKER}\n"
        shells.append(TemplateShell(
            source_project="keycloak/keycloak",
            source_category="auth_iam",
            source_license=lic,
            source_template=str(f.relative_to(base)),
            is_html=False,
            skeleton_id=compute_skeleton_id("keycloak/keycloak", shell_txt, False),
            shell_text=shell_txt,
            upstream_locales=locales,
            is_otp_native="code" in f.name or "verification" in f.name,
        ))
    return shells


def load_ory_kratos_shells(root: Path, lic: str) -> list[TemplateShell]:
    base = root / "templates/ory__kratos/raw"
    shells: list[TemplateShell] = []
    for f in sorted(base.rglob("email.body*.gotmpl")):
        is_plain = "plaintext" in f.name
        raw = f.read_text(encoding="utf-8", errors="ignore")
        rel = str(f.relative_to(base))
        en_lead = scrub_placeholders(strip_html_tags(raw)).replace("value", "").strip()
        en_lead = re.sub(r"\s+", " ", en_lead)[:220] or "Use the following verification code to continue."
        en_loc = {
            "en": {
                "subj": "Your account verification code",
                "title": "Ory Identity Verification",
                "lead": en_lead,
                "note": "This code expires in 10 minutes.",
                "ignore": "If you did not initiate this request, ignore this email.",
            }
        }
        if is_plain:
            shell_txt = f"Ory Kratos Courier\n\n{SLOT_MARKER}\n"
            skel = compute_skeleton_id("ory/kratos", shell_txt, False)
            shells.append(TemplateShell("ory/kratos", "auth_iam", lic, rel, False, skel, shell_txt, en_loc, "code" in rel))
        else:
            raw_clean = scrub_placeholders(raw)
            if "<html" not in raw_clean.lower():
                shell_html = (
                    '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Ory</title></head>'
                    f'<body><main class="ory-kratos-mail"><div class="ory-msg">{SLOT_MARKER}</div></main></body></html>'
                )
            else:
                shell_html = wrap_slot_in_html(raw_clean, "ory-kratos")
            skel = compute_skeleton_id("ory/kratos", shell_html, True)
            shells.append(TemplateShell("ory/kratos", "auth_iam", lic, rel, True, skel, shell_html, en_loc, "code" in rel))
    return shells


def load_appwrite_shells(root: Path, lic: str) -> list[TemplateShell]:
    base = root / "templates/appwrite__appwrite/raw"
    locales: dict[str, dict[str, str]] = {}
    for jf in sorted((base / "app/config/locale/translations").glob("*.json")):
        lang = normalize_lang(jf.stem)
        if not lang or lang in locales:
            continue
        data = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
        subj = data.get("emails.otpSession.subject") or data.get("emails.mfaChallenge.subject") or data.get("emails.verification.subject")
        lead = data.get("emails.otpSession.description") or data.get("emails.mfaChallenge.description") or data.get("emails.verification.body")
        if not subj or not lead:
            continue
        lead_c = scrub_placeholders(re.sub(r"\{\{/?[a-z]+\}\}", "", str(lead)))
        subj_c = scrub_placeholders(str(subj))
        locales[lang] = {
            "subj": subj_c[:90],
            "title": scrub_placeholders(str(data.get("emails.otpSession.heading") or data.get("emails.verification.heading") or subj_c))[:80],
            "lead": lead_c[:240],
            "note": scrub_placeholders(str(data.get("emails.otpSession.clientInfo") or get_otp_phrases(lang)["note"].format(mins=15)))[:140],
            "ignore": scrub_placeholders(str(data.get("emails.verification.footer") or get_otp_phrases(lang)["ignore"]))[:140],
        }

    base_tpl_path = base / "app/config/locale/templates/email-base-styled.tpl"
    base_tpl = base_tpl_path.read_text(encoding="utf-8", errors="ignore") if base_tpl_path.exists() else "<html><body><div>__BODY__</div></body></html>"
    shells: list[TemplateShell] = []
    for tf in sorted((base / "app/config/locale/templates").glob("email-*.tpl")):
        if tf.name in ("email-base.tpl", "email-base-styled.tpl", "email-inner-base.tpl"):
            continue
        inner = scrub_placeholders(tf.read_text(encoding="utf-8", errors="ignore"))
        combined = scrub_placeholders(base_tpl).replace("(body)", inner)
        shell_html = wrap_slot_in_html(combined, "appwrite-mail")
        skel = compute_skeleton_id("appwrite/appwrite", shell_html, True)
        shells.append(TemplateShell(
            "appwrite/appwrite", "auth_iam", lic, str(tf.relative_to(base)),
            True, skel, shell_html, locales, "otp" in tf.name or "mfa" in tf.name,
        ))
    return shells


def load_gitea_shells(root: Path, lic: str) -> list[TemplateShell]:
    base = root / "templates/go-gitea__gitea/raw"
    locales: dict[str, dict[str, str]] = {}
    for jf in sorted((base / "options/locale").glob("locale_*.json")):
        raw_loc = jf.stem.replace("locale_", "")
        lang = normalize_lang(raw_loc)
        if not lang or lang in locales:
            continue
        data = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
        subj = data.get("mail.activate_email") or data.get("mail.activate_account")
        lead = data.get("mail.activate_email.text") or data.get("mail.activate_account.text_2")
        if not subj or not lead:
            continue
        locales[lang] = {
            "subj": scrub_placeholders(strip_html_tags(str(subj)))[:90],
            "title": scrub_placeholders(strip_html_tags(str(subj)))[:80],
            "lead": scrub_placeholders(strip_html_tags(str(lead)))[:240],
            "note": get_otp_phrases(lang)["note"].format(mins=15),
            "ignore": get_otp_phrases(lang)["ignore"],
        }

    head_p = base / "templates/mail/base/head.tmpl"
    foot_p = base / "templates/mail/base/footer.tmpl"
    head = scrub_placeholders(head_p.read_text(encoding="utf-8", errors="ignore")) if head_p.exists() else "<html><head></head><body>"
    foot = scrub_placeholders(foot_p.read_text(encoding="utf-8", errors="ignore")) if foot_p.exists() else "</body></html>"
    shells: list[TemplateShell] = []
    for tf in sorted((base / "templates/mail").rglob("*.tmpl")):
        if tf.parent.name == "base":
            continue
        shell_html = (
            '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Gitea Mail</title></head>'
            f'<body class="gitea-mail-body"><header class="gitea-hdr"></header>'
            f'<article class="gitea-card"><div class="gitea-content">{SLOT_MARKER}</div></article>'
            f'<footer class="gitea-ftr"><span>Gitea Notifications</span></footer></body></html>'
        )
        _ = (head, foot)
        skel = compute_skeleton_id("go-gitea/gitea", shell_html, True)
        shells.append(TemplateShell(
            "go-gitea/gitea", "auth_iam", lic, str(tf.relative_to(base)),
            True, skel, shell_html, locales, "auth" in str(tf),
        ))
    return shells


def load_pocketbase_shells(root: Path, lic: str) -> list[TemplateShell]:
    src = root / "templates/pocketbase__pocketbase/raw/core/collection_model_auth_templates.go"
    txt = src.read_text(encoding="utf-8", errors="ignore")
    matches = re.findall(r'Subject:\s*"([^"]+)"[^`]*Body:\s*`([^`]+)`', txt, re.DOTALL)
    shells: list[TemplateShell] = []
    for idx, (subj, body) in enumerate(matches):
        subj_c = scrub_placeholders(subj.replace('" + EmailPlaceholderAppName + "', "PocketBase"))
        body_c = scrub_placeholders(body)
        shell_html = (
            '<!DOCTYPE html><html><head><meta charset="utf-8"><title>PocketBase</title></head>'
            f'<body><div class="pb-auth-mail pb-tpl-{idx}"><aside class="pb-badge"></aside>'
            f'<div class="pb-body">{SLOT_MARKER}</div></div></body></html>'
        )
        en_loc = {
            "en": {
                "subj": subj_c[:80],
                "title": subj_c[:60],
                "lead": scrub_placeholders(strip_html_tags(body_c))[:220],
                "note": "This code expires in 10 minutes.",
                "ignore": "If you did not request this, you can ignore this email.",
            }
        }
        skel = compute_skeleton_id("pocketbase/pocketbase", shell_html, True)
        shells.append(TemplateShell(
            "pocketbase/pocketbase", "auth_iam", lic, f"core/collection_model_auth_templates.go#{idx}",
            True, skel, shell_html, en_loc, "OTP" in subj,
        ))
    return shells


def load_casdoor_shells(root: Path, lic: str) -> list[TemplateShell]:
    base = root / "templates/casdoor__casdoor/raw"
    locales: dict[str, dict[str, str]] = {}
    for jf in sorted((base / "i18n/locales").glob("*/data.json")):
        lang = normalize_lang(jf.parent.name)
        if not lang or lang in locales:
            continue
        data = json.loads(jf.read_text(encoding="utf-8", errors="ignore"))
        mfa = data.get("mfa", {}) if isinstance(data.get("mfa"), dict) else {}
        ver = data.get("verification", {}) if isinstance(data.get("verification"), dict) else {}
        lead = (
            ver.get("This link was requested from another browser. Go back to that browser and enter the code: %s")
            or mfa.get("Please enter the verification code")
            or ""
        )
        if not lead:
            continue
        lead_c = scrub_placeholders(str(lead).replace(": %s", "").replace("%s", "")).strip()
        locales[lang] = {
            "subj": get_otp_phrases(lang)["subj"].format(app="Casdoor"),
            "title": scrub_placeholders(str(mfa.get("Please enter the verification code") or get_otp_phrases(lang)["title"]))[:80],
            "lead": lead_c[:220],
            "note": get_otp_phrases(lang)["note"].format(mins=5),
            "ignore": get_otp_phrases(lang)["ignore"],
        }
    shell_html = (
        '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Casdoor</title></head>'
        '<body><table class="casdoor-wrap"><tr><td><div class="casdoor-panel">'
        f'<span class="casdoor-brand"></span><div class="casdoor-slot">{SLOT_MARKER}</div>'
        '</div></td></tr></table></body></html>'
    )
    shell_txt = f"Casdoor Security Verification\n---\n{SLOT_MARKER}\n"
    return [
        TemplateShell("casdoor/casdoor", "auth_iam", lic, "controllers/verification.go#html", True,
                      compute_skeleton_id("casdoor/casdoor", shell_html, True), shell_html, locales, True),
        TemplateShell("casdoor/casdoor", "auth_iam", lic, "controllers/verification.go#txt", False,
                      compute_skeleton_id("casdoor/casdoor", shell_txt, False), shell_txt, locales, True),
    ]


def load_supabase_shells(root: Path, lic: str) -> list[TemplateShell]:
    src = root / "templates/supabase__auth/raw/internal/mailer/templatemailer/templatemailer.go"
    txt = src.read_text(encoding="utf-8", errors="ignore")
    matches = re.findall(r'const (default\w+Mail)\s*=\s*`([^`]+)`', txt, re.DOTALL)
    shells: list[TemplateShell] = []
    for name, body in matches:
        clean_lead = scrub_placeholders(strip_html_tags(body))[:220]
        shell_html = (
            '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Supabase Auth</title></head>'
            f'<body><section class="sb-auth-frame"><div class="sb-auth-inner">{SLOT_MARKER}</div></section></body></html>'
        )
        en_loc = {
            "en": {
                "subj": "Your verification code",
                "title": "Confirm your identity",
                "lead": clean_lead or "Enter the code below to continue.",
                "note": "This code expires in 10 minutes.",
                "ignore": "If you did not request this email, you can safely ignore it.",
            }
        }
        shells.append(TemplateShell(
            "supabase/auth", "auth_iam", lic, f"internal/mailer/templatemailer/templatemailer.go#{name}",
            True, compute_skeleton_id("supabase/auth", shell_html, True), shell_html, en_loc, "Reauth" in name,
        ))
    return shells

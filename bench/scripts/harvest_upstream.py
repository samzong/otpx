from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

PERMISSIVE_ALLOWLIST = frozenset({
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC0-1.0",
})

BLOCKED_REPO_TOKENS = ("discourse", "mastodon", "authentik")


@dataclass(frozen=True)
class RepoSpec:
    slug: str
    url: str
    category: str
    include_regex: str
    exclude_regex: str = r"(^|/)(test|tests|testdata|__tests__|vendor|node_modules|docs|examples?)(/|$)"
    max_files: int = 240
    compile_mjml: bool = False


REPO_SPECS: tuple[RepoSpec, ...] = (
    RepoSpec(
        slug="keycloak/keycloak",
        url="https://github.com/keycloak/keycloak.git",
        category="auth_iam",
        include_regex=(
            r"(^themes/src/main/resources/theme/base/email/"
            r"(html/[^/]+\.ftl|text/[^/]+\.ftl|messages/messages_[A-Za-z0-9_-]+\.properties)$"
            r"|^themes/src/main/resources-community/theme/base/email/"
            r"messages/messages_[A-Za-z0-9_-]+\.properties$)"
        ),
        exclude_regex=r"a^",
        max_files=160,
    ),
    RepoSpec(
        slug="ory/kratos",
        url="https://github.com/ory/kratos.git",
        category="auth_iam",
        include_regex=r"^courier/template/courier/builtin/templates/.+\.gotmpl$",
        exclude_regex=r"(test_stub|/sms\.)",
        max_files=120,
    ),
    RepoSpec(
        slug="supabase/auth",
        url="https://github.com/supabase/auth.git",
        category="auth_iam",
        include_regex=r"^internal/mailer/templatemailer/(template|templatemailer)\.go$",
        exclude_regex=r"_test\.go$",
        max_files=20,
    ),
    RepoSpec(
        slug="zitadel/zitadel",
        url="https://github.com/zitadel/zitadel.git",
        category="auth_iam",
        include_regex=r"^internal/notification/.+",
        exclude_regex=r"_test\.go",
        max_files=80,
    ),
    RepoSpec(
        slug="casdoor/casdoor",
        url="https://github.com/casdoor/casdoor.git",
        category="auth_iam",
        include_regex=(
            r"(^i18n/locales/[A-Za-z0-9_-]+/data\.json$"
            r"|^object/email[^/]*\.(html|go)$"
            r"|^controllers/verification\.go$)"
        ),
        exclude_regex=r"_test\.",
        max_files=80,
    ),
    RepoSpec(
        slug="authelia/authelia",
        url="https://github.com/authelia/authelia.git",
        category="auth_iam",
        include_regex=r"^internal/templates/embed/notification/.+\.(html|txt)$",
        exclude_regex=r"\.license$",
        max_files=40,
    ),
    RepoSpec(
        slug="pocketbase/pocketbase",
        url="https://github.com/pocketbase/pocketbase.git",
        category="auth_iam",
        include_regex=r"(^core/collection_model_auth_templates\.go$|^core/settings_model\.go$|^mails/(user|record)\.go$)",
        exclude_regex=r"_test\.go",
        max_files=40,
    ),
    RepoSpec(
        slug="appwrite/appwrite",
        url="https://github.com/appwrite/appwrite.git",
        category="auth_iam",
        include_regex=(
            r"(^app/config/locale/templates/email-.+\.tpl$"
            r"|^app/config/locale/translations/[A-Za-z0-9_-]+\.json$)"
        ),
        exclude_regex=r"test",
        max_files=160,
    ),
    RepoSpec(
        slug="go-gitea/gitea",
        url="https://github.com/go-gitea/gitea.git",
        category="auth_iam",
        include_regex=(
            r"(^templates/mail/.+\.tmpl$"
            r"|^options/locale/locale_[A-Za-z0-9_-]+\.json$)"
        ),
        exclude_regex=r"\.devtest\.",
        max_files=160,
    ),
    RepoSpec(
        slug="FusionAuth/fusionauth-localization",
        url="https://github.com/FusionAuth/fusionauth-localization.git",
        category="auth_iam",
        include_regex=r"^theme/messages(_[A-Za-z0-9_-]+)?\.properties$",
        exclude_regex=r"a^",
        max_files=80,
    ),
    RepoSpec(
        slug="teamhanko/hanko",
        url="https://github.com/teamhanko/hanko.git",
        category="auth_iam",
        include_regex=r"^backend/mailer/.+",
        exclude_regex=r"_test\.",
        max_files=40,
    ),
    RepoSpec(
        slug="wildbit/postmark-templates",
        url="https://github.com/wildbit/postmark-templates.git",
        category="transactional_layout",
        include_regex=r"^templates/.+\.(html|txt)$",
        exclude_regex=r"a^",
        max_files=120,
    ),
    RepoSpec(
        slug="mailgun/transactional-email-templates",
        url="https://github.com/mailgun/transactional-email-templates.git",
        category="transactional_layout",
        include_regex=r"^templates/.+\.html$",
        exclude_regex=r"a^",
        max_files=60,
    ),
    RepoSpec(
        slug="TedGoas/Cerberus",
        url="https://github.com/TedGoas/Cerberus.git",
        category="transactional_layout",
        include_regex=r"^cerberus-[a-z-]+\.html$",
        exclude_regex=r"a^",
        max_files=30,
    ),
    RepoSpec(
        slug="mjmlio/email-templates",
        url="https://github.com/mjmlio/email-templates.git",
        category="transactional_layout",
        include_regex=r"^templates/.+\.mjml$",
        exclude_regex=r"a^",
        max_files=60,
    ),
    RepoSpec(
        slug="leemunroe/responsive-html-email-template",
        url="https://github.com/leemunroe/responsive-html-email-template.git",
        category="transactional_layout",
        include_regex=r"^[A-Za-z0-9_-]+\.html$",
        exclude_regex=r"a^",
        max_files=20,
    ),
    RepoSpec(
        slug="saleor/saleor",
        url="https://github.com/saleor/saleor.git",
        category="transactional_layout",
        include_regex=r"^saleor/plugins/(user_email|admin_email)/default_email_templates/.+\.html$",
        exclude_regex=r"a^",
        max_files=60,
    ),
    RepoSpec(
        slug="sendgrid/email-templates",
        url="https://github.com/sendgrid/email-templates.git",
        category="transactional_layout",
        include_regex=r"^(merriweather-templates|paste-templates|dynamic-templates)/.+\.html$",
        exclude_regex=r"a^",
        max_files=60,
    ),
    RepoSpec(
        slug="foundation/foundation-emails",
        url="https://github.com/foundation/foundation-emails.git",
        category="transactional_layout",
        include_regex=r"^templates/[^/]+\.html$",
        exclude_regex=r"a^",
        max_files=40,
    ),
    RepoSpec(
        slug="laravel/framework",
        url="https://github.com/laravel/framework.git",
        category="transactional_layout",
        include_regex=r"^src/Illuminate/Mail/resources/views/(html|text)/[^/]+\.blade\.php$",
        exclude_regex=r"a^",
        max_files=40,
    ),
)


def detect_spdx(license_text: str) -> str:
    norm = re.sub(r"\s+", " ", license_text).strip()
    low = norm.lower()

    if "gnu affero general public license" in low:
        return "AGPL"
    if "gnu lesser general public license" in low:
        return "LGPL"
    if "gnu general public license" in low:
        return "GPL"
    if "mozilla public license" in low:
        return "MPL"
    if "server side public license" in low:
        return "SSPL"
    if "business source license" in low:
        return "BSL"
    if "functional source license" in low:
        return "FSL"
    if "elastic license" in low:
        return "Elastic"
    if "creative commons attribution-noncommercial" in low:
        return "CC-BY-NC"
    if "isc license" in low or "permission to use, copy, modify, and/or distribute this software" in low:
        return "ISC"

    if "apache license" in low and "version 2.0" in low and "january 2004" in low:
        return "Apache-2.0"
    if (
        "permission is hereby granted, free of charge" in low
        and "to deal in the software without restriction" in low
        and "substantial portions of the software" in low
    ):
        return "MIT"
    if "cc0 1.0 universal" in low or ("creative commons legal code" in low and "cc0 1.0" in low):
        return "CC0-1.0"
    if "redistribution and use in source and binary forms" in low and "without modification, are permitted" in low:
        if "neither the name" in low and "may be used to endorse or promote products" in low:
            return "BSD-3-Clause"
        if "redistributions of source code must retain the above copyright notice" in low:
            return "BSD-2-Clause"
    return "UNKNOWN"


def extract_copyright_lines(license_text: str) -> list[str]:
    lines = []
    for raw in license_text.splitlines():
        s = raw.strip()
        if re.search(r"copyright\s+(\(c\)|©|\d{4})", s, re.IGNORECASE):
            lines.append(s[:200])
        if len(lines) >= 5:
            break
    return lines


def run_git(args: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        env=env,
        check=check,
    )


def find_license_path(all_paths: list[str]) -> str | None:
    candidates = []
    for p in all_paths:
        if "/" not in p:
            base = p.lower()
            if base in ("license", "license.md", "license.txt", "copying", "copying.md", "copying.txt"):
                candidates.append(p)
    if not candidates:
        return None
    candidates.sort(key=lambda s: (len(s), s.lower()))
    return candidates[0]


def ensure_mjml_cli(scratch_root: Path) -> Path:
    mjml_dir = scratch_root / "mjml-runner"
    bin_path = mjml_dir / "node_modules" / ".bin" / "mjml"
    if bin_path.exists():
        return bin_path
    mjml_dir.mkdir(parents=True, exist_ok=True)
    pkg = mjml_dir / "package.json"
    pkg.write_text('{"name":"otpbench-mjml","private":true}\n', encoding="utf-8")
    subprocess.run(
        ["pnpm", "add", "mjml@4.15.3"],
        cwd=str(mjml_dir),
        check=True,
        text=True,
        capture_output=True,
    )
    if not bin_path.exists():
        raise RuntimeError("mjml binary missing after pnpm install")
    return bin_path


def compile_mjml_file(mjml_bin: Path, src: Path, dst: Path) -> bool:
    dst.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [str(mjml_bin), str(src), "-o", str(dst), "--config.validationLevel", "skip"],
        text=True,
        capture_output=True,
    )
    if res.returncode == 0 and dst.exists() and dst.stat().st_size > 100:
        return True
    return False


def harvest_repo(spec: RepoSpec, scratch_root: Path, out_templates: Path, mjml_bin: Path | None) -> dict | None:
    low_slug = spec.slug.lower()
    if any(tok in low_slug for tok in BLOCKED_REPO_TOKENS):
        print(f"REJECT {spec.slug}: blocked repository token", flush=True)
        return None

    repo_dir = scratch_root / spec.slug.replace("/", "__")
    if repo_dir.exists():
        shutil.rmtree(repo_dir)

    print(f"CLONE {spec.slug} ...", flush=True)
    clone_res = run_git(
        ["clone", "--depth", "1", "--filter=blob:none", "--no-checkout", spec.url, str(repo_dir)],
        check=False,
    )
    if clone_res.returncode != 0:
        print(f"SKIP {spec.slug}: clone failed: {clone_res.stderr.strip()[:200]}", flush=True)
        return None

    commit_sha = run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()
    tree_out = run_git(["ls-tree", "-r", "--name-only", "HEAD"], cwd=repo_dir).stdout
    all_paths = [p.strip() for p in tree_out.splitlines() if p.strip()]

    lic_path = find_license_path(all_paths)
    if not lic_path:
        print(f"REJECT {spec.slug}: missing root LICENSE", flush=True)
        return None

    lic_text = run_git(["show", f"HEAD:{lic_path}"], cwd=repo_dir).stdout
    spdx = detect_spdx(lic_text)
    if spdx not in PERMISSIVE_ALLOWLIST:
        print(f"REJECT {spec.slug}: disallowed license {spdx}", flush=True)
        return None

    inc_re = re.compile(spec.include_regex)
    exc_re = re.compile(spec.exclude_regex)
    matched = [p for p in all_paths if inc_re.search(p) and not exc_re.search(p)]
    matched.sort()

    if len(matched) == 0:
        print(f"WARN {spec.slug} ({spdx}): 0 paths matched include regex", flush=True)
        return {
            "slug": spec.slug,
            "url": spec.url,
            "commit": commit_sha,
            "category": spec.category,
            "license_file": lic_path,
            "spdx": spdx,
            "copyright": extract_copyright_lines(lic_text),
            "files": [],
            "compiled_mjml": [],
            "status": "no_match",
        }

    if len(matched) > spec.max_files:
        matched = matched[:spec.max_files]

    slug_out = out_templates / spec.slug.replace("/", "__")
    if slug_out.exists():
        shutil.rmtree(slug_out)
    slug_out.mkdir(parents=True, exist_ok=True)
    (slug_out / "LICENSE.txt").write_text(lic_text, encoding="utf-8")

    notice_paths = [p for p in all_paths if "/" not in p and p.lower() in ("notice", "notice.md", "notice.txt")]
    notice_text = ""
    if notice_paths:
        notice_text = run_git(["show", f"HEAD:{notice_paths[0]}"], cwd=repo_dir).stdout
        (slug_out / "NOTICE.txt").write_text(notice_text, encoding="utf-8")

    harvested_files: list[str] = []
    compiled_mjml: list[dict[str, str]] = []
    raw_dir = slug_out / "raw"
    compiled_dir = slug_out / "compiled"

    checkout_res = run_git(["checkout", "HEAD", "--", *matched], cwd=repo_dir, check=False)
    if checkout_res.returncode != 0:
        print(f"WARN {spec.slug}: batch checkout fallback ({checkout_res.stderr.strip()[:120]})", flush=True)
    for rel in matched:
        src = repo_dir / rel
        if not src.is_file() or src.stat().st_size == 0:
            continue
        dst = raw_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        harvested_files.append(rel)

        if spec.compile_mjml and mjml_bin is not None and rel.endswith(".mjml"):
            html_rel = rel[:-5] + ".html"
            html_dst = compiled_dir / html_rel
            if compile_mjml_file(mjml_bin, dst, html_dst):
                compiled_mjml.append({"source": rel, "compiled": f"compiled/{html_rel}"})

    shutil.rmtree(repo_dir, ignore_errors=True)
    print(
        f"OK {spec.slug} | {spdx} | {commit_sha[:12]} | files={len(harvested_files)} | mjml_compiled={len(compiled_mjml)}",
        flush=True,
    )
    return {
        "slug": spec.slug,
        "url": spec.url,
        "commit": commit_sha,
        "category": spec.category,
        "license_file": lic_path,
        "spdx": spdx,
        "copyright": extract_copyright_lines(lic_text),
        "has_notice": bool(notice_paths),
        "files": harvested_files,
        "compiled_mjml": compiled_mjml,
        "status": "harvested",
    }


def write_notices(entries: list[dict], out_path: Path) -> None:
    lines = [
        "# Third-Party Notices",
        "",
        "OTPBench harvests email templates and localization strings from permissive open-source repositories only.",
        "Every entry passed an automated SPDX allowlist check for `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, or `CC0-1.0`.",
        "See `data/PROVENANCE.json` for pinned commit hashes and exact file lists.",
        "",
    ]
    for entry in entries:
        lines.append(f"## {entry['slug']}")
        lines.append("")
        lines.append(f"- Repository: `{entry['url']}`")
        lines.append(f"- Commit: `{entry['commit']}`")
        lines.append(f"- License: `{entry['spdx']}` (`{entry['license_file']}`)")
        lines.append(f"- Harvested files: {len(entry['files'])}")
        if entry["compiled_mjml"]:
            lines.append(f"- Compiled MJML templates: {len(entry['compiled_mjml'])}")
        if entry["copyright"]:
            lines.append(f"- Notice: {entry['copyright'][0]}")
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--scratch-base", type=Path, default=Path(tempfile.gettempdir()))
    ap.add_argument("--keep-scratch", action="store_true")
    args = ap.parse_args()

    args.scratch_base.mkdir(parents=True, exist_ok=True)
    scratch_root = Path(tempfile.mkdtemp(prefix="otpbench-upstream-", dir=str(args.scratch_base)))
    out_templates = args.root / "templates"
    out_templates.mkdir(parents=True, exist_ok=True)

    mjml_bin: Path | None = None
    try:
        if any(s.compile_mjml for s in REPO_SPECS):
            print("Installing pinned mjml@4.15.3 in scratch directory...", flush=True)
            mjml_bin = ensure_mjml_cli(scratch_root)

        entries: list[dict] = []
        rejected: list[str] = []
        for spec in REPO_SPECS:
            res = harvest_repo(spec, scratch_root, out_templates, mjml_bin)
            if res is None:
                rejected.append(spec.slug)
            elif res["status"] == "harvested":
                entries.append(res)
            else:
                rejected.append(f"{spec.slug} ({res['status']})")

        prov = {
            "allowlist_spdx": sorted(PERMISSIVE_ALLOWLIST),
            "blocked_tokens": list(BLOCKED_REPO_TOKENS),
            "repository_count": len(entries),
            "repositories": entries,
            "skipped_or_rejected": rejected,
        }
        prov_path = args.root / "data" / "PROVENANCE.json"
        prov_path.parent.mkdir(parents=True, exist_ok=True)
        prov_path.write_text(json.dumps(prov, indent=2), encoding="utf-8")
        write_notices(entries, args.root / "THIRD_PARTY_NOTICES.md")
        print(f"DONE harvested={len(entries)} skipped={len(rejected)}", flush=True)
    finally:
        if not args.keep_scratch:
            shutil.rmtree(scratch_root, ignore_errors=True)


if __name__ == "__main__":
    main()

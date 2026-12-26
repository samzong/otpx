from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from bs4 import BeautifulSoup, Comment
from jsonschema import Draft202012Validator

PERMISSIVE_ALLOWLIST = frozenset({
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC0-1.0",
})

BLOCKED_REPO_TOKENS = ("discourse", "mastodon", "authentik")
PLACEHOLDER_TOKENS = ("{{", "}}", "${", "<%", "%s", "{0}")
HIDDEN_STYLE_RE = re.compile(
    r"(display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?\b|font-size\s*:\s*0(?:px|pt|em|rem)?\b)",
    re.IGNORECASE,
)
SAFE_DOMAIN_RE = re.compile(r"@(?:[a-z0-9-]+\.)*example\.(?:com|org|net)>?$", re.IGNORECASE)
NON_VISIBLE_TAGS = ("script", "style", "head", "title", "template", "xml", "svg", "noscript")


def extract_visible_text(body: str, is_html: bool) -> str:
    if not is_html:
        lines = []
        for line in body.splitlines():
            stripped = line.lstrip()
            if stripped.startswith(">"):
                continue
            lines.append(line)
        return "\n".join(lines)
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
        style = tag.get("style") or ""
        if HIDDEN_STYLE_RE.search(style):
            tag.decompose()
            continue
    return soup.get_text(" ", strip=True)


def compute_rendered_core_skeleton(body: str, is_html: bool) -> str:
    if not is_html:
        shape = re.sub(r"[0-9A-Za-z]+", "W", body)
        shape = re.sub(r"\s+", " ", shape).strip()[:500]
        return hashlib.sha256(shape.encode("utf-8")).hexdigest()[:16]
    soup = BeautifulSoup(body, "html.parser")
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag_name in ("head", "style", "script", "title", "xml", "svg", "template", "noscript"):
        for tag in soup.find_all(tag_name):
            tag.decompose()
    for tag in list(soup.find_all(attrs={"data-otpbench-inject": True})):
        tag.decompose()
    tags = [t.name for t in soup.find_all(True)][:400]
    return hashlib.sha256("/".join(tags).encode("utf-8")).hexdigest()[:16]


def validate_provenance(prov_path: Path) -> list[str]:
    errors: list[str] = []
    if not prov_path.exists():
        return [f"Missing provenance file: {prov_path}"]
    prov = json.loads(prov_path.read_text(encoding="utf-8"))
    repos = prov.get("repositories", [])
    if len(repos) < 12:
        errors.append(f"Expected >= 12 harvested repositories, found {len(repos)}")
    for r in repos:
        slug = r.get("slug", "")
        spdx = r.get("spdx", "")
        if any(tok in slug.lower() for tok in BLOCKED_REPO_TOKENS):
            errors.append(f"Blocked repository present in PROVENANCE.json: {slug}")
        if spdx not in PERMISSIVE_ALLOWLIST:
            errors.append(f"Non-permissive SPDX license in PROVENANCE.json: {slug} ({spdx})")
        if not r.get("commit") or not re.fullmatch(r"[0-9a-f]{40}", r["commit"]):
            errors.append(f"Invalid pinned commit SHA for {slug}")
        if not r.get("files"):
            errors.append(f"Repository has zero harvested files: {slug}")
    return errors


def check_placeholders(text: str) -> str | None:
    for tok in PLACEHOLDER_TOKENS:
        if tok in text:
            return tok
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--min-total", type=int, default=20000)
    ap.add_argument("--max-total", type=int, default=30000)
    ap.add_argument("--min-languages", type=int, default=25)
    ap.add_argument("--report-out", type=Path, default=None)
    args = ap.parse_args()

    errors = validate_provenance(args.root / "data" / "PROVENANCE.json")
    prov = json.loads((args.root / "data" / "PROVENANCE.json").read_text(encoding="utf-8"))
    prov_licenses = {r["slug"]: r["spdx"] for r in prov["repositories"]}

    schema = json.loads((args.root / "schema" / "record.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    splits = ("train", "dev", "test")
    seen_ids: set[str] = set()
    split_projects: dict[str, set[str]] = defaultdict(set)
    split_skeletons: dict[str, set[str]] = defaultdict(set)
    split_core_html_skel: dict[str, set[str]] = defaultdict(set)
    split_counts: Counter[str] = Counter()
    lang_counts: Counter[str] = Counter()
    trans_source_counts: Counter[str] = Counter()
    code_kind_counts: Counter[str] = Counter()
    trap_counts: Counter[str] = Counter()
    label_counts: Counter[str] = Counter()
    wire_counts: Counter[str] = Counter()
    trunc_4k = Counter()
    trunc_16k = Counter()
    twin_golds: dict[str, set[str]] = defaultdict(set)
    twin_negs: list[tuple[str, str, str, str]] = []

    total = 0
    schema_errs = 0
    placeholder_errs = 0
    gold_missing_errs = 0
    trunc_mismatch_errs = 0
    domain_errs = 0
    license_mismatch_errs = 0

    core_skel_sample_seen: dict[str, set[str]] = defaultdict(set)

    for split in splits:
        path = args.root / "data" / f"{split}.jsonl"
        if not path.exists():
            errors.append(f"Missing split file: {path}")
            continue
        with path.open("r", encoding="utf-8") as f:
            for lineno, raw_line in enumerate(f, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                total += 1
                rec = json.loads(line)
                verrs = list(validator.iter_errors(rec))
                if verrs:
                    schema_errs += 1
                    if schema_errs <= 10:
                        errors.append(f"{split}.jsonl:{lineno} schema error: {verrs[0].message}")
                    continue

                rid = rec["id"]
                if rid in seen_ids:
                    errors.append(f"Duplicate id: {rid}")
                seen_ids.add(rid)

                if rec["split"] != split:
                    errors.append(f"{rid} split field mismatch: {rec['split']} != {split}")

                proj = rec["source_project"]
                if proj not in prov_licenses:
                    license_mismatch_errs += 1
                    if license_mismatch_errs <= 10:
                        errors.append(f"{rid} unknown source_project not in PROVENANCE.json: {proj}")
                elif rec["source_license"] != prov_licenses[proj]:
                    license_mismatch_errs += 1
                    if license_mismatch_errs <= 10:
                        errors.append(f"{rid} license mismatch for {proj}")

                split_projects[split].add(proj)
                split_skeletons[split].add(rec["skeleton_id"])
                split_counts[split] += 1
                lang_counts[rec["language"]] += 1
                trans_source_counts[rec["translation_source"]] += 1
                label_counts[rec["label"]] += 1

                if not SAFE_DOMAIN_RE.search(rec["from"]):
                    domain_errs += 1
                    if domain_errs <= 10:
                        errors.append(f"{rid} unsafe sender domain: {rec['from']}")

                for field_name in ("subject", "body", "from"):
                    hit = check_placeholders(rec[field_name])
                    if hit is not None:
                        placeholder_errs += 1
                        if placeholder_errs <= 10:
                            errors.append(f"{rid} unrendered placeholder {hit!r} in {field_name}")

                wf = rec["wire_features"]
                for k, v in wf.items():
                    if isinstance(v, bool) and v:
                        wire_counts[k] += 1

                vis_check = rec["label"] == "positive"
                if vis_check:
                    code_kind_counts[rec["code_kind"]] += 1
                    gold = rec["gold_code"]
                    twin_golds[rec["twin_group_id"]].add(gold)
                    vis = extract_visible_text(rec["body"], rec["is_html"])
                    if gold not in vis:
                        gold_missing_errs += 1
                        if gold_missing_errs <= 10:
                            errors.append(f"{rid} gold_code missing from visible text")
                    body_bytes = rec["body"].encode("utf-8")
                    if rec["truncation"]["body_bytes"] != len(body_bytes):
                        trunc_mismatch_errs += 1
                    prefix_4k = body_bytes[:4096].decode("utf-8", errors="ignore")
                    prefix_16k = body_bytes[:16384].decode("utf-8", errors="ignore")
                    vis_4k = (gold in prefix_4k) and (gold in extract_visible_text(prefix_4k, rec["is_html"]))
                    vis_16k = (gold in prefix_16k) and (gold in extract_visible_text(prefix_16k, rec["is_html"]))
                    if rec["truncation"]["imap_4k_visible"] != vis_4k:
                        trunc_mismatch_errs += 1
                        if trunc_mismatch_errs <= 10:
                            errors.append(f"{rid} imap_4k_visible mismatch: recorded={rec['truncation']['imap_4k_visible']} actual={vis_4k}")
                    if rec["truncation"]["imap_16k_visible"] != vis_16k:
                        trunc_mismatch_errs += 1
                        if trunc_mismatch_errs <= 10:
                            errors.append(f"{rid} imap_16k_visible mismatch: recorded={rec['truncation']['imap_16k_visible']} actual={vis_16k}")
                    trunc_4k[vis_4k] += 1
                    trunc_16k[vis_16k] += 1
                else:
                    trap_counts[rec["trap_category"]] += 1
                    twin_negs.append((rid, rec["twin_group_id"], rec["subject"], rec["body"]))

                sample_key = f"{proj}:{rec['skeleton_id']}"
                if len(core_skel_sample_seen[sample_key]) < 1 and rec["is_html"]:
                    cs = compute_rendered_core_skeleton(rec["body"], True)
                    core_skel_sample_seen[sample_key].add(cs)
                    split_core_html_skel[split].add(cs)

    leak_errs = 0
    for rid, tgid, subj, body in twin_negs:
        for gold in twin_golds.get(tgid, ()):
            if gold in subj or gold in body:
                leak_errs += 1
                if leak_errs <= 10:
                    errors.append(f"{rid} leaked twin gold_code from {tgid}")

    proj_overlap = {}
    skel_overlap = {}
    html_skel_overlap = {}
    for i, s1 in enumerate(splits):
        for s2 in splits[i + 1:]:
            po = sorted(split_projects[s1] & split_projects[s2])
            if po:
                proj_overlap[f"{s1}&{s2}"] = po
                errors.append(f"source_project overlap {s1}&{s2}: {po}")
            so = sorted(split_skeletons[s1] & split_skeletons[s2])
            if so:
                skel_overlap[f"{s1}&{s2}"] = len(so)
                errors.append(f"skeleton_id overlap {s1}&{s2}: {len(so)} shared")
            ho = sorted(split_core_html_skel[s1] & split_core_html_skel[s2])
            if ho:
                html_skel_overlap[f"{s1}&{s2}"] = len(ho)
                errors.append(f"core HTML skeleton overlap {s1}&{s2}: {len(ho)} shared")

    if not (args.min_total <= total <= args.max_total):
        errors.append(f"Total records {total} outside [{args.min_total}, {args.max_total}]")
    if len(lang_counts) < args.min_languages:
        errors.append(f"Distinct languages {len(lang_counts)} < {args.min_languages}")

    summary = {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "total_records": total,
        "splits": dict(split_counts),
        "projects_per_split": {s: sorted(split_projects[s]) for s in splits},
        "unique_skeletons_per_split": {s: len(split_skeletons[s]) for s in splits},
        "cross_split_project_overlap": proj_overlap,
        "cross_split_skeleton_overlap": skel_overlap,
        "cross_split_core_html_overlap": html_skel_overlap,
        "language_count": len(lang_counts),
        "languages": dict(lang_counts.most_common()),
        "translation_source": dict(trans_source_counts),
        "labels": dict(label_counts),
        "code_kinds": dict(code_kind_counts),
        "trap_categories": dict(trap_counts),
        "wire_features": dict(wire_counts),
        "imap_4k_visible": {str(k): v for k, v in trunc_4k.items()},
        "imap_16k_visible": {str(k): v for k, v in trunc_16k.items()},
        "counts": {
            "schema_errors": schema_errs,
            "placeholder_errors": placeholder_errs,
            "gold_missing_errors": gold_missing_errs,
            "twin_gold_leak_errors": leak_errs,
            "truncation_mismatch_errors": trunc_mismatch_errs,
            "unsafe_domain_errors": domain_errs,
            "license_mismatch_errors": license_mismatch_errs,
        },
        "sample_errors": errors[:25],
    }

    if args.report_out:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(json.dumps(summary, indent=2))
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()

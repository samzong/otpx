# OTPBench Agent and Maintainer Guide

`OTPBench` is a license-clean 30-language benchmark and training generator for transactional email OTP extraction.
It compiles 24,000 deterministic records (`14,400` train, `3,600` dev, and `6,000` test) from 17 upstream repositories using seed `2026`.
Read `../AGENTS.md` for repository-wide `otpx` runtime budgets and read `README.md` for benchmark tables.

## Split isolation and license invariants

Every change inside `bench/` must keep these dataset invariants.
If a change breaks any rule below, `scripts/validate_dataset.py` fails or the benchmark loses validity.
Do not bypass or weaken rules in `scripts/validate_dataset.py`:

- Keep every upstream repository on the SPDX allowlist (`MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `CC0-1.0`).
- Assign each `source_project` to one split only (`train`, `dev`, or `test`) with zero HTML skeleton overlap across splits.
- Never move the four held-out `test` repositories (`authelia/authelia`, `FusionAuth/fusionauth-localization`, `saleor/saleor`, `TedGoas/Cerberus`) into `train` or `dev`.
- Keep two counterfactual negative twins per positive email (`TWINS_PER_POS = 2`) with zero gold-code leakage.
- Use the same template shell and readable content slot for each positive and its twins.
- Require exactly one visible occurrence of the expected code in each positive body. Never append a missing answer. Fix the template or generator.
- Keep `data/*.jsonl` out of Git and track only `templates/`, `data/PROVENANCE.json`, `THIRD_PARTY_NOTICES.md`, `schema/`, `scripts/`, and `reports/`.

## Add an upstream template repository

Adding an upstream repository requires coordinated edits across three scripts.
`scripts/validate_dataset.py` tests that emitted records appear in `data/PROVENANCE.json`, but it does not fail when a harvested repository emits zero shells.
Follow all four steps below so a new repository is not silently skipped:

1. Add a `RepoSpec` in `scripts/harvest_upstream.py` and run `uv run python scripts/harvest_upstream.py` to refresh `templates/`, `data/PROVENANCE.json`, and `THIRD_PARTY_NOTICES.md`.
2. Wire a shell loader in `scripts/upstream_shells_auth.py` or `scripts/upstream_shells.py`, and register it in `collect_all_shells` inside `scripts/upstream_shells.py`.
3. Assign the repository slug to one split in `SPLIT_MAP` inside `scripts/build_dataset.py`.
4. Run `scripts/build_dataset.py` and `scripts/validate_dataset.py`, then inspect `projects_per_split` in `reports/validation_report.json` for the new slug.

## Add languages, phrases, or wire-level traps

Multilingual phrases and wire-level noise live separately from upstream HTML shells.
Do not hardcode real sender domains or leave unrendered template tokens (`{{`, `}}`, `${`, `<%`, `%s`, `{0}`) in generated output.
Update the matching module below and rebuild from seed `2026`:

- Language codes and aliases: `scripts/locale_aliases.py` and `scripts/locales.py`.
- Positive OTP phrases across 30 languages: `scripts/locales_positive.py`.
- Negative trap phrases: `scripts/locales_negative_a.py` (first 15 languages) and `scripts/locales_negative_b.py` (remaining 15 languages).
- CSS padding, MSO XML, hidden preheaders, tracking links, reply quotes, diffs, and OTP shapes: `scripts/wire_realism.py`.

## Verification gate

Run these commands from the `bench/` directory with `uv` after any template, locale, generator, or schema change.
Require zero validation errors, including `gold_missing_errors` and `gold_duplicate_errors`.
Use `scripts/visibility.py` for benchmark visibility. It approximates inline styles and does not render email.
For each window, compare the sum of `miss_reasons` with `fn`. Report new and resolved errors separately.
Use test results for regression checks. Reserve fresh templates for independent evaluation before claiming broader gains.
If you evaluate `otpx`, build the release Rust library at the repository root first with `cargo build --release -p otpx-core`:

```bash
uv run python scripts/build_dataset.py
uv run python scripts/validate_dataset.py --report-out reports/validation_report.json
uv run python scripts/eval_baselines.py \
  --test data/test.jsonl \
  --out reports/benchmark_summary.json \
  --otpx-dylib auto \
  --otpx-model ../artifacts/otpx.bin \
  --otpx-name otpx_v2_joint
```

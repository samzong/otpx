# OTPBench

OTPBench is a license-clean, wire-realistic multilingual benchmark and training corpus for one-time password (OTP) extraction from transactional email.
It contains 24,000 rendered email records across 30 languages and 17 permissive open-source repositories.
Every positive email pairs with two counterfactual negative twins on the exact same HTML or text skeleton.

## Dataset summary

OTPBench splits records strictly by `source_project` so no upstream repository or HTML shell crosses split boundaries.
All 24,000 records pass the automated schema, language, and split-isolation script in `reports/validation_report.json` with zero errors.
Each property below describes the generated dataset built with seed `2026`.

| Property | Value |
| --- | --- |
| Total records | 24,000 (8,000 positive, 16,000 negative) |
| Splits | `train`: 14,400, `dev`: 3,600, `test`: 6,000 |
| Split isolation | Strict `source_project` and HTML skeleton disjointness |
| Verified repositories | 17 (`MIT`, `Apache-2.0`, `BSD-3-Clause`) |
| Rejected repositories | 3 (`zitadel/zitadel` AGPL, `teamhanko/hanko` AGPL, `mjmlio/email-templates` missing license) |
| Languages | 30 (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`, `de`, `fr`, `es`, `pt-BR`, `it`, `nl`, `ru`, `pl`, `tr`, `ar`, `he`, `hi`, `vi`, `th`, `id`, `sv`, `da`, `no`, `fi`, `cs`, `sk`, `uk`, `ro`, `hu`, `el`) |
| Translation provenance | `upstream_human`: 2,894, `curated_native_supplement`: 21,106 |
| Validation errors | 0 (`reports/validation_report.json`) |

### Splits by `source_project`

The compiler assigns each upstream repository to one split only.
This split keeps test projects out of training. Repeated evaluation on these projects limits what the results tell us about new templates.
The 17 upstream repositories map to the three splits below:

- `train` (10 repositories, 14,400 records): `keycloak/keycloak`, `ory/kratos`, `appwrite/appwrite`, `go-gitea/gitea`, `pocketbase/pocketbase`, `wildbit/postmark-templates`, `sendgrid/email-templates`, `foundation/foundation-emails`, `laravel/framework`, `leemunroe/responsive-html-email-template`.
- `dev` (3 repositories, 3,600 records): `casdoor/casdoor`, `supabase/auth`, `mailgun/transactional-email-templates`.
- `test` (4 held-out repositories, 6,000 records): `authelia/authelia`, `FusionAuth/fusionauth-localization`, `saleor/saleor`, `TedGoas/Cerberus`.

### Code shapes and counterfactual twins

Positive records follow target OTP shapes: `digits_6` (5,598, 70.0%), `digits_4` (780, 9.8%), `digits_5_7_8` (383, 4.8%), `grouped` (412, 5.2%), `upper_alnum` (522, 6.5%), and `mixed_alpha_alnum` (305, 3.8%).
Each positive record pairs with two counterfactual negative twins on the exact same HTML or text skeleton (`twin_group_id`).
The 16,000 negative records split evenly across six trap categories:

- `magic_link_only` (2,667)
- `negated_security_alert` (2,667)
- `meeting_passcode` (2,667)
- `commerce_billing_refund` (2,667)
- `dev_ci_diff_log` (2,666)
- `marketing_promo_newsletter` (2,666)

### Wire realism and IMAP truncation visibility

HTML records include injected `<head><style>` CSS blocks (1 to 12 KB), Outlook MSO XML, and VML markup.
They also include zero-width hidden preheaders, tracking URLs, company footers, quoted reply chains, and developer diffs.
Short IMAP prefix fetches often truncate HTML emails inside `<head><style>` before the verification code appears.
The dataset marks byte-window visibility for every positive record:

- `imap_4k_visible`: `True` for 3,984 positives (49.8%), `False` for 4,016 positives (50.2%).
- `imap_16k_visible`: `True` for 7,755 positives (96.9%), `False` for 245 positives (3.1%).
- Full body visibility: `True` for all 8,000 positives (100.0%).

## License provenance

The script `scripts/harvest_upstream.py` inspects every upstream root license file against an allowlist of `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, and `CC0-1.0`.
It rejects `GPL`, `AGPL`, `LGPL`, `MPL`, `SSPL`, and unrecognized or missing licenses.
Read `data/PROVENANCE.json` for pinned commits and file lists, and read `THIRD_PARTY_NOTICES.md` for attribution notices.

## Benchmark results on `data/test.jsonl`

Rebuild all splits before evaluation. Earlier datasets appended a second code to 500 Saleor messages.
The generator now keeps the template's readable container for positive and negative messages.
Generation and validation require exactly one visible code in each positive body.
The visibility check uses inline styles and an inherited font size. It does not render a browser DOM.

All metrics below come from the 6,000 held-out records (`2,000` positive, `4,000` negative) recorded in `reports/benchmark_summary.json`.
We report both strict exact-string matching (`exact_raw_match`) and separator-normalized matching (`normalized_code_match`), where grouped codes such as `123-456` match the canonical ungrouped string `123456`.
The `otpx_v2_joint` rows evaluate the frozen `mlp12` model (`../artifacts/otpx.bin`, 36,132 bytes) trained jointly on synthetic data, `OTPBench train`, and deduplicated real inbox data.

| System | Match Mode | Precision | Recall | FPR | Wrong code | Neg FP | Precision at 2% prior |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `naive_6digit_regex` | Exact / Norm | 27.40% | 69.95% | 85.575% | 284 | 3,423 | 1.64% |
| `keyword_proximity_heuristic` | Exact / Norm | 34.84% | 68.25% | 61.350% | 99 | 2,454 | 2.22% |
| `otpx_v2_joint` (`mlp12`, frozen) | Exact raw | 95.42% | 92.75% | 0.100% | 85 | 4 | 91.02% |
| `otpx_v2_joint` (`mlp12`, frozen) | Normalized | 99.79% | 97.00% | 0.100% | 0 | 4 | 95.19% |

The model normalizes separators in grouped codes. This accounts for all 85 exact-match errors.
The normalized evaluation counts 0 wrong codes and 4 false positives.
The top-level `by_source_project` and `by_language` tables use exact strings.
For example, the FusionAuth row counts 21 formatting differences as wrong codes. Use `normalized_code_match` for the overall normalized result.
We compared candidate models on this split during development. Treat the results as regression checks.

### Trap-category false positive rate on `data/test.jsonl`

Counterfactual negative twins place numeric distractors inside the exact same HTML shell as positive OTP emails.
The table below compares false positive rates across all six trap categories on the 4,000 held-out negative records.
Frozen `otpx_v2_joint` (`mlp12`) has no false positives in 5 of the 6 categories. Its overall FPR is `0.100%`.

| Trap category | `naive_6digit_regex` | `keyword_proximity_heuristic` | `otpx_v2_joint` (`mlp12`) |
| --- | ---: | ---: | ---: |
| `negated_security_alert` | 100.00% (667/667) | 96.85% (646/667) | 0.60% (4/667) |
| `commerce_billing_refund` | 100.00% (667/667) | 50.37% (336/667) | 0.00% (0/667) |
| `magic_link_only` | 63.42% (423/667) | 34.78% (232/667) | 0.00% (0/667) |
| `meeting_passcode` | 100.00% (667/667) | 40.33% (269/667) | 0.00% (0/667) |
| `dev_ci_diff_log` | 100.00% (666/666) | 100.00% (666/666) | 0.00% (0/666) |
| `marketing_promo_newsletter` | 50.00% (333/666) | 45.80% (305/666) | 0.00% (0/666) |

### IMAP byte-window ablation on `data/test.jsonl`

We ran the frozen `otpx_v2_joint` (`mlp12`) model against prefix-truncated bodies on `data/test.jsonl`.
The `isComplete` flag is false when the raw body exceeds the byte window, and `otpx` rejects incomplete boundary tokens.
Reading 16,384 bytes more than doubles normalized recall compared to 4,096 bytes.

| Fetch window | Exact recall | Normalized recall | FPR | Normalized precision at 2% prior |
| --- | ---: | ---: | ---: | ---: |
| 4,096 bytes | 42.45% (849/2,000) | 44.85% (897/2,000) | 0.025% | 97.34% |
| 16,384 bytes | 87.15% (1,743/2,000) | 91.20% (1,824/2,000) | 0.100% | 94.90% |
| Full body | 92.75% (1,855/2,000) | 97.00% (1,940/2,000) | 0.100% | 95.19% |

Each window reports `miss_reasons` for positive messages where the extractor returns no code.
If the normalized code has no candidate, the report distinguishes an invisible prefix from a missing candidate in visible text.
Otherwise, it checks the winning probability, the score margin, and the remaining policy rules in that order.
The winner can differ from the expected candidate. Wrong predictions count separately as `fp_wrong`.

| Window | Outside visible prefix | Missing candidate | Low probability | Total abstentions on positives |
| --- | ---: | ---: | ---: | ---: |
| 4 KiB | 1,042 | 3 | 58 | 1,103 |
| 16 KiB | 116 | 2 | 58 | 176 |
| Full body | 0 | 2 | 58 | 60 |

All 60 full-body misses came from the FusionAuth plain-text shell. That shell accounted for 500 positive messages.
All four false positives came from negated security alerts.
Compare results by source before attributing an improvement to other templates or languages.
On the corrected test split, `527b34a` recovered 500 positives that `6134f40` missed. All 500 used Saleor templates.

### Read-only 5-fold domain-disjoint CV on private labeled mail

These results come from the training run at `e57af81`. They predate the runtime changes at `527b34a`.
We ran 5-fold sender-domain-disjoint cross-validation against an out-of-repo audited inbox corpus (`170` positive across 103 domains and `5,755` negative across 1,034 domains).
No personal email data enters this repository, and all threshold calibration ran strictly on out-of-fold predictions.
The comparison uses the same sender groups across models.

| Model and training mix | TP | Wrong code | Neg FP | FN | Precision | Recall | FPR | Precision at 2% prior |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `linear` without `OTPBench train` | 153 | 0 | 0 | 17 | 100.00% | 90.00% | 0.0000% | 100.00% |
| `linear` with `OTPBench train` | 149 | 0 | 0 | 21 | 100.00% | 87.65% | 0.0000% | 100.00% |
| `gbdt32` with `OTPBench train` | 145 | 0 | 1 | 25 | 99.31% | 85.29% | 0.0174% | 99.01% |
| `mlp12` with `OTPBench train` (frozen) | 161 | 0 | 0 | 9 | 100.00% | 94.71% | 0.0000% | 100.00% |

## Commands

Git tracks `templates/`, `data/PROVENANCE.json`, `schema/`, `scripts/`, and `reports/`.
Git ignores `data/train.jsonl`, `data/dev.jsonl`, and `data/test.jsonl` to keep the repository small.
You rebuild those JSONL files deterministically with seed `2026` in about 14 seconds.

Build the native library with `cargo build --release -p otpx-core` at the repository root.
Run these commands from the `bench/` directory with `uv`:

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

## Extend OTPBench

You can expand `OTPBench` with new permissive upstream repositories, new locale phrases, or new wire-level traps.
Keep every sender address on `@*.example.com`, `@*.example.org`, or `@*.example.net`, and keep held-out `test` repositories isolated from `train` and `dev`.
Follow these four steps from `bench/` when you add an upstream repository:

1. Add a `RepoSpec` in `scripts/harvest_upstream.py` and run `uv run python scripts/harvest_upstream.py` to update `templates/`, `data/PROVENANCE.json`, and `THIRD_PARTY_NOTICES.md`.
2. Add or reuse a shell loader and register it inside `collect_all_shells` in `scripts/upstream_shells.py`.
3. Map the repository slug to `train`, `dev`, or `test` in `SPLIT_MAP` inside `scripts/build_dataset.py`.
4. Run `scripts/build_dataset.py` and `scripts/validate_dataset.py --report-out reports/validation_report.json`, then inspect `projects_per_split` to make sure that the new slug is active.

To expand multilingual phrasing or wire noise without new repositories, edit `scripts/locales_*.py` or `scripts/wire_realism.py` and rerun the commands above.
Read `AGENTS.md` in this directory for split-isolation invariants and silent-omission pitfalls.

## Layout

Each file and directory inside `bench/` has one dedicated role in template harvesting, dataset generation, validation, or evaluation.
Keep generated `.jsonl` files ignored in Git and commit only templates, schemas, scripts, provenance metadata, and summary reports.
The `bench/` directory contains these paths:

- `schema/record.schema.json`: JSON Schema Draft 2020-12 definition for each record.
- `scripts/harvest_upstream.py`: SPDX allowlist loader and upstream template harvester.
- `scripts/locale_aliases.py`: BCP-47 language list and locale alias normalization.
- `scripts/locales_positive.py`: Positive OTP phrase templates across 30 languages.
- `scripts/locales_negative_a.py`: Counterfactual trap phrases for the first 15 languages.
- `scripts/locales_negative_b.py`: Counterfactual trap phrases for the remaining 15 languages.
- `scripts/locales.py`: Public locale helper exports.
- `scripts/wire_realism.py`: CSS, MSO XML, tracking URL, footer, quote, diff, and OTP generators.
- `scripts/upstream_shells_auth.py`: Template shell loaders for the nine authentication repositories.
- `scripts/upstream_shells.py`: Template shell loaders for the eight transactional repositories.
- `scripts/visibility.py`: Visible text and inherited inline font sizes for generation, validation and baseline evaluation.
- `scripts/build_dataset.py`: Deterministic dataset compiler with `source_project` splits.
- `scripts/validate_dataset.py`: Automated quality and split-isolation gate.
- `scripts/eval_baselines.py`: Baseline runners and metric evaluator.
- `data/`: `PROVENANCE.json` (tracked in Git) plus generated `train.jsonl`, `dev.jsonl`, and `test.jsonl` (ignored in `.gitignore`).
- `templates/`: Compact harvested upstream templates and license texts.
- `reports/`: `validation_report.json` and `benchmark_summary.json`.

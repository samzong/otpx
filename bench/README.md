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
This design measures generalization to unseen senders, CSS layouts, and HTML table structures.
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

- `imap_4k_visible`: `True` for 3,798 positives (47.5%), `False` for 4,202 positives (52.5%).
- `imap_16k_visible`: `True` for 7,703 positives (96.3%), `False` for 297 positives (3.7%).
- Full body visibility: `True` for all 8,000 positives (100.0%).

## License provenance

The script `scripts/harvest_upstream.py` inspects every upstream root license file against an allowlist of `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, and `CC0-1.0`.
It rejects `GPL`, `AGPL`, `LGPL`, `MPL`, `SSPL`, and unrecognized or missing licenses.
Read `data/PROVENANCE.json` for pinned commits and file lists, and read `THIRD_PARTY_NOTICES.md` for attribution notices.

## Benchmark results on `data/test.jsonl`

All metrics below come from the 6,000 held-out records (`2,000` positive, `4,000` negative) recorded in `reports/benchmark_summary.json`.
We report both strict exact-string matching (`exact_raw_match`) and separator-normalized matching (`normalized_code_match`), where grouped codes such as `123-456` match the canonical ungrouped string `123456`.
The `otpx_v2_joint` rows evaluate the frozen `mlp12` model (`../artifacts/otpx.bin`, 36,132 bytes) trained jointly on synthetic data, `OTPBench train`, and deduplicated real inbox data.

| System | Match Mode | Precision | Recall | FPR | Wrong code | Neg FP | Precision at 2% prior |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `naive_6digit_regex` | Exact / Norm | 30.52% | 69.95% | 73.85% | 231 | 2,954 | 1.89% |
| `keyword_proximity_heuristic` | Exact / Norm | 42.85% | 72.40% | 46.53% | 70 | 1,861 | 3.07% |
| `otpx_v2_joint` (`mlp12`, frozen) | Exact raw | 95.25% | 87.15% | 0.175% | 80 | 7 | 87.39% |
| `otpx_v2_joint` (`mlp12`, frozen) | Normalized | 99.62% | 91.15% | 0.175% | 0 | 7 | 91.40% |

All 80 exact-match `fp_wrong` cases on `otpx_v2_joint` come from `grouped` codes where `otpx` strips the hyphen or space separator.
Under `normalized_code_match`, all 80 match the gold string and `wrong_code_rate` drops to `0.00%`.
Remaining false negatives come mainly from unseen `saleor/saleor` order-styled verification layouts (`159 / 177`).

### Trap-category false positive rate on `data/test.jsonl`

Counterfactual negative twins place numeric distractors inside the exact same HTML shell as positive OTP emails.
The table below compares false positive rates across all six trap categories on the 4,000 held-out negative records.
Frozen `otpx_v2_joint` (`mlp12`) achieves zero false positives on four of the six categories and `0.175%` overall FPR.

| Trap category | `naive_6digit_regex` | `keyword_proximity_heuristic` | `otpx_v2_joint` (`mlp12`) |
| --- | ---: | ---: | ---: |
| `negated_security_alert` | 74.96% (500/667) | 71.81% (479/667) | 0.75% (5/667) |
| `commerce_billing_refund` | 100.00% (667/667) | 38.98% (260/667) | 0.30% (2/667) |
| `magic_link_only` | 53.37% (356/667) | 27.44% (183/667) | 0.00% (0/667) |
| `meeting_passcode` | 74.96% (500/667) | 29.24% (195/667) | 0.00% (0/667) |
| `dev_ci_diff_log` | 100.00% (666/666) | 77.33% (515/666) | 0.00% (0/666) |
| `marketing_promo_newsletter` | 39.79% (265/666) | 34.38% (229/666) | 0.00% (0/666) |

### IMAP byte-window ablation on `data/test.jsonl`

We ran the frozen `otpx_v2_joint` (`mlp12`) model against prefix-truncated bodies on `data/test.jsonl`.
The `isComplete` flag is false when the raw body exceeds the byte window, and `otpx` rejects incomplete boundary tokens.
Reading 16,384 bytes more than doubles normalized recall compared to 4,096 bytes.

| Fetch window | Exact recall | Normalized recall | FPR | Normalized precision at 2% prior |
| --- | ---: | ---: | ---: | ---: |
| 4,096 bytes | 35.70% (714/2,000) | 37.65% (753/2,000) | 0.025% | 96.85% |
| 16,384 bytes | 79.75% (1,595/2,000) | 83.50% (1,670/2,000) | 0.175% | 90.69% |
| Full body | 87.15% (1,743/2,000) | 91.15% (1,823/2,000) | 0.175% | 91.40% |

### Read-only 5-fold domain-disjoint CV on private labeled mail

We ran 5-fold sender-domain-disjoint cross-validation against an out-of-repo audited inbox corpus (`170` positive across 103 domains and `5,755` negative across 1,034 domains).
No personal email data enters this repository, and all threshold calibration ran strictly on out-of-fold predictions.
Adding `OTPBench train` alongside `mlp12` reduced real negative false positives from 2 to 0 while keeping recall at 94.71%.

| Model and training mix | TP | Wrong code | Neg FP | FN | Precision | Recall | FPR | Precision at 2% prior |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `linear` without `OTPBench train` | 162 | 0 | 2 | 8 | 98.78% | 95.29% | 0.0348% | 98.24% |
| `linear` with `OTPBench train` | 162 | 0 | 1 | 8 | 99.39% | 95.29% | 0.0174% | 99.11% |
| `gbdt32` with `OTPBench train` | 159 | 0 | 1 | 11 | 99.38% | 93.53% | 0.0174% | 99.10% |
| `mlp12` with `OTPBench train` (frozen) | 161 | 0 | 0 | 9 | 100.00% | 94.71% | 0.0000% | 100.00% |

## Commands

Git tracks `templates/`, `data/PROVENANCE.json`, `schema/`, `scripts/`, and `reports/`.
Git ignores `data/train.jsonl`, `data/dev.jsonl`, and `data/test.jsonl` to keep the repository small.
You rebuild those JSONL files deterministically with seed `2026` in about 14 seconds.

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
- `scripts/build_dataset.py`: Deterministic dataset compiler with `source_project` splits.
- `scripts/validate_dataset.py`: Automated quality and split-isolation gate.
- `scripts/eval_baselines.py`: Baseline runners and metric evaluator.
- `data/`: `PROVENANCE.json` (tracked in Git) plus generated `train.jsonl`, `dev.jsonl`, and `test.jsonl` (ignored in `.gitignore`).
- `templates/`: Compact harvested upstream templates and license texts.
- `reports/`: `validation_report.json` and `benchmark_summary.json`.

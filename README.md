# otpx

`otpx` stands for One-Time Password eXtractor.
It is a zero-dependency embedded selective span ranker for email `Subject`, `From`, and raw MIME text parts (`text/plain` or unstripped `text/html`).
When confidence is low, a candidate sits at a truncation boundary, or multiple codes compete, `otpx` abstains and returns `nil`.

| Metric | Result | Scope |
| --- | --- | --- |
| Model binary | 36,132 B (35.29 KB) | Frozen `mlp12` in `artifacts/otpx.bin` |
| Unseen-domain 5-fold CV | 0 / 5,755 neg FP, 100.00% P@2%, 94.71% Rec | 1,083 labeled sender domains (`real_v2_verified`) |
| Held-out `OTPBench` (`6,000`) | 91.40% norm P@2% vs 1.89% regex / 3.07% heuristic | 4 unseen open-source repos across 30 languages |
| Latency and parity | 84.04 µs Rust `p99`, 62.71 µs Swift 6 `p99` | `#![no_std]` Rust, Swift 6, WASM `34/34` bit-exact |

## Overview

The Rust crate `crates/otpx-core` is the single source of truth for scanning, masking, candidate generation, feature extraction, and scoring.
It builds with `#![no_std]` and zero external dependencies.
It exports a C ABI (`cdylib` and `staticlib`) alongside a separate WebAssembly crate (`crates/otpx-wasm`).
The Swift 6 package in `Package.swift` and `swift/Sources/OTPX` implements the same algorithm with zero external dependencies for direct embedding in macOS and iOS mail clients.
All three runtimes match bit for bit on all 34 test cases in `tests/golden_vectors.json`.

The canonical model file is `artifacts/otpx.bin` (36,132 bytes, or 35.29 KB).
Version 2 of the binary format stores a 512-byte Bloom filter and 32,768 `Int8` signed FNV-1a hash weights.
It also stores a 12-unit ReLU multilayer perceptron (`mlp12`) over 56 dense features and three abstention parameters (`null_logit = 0.42433`, `prob_threshold = 0.750`, `margin_threshold = 2.000`).
Offline training calls the compiled Rust library directly through `ctypes` so training features and serving features stay identical.

## Architecture

Stage 1 cleans raw HTML and plain text with a depth-64 tag stack while keeping DOM salience intact.
It strips non-body tags, XML namespace subtrees (`o:*`, `v:*`, `w:*`, `m:*`, `xml:*`), hidden CSS rules, and reply quotes.
It separates single-token `<code>` (`FLAG_MONO`) from multi-line dumps (`FLAG_CODE_DUMP`), folds bare URLs, and masks noise before candidate generation.

Stage 2 scores candidates with six salted FNV-1a channels over 96-scalar windows, 45 structural features, and a 12-unit ReLU MLP.
Offline training calls the compiled Rust library through `ctypes` and uses 5-fold sender-group out-of-fold hash stacking so training and serving stay identical.
Read `docs/SPECIFICATION.md` for the full 56-feature table, C ABI struct layout, and n-gram rules.

```mermaid
flowchart LR
    subgraph Input["Raw MIME Input (16 KB)"]
        M["Subject + From + Body + isComplete"]
    end

    subgraph Stage1["Stage 1: Layout-Preserving Denoiser (no_std)"]
        S1["Prune style, head, o:*, hidden, quotes"] --> S2["Split mono token vs FLAG_CODE_DUMP"]
        S2 --> S3["Fold URLs + NFKC + Bitmap Masking"]
        S3 --> S4["Candidates + 512 B Bloom Filter (k=4)"]
    end

    subgraph Stage2["Stage 2: Selective Listwise Ranker (36,132 B)"]
        H["6 Salted FNV-1a Channels (32,768 Int8)"] --> D["56-dim Dense Vector (11 hash + 45 struct)"]
        D --> MLP["12-Unit ReLU MLP + NO_OTP (null_logit=0.424)"]
        MLP --> G{"Gate: P >= 0.75 and margin >= 2.0"}
    end

    M --> S1
    S4 --> H
    G -- "Pass" --> Out1["Some(code)"]
    G -- "Abstain" --> Out2["None"]

    subgraph Train["Offline Python Trainer (Zero Train-Serve Skew)"]
        FFI["ctypes C FFI (libotpx_core)"] --> OOF["5-Fold Sender-Group OOF Stacking"]
        OOF --> Cal["Listwise L-BFGS-B + 2% Prior Calibration"]
    end

    S4 -. "otpx_prepare (45 struct + raw hashes)" .-> FFI
    Cal -. "artifacts/otpx.bin + OTPXWeights.swift" .-> MLP
```

The frozen `artifacts/otpx.bin` binary packs four contiguous little-endian regions with zero runtime heap allocation:

```mermaid
flowchart LR
    H["Bytes 0..64 (64 B): OTPX v2 Header, kind=mlp12, thresholds"] --> B["Bytes 64..576 (512 B): Bloom Filter (k=4)"]
    B --> W["Bytes 576..33344 (32,768 B): Signed Int8 FNV-1a Hash Table"]
    W --> P["Bytes 33344..36132 (2,788 B): MLP12 Float32 Payload"]
```

Counterfactual twins with the exact same numeric token show how Stage 1 and Stage 2 separate true OTPs from distractors:

| Email Pattern (Same Token `482913`) | Key Stage-1 and Stage-2 Signals | Output |
| --- | --- | --- |
| `<td>482913</td>` after `Your login code is below` | `sole_block = 1`, `local_otp_cue = 1`, `P > 0.99` | `"482913"` |
| Zoom invite with `Meeting ID ... Passcode: 482913` | `doc_has_meeting = 1`, negative `MailIntent`, `P < 0.01` | `nil` |
| Spanish refund with `Reembolso ... Código: 482913` | `doc_has_commerce_dev = 1`, negative local hash context, `P < 0.01` | `nil` |
| Alert `无需输入验证码 ... 482913` | `local_negation = 1`, `P < 0.35` | `nil` |
| Multi-line `<pre>` or fenced JSON dump with `482913` | `FLAG_CODE_DUMP` dropped in Stage 1 (0 candidates) | `nil` |

## Repository layout

The workspace keeps core runtime code, bindings, training tools, open benchmarks, and contract fixtures in separate folders.
No private inbox data enters this repository at any point.
All real email corpora stay in an isolated out-of-repo directory with mode `0700`.

The repository contains these top-level directories:

- `crates/otpx-core`: Zero-dependency `#![no_std]` Rust core, C ABI, and embedded `src/weights.rs`.
- `crates/otpx-wasm`: Zero-dependency `wasm32-unknown-unknown` build target for JavaScript and TypeScript hosts.
- `crates/otpx-cli`: Command-line tool for golden-vector tests, reference dumps, and latency benchmarks.
- `Package.swift` and `swift`: Zero-dependency Swift 6 package (`OTPX`) with cross-language parity and latency tests.
- `ts`: Zero-dependency TypeScript WebAssembly loader and Node.js parity script (`ts/verify_wasm.mjs`).
- `python`: Bloom filter builder, 16-language counterfactual data generator, and leak-free out-of-fold trainer (`python/train.py`).
- `bench`: License-clean 30-language `OTPBench` dataset generator, templates, and evaluation scripts.
- `docs`: Model training playbook (`docs/TRAINING.md`) and feature, FFI, and binary specification (`docs/SPECIFICATION.md`).
- `tests`: Cross-language contract suite (`tests/golden_vectors.json`, 34 cases).
- `contracts`: Generated Rust reference predictions (`contracts/rust_reference.json`).
- `artifacts`: Canonical frozen model binary (`artifacts/otpx.bin`). Local `.summary.json` diagnostics stay ignored in `.gitignore`.

## Real inbox evaluation

We collected 6,356 domain-deduplicated sanitized emails read-only (`EXAMINE` and `BODY.PEEK`) across 1,132 sender domains from an out-of-repo private inbox evaluation corpus.
The collector discovers each account `\\All` mailbox through `LIST "" "*"` and scans headers in batches.
Per-domain caps keep single-domain concentration at 0.43% instead of 53.8%.
An audit of raw IMAP byte windows shows that HTML `<head>` and `<style>` blocks reach 10,176 bytes at `p90` across all mail.
Across OTP mail, those header blocks reach 7,337 bytes at `p90` and 11,346 bytes at maximum.
Raising the raw fetch window from 4 KB to 16 KB lifts HTML-only OTP Oracle recall from 89.8% to 91.5%.
It also lifts combined Subject-plus-Body Oracle recall from 98.8% to 100.0%, so IMAP clients must fetch 16,384 bytes per text part.

| Fetch Window | `Subject` Only | `text/plain` | `text/html` | `Subject + Body` | HTML-Only OTP (`n=59`) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4 KB | 25.1% | 63.2% | 39.2% | 98.8% | 89.8% |
| 16 KB | 25.1% | 63.7% | 41.5% | 100.0% | 91.5% |
| 32 KB / 64 KB | 25.1% | 63.7% | 41.5% | 100.0% | 91.5% |

We ran 5-fold sender-domain grouped out-of-fold cross-validation across all 1,083 labeled real domains alongside 20,000 synthetic emails and 14,400 `OTPBench` training records.
No validation sender domain ever appears in training.
We compared three model families (`mlp12`, `linear`, and `gbdt32`) on shared 5-fold group out-of-fold hash features.
The `mlp12` model won because it reached zero false positives across all 5,755 real negative emails.
It also beat both alternatives on held-out `OTPBench` precision at 2% prior while keeping real recall at 94.71%.
The table reports audited v2 ground-truth labels (`real_v2_verified`, 170 positives across 103 domains and 5,755 negatives across 1,034 domains).
It also reports production out-of-fold calibration (`prod_oof_real_cal`) and raw v1 labels (`real_v1_raw`).

| Dataset and Model | Size | Pos / Neg | TP / FP_wrong / FP_neg / FN | Raw Precision (95% CI) | Recall (95% CI) | FPR | Precision at 2% Prior (95% CI) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `real_v2_verified` (`mlp12`, frozen winner) | 36,132 B | 170 / 5,755 | 161 / 0 / 0 / 9 | 100.00% (97.67% to 100.00%) | 94.71% (90.25% to 97.19%) | 0.0000% | 100.00% (94.28% to 100.00%) |
| `real_v2_verified` (`linear`, with `OTPBench`) | 33,572 B | 170 / 5,755 | 162 / 0 / 1 / 8 | 99.39% (96.61% to 99.89%) | 95.29% (90.99% to 97.60%) | 0.0174% | 99.11% (92.83% to 99.85%) |
| `real_v2_verified` (`gbdt32`, with `OTPBench`) | 35,712 B | 170 / 5,755 | 159 / 0 / 1 / 11 | 99.38% (96.55% to 99.89%) | 93.53% (88.79% to 96.35%) | 0.0174% | 99.10% (92.66% to 99.84%) |
| `real_v2_verified` (`linear`, without `OTPBench`) | 33,572 B | 170 / 5,755 | 162 / 0 / 2 / 8 | 98.78% (95.66% to 99.66%) | 95.29% (90.99% to 97.60%) | 0.0348% | 98.24% (91.54% to 99.52%) |
| `prod_oof_real_cal` (`mlp12`, frozen OOF) | 36,132 B | 170 / 5,755 | 168 / 0 / 0 / 2 | 100.00% (97.77% to 100.00%) | 98.82% (95.81% to 99.68%) | 0.0000% | 100.00% (94.59% to 100.00%) |
| `real_v1_raw` (`mlp12`, with `OTPBench`) | 36,132 B | 171 / 5,768 | 155 / 1 / 2 / 15 | 98.10% (94.57% to 99.35%) | 90.64% (85.34% to 94.16%) | 0.0347% | 97.54% (90.05% to 99.40%) |

## OTPBench open benchmark

The `bench/` directory contains `OTPBench`, a license-clean benchmark and training generator built from 17 permissive open-source repositories across 30 languages.
Git tracks `bench/templates/`, `bench/data/PROVENANCE.json`, `bench/schema/`, `bench/scripts/`, and `bench/reports/`.
Git ignores the generated JSONL splits (`bench/data/train.jsonl`, `bench/data/dev.jsonl`, and `bench/data/test.jsonl`, totaling 194 MB) because you can rebuild them deterministically with seed `2026`.
The 6,000-record `test.jsonl` split (`2,000` positive and `4,000` negative) uses four held-out repositories (`authelia/authelia`, `FusionAuth/fusionauth-localization`, `saleor/saleor`, and `TedGoas/Cerberus`).
Zero projects or HTML templates overlap between `train.jsonl` (`14,400` records) and `test.jsonl`.

We report both strict exact-string matching (`exact_raw_match`) and separator-normalized matching (`normalized_code_match`), where grouped codes such as `123-456` match `123456`.
All 80 exact-match mismatches on `otpx_v2_joint` (`mlp12`) come from grouped codes that match after separator removal (`0` wrong codes under `normalized_code_match`).
Across the six trap categories (`4,000` negatives), `mlp12` produces `0 / 667` false positives on `magic_link_only`, `meeting_passcode`, `dev_ci_diff_log`, and `marketing_promo_newsletter`.
It produces `2 / 667` (`0.30%`) false positives on `commerce_billing_refund` and `5 / 667` (`0.75%`) on `negated_security_alert`.

| System | Match Mode | Precision | Recall | FPR | Wrong Code | Neg FP | Precision at 2% Prior |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `naive_6digit_regex` | Exact / Norm | 30.52% | 69.95% | 73.85% | 231 | 2,954 | 1.89% |
| `keyword_proximity_heuristic` | Exact / Norm | 42.85% | 72.40% | 46.53% | 70 | 1,861 | 3.07% |
| `otpx_v2_joint` (`mlp12`, frozen) | Exact raw | 95.25% | 87.15% | 0.175% | 80 | 7 | 87.39% |
| `otpx_v2_joint` (`mlp12`, frozen) | Normalized | 99.62% | 91.15% | 0.175% | 0 | 7 | 91.40% |

Truncated IMAP fetch ablation on `bench/data/test.jsonl` matches the real-inbox byte-window finding.
Increasing the fetch window from 4,096 bytes to 16,384 bytes raises normalized `OTPBench` recall from 37.65% to 83.50%.
Reading the full body raises normalized recall further to 91.15%.
Read `bench/README.md` and `bench/reports/benchmark_summary.json` for full per-language, per-project, and per-shape breakdowns.

| Fetch Window on `OTPBench test` | Exact Recall | Normalized Recall | FPR | Normalized Precision at 2% Prior |
| --- | ---: | ---: | ---: | ---: |
| 4,096 bytes | 35.70% (714/2,000) | 37.65% (753/2,000) | 0.025% | 96.85% |
| 16,384 bytes | 79.75% (1,595/2,000) | 83.50% (1,670/2,000) | 0.175% | 90.69% |
| Full body | 87.15% (1,743/2,000) | 91.15% (1,823/2,000) | 0.175% | 91.40% |

## Adversarial blind benchmarks

Independent blind LLM evaluation sessions authored unseen multilingual and counterfactual email sets across five suites.
Those five suites total 262 emails (`131` positive and `131` negative), and we evaluated the frozen `mlp12` model (`artifacts/otpx.bin`) unchanged on every suite.
Across all 131 adversarial negative emails, `mlp12` produced zero wrong-code extractions and only two negative false positives.
Both false positives occurred in Suite 5 (`r5x_voucher_fi` Finnish promo voucher and `r5x_passkey_support_thread_pt` European Portuguese passkey negation).

| Benchmark Suite | Cases (Pos / Neg) | TP / FP_wrong / FP_neg / FN | Precision | Recall |
| --- | ---: | ---: | ---: | ---: |
| Suite 1 (`HIST40`) | 40 (20 / 20) | 19 / 0 / 0 / 1 | 100.00% | 95.00% |
| Suite 2 (`HIST_R2_72`) | 72 (36 / 36) | 34 / 0 / 0 / 2 | 100.00% | 94.44% |
| Suite 3 (`HIST_R3_54`) | 54 (27 / 27) | 24 / 0 / 0 / 3 | 100.00% | 88.89% |
| Suite 4 (`HIST_R4_48`) | 48 (24 / 24) | 19 / 0 / 0 / 5 | 100.00% | 79.17% |
| Suite 5 (`BLIND_R5_48`) | 48 (24 / 24) | 22 / 0 / 2 / 2 | 91.67% | 91.67% |
| Total (5 suites combined) | 262 (131 / 131) | 118 / 0 / 2 / 13 | 98.33% | 90.08% |

## Known limitations and failure modes

`otpx` prioritizes near-zero false positives over maximum recall on ambiguous mail.
When an email mixes OTP digits with strong billing, shipping, or multi-number signals, the abstention gate returns `nil`.
Evaluations across private unseen-domain CV and blind suites expose four recurring boundaries:

- Commerce or shipping emails that append a 4-digit or 8-digit PIN below multi-number order details account for most real CV misses (`9 / 170` false negatives).
- Zero-cue singleton sender templates that show a bare token with no OTP cue words in Subject or Body trigger abstention.
- Out-of-distribution promotional voucher or regional negation phrasings absent from the training templates cause the two blind false positives (`2 / 131`).
- Raw IMAP prefixes shorter than 16,384 bytes truncate CSS-heavy HTML mail before the body appears (`<head>` and `<style>` reach 10,176 bytes at `p90`).

## Performance and binary size

All latency measurements ran in release mode on Apple Silicon with the frozen 36,132-byte `mlp12` model.
Both the Rust core and the pure Swift 6 package stay below the 100-microsecond `p99` target.
The raw WebAssembly module is 105,267 bytes because stable Rust keeps panic location strings and bounds checks without `build-std` or `wasm-opt`.
The gzipped WebAssembly size is 55,387 bytes.

| Target | Model Size | Artifact Size | `p50` | `p99` |
| --- | ---: | ---: | ---: | ---: |
| Rust Release (`20,000` iterations) | 36,132 B (35.29 KB) | `otpx-cli` / `libotpx_core` | 22.50 µs | 84.04 µs |
| Pure Swift 6 Release (`Package.swift`) | 36,132 B (35.29 KB) | Zero external dependencies | 56.96 µs | 62.71 µs |
| Rust `wasm32-unknown-unknown` | 36,132 B (35.29 KB) | 105,267 B raw / 55,387 B gzipped | N/A | N/A |

## Build and test commands

Run these commands from the repository root to build all three targets and make sure that cross-language parity holds.
Make sure that Rust (`cargo` with the `wasm32-unknown-unknown` target), Node.js 22.18+, and Xcode Swift 6 are available on your host before you run them.
The Swift test command runs from the root `Package.swift` manifest, and the final command runs the 20,000-iteration Rust latency benchmark.

```bash
cargo check -p otpx-core --no-default-features --release
cargo build --release --workspace
cargo build -p otpx-wasm --target wasm32-unknown-unknown --release
./target/release/otpx-cli check-golden tests/golden_vectors.json
./target/release/otpx-cli dump-golden tests/golden_vectors.json > contracts/rust_reference.json
node ts/verify_wasm.mjs target/wasm32-unknown-unknown/release/otpx_wasm.wasm tests/golden_vectors.json contracts/rust_reference.json
swift test -c release
./target/release/otpx-cli bench 20000
```

Run the offline training pipeline with `uv` after building the release Rust workspace.
`python/train.py` auto-detects `target/release/libotpx_core.dylib` on macOS, `libotpx_core.so` on Linux, and `otpx_core.dll` on Windows.
Pass your out-of-repo sanitized JSONL files to include real inbox samples, or omit `--real-raw` and `--real-verified` to train on synthetic and `OTPBench` data only.
The command writes `artifacts/otpx.bin` (embedded directly by Rust `include_bytes!`) and `swift/Sources/OTPX/OTPXWeights.swift`, plus a gitignored local summary report.
Read `docs/TRAINING.md` for the retraining playbook and `docs/SPECIFICATION.md` for the 56-feature, C FFI, and binary format specification.

```bash
uv run --with numpy --with scipy --with scikit-learn python python/train.py \
  --real-raw /path/to/private_raw.jsonl \
  --real-verified /path/to/private_verified.jsonl \
  --syn-pos 6800 --syn-neg 13200 --buckets 32768
```

Rebuild `OTPBench` locally and run the baseline evaluator from the repository root with `uv --project bench`.
Make sure that the release Rust library and `artifacts/otpx.bin` exist before you run `bench/scripts/eval_baselines.py`.
The command refreshes `bench/reports/benchmark_summary.json`.

```bash
uv run --project bench python bench/scripts/build_dataset.py
uv run --project bench python bench/scripts/eval_baselines.py \
  --test bench/data/test.jsonl \
  --out bench/reports/benchmark_summary.json \
  --otpx-dylib auto \
  --otpx-model artifacts/otpx.bin \
  --otpx-name otpx_v2_joint
```

## Integrating OTPX into Swift apps

Add the repository root (`Package.swift`) as a local SwiftPM dependency, or copy `swift/Sources/OTPX/` directly into the target app.
The Swift package uses `Sendable` types and requires zero external dependencies.
Set the IMAP `BODY.PEEK` fetch limit to 16,384 bytes so HTML emails with large `<head>` style blocks do not drop the verification code.

```swift
import OTPX

let extractor = try OTPXExtractor()
let result = extractor.extract(
    subject: message.subject,
    from: message.from,
    body: rawDecodedPart,
    isHTML: part.subtype == "HTML",
    isComplete: isComplete
)
let code: String? = result.code
```

## License

This repository uses the MIT License.
Read `LICENSE` for the full license terms covering the runtime code, training tools, and frozen weights.
Read `bench/THIRD_PARTY_NOTICES.md` for attribution notices covering harvested upstream `OTPBench` email templates.

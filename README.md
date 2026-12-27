# otpx

`otpx` stands for One-Time Password eXtractor.
It is a zero-dependency embedded selective span ranker for email `Subject`, `From`, and raw MIME text parts (`text/plain` or unstripped `text/html`).
The goal is to return more correct codes without increasing wrong codes or false positives.
The extractor drops incomplete boundary tokens. It returns `nil` when the winner fails the confidence, margin or quantity rules.

| Metric | Result | Scope |
| --- | --- | --- |
| Model binary | 36,132 B (35.29 KB) | Frozen `mlp12` in `artifacts/otpx.bin` |
| Unseen-domain 5-fold CV at `e57af81` | 0 / 5,755 neg FP, 100.00% P@2%, 94.71% Rec | 1,083 labeled sender domains (`real_v2_verified`) |
| `OTPBench` regression set (6,000 messages) | 91.20% recall at 16 KiB, 97.00% on full bodies | Normalized codes across 30 languages, 0 wrong codes and 4 negative false positives at both windows |
| Release benchmarks | 29.67 µs Rust `p99`, 28.54 µs Swift `p99` | Short inputs on Apple Silicon, 75 golden cases for parity |

## Overview

The Rust crate `crates/otpx-core` is the single source of truth for scanning, masking, candidate generation, feature extraction, and scoring.
It builds with `#![no_std]` and zero external dependencies.
It exports a C interface for native clients and Python training.
The Swift 6 package calls the same engine through a bundled static XCFramework for macOS and iOS.
The package preserves the public Swift API. The WebAssembly target and TypeScript loader are no longer available.

The canonical model file is `artifacts/otpx.bin` (36,132 bytes, or 35.29 KB).
Version 2 of the binary format stores a 512-byte Bloom filter and 32,768 `Int8` signed FNV-1a hash weights.
It also stores a 12-unit ReLU multilayer perceptron (`mlp12`) over 56 dense features and three abstention parameters (`null_logit = -1.22227`, `prob_threshold = 0.900`, `margin_threshold = 2.000`).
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
        D --> MLP["12-Unit ReLU MLP + NO_OTP (null_logit=-1.222)"]
        MLP --> G{"Gate: P >= 0.90 and margin >= 2.0"}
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
    Cal -. "artifacts/otpx.bin" .-> MLP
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
- `crates/otpx-cli`: Command-line tool for golden-vector tests, reference dumps, and latency benchmarks.
- `Package.swift` and `swift`: Swift 6 API, C headers, Apple archive, build script, and parity tests.
- `python`: Bloom filter builder, 16-language counterfactual data generator, and leak-free out-of-fold trainer (`python/train.py`).
- `bench`: License-clean 30-language `OTPBench` dataset generator, templates, and evaluation scripts.
- `docs`: Model training playbook (`docs/TRAINING.md`) and feature, FFI, and binary specification (`docs/SPECIFICATION.md`).
- `tests`: Cross-language contract suite (`tests/golden_vectors.json`, 75 cases).
- `contracts`: Generated Rust reference predictions (`contracts/rust_reference.json`).
- `artifacts`: Canonical frozen model binary (`artifacts/otpx.bin`). Local `.summary.json` diagnostics stay ignored in `.gitignore`.

## Real inbox evaluation

We collected 6,356 domain-deduplicated sanitized emails read-only (`EXAMINE` and `BODY.PEEK`) across 1,132 sender domains from an out-of-repo private inbox evaluation corpus.
The collector discovers each account `\\All` mailbox through `LIST "" "*"` and scans headers in batches.
Per-domain caps keep single-domain concentration at 0.43% instead of 53.8%.
An audit of raw IMAP byte windows shows that HTML `<head>` and `<style>` blocks reach 10,176 bytes at `p90` across all mail.
Across OTP mail, those header blocks reach 7,337 bytes at `p90` and 11,346 bytes at maximum.
Raising the raw fetch window from 4 KB to 16 KB lifts HTML-only OTP Oracle recall from 89.8% to 91.5%.
Combined Subject-plus-Body Oracle recall rose from 98.8% to 100.0% on this corpus.
Oracle recall measures whether the input contains the expected code. The extractor can still abstain.

| Fetch Window | `Subject` Only | `text/plain` | `text/html` | `Subject + Body` | HTML-Only OTP (`n=59`) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4 KB | 25.1% | 63.2% | 39.2% | 98.8% | 89.8% |
| 16 KB | 25.1% | 63.7% | 41.5% | 100.0% | 91.5% |
| 32 KB / 64 KB | 25.1% | 63.7% | 41.5% | 100.0% | 91.5% |

These private results describe the training run at `e57af81`. They predate the HTML visibility and sentence changes at `527b34a`.
We ran 5-fold sender-domain grouped out-of-fold cross-validation across all 1,083 labeled real domains alongside 20,000 synthetic emails and 14,400 `OTPBench` training records.
No validation sender domain ever appears in training.
We compared three model families (`mlp12`, `linear`, and `gbdt32`) on shared 5-fold group out-of-fold hash features.
We use `mlp12` for the frozen model. The release also has to pass all 75 extraction cases.
The production calibration row uses out-of-fold hash features. Only the sender-disjoint folds measure performance on unseen domains.
The raw labels are noisy. The strict calibration gate abstains on an entire fold when it cannot find a safe threshold.

| Dataset and Model | Size | Pos / Neg | TP / FP_wrong / FP_neg / FN | Raw Precision (95% CI) | Recall (95% CI) | FPR | Precision at 2% Prior (95% CI) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `real_v2_verified` (`mlp12`, frozen winner) | 36,132 B | 170 / 5,755 | 161 / 0 / 0 / 9 | 100.00% (97.67% to 100.00%) | 94.71% (90.25% to 97.19%) | 0.0000% | 100.00% |
| `real_v2_verified` (`linear`, with `OTPBench`) | 33,572 B | 170 / 5,755 | 149 / 0 / 0 / 21 | 100.00% (97.49% to 100.00%) | 87.65% (81.85% to 91.78%) | 0.0000% | 100.00% |
| `real_v2_verified` (`gbdt32`, with `OTPBench`) | 35,712 B | 170 / 5,755 | 145 / 0 / 1 / 25 | 99.31% (96.22% to 99.88%) | 85.29% (79.19% to 89.84%) | 0.0174% | 99.01% |
| `real_v2_verified` (`linear`, without `OTPBench`) | 33,572 B | 170 / 5,755 | 153 / 0 / 0 / 17 | 100.00% (97.55% to 100.00%) | 90.00% (84.57% to 93.66%) | 0.0000% | 100.00% |
| `prod_oof_real_cal` (`mlp12`, frozen OOF) | 36,132 B | 170 / 5,755 | 165 / 0 / 0 / 5 | 100.00% (97.72% to 100.00%) | 97.06% (93.30% to 98.74%) | 0.0000% | 100.00% |
| `real_v1_raw` (`mlp12`, with `OTPBench`) | 36,132 B | 171 / 5,768 | 18 / 0 / 0 / 153 | 100.00% (82.41% to 100.00%) | 10.53% (6.76% to 16.02%) | 0.0000% | 100.00% |

## OTPBench open benchmark

The `bench/` directory contains `OTPBench`, a license-clean benchmark and training generator built from 17 permissive open-source repositories across 30 languages.
Git tracks `bench/templates/`, `bench/data/PROVENANCE.json`, `bench/schema/`, `bench/scripts/`, and `bench/reports/`.
Git ignores the generated JSONL splits (`bench/data/train.jsonl`, `bench/data/dev.jsonl`, and `bench/data/test.jsonl`, totaling 194 MB) because you can rebuild them deterministically with seed `2026`.
The 6,000-record `test.jsonl` split (`2,000` positive and `4,000` negative) uses four held-out repositories (`authelia/authelia`, `FusionAuth/fusionauth-localization`, `saleor/saleor`, and `TedGoas/Cerberus`).
Zero projects or HTML templates overlap between `train.jsonl` (`14,400` records) and `test.jsonl`.

Rebuild the splits before evaluation. Earlier versions appended a second code to 500 test messages.
We report both strict exact-string matching (`exact_raw_match`) and separator-normalized matching (`normalized_code_match`), where grouped codes such as `123-456` match `123456`.
The model normalizes separators in grouped codes. This accounts for all 85 exact-match errors.
The normalized evaluation counts 0 wrong codes and 4 false positives.
We compared candidate models on this split during development. Treat the results as regression checks.

| System | Match Mode | Precision | Recall | FPR | Wrong Code | Neg FP | Precision at 2% Prior |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `naive_6digit_regex` | Exact / Norm | 27.40% | 69.95% | 85.575% | 284 | 3,423 | 1.64% |
| `keyword_proximity_heuristic` | Exact / Norm | 34.84% | 68.25% | 61.350% | 99 | 2,454 | 2.22% |
| `otpx_v2_joint` (`mlp12`, frozen) | Exact raw | 95.42% | 92.75% | 0.100% | 85 | 4 | 91.02% |
| `otpx_v2_joint` (`mlp12`, frozen) | Normalized | 99.79% | 97.00% | 0.100% | 0 | 4 | 95.19% |

Read `bench/README.md` and `bench/reports/benchmark_summary.json` for full per-language, per-project, and per-shape breakdowns.

| Fetch Window on `OTPBench test` | Exact Recall | Normalized Recall | FPR | Normalized Precision at 2% Prior |
| --- | ---: | ---: | ---: | ---: |
| 4,096 bytes | 42.45% (849/2,000) | 44.85% (897/2,000) | 0.025% | 97.34% |
| 16,384 bytes | 87.15% (1,743/2,000) | 91.20% (1,824/2,000) | 0.100% | 94.90% |
| Full body | 92.75% (1,855/2,000) | 97.00% (1,940/2,000) | 0.100% | 95.19% |

## Adversarial blind benchmarks

For the baseline at `935eaef`, independent blind LLM evaluation sessions authored unseen multilingual and counterfactual email sets across five suites.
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
The following limits include observations from the historical blind suites.

- The five validation folds at `e57af81` missed 9 of 170 positive messages. The extractor can also abstain when a new code follows an expired one.
- Zero-cue singleton sender templates that show a bare token with no OTP cue words in Subject or Body trigger abstention.
- Out-of-distribution promotional voucher or regional negation phrasings absent from the training templates cause the two blind false positives (`2 / 131`).
- Raw IMAP prefixes shorter than 16,384 bytes truncate CSS-heavy HTML mail before the body appears (`<head>` and `<style>` reach 10,176 bytes at `p90`).

## Performance and binary size

The release benchmarks use the 36,132-byte `mlp12` model on Apple Silicon.
Rust uses `opt-level = 3` for both the native library and the Apple archive.

| Short input benchmark | Iterations | `p50` | `p99` |
| --- | ---: | ---: | ---: |
| Rust CLI | 20,000 | 8.42 µs | 29.67 µs |
| Swift 6 | 2,000 | 24.04 µs | 28.54 µs |

Long messages can exceed the 100 µs target.
At `6134f40`, Swift processed 6,000 OTPBench messages. Its `p99` was 193 µs at 16 KiB and 251 µs for full bodies.
These figures use the median of three runs and exclude file reads and JSON decoding.

## Build and test commands

Run the commands below from the repository root with Rust and Xcode Swift 6.
For changes to the core or weights, [rebuild the Apple archive](docs/TRAINING.md#retraining-and-cross-language-release-workflow) before testing Swift.

```bash
cargo check -p otpx-core --no-default-features --release
cargo build --release --workspace
./target/release/otpx-cli check-golden tests/golden_vectors.json
swift test -c release
./target/release/otpx-cli bench 20000
```

Build and validate the OTPBench splits before training. If `train.jsonl` is missing, the trainer skips OTPBench.
`python/train.py` auto-detects `target/release/libotpx_core.dylib` on macOS, `libotpx_core.so` on Linux, and `otpx_core.dll` on Windows.
Pass your out-of-repo sanitized JSONL files to include real inbox samples, or omit `--real-raw` and `--real-verified` to train on synthetic and `OTPBench` data only.
The command writes `artifacts/otpx.bin` and a local summary. Rebuild the native library and Apple archive to embed the new weights.
Read `docs/TRAINING.md` for the retraining playbook and `docs/SPECIFICATION.md` for the 56-feature, C FFI, and binary format specification.

```bash
uv run --project bench python bench/scripts/build_dataset.py
uv run --project bench python bench/scripts/validate_dataset.py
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
uv run --project bench python bench/scripts/validate_dataset.py
uv run --project bench python bench/scripts/eval_baselines.py \
  --test bench/data/test.jsonl \
  --out bench/reports/benchmark_summary.json \
  --otpx-dylib auto \
  --otpx-model artifacts/otpx.bin \
  --otpx-name otpx_v2_joint
```

## Integrating OTPX into Swift apps

Add the repository root as a SwiftPM dependency and link the `OTPX` product.
The package includes the Rust core and model. App developers do not need Rust.
If you copied Swift sources into your app, remove those files and use the package instead.
The package supports macOS 13 and iOS 16 or later.
Start with 16 KiB per text part. Pass `isComplete: false` for a partial body.
On OTPBench, 116 of 2,000 positive messages still lacked a visible code at 16 KiB.
If a partial input returns `nil`, the client can fetch more and retry with the combined, decoded prefix.
The package does not fetch mail. OTPBench measures UTF-8 body bytes, which can differ from IMAP transfer bytes.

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

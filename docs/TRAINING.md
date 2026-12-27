# Model Training and Maintenance Guide

This guide explains how to retrain, evaluate, extend, and release models for `otpx`.
It targets machine learning engineers who inherit this repository without prior project context or private inbox access.
Read `docs/SPECIFICATION.md` alongside this guide for exact C FFI signatures, hash channel rules, the 56-feature table, and the `OTPX` Version 2 binary layout.

## System contracts and budgets

`otpx` is a selective one-time password (OTP) span ranker embedded across Rust, Swift 6, and WebAssembly.
Three hard production budgets constrain every model architecture and feature change.
Any candidate model that breaks one of these budgets is ineligible for release:

- Binary model size: `artifacts/otpx.bin` must stay under 50 KB (the frozen `mlp12` model is 36,132 bytes, or 35.29 KB).
- Release latency: both Rust (`otpx-cli bench 20000`) and pure Swift 6 (`swift test -c release`) must keep `p99` below 100 microseconds.
- Zero runtime dependencies: `crates/otpx-core` builds with `#![no_std]`, and `swift/Sources/OTPX` uses only the Swift standard library and `Foundation`.
- Bit-exact cross-language parity: Rust, Swift 6, and WebAssembly must return identical predictions and scores across all 68 cases in `tests/golden_vectors.json`.

Training enforces zero train-serve skew by design.
Python never re-implements HTML cleaning, text masking, candidate generation, or FNV-1a feature hashing.
Instead, `python/train_ffi.py` loads the compiled Rust shared library (`libotpx_core.dylib` on macOS or `libotpx_core.so` on Linux) through `ctypes` and reads exact serving features.

Real inbox data stays outside this repository at all times.
Keep private email corpora in a local folder with mode `0700`, outside the Git worktree.
Never copy raw email text, sender domains, personal addresses, or real verification codes into Git, fixtures, or summary JSON files.

## Training data sources and JSONL schemas

The training pipeline combines three isolated document sources so models generalize across unseen senders, templates, and languages.
Each source carries a `group` identifier that controls strict group-disjoint splits during cross-validation and out-of-fold stacking.
You can train an open-data-only model from the first two sources without private mail.

### Synthetic counterfactual generator

The modules `python/generate_synthetic.py`, `python/syn_helpers.py`, `python/syn_templates.py`, `python/syn_positive.py`, `python/syn_negative_a.py`, and `python/syn_negative_b.py` build deterministic multilingual emails using seed `2026`.
The default command generates 6,800 positive and 13,200 negative counterfactual examples across 16 languages.
Two family sets (`HOLDOUT_POS_FAMILIES` and `HOLDOUT_NEG_FAMILIES`) stay excluded from training and feed the `unseen_fam` generalization split.

At the release counts, `syn_counterfactual.py` contributes 425 matched pairs across all 16 synthetic languages.
Each pair keeps the sender and subject fixed and varies whether the body contains a usable code.
The distractors include card suffixes, request IDs in both table layouts, timers, expired codes and quoted replies.
Grouped digits remain positive examples when the message presents them as a code.

### OTPBench open-source training split

The `bench/` directory generates `OTPBench`, a 24,000-record corpus across 30 languages and 17 permissive repositories.
Git tracks the generator scripts and templates in `bench/`, and Git ignores the generated JSONL files (`bench/data/*.jsonl`).
Run `uv run --project bench python bench/scripts/build_dataset.py` from the repository root to rebuild `train.jsonl` (14,400 rows), `dev.jsonl` (3,600 rows), and `test.jsonl` (6,000 rows).

The loader `load_otpbench_train` in `python/train_ffi.py` accepts only a file named `train.jsonl`.
If you pass `dev.jsonl` or `test.jsonl` to `--otpbench-train`, the script raises `ValueError` to prevent benchmark leakage.
The loader strips hyphens and spaces from grouped `gold_code` strings, prefixes groups with `otpbench_<source_project>`, and applies a `0.25` sample weight during training.

### Optional private inbox JSONL schema

Pass sanitized private inbox files through `--real-verified` (audited ground truth) and optionally `--real-raw` (heuristic labels for comparison CV).
Use `python/corpus_collect.py` to collect a sanitized private dump through read-only IMAP `EXAMINE` and `BODY.PEEK`.
Use `python/corpus_label.py label` to build verified labels, and run `python/corpus_label.py eval` for read-only local evaluation.
Deduplicate private inbox dumps by sender domain before training, capping each sender domain to at most 10 positive and 15 negative emails across distinct subjects.
Without per-domain caps, high-volume senders distort both hash weights and prior-calibrated abstention thresholds.

| Field | Type | Description |
| --- | --- | --- |
| `id` | `string` | Anonymized unique document identifier |
| `group` | `string` | Hashed sender domain used for domain-disjoint `GroupKFold` |
| `family` | `string` | Template or collector bucket label |
| `split_label` | `string` | Either `"pos"` or `"neg"` (other values are skipped) |
| `subject` | `string` | Sanitized email subject line |
| `from` | `string` | Sanitized sender header keeping role tokens such as `noreply` or `billing` |
| `body` | `string` | Sanitized `text/plain` or raw unstripped `text/html` MIME part |
| `is_html` | `boolean` | True when `body` is HTML, false for plain text |
| `is_complete` | `boolean` | True when the full MIME part is present, false when truncated |
| `gold_code` | `string \| null` | Canonical ungrouped OTP string for `"pos"`, or `null` for `"neg"` |

### Real-inbox amplification and adaptive sample weighting

The trainer amplifies real-inbox signals through two automated mechanisms instead of duplicating private email rows.
You do not need to tune manual oversampling multipliers when you retrain the model.
Both mechanisms run automatically inside `python/generate_synthetic.py`, `python/train_hash.py`, and `python/train_models.py`:

- Structural counterfactual expansion: real-mail layouts and wire traps become parameterized generators across `20,000` synthetic and `24,000` `OTPBench` records (~250x versus `170` real positives).
- Adaptive sample weights: `adaptive_real_weights` scales real positives to `[2.0, 16.0]` (`16.0` at `170` positives, with `OTPBench` weighted `0.25`) and real negatives to `[1.5, 3.5]`.
- Small-sample guard: do not pass tiny private files to `--real-verified` because small counts saturate weights and distort calibration.

## Two-stage leak-free training and quantization

The trainer (`python/train.py`, `python/train_hash.py`, `python/train_models.py`, `python/train_eval.py`, and `python/train_cv.py`) separates sparse hash learning (Stage 2A) from dense listwise combination (Stage 2B).
Training Stage 2B on in-sample hash predictions leaks label signal and drops recall on unseen sender domains.
To prevent leakage, `build_oof_features` runs 5-fold `GroupKFold` grouped by `group_ids` and fills slots `0..10` using out-of-fold quantized hash tables.

### Stage 2A hash table training and Int8 quantization

`train_hash_table_int8` in `python/train_hash.py` fits two L2-regularized `LogisticRegression` models with `solver="lbfgs"` and `class_weight="balanced"`.
Before fitting, `eligible_buckets_min_groups` zeroes any hash bucket that appears in fewer than `min_doc_groups` distinct sender groups.
Intent training and joint `OTPBench` local training require at least 4 distinct sender groups per bucket so brand names stay out of the hash table.

1. Document-level intent model (`C = 0.5`): fits `X_intent` against `is_pos_doc` over documents that have at least one candidate.
2. Candidate-level local model (`C = 0.6`): fits `X_local = X_ch[0] + X_ch[2] + X_ch[3] + X_ch[4] + X_ch[5]` against `cand_y`.

`adaptive_real_weights` balances real positive and real negative weights against the synthetic and `OTPBench` pool.
After fitting, `w_int` scales to match `max(|w_loc|)` and adds into `w = w_loc + w_int`.
Symmetric quantization computes `hash_scale = max(|w|) / 127.0`, clips `round(w / hash_scale)` to `[-127, 127]` as `Int8`, and zeroes buckets with `|q| <= 1`.

### Stage 2B listwise softmax combiners

All three dense model families in `python/train_models.py` optimize the same document-level listwise cross-entropy loss (`_listwise_loss_grad_logits`) with a learnable abstention logit `null_logit`.
For a document with candidates `1..k` and logits `s_1..s_k`, the training partition function is `Z = exp(null_logit) + sum_j cost_j * exp(s_j)`.
On positive documents each competing wrong code carries a cost of four. All other costs are one.
Inference uses the original logits.
Positive documents minimize `-log(exp(s_gold) / Z)` and negative documents minimize `-log(exp(null_logit) / Z)`.

| Model Family | Kind ID | Parameters | Optimizer and Regularization | Frozen `.bin` Size |
| --- | ---: | --- | --- | ---: |
| `linear` | `0` | 56 weights, 1 bias, `null_logit` | L-BFGS-B (`l2 = 2.0`) with monotonicity sign bounds and `w[54] = 0` | 33,572 B (32.79 KB) |
| `mlp12` (production winner) | `1` | `W1[12 x 56]`, `b1[12]`, `W2[12]`, `b2`, `null_logit` | ReLU hidden layer, L-BFGS-B (`l2 = 10.0`, 250 max iters) | 36,132 B (35.29 KB) |
| `gbdt32` | `2` | 32 depth-3 trees (`7` nodes, `8` leaves each), `null_logit` | Newton listwise boosting (`lr = 0.20`, `l2 = 4.0`, `float32`-exact 20-quantile bins) | 35,712 B (34.88 KB) |

For the MLP, the sign of each hidden unit's output weight fixes the allowed signs on its input weights.
The resulting score respects the linear model's increasing and decreasing feature sets. Both models ignore the HTML flag.
For the dense MLP fit, real positive and negative examples receive 16 and 6 times their adaptive weights respectively.
The hash fits keep the original sampling weights.

When `--real-verified` is supplied, `train.py` runs 5-fold sender-domain-disjoint cross-validation on all three model families using shared OOF folds (`precompute_real_cv_folds`).
The automatic selector ranks families by fewest real errors (`fp_neg + fp_wrong`), fewest wrong codes, highest real precision at 2% prior, `unseen_fam` recall, real recall, and calibration recall.
Use `--force-winner <linear|mlp12|gbdt32>` to override automatic selection and `--candidates-dir <dir>` to export eligible production `.bin` binaries for head-to-head benchmarking.

## Abstention gate

At inference time, `Workspace::extract` picks the highest-scoring candidate `c1` with score `s1` and runner-up score `s2` (`-inf` when `k == 1`).
It computes `m = max(null_logit, s1)`, `prob = exp(s1 - m) / (exp(null_logit - m) + sum_j exp(s_j - m))`, and `margin = +inf` if `k == 1` else `s1 - s2`.
The extractor requires `prob >= prob_threshold` and `margin >= margin_threshold`.
An inline numeric quantity (features 13 and 49 set, 27 clear) causes abstention.
Calibration applies the same check to the winner. A rejected winner never promotes the runner-up.

Offline calibration searches probability thresholds from 0.90 to 0.94 in steps of 0.005, plus 0.95, 0.98, 0.99, 0.995, 0.999 and 0.9999.
The candidate margin thresholds are 0.5, 1, 1.5 and 2.
A feasible point must return at least one correct code with zero wrong codes and zero false positives on the real calibration set.
The false positive rate on background negatives must stay at or below 0.25%.
Without both real classes, the zero-error rule applies to the entire calibration set.
Calibration maximizes correct extractions, then favors a wider probability buffer and margin.
If no threshold qualifies, the fold abstains on every message and production export skips that model.
The 2% prior remains a reporting metric.

## Retraining and cross-language release workflow

Run every command below from the repository root.
Make sure that Rust (`cargo` with target `wasm32-unknown-unknown`), `uv`, Node.js 22.18+, and Xcode Swift 6 are installed on your host before you start.
Each training run writes two tracked outputs (`artifacts/otpx.bin` and `swift/Sources/OTPX/OTPXWeights.swift`) plus a gitignored local diagnostic summary (`artifacts/otpx.bin.summary.json`).
Rust embeds `artifacts/otpx.bin` directly at compile time through `include_bytes!` in `crates/otpx-core/src/weights.rs`.

1. Build the release Rust library that Python loads through C FFI:

```bash
cargo build --release --workspace
```

2. Build the deterministic `OTPBench` JSONL splits if `bench/data/train.jsonl` and `bench/data/test.jsonl` are not present:

```bash
uv run --project bench python bench/scripts/build_dataset.py
```

3. Train and export models using open data only, or add `--real-verified` and `--real-raw` to include private out-of-repo inbox data. The release command selects the MLP to match the binary embedded in all three runtimes.

```bash
uv run --with numpy --with scipy --with scikit-learn python python/train.py \
  --otpbench-train bench/data/train.jsonl \
  --syn-pos 6800 --syn-neg 13200 --buckets 32768
```

```bash
uv run --with numpy --with scipy --with scikit-learn python python/train.py \
  --real-raw /path/to/private_raw.jsonl \
  --real-verified /path/to/private_verified.jsonl --force-winner mlp12 \
  --otpbench-train bench/data/train.jsonl \
  --syn-pos 6800 --syn-neg 13200 --buckets 32768
```

4. Rebuild Rust and WebAssembly so the updated `artifacts/otpx.bin` compiles into every binary:

```bash
cargo check -p otpx-core --no-default-features --release
cargo build --release --workspace
cargo build -p otpx-wasm --target wasm32-unknown-unknown --release
```

5. Run golden-vector tests, refresh `contracts/rust_reference.json`, and run WebAssembly, Swift 6, latency, and `OTPBench` gates:

```bash
./target/release/otpx-cli check-golden tests/golden_vectors.json
./target/release/otpx-cli dump-golden tests/golden_vectors.json > contracts/rust_reference.json
node ts/verify_wasm.mjs target/wasm32-unknown-unknown/release/otpx_wasm.wasm tests/golden_vectors.json contracts/rust_reference.json
swift test -c release
./target/release/otpx-cli bench 20000
uv run --project bench python bench/scripts/eval_baselines.py \
  --test bench/data/test.jsonl \
  --out bench/reports/benchmark_summary.json \
  --otpx-dylib auto \
  --otpx-model artifacts/otpx.bin \
  --otpx-name otpx_v2_joint
```

If `otpx-cli check-golden`, `verify_wasm.mjs`, or `swift test -c release` fails, do not ship the model.
Inspect the score delta in `contracts/rust_reference.json` first to separate weight drift from Rust-Swift parity drift.

## Safe modification checklist and pitfalls

Changes to Stage-1 parsing, candidate generation, dense features, or model scoring require lockstep updates across Rust and Swift.
If you touch only Rust, `swift test -c release` will fail on `testCrossLanguageParityWithRust`.
Follow this ownership map whenever you extend the engine:

- HTML and plain-text scanning: update `crates/otpx-core/src/{scanner,scanner_css,scanner_plain}.rs` and `swift/Sources/OTPX/{OTPXScanner,OTPXScannerCSS,OTPXScannerPlain}.swift` together.
- Noise masking and candidate generation: update `crates/otpx-core/src/{mask,mask_patterns,candidates}.rs` and `swift/Sources/OTPX/{OTPXMask,OTPXCandidates}.swift` together.
- Dense features and scoring: update `crates/otpx-core/src/{features,features_struct,model}.rs` and `swift/Sources/OTPX/{OTPXHashFeatures,OTPXStructFeatures,OTPXModel,OTPXExtractor}.swift` together.
- Feature vector length (`NUM_DENSE`): update `NUM_DENSE` in `features.rs`, `OTPXCore.swift`, and `train_ffi.py`, and bump `MODEL_VERSION` if old binaries must be rejected.
- Bloom filter word list: edit `python/bloom_words.py` and retrain so the updated 512-byte bitset is written into `artifacts/otpx.bin` and `OTPXWeights.swift`.
- Golden contract vectors: edit `tests/golden_vectors.json`, then regenerate `contracts/rust_reference.json`.
- Hard negative traps or new languages: add paired counterfactual templates to `python/syn_positive.py`, `python/syn_negative_a.py`, or `python/syn_negative_b.py`.

Avoid four common training pitfalls:

- Never train Stage-2 combiners on in-sample hash scores. Always use group-disjoint out-of-fold features from `build_oof_features`.
- Never use `float64` split thresholds in `gbdt32` scoring without casting to `float32`, because runtime deserialization reads IEEE-754 `f32`.
- Never add standard-library allocations or external crates to `crates/otpx-core`. Always run `cargo check -p otpx-core --no-default-features --release`.
- Never commit `bench/data/*.jsonl` or private real email corpora into Git. Keep `bench/data/*.jsonl` ignored in `.gitignore` and keep real mail outside the repository.

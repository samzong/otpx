# OTPX Agent and Maintainer Guide

`otpx` is an embedded one-time password span ranker for email `Subject`, `From`, and raw MIME text parts.
The Swift 6 package calls the same `#![no_std]` Rust core as the native library.
When candidate evidence is weak, ambiguous, or truncated at a fetch boundary, `otpx` abstains and returns `nil`.

Read `docs/SPECIFICATION.md` for the 56-feature layout, C FFI contract, and Version 2 binary format.
Read `docs/TRAINING.md` for the two-stage out-of-fold trainer and calibration rules.
Read `bench/README.md` for the `OTPBench` 30-language corpus and upstream license rules.

Optimize correct-code recall at the fetch window the client uses.
Keep wrong codes on positive mail (`fp_wrong`) and false positives on negative mail (`fp_neg`) separate.
A wrong code costs more than an abstention. Protect both error counts when comparing recall.

## Production budgets and runtime parity

Every code, feature, or model change must keep four hard production budgets.
If a change breaks any budget below, do not merge or release it.
Rebuild the Apple package whenever runtime logic, the C interface, or the model changes.

- Keep `artifacts/otpx.bin` under 50 KB (`36,132` bytes in the current `mlp12` release).
- Keep release `p99` below 100 microseconds on the short Rust and Swift benchmarks. Read the Rust CLI result even when it exits successfully.
  Report long-message latency separately. Once the short benchmarks pass, prioritize correct-code recall.
- Keep zero external runtime dependencies. Swift links the bundled Rust static library and uses Foundation.
- Keep bit-exact output and score parity between Rust and Swift on `tests/golden_vectors.json`.
  The Swift tests allow a numeric tolerance of `1e-4`. Compare float bit patterns before claiming bit-exact scores.

Keep scanning, masking, candidate generation, features, and scoring in `crates/otpx-core/src/`.
Keep `swift/include/COTPX.h` in sync with the Swift entry points in `ffi.rs`.
Commit the rebuilt `swift/COTPX.xcframework.zip` with the source changes.
If you change `NUM_DENSE`, update `features.rs`, `OTPXCore.swift`, and `python/train_ffi.py` in the same commit.

## Architecture boundary against bad-case patching

Do not fix individual bad cases by adding single-language phrases to hardcoded word lists in `features_struct.rs`.
Point patches overfit one English phrasing, miss 29 other languages, and turn the ranker into brittle regex rules.
Freeze reported bad cases as read-only evaluation probes first, and diagnose the underlying structural or training gap:

- Put language-agnostic structure in Stage 1: DOM and table column topology, MIME reply quotes, and token span boundaries.
- Put lexical and contextual disambiguation in Stage 2: hash context windows, smooth competition features, and cost-sensitive listwise training.
- Teach new disambiguation patterns through multilingual counterfactual template families in `python/syn_*.py` or `bench/scripts/`.
- Trace misses from fetch coverage through visible text, candidate generation and the decision gate before changing weights or thresholds.

## Data privacy, licenses, and model weights

Private inbox corpora never enter this repository, tests, fixtures, pull requests, or commit messages.
Do not commit sanitized or scrubbed real emails either.
Commercial HTML emails carry third-party copyright and hidden personal identifiers that break MIT license hygiene:

- Rewrite misses from real mail as cleanroom templates with synthetic brands, `*.example` domains, and random digits.
- Keep `bench/` strictly on the permissive license allowlist (`MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `CC0-1.0`).
- Keep `bench/data/*.jsonl` out of Git because `bench/scripts/build_dataset.py` rebuilds them deterministically from seed `2026`.

External pull requests test parser, feature, and template changes on open data only (`python/generate_synthetic.py` plus `OTPBench`).
Do not commit a model or Apple archive trained on small or unshared private JSONL files.
Small private sets distort adaptive sample weights in `python/train_hash.py` and threshold calibration in `python/train_eval.py`.
The maintainer builds the release model and Apple archive after unseen-domain cross-validation on the holdout vault.

## Maintainer cold-start runbook

This section records the local private-corpus layout so the maintainer can resume work after months away.
The private holdout vault lives outside this repository at `~/.local/share/otpx-corpus/` (mode `0700`) and syncs with the private `samzong/otpx-corpus` repository.
Three scripts and snapshot artifacts produce the audited real-inbox benchmark:

- `python/corpus_collect.py` reads Mailbell Gmail OAuth tokens from macOS Keychain or standard IMAP environment variables through read-only `EXAMINE` and `BODY.PEEK`.
- `python/corpus_label.py label` filters ambiguous mail from `sanitized_corpus.jsonl` and writes `real_labeled_v2_verified.jsonl` (`170` positives and `5,755` negatives across `1,083` domains).
- `python/corpus_label.py eval` evaluates `artifacts/otpx.bin` against a labeled JSONL file without printing email text.

Both `corpus_collect.py` and `corpus_label.py label` refuse to overwrite an existing output file unless you pass `--overwrite`.
To restore the vault on a new machine, clone `samzong/otpx-corpus` to `~/.local/share/otpx-corpus` and run `make unpack`.
Before you refresh the corpus, run `make pack SNAPSHOT=vN` to save a new `zstd` snapshot and SHA-256 manifest.
If the private vault is unavailable, `python/train.py` still trains a working open-data model from synthetic and `OTPBench` data.

To expand `OTPBench`, register permissive upstream repositories in `bench/scripts/harvest_upstream.py`, `bench/scripts/upstream_shells.py`, and `bench/scripts/build_dataset.py`.
Add multilingual phrases or wire-level traps in `bench/scripts/locales_*.py` and `bench/scripts/wire_realism.py`.
Rebuild `bench/data/*.jsonl` and run `bench/scripts/validate_dataset.py` to make sure that zero split leakage or license errors exist.

## Verification gate

Run these commands from the repository root with Rust, Xcode Swift 6, and `uv`.
Install the Apple targets listed in `docs/TRAINING.md` first.
If `xcode-select` points to CommandLineTools, run `export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer`.
Every runtime change must pass all commands below with exit code `0`.
If you retrain weights, regenerate `contracts/rust_reference.json` with `dump-golden` before the Swift tests.

```bash
cargo check -p otpx-core --no-default-features --release
cargo build --release --workspace
bash swift/build-xcframework.sh
./target/release/otpx-cli check-golden tests/golden_vectors.json
git diff --exit-code -- swift/COTPX.xcframework.zip
swift test -c release
./target/release/otpx-cli bench 20000
```

When a change touches candidate generation, features, synthetic templates, `OTPBench`, or model weights, also run the benchmark gate.
Rebuild the splits before evaluation. Ignored JSONL files can survive a generator change.
Compare the baseline and candidate on the same 6,000 test records at 4 KiB, 16 KiB and full body.
Keep `fp_wrong` and `fp_neg` from increasing. Report exact and normalized results separately.
If the dataset changes, rerun the baseline on the corrected split before attributing gains to the runtime.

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

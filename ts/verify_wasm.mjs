import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { loadOtpx } from "./otpx.ts";

const wasmPath = process.argv[2] ?? "target/wasm32-unknown-unknown/release/otpx_wasm.wasm";
const goldenPath = process.argv[3] ?? "tests/golden_vectors.json";
const refPath = process.argv[4] ?? "contracts/rust_reference.json";

const wasmAbs = resolve(wasmPath);
const wasmBytes = (await readFile(wasmAbs)).length;
const otpx = await loadOtpx(wasmAbs);

const golden = JSON.parse(await readFile(resolve(goldenPath), "utf8"));
const ref = JSON.parse(await readFile(resolve(refPath), "utf8"));
if (!Array.isArray(golden.cases) || golden.cases.length === 0) {
  console.error("WASM_FAIL: empty golden cases");
  process.exit(1);
}
if (!Array.isArray(ref.cases) || ref.cases.length !== golden.cases.length) {
  console.error(`WASM_FAIL: reference case count mismatch (${ref.cases?.length} vs ${golden.cases.length})`);
  process.exit(1);
}
const refById = new Map(ref.cases.map((c) => [c.id, c]));

let failures = 0;
for (const c of golden.cases) {
  const r = refById.get(c.id);
  if (!r || typeof r.abstained !== "boolean" || typeof r.k !== "number") {
    console.error(`[FAIL] ${c.id}: missing or malformed rust reference entry`);
    failures++;
    continue;
  }
  const res = otpx.extract(
    c.subject ?? "",
    c.body ?? "",
    Boolean(c.is_html),
    Boolean(c.is_complete),
    c.from ?? "",
  );
  const s1Ok = r.s1 === null ? !Number.isFinite(res.s1) : Math.abs(res.s1 - r.s1) < 1e-4;
  const s2Ok = r.s2 === null ? !Number.isFinite(res.s2) : Math.abs(res.s2 - r.s2) < 1e-4;
  const mOk = r.margin === null ? !Number.isFinite(res.margin) : Math.abs(res.margin - r.margin) < 1e-4;
  const pOk = Math.abs(res.prob - (r.prob ?? 0)) < 1e-4;
  if (
    res.code !== r.code ||
    res.abstained !== r.abstained ||
    res.candidateCount !== r.k ||
    !s1Ok ||
    !s2Ok ||
    !mOk ||
    !pOk
  ) {
    console.error(`[FAIL] ${c.id}: wasm=${JSON.stringify(res)} rust=${JSON.stringify(r)}`);
    failures++;
  }
}

if (failures > 0) {
  console.error(`WASM_FAIL: ${failures}`);
  process.exit(1);
}
console.log(`WASM_PASS: ${golden.cases.length} cases, wasm_bytes=${wasmBytes}, model_bytes=${otpx.modelBytes}`);

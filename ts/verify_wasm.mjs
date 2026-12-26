import { readFile } from "node:fs/promises";
import { resolve } from "node:path";

const wasmPath = process.argv[2] ?? "target/wasm32-unknown-unknown/release/otpx_wasm.wasm";
const goldenPath = process.argv[3] ?? "tests/golden_vectors.json";
const refPath = process.argv[4] ?? "contracts/rust_reference.json";

const bytes = await readFile(resolve(wasmPath));
const { instance } = await WebAssembly.instantiate(bytes, {});
const ex = instance.exports;
const enc = new TextEncoder();
const dec = new TextDecoder();

const subjPtr = ex.otpx_wasm_subj_ptr();
const fromPtr = ex.otpx_wasm_from_ptr();
const bodyPtr = ex.otpx_wasm_body_ptr();
const outPtr = ex.otpx_wasm_out_ptr();
const modelBytes = ex.otpx_wasm_model_size();

const golden = JSON.parse(await readFile(resolve(goldenPath), "utf8"));
const ref = JSON.parse(await readFile(resolve(refPath), "utf8"));
const refById = new Map(ref.cases.map((c) => [c.id, c]));

let failures = 0;
for (const c of golden.cases) {
  const sb = enc.encode(c.subject ?? "").subarray(0, 1024);
  const fb = enc.encode(c.from ?? "").subarray(0, 256);
  const bb = enc.encode(c.body ?? "").subarray(0, 65536);
  const mem = new Uint8Array(ex.memory.buffer);
  mem.set(sb, subjPtr);
  mem.set(fb, fromPtr);
  mem.set(bb, bodyPtr);
  ex.otpx_wasm_extract(sb.length, fb.length, bb.length, c.is_html ? 1 : 0, c.is_complete ? 1 : 0);
  const out = new DataView(ex.memory.buffer, outPtr, 32);
  const abstained = out.getUint8(0) !== 0;
  const k = out.getUint8(1);
  const codeLen = out.getUint8(2);
  const s1 = out.getFloat32(4, true);
  const s2 = out.getFloat32(8, true);
  const margin = out.getFloat32(12, true);
  const prob = out.getFloat32(16, true);
  const code = !abstained && codeLen > 0
    ? dec.decode(new Uint8Array(ex.memory.buffer, outPtr + 20, codeLen))
    : null;
  const r = refById.get(c.id);
  if (!r) continue;
  const s1Ok = r.s1 === null ? !Number.isFinite(s1) : Math.abs(s1 - r.s1) < 1e-4;
  const s2Ok = r.s2 === null ? !Number.isFinite(s2) : Math.abs(s2 - r.s2) < 1e-4;
  const mOk = r.margin === null ? !Number.isFinite(margin) : Math.abs(margin - r.margin) < 1e-4;
  const pOk = Math.abs(prob - (r.prob ?? 0)) < 1e-4;
  if (code !== r.code || abstained !== r.abstained || k !== r.k || !s1Ok || !s2Ok || !mOk || !pOk) {
    console.error(`[FAIL] ${c.id}: wasm=${JSON.stringify({ code, abstained, k, s1, s2, margin, prob })} rust=${JSON.stringify(r)}`);
    failures++;
  }
}

if (failures > 0) {
  console.error(`WASM_FAIL: ${failures}`);
  process.exit(1);
}
console.log(`WASM_PASS: ${golden.cases.length} cases, wasm_bytes=${bytes.length}, model_bytes=${modelBytes}`);

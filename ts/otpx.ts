import { readFile } from "node:fs/promises";

export interface OtpxResult {
  code: string | null;
  abstained: boolean;
  candidateCount: number;
  s1: number;
  s2: number;
  margin: number;
  prob: number;
}

export interface OtpxWasmExports {
  memory: WebAssembly.Memory;
  otpx_wasm_subj_ptr(): number;
  otpx_wasm_from_ptr(): number;
  otpx_wasm_body_ptr(): number;
  otpx_wasm_out_ptr(): number;
  otpx_wasm_model_size(): number;
  otpx_wasm_extract(
    subjLen: number,
    fromLen: number,
    bodyLen: number,
    isHtml: number,
    isComplete: number,
  ): number;
}

const enc = new TextEncoder();
const dec = new TextDecoder();

export async function loadOtpx(wasmPath: string | URL): Promise<{
  modelBytes: number;
  extract(
    subject: string,
    body: string,
    isHtml: boolean,
    isComplete: boolean,
    from?: string,
  ): OtpxResult;
}> {
  const bytes = await readFile(wasmPath);
  const { instance } = await WebAssembly.instantiate(bytes, {});
  const ex = instance.exports as unknown as OtpxWasmExports;
  const subjPtr = ex.otpx_wasm_subj_ptr();
  const fromPtr = ex.otpx_wasm_from_ptr();
  const bodyPtr = ex.otpx_wasm_body_ptr();
  const outPtr = ex.otpx_wasm_out_ptr();
  const modelBytes = ex.otpx_wasm_model_size();

  return {
    modelBytes,
    extract(
      subject: string,
      body: string,
      isHtml: boolean,
      isComplete: boolean,
      from = "",
    ): OtpxResult {
      const mem = new Uint8Array(ex.memory.buffer);
      const sb = enc.encode(subject).subarray(0, 1024);
      const fb = enc.encode(from).subarray(0, 256);
      const bodyRaw = enc.encode(body);
      const bodyTruncated = bodyRaw.length > 65536;
      const bb = bodyRaw.subarray(0, 65536);
      mem.set(sb, subjPtr);
      mem.set(fb, fromPtr);
      mem.set(bb, bodyPtr);
      ex.otpx_wasm_extract(sb.length, fb.length, bb.length, isHtml ? 1 : 0, isComplete && !bodyTruncated ? 1 : 0);
      const out = new DataView(ex.memory.buffer, outPtr, 32);
      const abstained = out.getUint8(0) !== 0;
      const candidateCount = out.getUint8(1);
      const codeLen = out.getUint8(2);
      const s1 = out.getFloat32(4, true);
      const s2 = out.getFloat32(8, true);
      const margin = out.getFloat32(12, true);
      const prob = out.getFloat32(16, true);
      const code = !abstained && codeLen > 0
        ? dec.decode(new Uint8Array(ex.memory.buffer, outPtr + 20, codeLen))
        : null;
      return { code, abstained, candidateCount, s1, s2, margin, prob };
    },
  };
}

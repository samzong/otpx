#![no_std]

use otpx_core::candidates::MAX_CODE_LEN;
use otpx_core::model::ModelView;
use otpx_core::weights::DEFAULT_MODEL_BYTES;
use otpx_core::Workspace;

const SUBJ_CAP: usize = 1024;
const FROM_CAP: usize = 256;
const BODY_CAP: usize = 65536;
const OUT_CAP: usize = 20 + MAX_CODE_LEN;

static mut WASM_WS: Workspace = Workspace::new();
static mut WASM_SUBJ: [u8; SUBJ_CAP] = [0; SUBJ_CAP];
static mut WASM_FROM: [u8; FROM_CAP] = [0; FROM_CAP];
static mut WASM_BODY: [u8; BODY_CAP] = [0; BODY_CAP];
static mut WASM_OUT: [u8; OUT_CAP] = [0; OUT_CAP];

#[no_mangle]
pub extern "C" fn otpx_wasm_subj_ptr() -> *mut u8 {
    core::ptr::addr_of_mut!(WASM_SUBJ) as *mut u8
}

#[no_mangle]
pub extern "C" fn otpx_wasm_from_ptr() -> *mut u8 {
    core::ptr::addr_of_mut!(WASM_FROM) as *mut u8
}

#[no_mangle]
pub extern "C" fn otpx_wasm_body_ptr() -> *mut u8 {
    core::ptr::addr_of_mut!(WASM_BODY) as *mut u8
}

#[no_mangle]
pub extern "C" fn otpx_wasm_out_ptr() -> *const u8 {
    core::ptr::addr_of!(WASM_OUT) as *const u8
}

#[no_mangle]
pub extern "C" fn otpx_wasm_model_size() -> usize {
    DEFAULT_MODEL_BYTES.len()
}

fn utf8_prefix(slice: &[u8]) -> &str {
    match core::str::from_utf8(slice) {
        Ok(s) => s,
        Err(e) => core::str::from_utf8(&slice[..e.valid_up_to()]).unwrap_or(""),
    }
}

#[no_mangle]
pub extern "C" fn otpx_wasm_extract(
    subj_len: usize,
    from_len: usize,
    body_len: usize,
    is_html: u8,
    is_complete: u8,
) -> i32 {
    unsafe {
        let sl = subj_len.min(SUBJ_CAP);
        let fl = from_len.min(FROM_CAP);
        let bl = body_len.min(BODY_CAP);
        let subj_slice = core::slice::from_raw_parts(core::ptr::addr_of!(WASM_SUBJ) as *const u8, sl);
        let from_slice = core::slice::from_raw_parts(core::ptr::addr_of!(WASM_FROM) as *const u8, fl);
        let body_slice = core::slice::from_raw_parts(core::ptr::addr_of!(WASM_BODY) as *const u8, bl);
        let subj = utf8_prefix(subj_slice);
        let from = utf8_prefix(from_slice);
        let body = utf8_prefix(body_slice);
        let ws = &mut *core::ptr::addr_of_mut!(WASM_WS);
        let out = core::slice::from_raw_parts_mut(core::ptr::addr_of_mut!(WASM_OUT) as *mut u8, OUT_CAP);
        for b in out.iter_mut() {
            *b = 0;
        }
        let Ok(model) = ModelView::parse(DEFAULT_MODEL_BYTES) else {
            return -2;
        };
        let dec = ws.extract(&model, subj, from, body, is_html != 0, is_complete != 0);
        out[0] = if dec.abstained { 1 } else { 0 };
        out[1] = dec.candidate_count.min(255) as u8;
        out[4..8].copy_from_slice(&dec.s1.to_le_bytes());
        out[8..12].copy_from_slice(&dec.s2.to_le_bytes());
        out[12..16].copy_from_slice(&dec.margin.to_le_bytes());
        out[16..20].copy_from_slice(&dec.prob.to_le_bytes());
        if let Some(code) = dec.code {
            let cb = code.as_bytes();
            let cl = cb.len().min(MAX_CODE_LEN);
            out[2] = cl as u8;
            out[20..20 + cl].copy_from_slice(&cb[..cl]);
            cl as i32
        } else {
            0
        }
    }
}

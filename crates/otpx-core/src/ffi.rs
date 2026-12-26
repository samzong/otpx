#[cfg(not(target_arch = "wasm32"))]
use crate::candidates::MAX_CODE_LEN;
#[cfg(not(target_arch = "wasm32"))]
use crate::features::{
    finalize_hash_features, for_each_candidate_hash, for_each_mail_intent_hash, NUM_CHANNELS,
    NUM_DENSE,
};
#[cfg(not(target_arch = "wasm32"))]
use crate::model::ModelView;
#[cfg(not(target_arch = "wasm32"))]
use crate::weights::DEFAULT_MODEL_BYTES;
#[cfg(not(target_arch = "wasm32"))]
use crate::MAX_CANDIDATES;
#[cfg(not(target_arch = "wasm32"))]
use crate::Workspace;

#[cfg(not(target_arch = "wasm32"))]
#[repr(C)]
pub struct OtpxResult {
    pub code: [u8; MAX_CODE_LEN],
    pub code_len: u8,
    pub abstained: u8,
    pub candidate_count: u16,
    pub s1: f32,
    pub s2: f32,
    pub margin: f32,
    pub prob: f32,
}

#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub extern "C" fn otpx_workspace_size() -> usize {
    core::mem::size_of::<Workspace>()
}

#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub unsafe extern "C" fn otpx_workspace_init(ws: *mut Workspace) {
    if !ws.is_null() {
        core::ptr::write(ws, Workspace::new());
    }
}

#[cfg(not(target_arch = "wasm32"))]
unsafe fn bytes_to_str<'a>(ptr: *const u8, len: usize) -> &'a str {
    if ptr.is_null() || len == 0 {
        return "";
    }
    let slice = core::slice::from_raw_parts(ptr, len);
    match core::str::from_utf8(slice) {
        Ok(s) => s,
        Err(e) => core::str::from_utf8(&slice[..e.valid_up_to()]).unwrap_or(""),
    }
}

#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub unsafe extern "C" fn otpx_extract(
    ws_ptr: *mut Workspace,
    model_ptr: *const u8,
    model_len: usize,
    subj_ptr: *const u8,
    subj_len: usize,
    from_ptr: *const u8,
    from_len: usize,
    body_ptr: *const u8,
    body_len: usize,
    is_html: u8,
    is_complete: u8,
    out_ptr: *mut OtpxResult,
) -> i32 {
    if ws_ptr.is_null() || out_ptr.is_null() {
        return -1;
    }
    let model_bytes = if model_ptr.is_null() || model_len == 0 {
        DEFAULT_MODEL_BYTES
    } else {
        core::slice::from_raw_parts(model_ptr, model_len)
    };
    let Ok(model) = ModelView::parse(model_bytes) else {
        return -2;
    };
    let ws = &mut *ws_ptr;
    let subj = bytes_to_str(subj_ptr, subj_len);
    let from = bytes_to_str(from_ptr, from_len);
    let body = bytes_to_str(body_ptr, body_len);
    let dec = ws.extract(&model, subj, from, body, is_html != 0, is_complete != 0);

    let mut res = OtpxResult {
        code: [0; MAX_CODE_LEN],
        code_len: 0,
        abstained: if dec.abstained { 1 } else { 0 },
        candidate_count: dec.candidate_count as u16,
        s1: dec.s1,
        s2: dec.s2,
        margin: dec.margin,
        prob: dec.prob,
    };
    if let Some(code) = dec.code {
        let cb = code.as_bytes();
        let cl = cb.len().min(MAX_CODE_LEN);
        res.code[..cl].copy_from_slice(&cb[..cl]);
        res.code_len = cl as u8;
    }
    *out_ptr = res;
    0
}

#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub unsafe extern "C" fn otpx_prepare(
    ws_ptr: *mut Workspace,
    bloom_ptr: *const u8,
    bloom_len: usize,
    bloom_k: u16,
    subj_ptr: *const u8,
    subj_len: usize,
    from_ptr: *const u8,
    from_len: usize,
    body_ptr: *const u8,
    body_len: usize,
    is_html: u8,
    is_complete: u8,
) -> i32 {
    if ws_ptr.is_null() {
        return -1;
    }
    let ws = &mut *ws_ptr;
    let bloom = if !bloom_ptr.is_null() && bloom_len > 0 && bloom_k > 0 {
        Some((core::slice::from_raw_parts(bloom_ptr, bloom_len), bloom_k))
    } else {
        None
    };
    let subj = bytes_to_str(subj_ptr, subj_len);
    let from = bytes_to_str(from_ptr, from_len);
    let body = bytes_to_str(body_ptr, body_len);
    ws.prepare(subj, from, body, is_html != 0, is_complete != 0, bloom);
    ws.cand_count as i32
}

#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub unsafe extern "C" fn otpx_get_candidate(
    ws_ptr: *const Workspace,
    idx: usize,
    code_out: *mut u8,
    dense_out: *mut f32,
) -> i32 {
    if ws_ptr.is_null() {
        return -1;
    }
    let ws = &*ws_ptr;
    if idx >= ws.cand_count || idx >= MAX_CANDIDATES {
        return -2;
    }
    let c = &ws.candidates[idx];
    if !code_out.is_null() {
        core::ptr::copy_nonoverlapping(c.bytes.as_ptr(), code_out, c.len as usize);
    }
    if !dense_out.is_null() {
        core::ptr::copy_nonoverlapping(ws.features[idx].as_ptr(), dense_out, NUM_DENSE);
    }
    c.len as i32
}

#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub unsafe extern "C" fn otpx_get_mail_intent_hashes(
    ws_ptr: *const Workspace,
    hash_buckets: u32,
    bucket_out: *mut u32,
    sign_out: *mut i8,
    cap: usize,
) -> i32 {
    if ws_ptr.is_null() {
        return -1;
    }
    let ws = &*ws_ptr;
    let mut n = 0usize;
    for_each_mail_intent_hash(ws, hash_buckets, |bucket, sign| {
        if n < cap {
            if !bucket_out.is_null() {
                *bucket_out.add(n) = bucket;
            }
            if !sign_out.is_null() {
                *sign_out.add(n) = if sign > 0.0 { 1 } else { -1 };
            }
        }
        n += 1;
    });
    n as i32
}

#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub unsafe extern "C" fn otpx_get_candidate_hashes(
    ws_ptr: *const Workspace,
    idx: usize,
    hash_buckets: u32,
    ch_out: *mut u8,
    bucket_out: *mut u32,
    sign_out: *mut i8,
    cap: usize,
) -> i32 {
    if ws_ptr.is_null() {
        return -1;
    }
    let ws = &*ws_ptr;
    if idx >= ws.cand_count {
        return -2;
    }
    let mut n = 0usize;
    for_each_candidate_hash(ws, idx, hash_buckets, |ch, bucket, sign| {
        if n < cap {
            if !ch_out.is_null() {
                *ch_out.add(n) = ch;
            }
            if !bucket_out.is_null() {
                *bucket_out.add(n) = bucket;
            }
            if !sign_out.is_null() {
                *sign_out.add(n) = if sign > 0.0 { 1 } else { -1 };
            }
        }
        n += 1;
    });
    n as i32
}

#[cfg(not(target_arch = "wasm32"))]
#[no_mangle]
pub unsafe extern "C" fn otpx_finalize_hash_features(
    ws_ptr: *mut Workspace,
    h_scores_ptr: *const f32,
    cand_count: usize,
) -> i32 {
    if ws_ptr.is_null() || h_scores_ptr.is_null() {
        return -1;
    }
    let ws = &mut *ws_ptr;
    let k = cand_count.min(ws.cand_count).min(MAX_CANDIDATES);
    let mut buf = [[0.0f32; NUM_CHANNELS]; MAX_CANDIDATES];
    for i in 0..k {
        for ch in 0..NUM_CHANNELS {
            buf[i][ch] = *h_scores_ptr.add(i * NUM_CHANNELS + ch);
        }
    }
    finalize_hash_features(ws, &buf[..k]);
    k as i32
}

pub use crate::features_struct::extract_struct_features;

use crate::bloom::{fnv1a_32_byte, fnv1a_32_init, fnv1a_32_u32};
use crate::model::ModelView;
use crate::normalize::{ascii_lower, is_ascii_digit};
use crate::scanner::{MAX_BLOCKS, URL_PLACEHOLDER};
use crate::Workspace;

pub const NUM_DENSE: usize = 56;
pub const NUM_HASH_FEATURES: usize = 11;
pub const NUM_STRUCT_DENSE: usize = NUM_DENSE - NUM_HASH_FEATURES;
pub const NUM_CHANNELS: usize = 6;

pub const CH_SUBJECT: u8 = 0;
pub const CH_MAIL_INTENT: u8 = 1;
pub const CH_LEFT: u8 = 2;
pub const CH_RIGHT: u8 = 3;
pub const CH_SURROUND_BLOCKS: u8 = 4;
pub const CH_IN_BLOCK: u8 = 5;

const PLACEHOLDER_SCALAR: u32 = 0xE000;
const URL_SCALAR: u32 = URL_PLACEHOLDER as u32;
const SUBJ_CHAN_MAX: usize = 160;
const INTENT_BODY_WIN: usize = 320;
const LEFT_WIN: usize = 96;
const RIGHT_WIN: usize = 96;
const SURROUND_SIDE_WIN: usize = 96;
const IN_BLOCK_HALF: usize = 48;
const MAX_CHAN_BUF: usize = 600;

#[inline]
fn norm_ctx_scalar(c: char) -> u32 {
    if is_ascii_digit(c) {
        '#' as u32
    } else if c.is_ascii_uppercase() {
        ascii_lower(c) as u32
    } else {
        c as u32
    }
}

#[inline]
fn is_word_scalar(v: u32) -> bool {
    (v >= 'a' as u32 && v <= 'z' as u32)
        || v == '@' as u32
        || (v >= 0xC0 && v < 0x2E80 && v != 0x00D7 && v != 0x00F7)
        || (v >= 0xAC00 && v <= 0xD7A3)
}

#[inline]
fn is_hex_uuid_scalar(v: u32) -> bool {
    v == '#' as u32 || v == '-' as u32 || (v >= 'a' as u32 && v <= 'f' as u32)
}

fn finalize_chan_buf(ch: u8, buf: &mut [u32; MAX_CHAN_BUF], raw_len: usize) -> usize {
    let mut w = 0usize;
    for r in 0..raw_len {
        let v = buf[r];
        if v == '#' as u32 && w > 0 && buf[w - 1] == '#' as u32 {
            continue;
        }
        buf[w] = v;
        w += 1;
    }
    let mut w2 = 0usize;
    let mut i = 0usize;
    while i < w {
        if is_hex_uuid_scalar(buf[i]) {
            let s = i;
            let mut hashes = 0usize;
            let mut hex_letters = 0usize;
            while i < w && is_hex_uuid_scalar(buf[i]) {
                if buf[i] == '#' as u32 {
                    hashes += 1;
                } else if buf[i] >= 'a' as u32 && buf[i] <= 'f' as u32 {
                    hex_letters += 1;
                }
                i += 1;
            }
            if i - s >= 12 && hashes >= 2 && hex_letters >= 2 {
                if w2 == 0 || buf[w2 - 1] != '#' as u32 {
                    buf[w2] = '#' as u32;
                    w2 += 1;
                }
            } else {
                for k in s..i {
                    buf[w2] = buf[k];
                    w2 += 1;
                }
            }
        } else {
            buf[w2] = buf[i];
            w2 += 1;
            i += 1;
        }
    }
    if ch != CH_MAIL_INTENT && w2 <= 1 {
        0
    } else {
        w2
    }
}

fn fill_subject_channel(ws: &Workspace, cand_idx: usize, buf: &mut [u32; MAX_CHAN_BUF]) -> usize {
    let c = &ws.candidates[cand_idx];
    let n = ws.subj_len;
    let mut len = 0usize;
    let mut i = 0usize;
    while i < n && len < SUBJ_CHAN_MAX {
        if c.seen_in_subject && i == c.subj_start as usize {
            buf[len] = PLACEHOLDER_SCALAR;
            len += 1;
            i = (c.subj_end as usize).max(i + 1);
            continue;
        }
        buf[len] = norm_ctx_scalar(ws.subj_chars[i]);
        len += 1;
        i += 1;
    }
    len
}

fn fill_mail_intent_channel(ws: &Workspace, buf: &mut [u32; MAX_CHAN_BUF]) -> usize {
    let mut len = 0usize;
    for i in 0..ws.from_len {
        if len >= MAX_CHAN_BUF {
            break;
        }
        buf[len] = norm_ctx_scalar(ws.from_chars[i]);
        len += 1;
    }
    if len > 0 && len < MAX_CHAN_BUF {
        buf[len] = '\n' as u32;
        len += 1;
    }
    let subj_cap = ws.subj_len.min(148);
    for i in 0..subj_cap {
        if len >= MAX_CHAN_BUF {
            break;
        }
        buf[len] = norm_ctx_scalar(ws.subj_chars[i]);
        len += 1;
    }
    if len > 0 && len < MAX_CHAN_BUF {
        buf[len] = '\n' as u32;
        len += 1;
    }
    let body_cap = ws.body_len.min(INTENT_BODY_WIN);
    for i in 0..body_cap {
        if len >= MAX_CHAN_BUF {
            break;
        }
        buf[len] = norm_ctx_scalar(ws.body_chars[i]);
        len += 1;
    }
    len
}

fn fill_left_channel(ws: &Workspace, cand_idx: usize, buf: &mut [u32; MAX_CHAN_BUF]) -> usize {
    let c = &ws.candidates[cand_idx];
    let mut len = 0usize;
    if c.seen_in_body {
        let cs = (c.body_start as usize).min(ws.body_len);
        let ls = cs.saturating_sub(LEFT_WIN);
        for i in ls..cs {
            if len + 1 >= MAX_CHAN_BUF {
                break;
            }
            buf[len] = norm_ctx_scalar(ws.body_chars[i]);
            len += 1;
        }
        buf[len] = PLACEHOLDER_SCALAR;
        return len + 1;
    }
    if c.seen_in_subject {
        let cs = (c.subj_start as usize).min(ws.subj_len);
        let ls = cs.saturating_sub(LEFT_WIN);
        for i in ls..cs {
            if len + 1 >= MAX_CHAN_BUF {
                break;
            }
            buf[len] = norm_ctx_scalar(ws.subj_chars[i]);
            len += 1;
        }
        buf[len] = PLACEHOLDER_SCALAR;
        return len + 1;
    }
    0
}

fn fill_right_channel(ws: &Workspace, cand_idx: usize, buf: &mut [u32; MAX_CHAN_BUF]) -> usize {
    let c = &ws.candidates[cand_idx];
    let mut len = 1usize;
    buf[0] = PLACEHOLDER_SCALAR;
    if c.seen_in_body {
        let ce = (c.body_end as usize).min(ws.body_len);
        let re = (ce + RIGHT_WIN).min(ws.body_len);
        for i in ce..re {
            if len >= MAX_CHAN_BUF {
                break;
            }
            buf[len] = norm_ctx_scalar(ws.body_chars[i]);
            len += 1;
        }
        return len;
    }
    if c.seen_in_subject {
        let ce = (c.subj_end as usize).min(ws.subj_len);
        let re = (ce + RIGHT_WIN).min(ws.subj_len);
        for i in ce..re {
            if len >= MAX_CHAN_BUF {
                break;
            }
            buf[len] = norm_ctx_scalar(ws.subj_chars[i]);
            len += 1;
        }
        return len;
    }
    0
}

fn fill_surround_blocks_channel(ws: &Workspace, cand_idx: usize, buf: &mut [u32; MAX_CHAN_BUF]) -> usize {
    let c = &ws.candidates[cand_idx];
    if !c.seen_in_body {
        return 0;
    }
    let bi = c.block_id as usize;
    let mut len = 0usize;

    if bi >= 1 && bi - 1 < ws.block_count && bi - 1 < MAX_BLOCKS {
        let p1s = (ws.block_start[bi - 1] as usize).min(ws.body_len);
        let p1e = (ws.block_end[bi - 1] as usize).min(ws.body_len);
        let p1_len = p1e.saturating_sub(p1s);
        if p1_len < SURROUND_SIDE_WIN && bi >= 2 && bi - 2 < ws.block_count && bi - 2 < MAX_BLOCKS {
            let rem = SURROUND_SIDE_WIN.saturating_sub(p1_len + 1);
            if rem > 0 {
                let p2s = (ws.block_start[bi - 2] as usize).min(ws.body_len);
                let p2e = (ws.block_end[bi - 2] as usize).min(ws.body_len);
                let start2 = p2e.saturating_sub(rem).max(p2s);
                for i in start2..p2e {
                    buf[len] = norm_ctx_scalar(ws.body_chars[i]);
                    len += 1;
                }
                if len > 0 {
                    buf[len] = '\n' as u32;
                    len += 1;
                }
            }
        }
        let start1 = p1e.saturating_sub(SURROUND_SIDE_WIN).max(p1s);
        for i in start1..p1e {
            if len >= SURROUND_SIDE_WIN {
                break;
            }
            buf[len] = norm_ctx_scalar(ws.body_chars[i]);
            len += 1;
        }
        if len > 0 {
            buf[len] = '\n' as u32;
            len += 1;
        }
    }

    buf[len] = PLACEHOLDER_SCALAR;
    len += 1;

    let mut next_written = 0usize;
    for offset in [1usize, 2usize] {
        let nb = bi + offset;
        if nb >= ws.block_count || nb >= MAX_BLOCKS || next_written >= SURROUND_SIDE_WIN {
            break;
        }
        let nbs = (ws.block_start[nb] as usize).min(ws.body_len);
        let nbe = (ws.block_end[nb] as usize).min(ws.body_len);
        if nbe <= nbs {
            continue;
        }
        buf[len] = '\n' as u32;
        len += 1;
        if offset == 2 {
            next_written += 1;
        }
        for i in nbs..nbe {
            if next_written >= SURROUND_SIDE_WIN || len >= MAX_CHAN_BUF {
                break;
            }
            buf[len] = norm_ctx_scalar(ws.body_chars[i]);
            len += 1;
            next_written += 1;
        }
    }

    if len <= 1 {
        0
    } else {
        len
    }
}

fn fill_in_block_channel(ws: &Workspace, cand_idx: usize, buf: &mut [u32; MAX_CHAN_BUF]) -> usize {
    let c = &ws.candidates[cand_idx];
    if !c.seen_in_body {
        return 0;
    }
    let bi = c.block_id as usize;
    let (bs, be) = if bi < ws.block_count && bi < MAX_BLOCKS {
        (
            (ws.block_start[bi] as usize).min(ws.body_len),
            (ws.block_end[bi] as usize).min(ws.body_len),
        )
    } else {
        (c.body_start as usize, c.body_end as usize)
    };
    let cs = (c.body_start as usize).min(ws.body_len);
    let ce = (c.body_end as usize).min(ws.body_len);
    let s = cs.saturating_sub(IN_BLOCK_HALF).max(bs);
    let e = (ce + IN_BLOCK_HALF).min(be);
    let mut len = 0usize;
    let mut i = s;
    while i < e && len < MAX_CHAN_BUF {
        if i == cs {
            buf[len] = PLACEHOLDER_SCALAR;
            len += 1;
            i = ce.max(i + 1);
            continue;
        }
        buf[len] = norm_ctx_scalar(ws.body_chars[i]);
        len += 1;
        i += 1;
    }
    len
}

fn emit_channel_buf<F: FnMut(u8, u32, f32)>(ch: u8, buf: &[u32], hash_buckets: u32, emit: &mut F) {
    let len = buf.len();
    if len == 0 {
        return;
    }
    let mask = hash_buckets - 1;

    for i in 0..len {
        let c0 = buf[i];
        let c1 = if i + 1 < len { buf[i + 1] } else { 0 };
        let cjk_or_spec = c0 >= 0x2E80
            || c0 == PLACEHOLDER_SCALAR
            || c0 == URL_SCALAR
            || c1 >= 0x2E80
            || c1 == PLACEHOLDER_SCALAR
            || c1 == URL_SCALAR;
        let (min_g, max_g) = if cjk_or_spec { (2usize, 4usize) } else { (3usize, 5usize) };
        let lim = max_g.min(len - i);
        if lim < min_g {
            continue;
        }
        let mut h = fnv1a_32_byte(fnv1a_32_init(), ch);
        for g in 0..lim {
            h = fnv1a_32_u32(h, buf[i + g]);
            if g + 1 >= min_g {
                let bucket = h & mask;
                let sign = if ((h >> 31) & 1) == 0 { 1.0f32 } else { -1.0f32 };
                emit(ch, bucket, sign);
            }
        }
    }

    let mut prev: Option<(usize, usize)> = None;
    let mut i = 0usize;
    while i < len {
        let (ts, te) = if buf[i] == PLACEHOLDER_SCALAR || buf[i] == URL_SCALAR || buf[i] == '#' as u32 {
            let s = i;
            i += 1;
            (s, i)
        } else if is_word_scalar(buf[i]) {
            let s = i;
            while i < len && is_word_scalar(buf[i]) {
                i += 1;
            }
            let e = i.min(s + 24);
            if e - s < 2 {
                continue;
            }
            (s, e)
        } else {
            i += 1;
            continue;
        };

        let mut hu = fnv1a_32_byte(fnv1a_32_init(), ch | 0x40);
        for k in ts..te {
            hu = fnv1a_32_u32(hu, buf[k]);
        }
        let b_u = hu & mask;
        let s_u = if ((hu >> 31) & 1) == 0 { 1.0f32 } else { -1.0f32 };
        emit(ch, b_u, s_u);

        if let Some((ps, pe)) = prev {
            let mut hb = fnv1a_32_byte(fnv1a_32_init(), ch | 0x80);
            for k in ps..pe {
                hb = fnv1a_32_u32(hb, buf[k]);
            }
            hb = fnv1a_32_u32(hb, 0x1F);
            for k in ts..te {
                hb = fnv1a_32_u32(hb, buf[k]);
            }
            let b_b = hb & mask;
            let s_b = if ((hb >> 31) & 1) == 0 { 1.0f32 } else { -1.0f32 };
            emit(ch, b_b, s_b);
        }
        prev = Some((ts, te));
    }
}

pub fn for_each_mail_intent_hash<F: FnMut(u32, f32)>(
    ws: &Workspace,
    hash_buckets: u32,
    mut emit: F,
) {
    if hash_buckets == 0 || !hash_buckets.is_power_of_two() {
        return;
    }
    let mut buf = [0u32; MAX_CHAN_BUF];
    let raw_len = fill_mail_intent_channel(ws, &mut buf);
    let len = finalize_chan_buf(CH_MAIL_INTENT, &mut buf, raw_len);
    emit_channel_buf(CH_MAIL_INTENT, &buf[..len], hash_buckets, &mut |_, b, s| emit(b, s));
}

pub fn for_each_candidate_hash<F: FnMut(u8, u32, f32)>(
    ws: &Workspace,
    cand_idx: usize,
    hash_buckets: u32,
    mut emit: F,
) {
    if hash_buckets == 0 || !hash_buckets.is_power_of_two() {
        return;
    }
    let mut buf = [0u32; MAX_CHAN_BUF];
    let candidate = &ws.candidates[cand_idx];
    let label = ws.block_label[candidate.block_id as usize];
    for ch in [CH_SUBJECT, CH_LEFT, CH_RIGHT, CH_SURROUND_BLOCKS, CH_IN_BLOCK] {
        let raw_len = match ch {
            CH_SUBJECT => fill_subject_channel(ws, cand_idx, &mut buf),
            CH_LEFT if candidate.seen_in_body && label > 0 => {
                let index = label as usize - 1;
                let end = ws.block_end[index] as usize;
                let start = (ws.block_start[index] as usize).max(end.saturating_sub(LEFT_WIN));
                for i in start..end {
                    buf[i - start] = norm_ctx_scalar(ws.body_chars[i]);
                }
                buf[end - start] = PLACEHOLDER_SCALAR;
                end - start + 1
            }
            CH_RIGHT | CH_SURROUND_BLOCKS if candidate.seen_in_body && label > 0 => 0,
            CH_LEFT => fill_left_channel(ws, cand_idx, &mut buf),
            CH_RIGHT => fill_right_channel(ws, cand_idx, &mut buf),
            CH_SURROUND_BLOCKS => fill_surround_blocks_channel(ws, cand_idx, &mut buf),
            _ => fill_in_block_channel(ws, cand_idx, &mut buf),
        };
        let len = finalize_chan_buf(ch, &mut buf, raw_len);
        if len > 0 {
            emit_channel_buf(ch, &buf[..len], hash_buckets, &mut emit);
        }
    }
}

pub fn compute_mail_intent_score(ws: &Workspace, model: &ModelView<'_>) -> f32 {
    let mut sum = 0.0f32;
    let mut cnt = 0u32;
    for_each_mail_intent_hash(ws, model.hash_buckets, |bucket, sign| {
        sum += (model.hash_weights[bucket as usize] as f32) * sign;
        cnt += 1;
    });
    sum * model.hash_scale / norm_denom(cnt)
}

pub fn compute_candidate_channel_scores(
    ws: &Workspace,
    cand_idx: usize,
    intent_score: f32,
    model: &ModelView<'_>,
) -> [f32; NUM_CHANNELS] {
    let mut sums = [0.0f32; NUM_CHANNELS];
    let mut cnts = [0u32; NUM_CHANNELS];
    for_each_candidate_hash(ws, cand_idx, model.hash_buckets, |ch, bucket, sign| {
        let w = model.hash_weights[bucket as usize] as f32;
        sums[ch as usize] += w * sign;
        cnts[ch as usize] += 1;
    });
    let s = model.hash_scale;
    [
        sums[0] * s / norm_denom(cnts[0]),
        intent_score,
        sums[2] * s / norm_denom(cnts[2]),
        sums[3] * s / norm_denom(cnts[3]),
        sums[4] * s / norm_denom(cnts[4]),
        sums[5] * s / norm_denom(cnts[5]),
    ]
}

pub fn finalize_hash_features(ws: &mut Workspace, h_scores: &[[f32; NUM_CHANNELS]]) {
    let k = ws.cand_count.min(h_scores.len());
    if k == 0 {
        return;
    }
    let mut max_local = f32::NEG_INFINITY;
    for i in 0..k {
        let hs = h_scores[i];
        let local_sum = hs[0] + hs[2] + hs[3] + hs[4] + hs[5];
        ws.features[i][0] = hs[0];
        ws.features[i][1] = hs[1];
        ws.features[i][2] = hs[2];
        ws.features[i][3] = hs[3];
        ws.features[i][4] = hs[4];
        ws.features[i][5] = hs[5];
        ws.features[i][6] = local_sum;
        ws.features[i][7] = local_sum + hs[1];
        if local_sum > max_local {
            max_local = local_sum;
        }
    }
    for i in 0..k {
        let cur = ws.features[i][6];
        let mut best_other = f32::NEG_INFINITY;
        let mut better = 0usize;
        for j in 0..k {
            if j == i {
                continue;
            }
            let oj = ws.features[j][6];
            if oj > best_other {
                best_other = oj;
            }
            if oj > cur + 1e-6 {
                better += 1;
            }
        }
        ws.features[i][8] = if cur >= max_local - 1e-6 { 1.0 } else { 0.0 };
        ws.features[i][9] = if k <= 1 {
            0.0
        } else {
            let g = cur - best_other;
            if g > 6.0 {
                6.0
            } else if g < -6.0 {
                -6.0
            } else {
                g
            }
        };
        ws.features[i][10] = if k <= 1 {
            0.0
        } else {
            better as f32 / (k - 1) as f32
        };
    }
}

#[inline]
fn norm_denom(count: u32) -> f32 {
    if count <= 1 {
        1.0
    } else {
        sqrt_approx(count as f32)
    }
}

pub fn sqrt_approx(x: f32) -> f32 {
    if x <= 0.0 {
        return 0.0;
    }
    let mut g = x;
    if g > 1.0 {
        g = x * 0.5;
    }
    for _ in 0..8 {
        g = 0.5 * (g + x / g);
    }
    g
}

pub fn ln1p_approx(x: f32) -> f32 {
    let v = 1.0 + x;
    if v <= 1.0 {
        return 0.0;
    }
    let mut y = v;
    let mut exp: i32 = 0;
    while y >= 2.0 {
        y *= 0.5;
        exp += 1;
    }
    let t = (y - 1.0) / (y + 1.0);
    let t2 = t * t;
    let ln_y = 2.0 * t * (1.0 + t2 / 3.0 + (t2 * t2) / 5.0 + (t2 * t2 * t2) / 7.0);
    ln_y + (exp as f32) * core::f32::consts::LN_2
}

pub fn exp_approx(x: f32) -> f32 {
    if x < -20.0 {
        return 0.0;
    }
    if x >= 0.0 {
        return 1.0;
    }
    let inv_ln2: f32 = 1.4426950408889634;
    let ln2: f32 = 0.6931471805599453;
    let kf = x * inv_ln2;
    let k: i32 = if kf >= 0.0 { (kf + 0.5) as i32 } else { (kf - 0.5) as i32 };
    let r = x - (k as f32) * ln2;
    let poly = 1.0 + r * (1.0 + r * (0.5 + r * (0.16666667 + r * (0.041666668 + r * 0.008333334))));
    let exp_bits = ((127 + k).max(1) as u32) << 23;
    poly * f32::from_bits(exp_bits)
}

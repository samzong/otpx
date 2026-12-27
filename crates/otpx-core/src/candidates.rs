use crate::bloom;
use crate::mask::any_masked;
use crate::normalize::{
    ascii_lower, is_ascii_alnum, is_ascii_digit, is_ascii_lower, is_ascii_upper, is_punct_or_ws,
};
use crate::scanner::{
    FLAG_BOLD, FLAG_CODE_DUMP, FLAG_HEADING, FLAG_LARGE_FONT, FLAG_LETTER_SPACE, FLAG_LINK,
    FLAG_MONO, FLAG_XLARGE_FONT, MAX_BLOCKS,
};
use crate::Workspace;

pub const MAX_CANDIDATES: usize = 48;
pub const MAX_CODE_LEN: usize = 12;

pub const KIND_DIGIT: u8 = 0;
pub const KIND_GROUPED: u8 = 1;
pub const KIND_ALNUM_UPPER: u8 = 2;
pub const KIND_ALPHA_MIXED: u8 = 3;

#[derive(Clone, Copy)]
pub struct Candidate {
    pub bytes: [u8; MAX_CODE_LEN],
    pub len: u8,
    pub kind: u8,
    pub seen_in_subject: bool,
    pub seen_in_body: bool,
    pub subj_start: u16,
    pub subj_end: u16,
    pub body_start: u16,
    pub body_end: u16,
    pub best_style: u8,
    pub sole_block: bool,
    pub sole_line: bool,
    pub block_id: u16,
    pub occurrence_count: u8,
    pub preceded_by_g_dash: bool,
    pub preceded_by_hash: bool,
    pub is_title_case: bool,
}

impl Candidate {
    pub const EMPTY: Self = Self {
        bytes: [0; MAX_CODE_LEN],
        len: 0,
        kind: 0,
        seen_in_subject: false,
        seen_in_body: false,
        subj_start: 0,
        subj_end: 0,
        body_start: 0,
        body_end: 0,
        best_style: 0,
        sole_block: false,
        sole_line: false,
        block_id: 0,
        occurrence_count: 0,
        preceded_by_g_dash: false,
        preceded_by_hash: false,
        is_title_case: false,
    };

    pub fn salience_score(&self) -> u8 {
        if (self.best_style & FLAG_CODE_DUMP) != 0 {
            return 0;
        }
        let mut s = 0u8;
        if self.sole_block {
            s += 4;
        }
        if self.sole_line {
            s += 2;
        }
        if (self.best_style & FLAG_XLARGE_FONT) != 0 {
            s += 3;
        } else if (self.best_style & FLAG_LARGE_FONT) != 0 {
            s += 2;
        }
        if (self.best_style & FLAG_HEADING) != 0 {
            s += 2;
        }
        if (self.best_style & FLAG_LETTER_SPACE) != 0 {
            s += 2;
        }
        if (self.best_style & FLAG_BOLD) != 0 {
            s += 1;
        }
        if (self.best_style & FLAG_MONO) != 0 {
            s += 1;
        }
        if (self.best_style & FLAG_LINK) != 0 {
            s = s.saturating_sub(2);
        }
        s
    }
}

fn check_sole_line(chars: &[char], start: usize, end: usize) -> bool {
    let mut l = start;
    while l > 0 && chars[l - 1] != '\n' {
        if !is_punct_or_ws(chars[l - 1]) {
            return false;
        }
        l -= 1;
    }
    let mut r = end;
    while r < chars.len() && chars[r] != '\n' {
        if !is_punct_or_ws(chars[r]) {
            return false;
        }
        r += 1;
    }
    true
}

fn check_sole_block(ws: &Workspace, block_id: u16, start: usize, end: usize) -> bool {
    let bi = block_id as usize;
    if bi >= ws.block_count || bi >= MAX_BLOCKS {
        return check_sole_line(&ws.body_chars[..ws.body_len], start, end);
    }
    let bs = (ws.block_start[bi] as usize).min(ws.body_len);
    let be = (ws.block_end[bi] as usize).min(ws.body_len);
    if start < bs || end > be {
        return check_sole_line(&ws.body_chars[..ws.body_len], start, end);
    }
    for i in bs..start {
        if !is_punct_or_ws(ws.body_chars[i]) {
            return false;
        }
    }
    for i in end..be {
        if !is_punct_or_ws(ws.body_chars[i]) {
            return false;
        }
    }
    true
}

fn check_prefix_markers(chars: &[char], start: usize) -> (bool, bool) {
    let hash = start >= 1 && chars[start - 1] == '#';
    let g_dash = start >= 2
        && chars[start - 1] == '-'
        && (chars[start - 2] == 'G' || chars[start - 2] == 'g')
        && (start == 2 || !is_ascii_alnum(chars[start - 3]));
    (g_dash, hash)
}

fn is_word_plus_digits(bytes: &[u8]) -> bool {
    let n = bytes.len();
    let mut i = 0usize;
    let mut u1 = 0usize;
    while i < n && bytes[i].is_ascii_uppercase() {
        u1 += 1;
        i += 1;
    }
    let mut l1 = 0usize;
    while i < n && bytes[i].is_ascii_lowercase() {
        l1 += 1;
        i += 1;
    }
    let mut d1 = 0usize;
    while i < n && bytes[i].is_ascii_digit() {
        d1 += 1;
        i += 1;
    }
    if u1 >= 1 && u1 <= 2 && l1 >= 2 && d1 >= 1 && i == n {
        return true;
    }

    if n >= 5 && bytes[0].is_ascii_lowercase() && bytes[1].is_ascii_uppercase() {
        let mut j = 2usize;
        let mut l2 = 0usize;
        while j < n && bytes[j].is_ascii_lowercase() {
            l2 += 1;
            j += 1;
        }
        let mut d2 = 0usize;
        while j < n && bytes[j].is_ascii_digit() {
            d2 += 1;
            j += 1;
        }
        if l2 >= 2 && d2 >= 1 && j == n {
            return true;
        }
    }

    let mut k = 0usize;
    let mut d0 = 0usize;
    while k < n && bytes[k].is_ascii_digit() {
        d0 += 1;
        k += 1;
    }
    let mut u2 = 0usize;
    while k < n && bytes[k].is_ascii_uppercase() {
        u2 += 1;
        k += 1;
    }
    let mut l3 = 0usize;
    while k < n && bytes[k].is_ascii_lowercase() {
        l3 += 1;
        k += 1;
    }
    d0 >= 1 && d0 <= 4 && u2 <= 1 && l3 >= 2 && k == n
}

fn char_class_switches(bytes: &[u8]) -> u32 {
    if bytes.len() <= 1 {
        return 0;
    }
    let mut switches = 0u32;
    let mut prev = if bytes[0].is_ascii_digit() {
        1u8
    } else if bytes[0].is_ascii_uppercase() {
        2u8
    } else {
        3u8
    };
    for &b in &bytes[1..] {
        let cur = if b.is_ascii_digit() {
            1u8
        } else if b.is_ascii_uppercase() {
            2u8
        } else {
            3u8
        };
        if cur != prev {
            switches += 1;
        }
        prev = cur;
    }
    switches
}

fn classify_token(
    chars: &[char],
    start: usize,
    end: usize,
    bloom_opt: Option<(&[u8], u16)>,
    out_bytes: &mut [u8; MAX_CODE_LEN],
) -> Option<(u8, u8, bool)> {
    let len = end - start;
    if len < 4 || len > 8 {
        return None;
    }
    let mut has_digit = false;
    let mut has_upper = false;
    let mut has_lower = false;
    let mut lower_bytes = [0u8; MAX_CODE_LEN];
    for idx in 0..len {
        let c = chars[start + idx];
        if is_ascii_digit(c) {
            has_digit = true;
        } else if is_ascii_upper(c) {
            has_upper = true;
        } else if is_ascii_lower(c) {
            has_lower = true;
        } else {
            return None;
        }
        let b = c as u8;
        out_bytes[idx] = b;
        lower_bytes[idx] = ascii_lower(c) as u8;
    }

    if has_digit && !has_upper && !has_lower {
        return Some((len as u8, KIND_DIGIT, false));
    }
    if has_digit && has_upper && !has_lower && len >= 5 {
        return Some((len as u8, KIND_ALNUM_UPPER, false));
    }
    if !has_digit && has_upper && has_lower && len >= 5 {
        let mut rest_lower = true;
        for idx in 1..len {
            if !is_ascii_lower(chars[start + idx]) {
                rest_lower = false;
                break;
            }
        }
        let is_title = is_ascii_upper(chars[start]) && rest_lower;
        if is_title {
            return None;
        }
        if let Some((b_data, b_k)) = bloom_opt {
            if bloom::contains_lower(b_data, b_k, &lower_bytes[..len]) {
                return None;
            }
        }
        return Some((len as u8, KIND_ALPHA_MIXED, false));
    }
    if has_digit && has_upper && has_lower && len >= 5 {
        if is_word_plus_digits(&out_bytes[..len]) || char_class_switches(&out_bytes[..len]) < 2 {
            return None;
        }
        return Some((len as u8, KIND_ALPHA_MIXED, false));
    }
    None
}

fn try_grouped_digit(
    chars: &[char],
    i: usize,
    out_bytes: &mut [u8; MAX_CODE_LEN],
) -> Option<(usize, u8)> {
    let n = chars.len();
    for g in [3usize, 4usize] {
        if i + g >= n || !is_ascii_digit(chars[i]) {
            continue;
        }
        let mut second = i + g;
        while second < n && chars[second] == ' ' {
            second += 1;
        }
        let ambiguous = matches!(chars.get(second), Some('/' | '|'));
        if ambiguous || chars.get(second) == Some(&'-') {
            second += 1;
            while second < n && chars[second] == ' ' {
                second += 1;
            }
        }
        let total = second + g - i;
        if second > i + g && i + total <= n {
            if i > 0 && (is_ascii_alnum(chars[i - 1]) || chars[i - 1] == '-') {
                continue;
            }
            if i + total < n && (is_ascii_alnum(chars[i + total]) || chars[i + total] == '-') {
                continue;
            }
            let mut ok = true;
            for k in 0..g {
                if !is_ascii_digit(chars[i + k]) || !is_ascii_digit(chars[second + k]) {
                    ok = false;
                    break;
                }
            }
            if ok && ambiguous {
                return Some((second + g, 0));
            }
            if ok {
                for k in 0..g {
                    out_bytes[k] = chars[i + k] as u8;
                    out_bytes[g + k] = chars[second + k] as u8;
                }
                return Some((i + total, (g * 2) as u8));
            }
        }
    }
    None
}

fn upsert_candidate(
    ws: &mut Workspace,
    bytes: &[u8],
    len: u8,
    kind: u8,
    is_subject: bool,
    start: usize,
    end: usize,
    style: u8,
    sole_block: bool,
    sole_line: bool,
    block_id: u16,
    g_dash: bool,
    hash_pref: bool,
    is_title_case: bool,
) {
    for idx in 0..ws.cand_count {
        let c = &mut ws.candidates[idx];
        if c.len == len && &c.bytes[..len as usize] == &bytes[..len as usize] {
            c.occurrence_count = c.occurrence_count.saturating_add(1);
            if is_subject {
                if !c.seen_in_subject {
                    c.seen_in_subject = true;
                    c.subj_start = start as u16;
                    c.subj_end = end as u16;
                }
                if g_dash {
                    c.preceded_by_g_dash = true;
                }
                if hash_pref {
                    c.preceded_by_hash = true;
                }
            } else {
                let mut tmp = *c;
                tmp.best_style = style;
                tmp.sole_block = sole_block;
                tmp.sole_line = sole_line;
                if !c.seen_in_body || tmp.salience_score() > c.salience_score() {
                    c.seen_in_body = true;
                    c.body_start = start as u16;
                    c.body_end = end as u16;
                    c.best_style = style;
                    c.sole_block = sole_block;
                    c.sole_line = sole_line;
                    c.block_id = block_id;
                    c.preceded_by_g_dash = c.preceded_by_g_dash || g_dash;
                    c.preceded_by_hash = hash_pref;
                }
            }
            return;
        }
    }
    if ws.cand_count < MAX_CANDIDATES {
        let mut c = Candidate::EMPTY;
        c.bytes[..len as usize].copy_from_slice(&bytes[..len as usize]);
        c.len = len;
        c.kind = kind;
        c.occurrence_count = 1;
        c.is_title_case = is_title_case;
        c.preceded_by_g_dash = g_dash;
        c.preceded_by_hash = hash_pref;
        if is_subject {
            c.seen_in_subject = true;
            c.subj_start = start as u16;
            c.subj_end = end as u16;
        } else {
            c.seen_in_body = true;
            c.body_start = start as u16;
            c.body_end = end as u16;
            c.best_style = style;
            c.sole_block = sole_block;
            c.sole_line = sole_line;
            c.block_id = block_id;
        }
        ws.candidates[ws.cand_count] = c;
        ws.cand_count += 1;
    }
}

fn scan_candidates_in_slice(
    ws: &mut Workspace,
    is_subject: bool,
    is_complete: bool,
    bloom_opt: Option<(&[u8], u16)>,
) {
    let n = if is_subject { ws.subj_len } else { ws.body_len };
    let truncated_end = if is_subject {
        ws.subj_truncated
    } else {
        !is_complete || ws.body_truncated
    };
    let mut i = 0;

    while i < n {
        let ch = if is_subject { ws.subj_chars[i] } else { ws.body_chars[i] };
        if !is_ascii_alnum(ch) {
            i += 1;
            continue;
        }

        let mut g_bytes = [0u8; MAX_CODE_LEN];
        let grouped = if is_subject {
            try_grouped_digit(&ws.subj_chars[..n], i, &mut g_bytes)
        } else {
            try_grouped_digit(&ws.body_chars[..n], i, &mut g_bytes)
        };

        if let Some((end, clen)) = grouped {
            let masked = if is_subject {
                any_masked(&ws.subj_mask, i, end)
            } else {
                any_masked(&ws.body_mask, i, end)
            };
            let cut = truncated_end && end >= n;
            if clen == 0 || masked || cut {
                i = end;
                continue;
            }
            let (style, sole_block, sole_line, block_id, g_dash, hash_pref) = if is_subject {
                let (gd, hp) = check_prefix_markers(&ws.subj_chars[..n], i);
                (0, false, false, 0, gd, hp)
            } else {
                let mut st = 0u8;
                for k in i..end {
                    st |= ws.body_styles[k];
                }
                if (st & FLAG_CODE_DUMP) != 0 {
                    i = end;
                    continue;
                }
                let bid = ws.body_blocks[i];
                let sb = check_sole_block(ws, bid, i, end);
                let sl = check_sole_line(&ws.body_chars[..n], i, end);
                let (gd, hp) = check_prefix_markers(&ws.body_chars[..n], i);
                (st, sb, sl, bid, gd, hp)
            };
            upsert_candidate(
                ws,
                &g_bytes,
                clen,
                KIND_GROUPED,
                is_subject,
                i,
                end,
                style,
                sole_block,
                sole_line,
                block_id,
                g_dash,
                hash_pref,
                false,
            );
            i = end;
            continue;
        }

        let start = i;
        while i < n {
            let c = if is_subject { ws.subj_chars[i] } else { ws.body_chars[i] };
            if !is_ascii_alnum(c) {
                break;
            }
            i += 1;
        }
        let end = i;

        let masked = if is_subject {
            any_masked(&ws.subj_mask, start, end)
        } else {
            any_masked(&ws.body_mask, start, end)
        };
        if masked {
            continue;
        }
        if truncated_end && end >= n {
            continue;
        }

        let mut c_bytes = [0u8; MAX_CODE_LEN];
        let classified = if is_subject {
            classify_token(&ws.subj_chars[..n], start, end, bloom_opt, &mut c_bytes)
        } else {
            classify_token(&ws.body_chars[..n], start, end, bloom_opt, &mut c_bytes)
        };
        let Some((clen, kind, is_title)) = classified else {
            continue;
        };

        let (style, sole_block, sole_line, block_id, g_dash, hash_pref) = if is_subject {
            let (gd, hp) = check_prefix_markers(&ws.subj_chars[..n], start);
            (0, false, false, 0, gd, hp)
        } else {
            let mut st = 0u8;
            for k in start..end {
                st |= ws.body_styles[k];
            }
            if (st & FLAG_CODE_DUMP) != 0 {
                continue;
            }
            let bid = ws.body_blocks[start];
            let sb = check_sole_block(ws, bid, start, end);
            let sl = check_sole_line(&ws.body_chars[..n], start, end);
            let (gd, hp) = check_prefix_markers(&ws.body_chars[..n], start);
            (st, sb, sl, bid, gd, hp)
        };

        if kind == KIND_ALPHA_MIXED {
            let salient_mask = FLAG_HEADING | FLAG_LARGE_FONT | FLAG_XLARGE_FONT | FLAG_LETTER_SPACE | FLAG_BOLD | FLAG_MONO;
            let unstyled_inline = is_subject || (!sole_block && !sole_line && (style & salient_mask) == 0);
            let slice = &c_bytes[..(clen as usize)];
            let has_d = slice.iter().any(|&b| b.is_ascii_digit());
            if has_d {
                if is_subject || (style & FLAG_LINK) != 0 {
                    continue;
                }
                if unstyled_inline && char_class_switches(slice) < 4 {
                    continue;
                }
            } else if unstyled_inline {
                let mut switches = 0u32;
                let mut prev_u = (c_bytes[0] as char).is_ascii_uppercase();
                for idx in 1..(clen as usize) {
                    let cur_u = (c_bytes[idx] as char).is_ascii_uppercase();
                    if cur_u != prev_u {
                        switches += 1;
                    }
                    prev_u = cur_u;
                }
                if switches < 4 {
                    continue;
                }
            }
        }

        upsert_candidate(
            ws,
            &c_bytes,
            clen,
            kind,
            is_subject,
            start,
            end,
            style,
            sole_block,
            sole_line,
            block_id,
            g_dash,
            hash_pref,
            is_title,
        );
    }
}

pub fn extract_candidates(ws: &mut Workspace, is_complete: bool, bloom_opt: Option<(&[u8], u16)>) {
    scan_candidates_in_slice(ws, true, true, bloom_opt);
    scan_candidates_in_slice(ws, false, is_complete, bloom_opt);
}

use crate::normalize::{
    ascii_lower, is_ascii_alnum, is_ascii_alpha, is_ascii_digit, is_ascii_hex, is_ws,
};
use crate::mask::set_mask;

pub(crate) fn match_ascii_ci(chars: &[char], pos: usize, pat: &[u8]) -> bool {
    if pos + pat.len() > chars.len() {
        return false;
    }
    for i in 0..pat.len() {
        let c = ascii_lower(chars[pos + i]);
        if !c.is_ascii() || (c as u8) != pat[i] {
            return false;
        }
    }
    true
}

pub(crate) fn is_url_stop(c: char) -> bool {
    is_ws(c) || matches!(c, '<' | '>' | '"' | '\'' | ')' | ']' | '}' | ',')
}

pub(crate) fn is_email_local(c: char) -> bool {
    is_ascii_alnum(c) || matches!(c, '.' | '_' | '%' | '+' | '-')
}

pub(crate) fn is_domain_char(c: char) -> bool {
    is_ascii_alnum(c) || c == '-' || c == '.'
}

pub(crate) fn digits_count(chars: &[char], pos: usize) -> usize {
    let mut i = pos;
    while i < chars.len() && is_ascii_digit(chars[i]) {
        i += 1;
    }
    i - pos
}

pub(crate) fn match_month_name(chars: &[char], pos: usize) -> Option<usize> {
    const MONTHS: [&[u8]; 24] = [
        b"september", b"november", b"december", b"february", b"january", b"october", b"august",
        b"april", b"march", b"july", b"june", b"may", b"sept", b"jan", b"feb", b"mar", b"apr",
        b"jun", b"jul", b"aug", b"sep", b"oct", b"nov", b"dec",
    ];
    for m in MONTHS {
        if match_ascii_ci(chars, pos, m) {
            let end = pos + m.len();
            if end == chars.len() || !is_ascii_alpha(chars[end]) {
                return Some(end);
            }
        }
    }
    None
}

pub(crate) fn mask_tz_suffix(chars: &[char], mut pos: usize) -> usize {
    while pos < chars.len() && chars[pos] == ' ' {
        pos += 1;
    }
    if match_ascii_ci(chars, pos, b"am") || match_ascii_ci(chars, pos, b"pm") {
        let e = pos + 2;
        if e == chars.len() || !is_ascii_alpha(chars[e]) {
            pos = e;
            while pos < chars.len() && chars[pos] == ' ' {
                pos += 1;
            }
        }
    }
    const TZS: [&[u8]; 12] = [
        b"utc", b"gmt", b"pst", b"pdt", b"est", b"edt", b"cst", b"cdt", b"jst", b"kst", b"cet", b"cest",
    ];
    for tz in TZS {
        if match_ascii_ci(chars, pos, tz) {
            let mut e = pos + tz.len();
            if e < chars.len() && (chars[e] == '+' || chars[e] == '-') {
                e += 1;
                let d1 = digits_count(chars, e);
                if d1 >= 1 && d1 <= 2 {
                    e += d1;
                    if e < chars.len() && chars[e] == ':' {
                        let d2 = digits_count(chars, e + 1);
                        if d2 == 2 {
                            e += 1 + d2;
                        }
                    } else {
                        let d2 = digits_count(chars, e);
                        if d2 == 2 {
                            e += d2;
                        }
                    }
                }
            }
            if e == chars.len() || !is_ascii_alpha(chars[e]) {
                return e;
            }
        }
    }
    if pos < chars.len() && chars[pos] == 'Z' {
        return pos + 1;
    }
    if pos < chars.len() && (chars[pos] == '+' || chars[pos] == '-') {
        let d1 = digits_count(chars, pos + 1);
        if d1 == 2 {
            let mut e = pos + 3;
            if e < chars.len() && chars[e] == ':' && digits_count(chars, e + 1) == 2 {
                e += 3;
                return e;
            } else if digits_count(chars, e) == 2 {
                e += 2;
                return e;
            }
        }
    }
    pos
}

pub(crate) fn mask_time_at(chars: &[char], pos: usize) -> Option<usize> {
    let d1 = digits_count(chars, pos);
    if (d1 == 1 || d1 == 2) && pos + d1 + 2 < chars.len() && chars[pos + d1] == ':' {
        let d2 = digits_count(chars, pos + d1 + 1);
        if d2 == 2 {
            let mut e = pos + d1 + 3;
            if e < chars.len() && chars[e] == ':' && digits_count(chars, e + 1) == 2 {
                e += 3;
                if e < chars.len() && chars[e] == '.' {
                    let df = digits_count(chars, e + 1);
                    if df > 0 && df <= 9 {
                        e += 1 + df;
                    }
                }
            }
            let e2 = mask_tz_suffix(chars, e);
            return Some(if e2 > e { e2 } else { e });
        }
    }
    None
}

pub(crate) fn mask_git_diff_line(chars: &[char], s: usize, e: usize, mask: &mut [u8], in_diff: bool) -> bool {
    if e <= s {
        return false;
    }
    if match_ascii_ci(chars, s, b"diff --git ") {
        set_mask(mask, s, e);
        return true;
    }
    if match_ascii_ci(chars, s, b"@@ -") {
        set_mask(mask, s, e);
        return true;
    }
    if in_diff && (chars[s] == '+' || chars[s] == '-') {
        set_mask(mask, s, e);
        return true;
    }
    if match_ascii_ci(chars, s, b"index ") && e - s >= 15 {
        set_mask(mask, s, e);
        return true;
    }
    if match_ascii_ci(chars, s, b"commit ") && e - s >= 14 {
        let mut j = s + 7;
        let mut hex_ok = true;
        let mut count = 0;
        while j < e && !is_ws(chars[j]) {
            if !is_ascii_hex(chars[j]) {
                hex_ok = false;
                break;
            }
            count += 1;
            j += 1;
        }
        if hex_ok && count >= 7 {
            set_mask(mask, s, j);
        }
    }
    if chars[s] == '+' || chars[s] == '-' {
        let mut j = s + 1;
        while j < e && chars[j] == ' ' {
            j += 1;
        }
        let d = digits_count(chars, j);
        if (1..=6).contains(&d) && j + d < e && matches!(chars[j + d], ':' | '|' | ' ') {
            if matches!(chars[j + d], ':' | '|') {
                set_mask(mask, s, j + d + 1);
            }
        }
    }
    let d1 = digits_count(chars, s);
    if (1..=6).contains(&d1) && s + d1 < e && chars[s + d1] == ' ' {
        let mut j = s + d1;
        while j < e && chars[j] == ' ' {
            j += 1;
        }
        let d2 = digits_count(chars, j);
        if (1..=6).contains(&d2) && j + d2 < e && matches!(chars[j + d2], '+' | '-' | ' ') {
            if j + d2 < e && matches!(chars[j + d2], '+' | '-') {
                set_mask(mask, s, j + d2 + 1);
            }
        }
    }
    in_diff
}

pub(crate) fn match_composite_id(chars: &[char], start: usize) -> Option<usize> {
    let n = chars.len();
    let mut i = start;
    let mut segs = 0;
    let mut total_digits = 0;
    let mut last_end = start;
    loop {
        let seg_start = i;
        let mut seg_digits = 0;
        while i < n && is_ascii_alnum(chars[i]) {
            if is_ascii_digit(chars[i]) {
                seg_digits += 1;
            }
            i += 1;
        }
        if i == seg_start {
            break;
        }
        segs += 1;
        total_digits += seg_digits;
        last_end = i;
        if i < n && i + 1 < n && is_ascii_alnum(chars[i + 1]) {
            let sep = chars[i];
            if sep == '-' || sep == '.' || (sep == ':' && seg_digits > 0) {
                i += 1;
                continue;
            }
        }
        break;
    }
    if segs >= 3 && total_digits >= 4 {
        return Some(last_end);
    }
    if segs == 1 && total_digits >= 9 {
        return Some(last_end);
    }
    None
}

pub(crate) fn match_currency_prefix(chars: &[char], i: usize, left_bound: bool) -> bool {
    if !left_bound {
        return false;
    }
    const P3: [&[u8]; 10] = [
        b"usd", b"eur", b"gbp", b"jpy", b"cny", b"rmb", b"sgd", b"aud", b"cad", b"hkd",
    ];
    for p in P3 {
        if match_ascii_ci(chars, i, p) {
            let e = i + p.len();
            if e < chars.len() && (chars[e] == ' ' || is_ascii_digit(chars[e])) {
                return true;
            }
        }
    }
    match_ascii_ci(chars, i, b"us$")
        || match_ascii_ci(chars, i, b"hk$")
        || (i + 3 <= chars.len()
            && ascii_lower(chars[i]) == 'c'
            && ascii_lower(chars[i + 1]) == 'n'
            && chars[i + 2] == '¥')
}

pub(crate) fn currency_prefix_len(_chars: &[char], _i: usize) -> usize {
    3
}

pub(crate) fn match_currency_suffix(chars: &[char], i: usize) -> bool {
    if i >= chars.len() {
        return false;
    }
    if matches!(chars[i], '元' | '円' | '원') {
        return true;
    }
    const P3: [&[u8]; 9] = [
        b"usd", b"eur", b"gbp", b"jpy", b"cny", b"rmb", b"sgd", b"aud", b"cad",
    ];
    for p in P3 {
        if match_ascii_ci(chars, i, p) {
            let e = i + p.len();
            if e == chars.len() || !is_ascii_alpha(chars[e]) {
                return true;
            }
        }
    }
    false
}

pub(crate) fn currency_suffix_end(chars: &[char], i: usize) -> usize {
    if matches!(chars[i], '元' | '円' | '원') {
        i + 1
    } else {
        i + 3
    }
}

pub(crate) fn parse_u32(cs: &[char]) -> u32 {
    let mut v = 0u32;
    for &c in cs {
        v = v * 10 + (c as u32 - '0' as u32);
    }
    v
}

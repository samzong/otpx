use crate::normalize::{is_ascii_alnum, is_ascii_alpha, is_ascii_digit, is_ascii_hex};
use crate::mask_patterns::{
    currency_prefix_len, currency_suffix_end, digits_count, is_domain_char, is_email_local,
    is_url_stop, mask_git_diff_line, mask_time_at, match_ascii_ci,
    match_composite_id, match_currency_prefix, match_currency_suffix, match_month_name, parse_u32,
};

#[inline]
pub fn set_mask(mask: &mut [u8], start: usize, end: usize) {
    let cap = mask.len() * 8;
    let s = start.min(cap);
    let e = end.min(cap);
    for i in s..e {
        mask[i >> 3] |= 1u8 << (i & 7);
    }
}

#[inline]
pub fn is_masked(mask: &[u8], idx: usize) -> bool {
    let byte = idx >> 3;
    if byte >= mask.len() {
        return false;
    }
    (mask[byte] & (1u8 << (idx & 7))) != 0
}

#[inline]
pub fn any_masked(mask: &[u8], start: usize, end: usize) -> bool {
    for i in start..end {
        if is_masked(mask, i) {
            return true;
        }
    }
    false
}


pub fn build_mask(chars: &[char], mask: &mut [u8]) {
    let n = chars.len();
    let mut i = 0;

    let mut line_start = 0;
    let mut in_diff = false;
    while line_start < n {
        let mut line_end = line_start;
        while line_end < n && chars[line_end] != '\n' {
            line_end += 1;
        }
        in_diff = mask_git_diff_line(chars, line_start, line_end, mask, in_diff);
        line_start = if line_end < n { line_end + 1 } else { n };
    }

    while i < n {
        let c = chars[i];
        let left_bound = i == 0 || !is_ascii_alnum(chars[i - 1]);

        if left_bound
            && (match_ascii_ci(chars, i, b"https://")
                || match_ascii_ci(chars, i, b"http://")
                || match_ascii_ci(chars, i, b"ftp://")
                || match_ascii_ci(chars, i, b"mailto:")
                || match_ascii_ci(chars, i, b"www."))
        {
            let mut j = i;
            while j < n && !is_url_stop(chars[j]) {
                j += 1;
            }
            while j > i && matches!(chars[j - 1], '.' | ';' | ':' | '!' | '?') {
                j -= 1;
            }
            set_mask(mask, i, j);
            i = j;
            continue;
        }

        if c == '@' && i > 0 && i + 3 < n {
            let mut l = i;
            while l > 0 && is_email_local(chars[l - 1]) {
                l -= 1;
            }
            let mut r = i + 1;
            let mut has_dot = false;
            while r < n && is_domain_char(chars[r]) {
                if chars[r] == '.' {
                    has_dot = true;
                }
                r += 1;
            }
            while r > i + 1 && chars[r - 1] == '.' {
                r -= 1;
            }
            if l < i && has_dot && r > i + 3 {
                set_mask(mask, l, r);
                i = r;
                continue;
            }
        }

        if c == '©'
            || (left_bound && match_ascii_ci(chars, i, b"(c)"))
            || (left_bound && match_ascii_ci(chars, i, b"copyright"))
        {
            let mut j = i + if c == '©' {
                1
            } else if match_ascii_ci(chars, i, b"(c)") {
                3
            } else {
                9
            };
            let limit = n.min(j + 40);
            let mut last_year_end = None;
            while j < limit && chars[j] != '\n' {
                if is_ascii_digit(chars[j]) && digits_count(chars, j) == 4 {
                    let y = parse_u32(&chars[j..j + 4]);
                    if (1970..=2099).contains(&y) {
                        j += 4;
                        last_year_end = Some(j);
                        if j < limit && (chars[j] == '-' || chars[j] == '/') {
                            if j + 5 <= n && digits_count(chars, j + 1) == 4 {
                                let y2 = parse_u32(&chars[j + 1..j + 5]);
                                if (1970..=2099).contains(&y2) {
                                    j += 5;
                                    last_year_end = Some(j);
                                }
                            }
                        }
                        continue;
                    }
                }
                j += 1;
            }
            if let Some(end) = last_year_end {
                set_mask(mask, i, end);
            }
        }

        if c == '(' && i + 13 <= n {
            if digits_count(chars, i + 1) == 3 && chars[i + 4] == ')' {
                let mut j = i + 5;
                while j < n && chars[j] == ' ' {
                    j += 1;
                }
                if digits_count(chars, j) == 3
                    && j + 3 < n
                    && (chars[j + 3] == '-' || chars[j + 3] == ' ' || chars[j + 3] == '.')
                    && digits_count(chars, j + 4) == 4
                {
                    let end = j + 8;
                    if end == n || !is_ascii_alnum(chars[end]) {
                        set_mask(mask, i, end);
                        i = end;
                        continue;
                    }
                }
            }
        }

        if c == '+' && left_bound && i + 8 <= n && is_ascii_digit(chars[i + 1]) {
            let mut j = i + 1;
            let mut total_d = 0usize;
            let mut seps = 0usize;
            let mut last_d_end = i;
            while j < n && total_d <= 15 {
                let ch = chars[j];
                if is_ascii_digit(ch) {
                    total_d += 1;
                    last_d_end = j + 1;
                    j += 1;
                } else if matches!(ch, ' ' | '-' | '.' | '(' | ')') && j + 1 < n {
                    seps += 1;
                    j += 1;
                } else {
                    break;
                }
            }
            if seps >= 1 && total_d >= 7 && total_d <= 15 && (last_d_end == n || !is_ascii_alnum(chars[last_d_end])) {
                set_mask(mask, i, last_d_end);
                i = last_d_end;
                continue;
            }
        }

        if left_bound && is_ascii_digit(c) {
            let d = digits_count(chars, i);
            if d == 4
                && i + 5 < n
                && matches!(chars[i + 4], '-' | '/' | '.')
                && is_ascii_digit(chars[i + 5])
            {
                let sep = chars[i + 4];
                let d2 = digits_count(chars, i + 5);
                if (d2 == 1 || d2 == 2)
                    && i + 5 + d2 < n
                    && chars[i + 5 + d2] == sep
                {
                    let d3 = digits_count(chars, i + 6 + d2);
                    if d3 == 1 || d3 == 2 {
                        let y = parse_u32(&chars[i..i + 4]);
                        let mo = parse_u32(&chars[i + 5..i + 5 + d2]);
                        let da = parse_u32(&chars[i + 6 + d2..i + 6 + d2 + d3]);
                        if (1970..=2099).contains(&y) && (1..=12).contains(&mo) && (1..=31).contains(&da) {
                            let mut e = i + 6 + d2 + d3;
                            if e < n && (chars[e] == 'T' || chars[e] == 't' || chars[e] == ' ') {
                                if let Some(te) = mask_time_at(chars, e + 1) {
                                    e = te;
                                }
                            }
                            set_mask(mask, i, e);
                            i = e;
                            continue;
                        }
                    }
                }
            }
            if (d == 1 || d == 2)
                && i + d < n
                && matches!(chars[i + d], '-' | '/' | '.')
            {
                let sep = chars[i + d];
                let d2 = digits_count(chars, i + d + 1);
                if (d2 == 1 || d2 == 2)
                    && i + d + 1 + d2 < n
                    && chars[i + d + 1 + d2] == sep
                {
                    let d3 = digits_count(chars, i + d + 2 + d2);
                    if d3 == 4 {
                        let a = parse_u32(&chars[i..i + d]);
                        let b = parse_u32(&chars[i + d + 1..i + d + 1 + d2]);
                        let y = parse_u32(&chars[i + d + 2 + d2..i + d + 2 + d2 + 4]);
                        let valid_md = ((1..=12).contains(&a) && (1..=31).contains(&b))
                            || ((1..=31).contains(&a) && (1..=12).contains(&b));
                        if (1970..=2099).contains(&y) && valid_md {
                            let mut e = i + d + 2 + d2 + 4;
                            if e < n && (chars[e] == 'T' || chars[e] == 't' || chars[e] == ' ') {
                                if let Some(te) = mask_time_at(chars, e + 1) {
                                    e = te;
                                }
                            }
                            set_mask(mask, i, e);
                            i = e;
                            continue;
                        }
                    }
                }
            }
            if d == 4 && i + 4 < n && chars[i + 4] == '年' {
                let mut e = i + 5;
                let dm = digits_count(chars, e);
                if (1..=2).contains(&dm) && e + dm < n && chars[e + dm] == '月' {
                    e += dm + 1;
                    let dd = digits_count(chars, e);
                    if (1..=2).contains(&dd) && e + dd < n && chars[e + dd] == '日' {
                        e += dd + 1;
                    }
                }
                set_mask(mask, i, e);
                i = e;
                continue;
            }
            if let Some(te) = mask_time_at(chars, i) {
                set_mask(mask, i, te);
                i = te;
                continue;
            }
            if (1..=2).contains(&d) && i + d + 1 < n && chars[i + d] == ' ' {
                if let Some(me) = match_month_name(chars, i + d + 1) {
                    let mut e = me;
                    if e < n && (chars[e] == ',' || chars[e] == ' ') {
                        let mut k = e;
                        if chars[k] == ',' {
                            k += 1;
                        }
                        while k < n && chars[k] == ' ' {
                            k += 1;
                        }
                        if digits_count(chars, k) == 4 {
                            e = k + 4;
                        }
                    }
                    set_mask(mask, i, e);
                    i = e;
                    continue;
                }
            }
            if d == 4 && i + 5 <= n && chars[i + 4] == '-' && digits_count(chars, i + 5) == 4 {
                let y1 = parse_u32(&chars[i..i + 4]);
                let y2 = parse_u32(&chars[i + 5..i + 9]);
                let after = i + 9;
                if (1990..=2040).contains(&y1)
                    && (1990..=2040).contains(&y2)
                    && (after == n || !is_ascii_alnum(chars[after]))
                {
                    set_mask(mask, i, after);
                    i = after;
                    continue;
                }
            }
        }

        if left_bound && is_ascii_alpha(c) {
            if let Some(me) = match_month_name(chars, i) {
                let mut k = me;
                while k < n && (chars[k] == ' ' || chars[k] == '.') {
                    k += 1;
                }
                let dd = digits_count(chars, k);
                if (1..=2).contains(&dd) {
                    let mut e = k + dd;
                    if e < n && chars[e] == ',' {
                        let mut ky = e + 1;
                        while ky < n && chars[ky] == ' ' {
                            ky += 1;
                        }
                        if digits_count(chars, ky) == 4 {
                            e = ky + 4;
                        }
                    } else if e + 5 <= n && chars[e] == ' ' && digits_count(chars, e + 1) == 4 {
                        e += 5;
                    }
                    set_mask(mask, i, e);
                    i = e;
                    continue;
                }
            }
        }

        if left_bound && is_ascii_alnum(c) {
            if let Some(end) = match_composite_id(chars, i) {
                set_mask(mask, i, end);
                i = end;
                continue;
            }
        }

        if left_bound && is_ascii_digit(c) {
            let mut e = i;
            let mut has_decimal_or_comma = false;
            while e < n && (is_ascii_digit(chars[e]) || chars[e] == ',' || chars[e] == '.') {
                if chars[e] == ',' || chars[e] == '.' {
                    if e + 1 < n && is_ascii_digit(chars[e + 1]) {
                        has_decimal_or_comma = true;
                        e += 1;
                        continue;
                    }
                    break;
                }
                e += 1;
            }
            if e < n && chars[e] == '%' {
                set_mask(mask, i, e + 1);
                i = e + 1;
                continue;
            }
            let mut k = e;
            if k < n && chars[k] == ' ' {
                k += 1;
            }
            if has_decimal_or_comma || e > i {
                if match_currency_suffix(chars, k) {
                    let end = currency_suffix_end(chars, k);
                    set_mask(mask, i, end);
                    i = end;
                    continue;
                }
            }
        }

        if matches!(c, '$' | '€' | '£' | '¥' | '₹' | '₩' | '₽') || match_currency_prefix(chars, i, left_bound) {
            let mut j = i + if matches!(c, '$' | '€' | '£' | '¥' | '₹' | '₩' | '₽') {
                1
            } else {
                currency_prefix_len(chars, i)
            };
            while j < n && chars[j] == ' ' {
                j += 1;
            }
            let start_num = j;
            while j < n && (is_ascii_digit(chars[j]) || chars[j] == ',' || chars[j] == '.') {
                j += 1;
            }
            if j > start_num && is_ascii_digit(chars[start_num]) {
                set_mask(mask, i, j);
                i = j;
                continue;
            }
        }

        if c == '#' && i + 4 <= n {
            let mut j = i + 1;
            let mut has_letter = false;
            while j < n && is_ascii_hex(chars[j]) {
                if chars[j].is_ascii_alphabetic() {
                    has_letter = true;
                }
                j += 1;
            }
            let hlen = j - (i + 1);
            let right_ok = j == n || !is_ascii_alnum(chars[j]);
            if right_ok && matches!(hlen, 3 | 4 | 6 | 8) && has_letter {
                let css_ctx = (i >= 6 && match_ascii_ci(chars, i - 6, b"color:"))
                    || (i >= 7 && match_ascii_ci(chars, i - 7, b"color: "))
                    || (i >= 1 && (chars[i - 1] == '=' || chars[i - 1] == ':'));
                let lower_hex = chars[i + 1..j].iter().all(|&ch| is_ascii_digit(ch) || matches!(ch, 'a'..='f'));
                if css_ctx || lower_hex || hlen == 3 {
                    set_mask(mask, i, j);
                    i = j;
                    continue;
                }
            }
        }

        if left_bound && match_ascii_ci(chars, i, b"0x") {
            let mut j = i + 2;
            while j < n && is_ascii_hex(chars[j]) {
                j += 1;
            }
            if j > i + 2 {
                set_mask(mask, i, j);
                i = j;
                continue;
            }
        }

        if left_bound && is_ascii_hex(c) && (is_ascii_digit(c) || matches!(c, 'a'..='f')) {
            let mut j = i;
            let mut has_d = false;
            let mut has_a = false;
            while j < n && (is_ascii_digit(chars[j]) || matches!(chars[j], 'a'..='f')) {
                if is_ascii_digit(chars[j]) {
                    has_d = true;
                } else {
                    has_a = true;
                }
                j += 1;
            }
            let hlen = j - i;
            let right_ok = j == n || !is_ascii_alnum(chars[j]);
            if right_ok && hlen >= 7 && hlen <= 40 && has_d && has_a {
                set_mask(mask, i, j);
                i = j;
                continue;
            }
        }

        i += 1;
    }
}

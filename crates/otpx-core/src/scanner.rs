pub use crate::scanner_plain::{is_alnum_char, is_same_lower, scan_from_roles, scan_plain, scan_subject};

use crate::normalize::{ascii_lower, is_inline_ws, normalize_scalar};
use crate::Workspace;
use crate::scanner_css::{
    collect_hidden_css_classes, decode_entity, eq_ignore_ascii_case, is_block_tag, is_hidden_tag,
    is_void_tag, is_xml_ns_tag, parse_tag_attrs, tag_hash_lower, trim_ascii, HiddenClass, StackFrame,
};

pub const MAX_TEXT_CHARS: usize = 6144;
pub const MAX_SUBJ_CHARS: usize = 256;
pub const MAX_FROM_CHARS: usize = 128;
pub const MAX_BLOCKS: usize = 512;
pub const MAX_STACK: usize = 64;
pub(crate) const MAX_HIDDEN_CLASSES: usize = 16;

pub const URL_PLACEHOLDER: char = '\u{E001}';

pub const FLAG_HEADING: u8 = 1 << 0;
pub const FLAG_LARGE_FONT: u8 = 1 << 1;
pub const FLAG_XLARGE_FONT: u8 = 1 << 2;
pub const FLAG_LETTER_SPACE: u8 = 1 << 3;
pub const FLAG_BOLD: u8 = 1 << 4;
pub const FLAG_MONO: u8 = 1 << 5;
pub const FLAG_LINK: u8 = 1 << 6;
pub const FLAG_CODE_DUMP: u8 = 1 << 7;

pub(crate) const CODE_TAG_NONE: u8 = 0;
pub(crate) const CODE_TAG_INLINE: u8 = 1;
pub(crate) const CODE_TAG_PRE: u8 = 2;


fn is_code_syntax_char(c: char) -> bool {
    matches!(c, '{' | '}' | ';' | '=' | '<' | '>' | '(' | ')' | '/' | '\\')
}

fn is_strong_code_syntax_char(c: char) -> bool {
    matches!(c, '{' | '}' | ';' | '=' | '<' | '>' | '/' | '\\')
}

fn finalize_code_span(ws: &mut Workspace, start: usize, end: usize, code_tag: u8) {
    let s = start.min(ws.body_len);
    let e = end.min(ws.body_len);
    if s >= e {
        return;
    }
    let mut ts = s;
    while ts < e && ws.body_chars[ts] == ' ' {
        ts += 1;
    }
    let mut te = e;
    while te > ts && ws.body_chars[te - 1] == ' ' {
        te -= 1;
    }
    let mut has_newline = false;
    let mut non_ws = 0usize;
    let mut syntax_cnt = 0usize;
    let mut strong_syntax_cnt = 0usize;
    for i in ts..te {
        let ch = ws.body_chars[i];
        if ch == '\n' {
            has_newline = true;
        } else if ch != ' ' {
            non_ws += 1;
        }
        if is_code_syntax_char(ch) {
            syntax_cnt += 1;
        }
        if is_strong_code_syntax_char(ch) {
            strong_syntax_cnt += 1;
        }
    }
    let is_single_token = !has_newline && non_ws >= 1 && non_ws <= 12 && (te - ts) <= 14 && syntax_cnt == 0;
    if is_single_token {
        return;
    }
    let is_dump = if code_tag == CODE_TAG_PRE {
        strong_syntax_cnt >= 2 || (has_newline && syntax_cnt >= 2) || has_code_dump_marker(&ws.body_chars[ts..te])
    } else {
        strong_syntax_cnt >= 2 || has_newline && syntax_cnt >= 1 || has_code_dump_marker(&ws.body_chars[ts..te])
    };
    for i in s..e {
        ws.body_styles[i] &= !FLAG_MONO;
        if is_dump {
            ws.body_styles[i] |= FLAG_CODE_DUMP;
        }
    }
}

fn chars_contains_ci(slice: &[char], pat: &[u8]) -> bool {
    if pat.is_empty() || pat.len() > slice.len() {
        return false;
    }
    let last = slice.len() - pat.len();
    for i in 0..=last {
        let mut ok = true;
        for k in 0..pat.len() {
            let lc = ascii_lower(slice[i + k]);
            if !lc.is_ascii() || (lc as u8) != pat[k] {
                ok = false;
                break;
            }
        }
        if ok {
            return true;
        }
    }
    false
}

fn has_code_dump_marker(slice: &[char]) -> bool {
    chars_contains_ci(slice, b"diff --git")
        || chars_contains_ci(slice, b"@@ -")
        || chars_contains_ci(slice, b"traceback (most recent")
        || chars_contains_ci(slice, b"exception in thread")
        || chars_contains_ci(slice, b"\":")
        || chars_contains_ci(slice, b":=")
        || chars_contains_ci(slice, b"=>")
}

pub(crate) fn push_char_body(ws: &mut Workspace, c: char, style: u8, current_block: &mut u16, block_open: &mut bool) {
    if ws.body_len >= MAX_TEXT_CHARS {
        return;
    }
    let Some(nc) = normalize_scalar(c) else {
        return;
    };
    if nc == '\r' {
        return;
    }
    if nc == '\n' {
        if ws.body_len > 0 && ws.body_chars[ws.body_len - 1] != '\n' {
            ws.body_chars[ws.body_len] = '\n';
            ws.body_styles[ws.body_len] = 0;
            ws.body_blocks[ws.body_len] = *current_block;
            ws.body_len += 1;
        }
        close_block(ws, current_block, block_open);
        return;
    }
    let out = if is_inline_ws(nc) { ' ' } else { nc };
    if out == ' ' {
        if ws.body_len == 0 || ws.body_chars[ws.body_len - 1] == ' ' || ws.body_chars[ws.body_len - 1] == '\n' {
            return;
        }
    } else if !*block_open {
        open_block(ws, current_block, block_open);
    }
    ws.body_chars[ws.body_len] = out;
    ws.body_styles[ws.body_len] = style;
    ws.body_blocks[ws.body_len] = *current_block;
    if *block_open && out != ' ' {
        let bi = *current_block as usize;
        if bi < MAX_BLOCKS {
            ws.block_non_ws[bi] = ws.block_non_ws[bi].saturating_add(1);
            ws.block_end[bi] = (ws.body_len + 1) as u16;
        }
    }
    ws.body_len += 1;
}

fn open_block(ws: &mut Workspace, current_block: &mut u16, block_open: &mut bool) {
    if *block_open {
        return;
    }
    if ws.block_count < MAX_BLOCKS {
        let bi = ws.block_count;
        ws.block_start[bi] = ws.body_len as u16;
        ws.block_end[bi] = ws.body_len as u16;
        ws.block_non_ws[bi] = 0;
        ws.block_label[bi] = 0;
        *current_block = bi as u16;
        ws.block_count += 1;
        *block_open = true;
    }
}

pub(crate) fn close_block(ws: &mut Workspace, current_block: &mut u16, block_open: &mut bool) {
    if *block_open {
        let bi = *current_block as usize;
        if bi < MAX_BLOCKS && ws.block_end[bi] < ws.block_start[bi] {
            ws.block_end[bi] = ws.block_start[bi];
        }
        *block_open = false;
    }
}

pub(crate) fn emit_block_break(ws: &mut Workspace, current_block: &mut u16, block_open: &mut bool) {
    if ws.body_len > 0 && ws.body_chars[ws.body_len - 1] != '\n' && ws.body_len < MAX_TEXT_CHARS {
        ws.body_chars[ws.body_len] = '\n';
        ws.body_styles[ws.body_len] = 0;
        ws.body_blocks[ws.body_len] = *current_block;
        ws.body_len += 1;
    }
    close_block(ws, current_block, block_open);
}

fn is_url_byte_stop(b: u8) -> bool {
    b.is_ascii_whitespace() || matches!(b, b'<' | b'>' | b'"' | b'\'' | b')' | b']' | b'}' | b',')
}

pub(crate) fn match_url_prefix_bytes(bytes: &[u8], pos: usize) -> bool {
    if pos > 0 && bytes[pos - 1].is_ascii_alphanumeric() {
        return false;
    }
    (pos + 8 <= bytes.len() && eq_ignore_ascii_case(&bytes[pos..pos + 8], b"https://"))
        || (pos + 7 <= bytes.len() && eq_ignore_ascii_case(&bytes[pos..pos + 7], b"http://"))
}

pub(crate) fn skip_url_bytes(bytes: &[u8], pos: usize) -> usize {
    let mut j = pos;
    while j < bytes.len() && !is_url_byte_stop(bytes[j]) {
        j += 1;
    }
    while j > pos && matches!(bytes[j - 1], b'.' | b';' | b':' | b'!' | b'?') {
        j -= 1;
    }
    j
}

fn scan_text_bytes(bytes: &[u8], ws: &mut Workspace, style: u8, current_block: &mut u16, block_open: &mut bool) {
    let mut i = 0;
    while i < bytes.len() && ws.body_len < MAX_TEXT_CHARS {
        if match_url_prefix_bytes(bytes, i) {
            let end = skip_url_bytes(bytes, i);
            push_char_body(ws, URL_PLACEHOLDER, style, current_block, block_open);
            i = end;
            continue;
        }
        if bytes[i] == b'&' {
            let mut j = i + 1;
            let limit = bytes.len().min(i + 16);
            while j < limit && bytes[j] != b';' && bytes[j] != b'&' && !bytes[j].is_ascii_whitespace() {
                j += 1;
            }
            if j < limit && bytes[j] == b';' {
                if let Some((dc, _)) = decode_entity(&bytes[i + 1..j]) {
                    push_char_body(ws, dc, style, current_block, block_open);
                    i = j + 1;
                    continue;
                }
            }
        }
        let b0 = bytes[i];
        if b0 < 0x80 {
            push_char_body(ws, b0 as char, style, current_block, block_open);
            i += 1;
            continue;
        }
        let s = core::str::from_utf8(&bytes[i..]);
        match s {
            Ok(valid) => {
                if let Some(c) = valid.chars().next() {
                    push_char_body(ws, c, style, current_block, block_open);
                    i += c.len_utf8();
                } else {
                    break;
                }
            }
            Err(e) => {
                let good = e.valid_up_to();
                if good > 0 {
                    if let Ok(valid) = core::str::from_utf8(&bytes[i..i + good]) {
                        for c in valid.chars() {
                            push_char_body(ws, c, style, current_block, block_open);
                        }
                    }
                    i += good;
                } else {
                    i += e.error_len().unwrap_or(1);
                }
            }
        }
    }
}

fn bind_cell(ws: &mut Workspace, stack: &mut [StackFrame], cell: usize, header: bool) {
    if cell == 0 || stack[cell - 1].tag_hash != tag_hash_lower(b"tr") {
        return;
    }
    let row = cell - 1;
    let column = stack[row].column;
    stack[row].column += 1;
    let first = stack[cell].first_block;
    let table = stack[..row].iter()
        .rposition(|f| f.tag_hash == tag_hash_lower(b"table"))
        .unwrap_or(MAX_STACK);
    if column >= stack[table].headers.len() {
        return;
    }
    let single = first + 1 == ws.block_count;
    if header {
        stack[table].headers[column] = if single { first as u16 + 1 } else { 0 };
    } else if single {
        let label = stack[table].headers[column];
        ws.block_label[first] = if label == 0 && column == 1 && first == stack[row].first_block + 1 {
            first as u16
        } else {
            label
        };
    }
}

pub fn scan_html(input: &str, ws: &mut Workspace) {
    let bytes = input.as_bytes();
    let n = bytes.len();
    let mut i = 0;
    let mut stack = [StackFrame::EMPTY; MAX_STACK + 1];
    let mut sp: usize = 0;
    let mut overflow_depth: usize = 0;
    let mut overflow_hidden: usize = 0;
    let mut current_block: u16 = 0;
    let mut block_open = false;
    let mut hidden_tag_hash: Option<u32> = None;
    let mut hidden_tag_exit_on_body = false;
    let mut style_start: Option<usize> = None;
    let mut hidden_classes = [HiddenClass::default(); MAX_HIDDEN_CLASSES];
    let mut hidden_class_count = 0usize;
    let head_hash = tag_hash_lower(b"head");
    let body_hash = tag_hash_lower(b"body");
    let style_hash = tag_hash_lower(b"style");

    while i < n && ws.body_len < MAX_TEXT_CHARS {
        let cur_flags = if sp > 0 { stack[sp - 1].flags } else { 0 };
        let cur_hidden = overflow_hidden > 0 || (sp > 0 && stack[sp - 1].hidden);
        let mut font_px = if sp > 0 { stack[sp - 1].font_px } else { 16.0 };
        let hidden = hidden_tag_hash.is_some() || cur_hidden || font_px < 2.0;

        if bytes[i] != b'<' {
            let start = i;
            while i < n && bytes[i] != b'<' {
                i += 1;
            }
            if !hidden {
                scan_text_bytes(&bytes[start..i], ws, cur_flags, &mut current_block, &mut block_open);
                if ws.body_len >= MAX_TEXT_CHARS && i < n {
                    ws.body_truncated = true;
                }
            }
            continue;
        }

        if i + 4 <= n && &bytes[i..i + 4] == b"<!--" {
            if let Some(rel) = find_bytes(&bytes[i + 4..], b"-->") {
                i += 4 + rel + 3;
                continue;
            } else {
                ws.body_truncated = true;
                break;
            }
        }

        let tag_open_pos = i;
        let mut j = i + 1;
        let mut quote: u8 = 0;
        let mut found_gt = false;
        while j < n {
            let b = bytes[j];
            if quote != 0 {
                if b == quote {
                    quote = 0;
                }
            } else if b == b'"' || b == b'\'' {
                quote = b;
            } else if b == b'>' {
                found_gt = true;
                break;
            }
            j += 1;
        }
        if !found_gt {
            ws.body_truncated = true;
            break;
        }

        let raw_tag = trim_ascii(&bytes[i + 1..j]);
        i = j + 1;
        if raw_tag.is_empty() || raw_tag[0] == b'!' || raw_tag[0] == b'?' {
            continue;
        }

        let is_close = raw_tag[0] == b'/';
        let body_tag = if is_close { &raw_tag[1..] } else { raw_tag };
        let mut name_end = 0;
        while name_end < body_tag.len()
            && !body_tag[name_end].is_ascii_whitespace()
            && body_tag[name_end] != b'/'
        {
            name_end += 1;
        }
        let name_raw = &body_tag[..name_end];
        if name_raw.is_empty() {
            continue;
        }
        let mut name_buf = [0u8; 32];
        let name_len = name_raw.len().min(32);
        for k in 0..name_len {
            name_buf[k] = if name_raw[k].is_ascii_uppercase() {
                name_raw[k] + 32
            } else {
                name_raw[k]
            };
        }
        let name = &name_buf[..name_len];
        let th = tag_hash_lower(name);

        if let Some(hh) = hidden_tag_hash {
            if is_close && th == hh {
                if hh == style_hash || hh == head_hash {
                    if let Some(ss) = style_start.take() {
                        collect_hidden_css_classes(&bytes[ss..tag_open_pos], &mut hidden_classes, &mut hidden_class_count);
                    }
                }
                hidden_tag_hash = None;
                hidden_tag_exit_on_body = false;
                continue;
            } else if hh == head_hash && !is_close && th == style_hash && !body_tag.ends_with(b"/") {
                style_start = Some(i);
                continue;
            } else if hh == head_hash && is_close && th == style_hash {
                if let Some(ss) = style_start.take() {
                    collect_hidden_css_classes(&bytes[ss..tag_open_pos], &mut hidden_classes, &mut hidden_class_count);
                }
                continue;
            } else if hidden_tag_exit_on_body && !is_close && th == body_hash {
                if let Some(ss) = style_start.take() {
                    collect_hidden_css_classes(&bytes[ss..tag_open_pos], &mut hidden_classes, &mut hidden_class_count);
                }
                hidden_tag_hash = None;
                hidden_tag_exit_on_body = false;
            } else {
                continue;
            }
        }

        if is_close {
            if name == b"o:p" {
                continue;
            }
            if overflow_depth > 0 {
                overflow_depth -= 1;
                if overflow_hidden > overflow_depth {
                    overflow_hidden = overflow_depth;
                }
                if is_block_tag(name) && overflow_hidden == 0 {
                    emit_block_break(ws, &mut current_block, &mut block_open);
                }
                continue;
            }
            let mut match_idx: Option<usize> = None;
            for k in (0..sp).rev() {
                if stack[k].tag_hash == th {
                    match_idx = Some(k);
                    break;
                }
            }
            if let Some(k) = match_idx {
                let end_len = ws.body_len;
                for m in (k..sp).rev() {
                    if stack[m].code_tag != CODE_TAG_NONE {
                        finalize_code_span(ws, stack[m].code_start as usize, end_len, stack[m].code_tag);
                    }
                }
                if stack[k].is_block {
                    emit_block_break(ws, &mut current_block, &mut block_open);
                }
                if matches!(name, b"td" | b"th") {
                    bind_cell(ws, &mut stack, k, name == b"th");
                }
                sp = k;
            } else if is_block_tag(name) {
                emit_block_break(ws, &mut current_block, &mut block_open);
            }
            continue;
        }

        if is_hidden_tag(name) {
            let self_close = body_tag.ends_with(b"/");
            if !self_close {
                hidden_tag_hash = Some(th);
                hidden_tag_exit_on_body = th == head_hash || is_xml_ns_tag(name);
                if th == style_hash {
                    style_start = Some(i);
                }
            }
            continue;
        }

        let self_close = body_tag.ends_with(b"/") || is_void_tag(name);
        let is_blk = is_block_tag(name);
        if is_blk && !cur_hidden {
            emit_block_break(ws, &mut current_block, &mut block_open);
        }
        if self_close {
            continue;
        }

        let mut flags = cur_flags;
        let mut frame_hidden = cur_hidden;
        let mut code_tag = CODE_TAG_NONE;
        if name == b"h1" || name == b"h2" || name == b"h3" {
            flags |= FLAG_HEADING | FLAG_LARGE_FONT;
            if name == b"h1" {
                flags |= FLAG_XLARGE_FONT;
            }
        } else if name == b"b" || name == b"strong" || name == b"th" {
            flags |= FLAG_BOLD;
        } else if name == b"pre" {
            flags |= FLAG_MONO;
            code_tag = CODE_TAG_PRE;
        } else if name == b"code" || name == b"kbd" || name == b"tt" {
            flags |= FLAG_MONO;
            code_tag = CODE_TAG_INLINE;
        } else if name == b"blockquote" {
            frame_hidden = true;
        }

        let attrs = if name_end < body_tag.len() {
            let mut a = &body_tag[name_end..];
            if a.ends_with(b"/") {
                a = &a[..a.len() - 1];
            }
            a
        } else {
            &[]
        };
        if parse_tag_attrs(
            attrs,
            name,
            &mut flags,
            &mut frame_hidden,
            &mut font_px,
            &hidden_classes[..hidden_class_count],
        ) && !cur_hidden {
            break;
        }

        if sp < MAX_STACK {
            stack[sp] = StackFrame {
                tag_hash: th,
                flags,
                hidden: frame_hidden,
                font_px,
                is_block: is_blk,
                code_tag,
                code_start: ws.body_len as u16,
                first_block: ws.block_count,
                ..StackFrame::EMPTY
            };
            sp += 1;
        } else {
            overflow_depth += 1;
            if (frame_hidden || font_px < 2.0) && overflow_hidden == 0 {
                overflow_hidden = overflow_depth;
            }
        }
    }
    let final_len = ws.body_len;
    for m in (0..sp).rev() {
        if stack[m].code_tag != CODE_TAG_NONE {
            finalize_code_span(ws, stack[m].code_start as usize, final_len, stack[m].code_tag);
        }
    }
    if ws.body_len >= MAX_TEXT_CHARS && i < n {
        ws.body_truncated = true;
    }

    close_block(ws, &mut current_block, &mut block_open);
}

fn find_bytes(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    if needle.is_empty() || needle.len() > haystack.len() {
        return None;
    }
    let last = haystack.len() - needle.len();
    for i in 0..=last {
        if &haystack[i..i + needle.len()] == needle {
            return Some(i);
        }
    }
    None
}

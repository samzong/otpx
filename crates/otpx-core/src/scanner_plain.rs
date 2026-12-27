use crate::normalize::{ascii_lower, is_ascii_alnum, is_ws, normalize_scalar};
use crate::scanner::{
    close_block, emit_block_break, match_url_prefix_bytes, push_char_body, skip_url_bytes,
    FLAG_CODE_DUMP, MAX_FROM_CHARS, MAX_SUBJ_CHARS, MAX_TEXT_CHARS, URL_PLACEHOLDER,
};
use crate::scanner_css::{eq_ignore_ascii_case, tag_hash_lower};
use crate::Workspace;

const SENDER_ROLES: [&[u8]; 76] = [
    b"noreply", b"donotreply", b"verify", b"verification", b"auth", b"authentication",
    b"security", b"login", b"signin", b"account", b"accounts", b"otp", b"code", b"passcode",
    b"mfa", b"2fa", b"sso", b"identity", b"id", b"access", b"confirm", b"confirmation",
    b"sms", b"voice", b"alert", b"alerts", b"notify", b"notification", b"notifications",
    b"service", b"support", b"team", b"hello", b"info", b"mail", b"mailer", b"automated",
    b"system", b"billing", b"invoice", b"invoices", b"receipt", b"receipts", b"order",
    b"orders", b"payment", b"payments", b"refund", b"refunds", b"store", b"shop",
    b"shipping", b"delivery", b"booking", b"reservations", b"travel", b"zoom", b"calendar",
    b"meet", b"meeting", b"meetings", b"teams", b"invite", b"invites", b"github", b"gitlab",
    b"bitbucket", b"jira", b"linear", b"sentry", b"ci", b"build", b"deploy", b"newsletter",
    b"marketing", b"promo",
];

fn is_dashed_reply_divider(t: &str) -> bool {
    let te = t.trim_end();
    te.len() >= 14
        && te.len() <= 72
        && te.starts_with("-----")
        && te.ends_with("-----")
        && te[5..te.len() - 5].chars().any(|c| c.is_alphabetic())
}

fn line_starts_quote(line: &str) -> bool {
    let t = line.trim_start();
    if t.starts_with('>') || t == "--" {
        return true;
    }
    if is_dashed_reply_divider(t)
        || t.starts_with("-----Original Message-----")
        || t.starts_with("---------- Forwarded message")
        || t.starts_with("Sent from my ")
    {
        return true;
    }
    false
}

fn is_reply_cutoff(line: &str) -> bool {
    let t = line.trim_start();
    is_dashed_reply_divider(t)
        || t.starts_with("-----Original Message-----")
        || t.starts_with("---------- Forwarded message")
        || t == "--"
}

fn is_attribution_start(line: &str) -> bool {
    let t = line.trim_start();
    t.starts_with("On ") || t.starts_with("Am ") || t.starts_with("Le ") || t.starts_with("El ")
}

const ATTRIBUTION_ENDS: &[&str] = &[
    "wrote:", "wrote：", "schrieb:", "写道：", "写道:", "a écrit :", "a écrit:", "escribió:",
    "a e\u{301}crit :", "a e\u{301}crit:", "escribio\u{301}:",
];

fn is_attribution_end(line: &str) -> bool {
    ATTRIBUTION_ENDS.contains(&line.trim())
}

fn is_fence_line(line: &str) -> bool {
    let t = line.trim_start();
    t.starts_with("```") || t.starts_with("~~~")
}

fn is_diff_start_line(line: &str) -> bool {
    let b = line.as_bytes();
    (b.len() >= 11 && eq_ignore_ascii_case(&b[..11], b"diff --git "))
        || line.starts_with("@@ -")
        || line.starts_with("--- a/")
        || line.starts_with("+++ b/")
}

fn is_plain_code_dump_line(line: &str) -> bool {
    let t = line.trim_start();
    if t.is_empty() {
        return false;
    }
    if t.starts_with("Traceback (most recent call last)")
        || t.starts_with("Exception in thread ")
        || t.starts_with("Caused by:")
    {
        return true;
    }
    if t.starts_with("at ") && t.contains('(') && t.contains(')') {
        return true;
    }
    if t.starts_with("File \"") && t.contains(", line ") {
        return true;
    }
    if t.starts_with('"') && t.contains("\":") {
        return true;
    }
    if (t.starts_with('{') || t.starts_with('[')) && t.contains("\":") {
        return true;
    }
    let bytes = t.as_bytes();
    if (bytes[0] == b'<' && bytes.len() > 2 && (bytes[1] == b'/' || bytes[1].is_ascii_alphabetic()))
        && t.contains('>')
        && (t.contains("</") || t.contains("=\""))
    {
        return true;
    }
    false
}

fn scan_plain_line(line: &str, ws: &mut Workspace, style: u8, current_block: &mut u16, block_open: &mut bool) -> bool {
    let bytes = line.as_bytes();
    let mut i = 0;
    while i < bytes.len() {
        if ws.body_len >= MAX_TEXT_CHARS {
            return true;
        }
        if match_url_prefix_bytes(bytes, i) {
            let end = skip_url_bytes(bytes, i);
            push_char_body(ws, URL_PLACEHOLDER, style, current_block, block_open);
            i = end;
            continue;
        }
        let ch = line[i..].chars().next().unwrap();
        push_char_body(ws, ch, style, current_block, block_open);
        i += ch.len_utf8();
    }
    false
}

pub fn strip_reply(ws: &mut Workspace) {
    let mut previous = (0, false, false);
    for i in 0..ws.block_count {
        if i + 1 < ws.block_count && ws.block_label[i + 1] as usize == i + 1 {
            continue;
        }
        let paired = i > 0 && ws.block_label[i] as usize == i;
        let start = if paired { i - 1 } else { i };
        let block = |b: usize| &ws.body_chars[ws.block_start[b] as usize..ws.block_end[b] as usize];
        let line = block(i);
        let label = block(start);
        let colon = label.iter().position(|&c| c == ':').unwrap_or(label.len());
        let key = &label[..colon];
        let value = if paired { line } else { line.get(colon + 1..).unwrap_or_default() };
        let field = (1..=16).contains(&key.len()) && !value.is_empty();
        let runs = line.split(|c| !c.is_ascii_digit()).filter(|n| !n.is_empty()).count();
        let year = line.split(|c| !c.is_ascii_digit()).any(|n| matches!(n, ['1', '9', _, _] | ['2', '0', _, _]));
        let dated = year && runs >= 2;
        let date = field && (dated || is_same_lower(key, b"sent") || is_same_lower(key, b"date"));
        let sender = field && !date && !value.contains(&URL_PLACEHOLDER) && value.len() <= 96
            && (value.contains(&'@') || !value.iter().any(char::is_ascii_digit));
        let (prior, was_sender, was_date) = previous;
        let envelope = (was_sender && date) || (was_date && sender);
        let short_intro = line.starts_with(&['O', 'n', ' ']) && line.iter().filter(|&&c| c == ' ').count() <= 3;
        let attribution = line.last() == Some(&':') && (dated || ((runs > 0 || line.contains(&'@') || short_intro)
            && ATTRIBUTION_ENDS.iter()
                .any(|end| line.iter().rev().copied().take(end.chars().count()).eq(end.chars().rev()))));
        if envelope || attribution {
            ws.block_count = if envelope { prior } else { start };
            ws.body_len = ws.block_start[ws.block_count] as usize;
            ws.body_truncated = false;
            break;
        }
        previous = (start, sender, date);
    }
}

pub fn scan_plain(input: &str, ws: &mut Workspace) {
    let mut current_block: u16 = 0;
    let mut block_open = false;
    let mut lines = input.split('\n').peekable();
    let mut pending_attribution = false;
    let mut in_fence = false;
    let mut in_diff = false;

    while let Some(raw_line) = lines.next() {
        let has_next = lines.peek().is_some();
        let line = raw_line.strip_suffix('\r').unwrap_or(raw_line);
        if is_fence_line(line) {
            in_fence = !in_fence;
            if has_next {
                emit_block_break(ws, &mut current_block, &mut block_open);
            }
            continue;
        }
        if !in_fence {
            if line.trim_start().starts_with("From:") && lines.peek().is_some_and(|next| {
                let next = next.trim_start();
                next.starts_with("Sent:") || next.starts_with("Date:")
            }) {
                break;
            }
            if is_reply_cutoff(line) || (pending_attribution && is_attribution_end(line)) {
                break;
            }
            if is_attribution_start(line) {
                if let Some(&nxt) = lines.peek() {
                    if is_attribution_end(nxt.strip_suffix('\r').unwrap_or(nxt)) {
                        break;
                    }
                }
                pending_attribution = true;
            } else {
                pending_attribution = false;
            }
            if line_starts_quote(line) {
                continue;
            }
        }
        if line.trim().is_empty() {
            in_diff = false;
            if has_next {
                emit_block_break(ws, &mut current_block, &mut block_open);
            }
            continue;
        }
        if is_diff_start_line(line) {
            in_diff = true;
        } else if in_diff {
            let first = line.as_bytes()[0];
            if !matches!(first, b'+' | b'-' | b' ' | b'@') && !line.starts_with("index ") {
                in_diff = false;
            }
        }
        let line_style = if in_fence || in_diff || is_plain_code_dump_line(line) {
            FLAG_CODE_DUMP
        } else {
            0
        };
        let overflowed = scan_plain_line(line, ws, line_style, &mut current_block, &mut block_open);
        if overflowed {
            ws.body_truncated = true;
            break;
        }
        if has_next && ws.body_len < MAX_TEXT_CHARS {
            emit_block_break(ws, &mut current_block, &mut block_open);
        }
        if ws.body_len >= MAX_TEXT_CHARS {
            if has_next {
                ws.body_truncated = true;
            }
            break;
        }
    }
    close_block(ws, &mut current_block, &mut block_open);
}

pub fn scan_subject(input: &str, ws: &mut Workspace) {
    let mut subject = input.trim_start();
    while let Some((_, rest)) = subject.strip_prefix('[').and_then(|v| v.split_once(']')) {
        subject = rest.trim_start();
    }
    if let Some((prefix, _)) = subject.split_once([':', '：']) {
        if ["re", "fwd", "fw", "aw", "antw", "sv", "vs", "res", "enc", "答复", "回复", "转发"]
            .iter().any(|p| prefix.trim_end().eq_ignore_ascii_case(p))
        {
            return;
        }
    }
    let bytes = input.as_bytes();
    let mut len = 0;
    let mut i = 0;
    while i < bytes.len() {
        if len >= MAX_SUBJ_CHARS {
            ws.subj_truncated = true;
            break;
        }
        if match_url_prefix_bytes(bytes, i) {
            let end = skip_url_bytes(bytes, i);
            ws.subj_chars[len] = URL_PLACEHOLDER;
            len += 1;
            i = end;
            continue;
        }
        let c = input[i..].chars().next().unwrap();
        i += c.len_utf8();
        let Some(nc) = normalize_scalar(c) else {
            continue;
        };
        let out = if is_ws(nc) { ' ' } else { nc };
        if out == ' ' && (len == 0 || ws.subj_chars[len - 1] == ' ') {
            continue;
        }
        ws.subj_chars[len] = out;
        len += 1;
    }
    while len > 0 && ws.subj_chars[len - 1] == ' ' {
        len -= 1;
    }
    ws.subj_len = len;
}

fn is_sender_role(tok: &[u8]) -> bool {
    for r in SENDER_ROLES {
        if tok == r {
            return true;
        }
    }
    false
}

pub fn scan_from_roles(from: &str, ws: &mut Workspace) {
    let bytes = from.as_bytes();
    let mut out_len = 0usize;
    let mut i = 0usize;
    let mut prev_no = false;
    let mut prev_sign = false;
    let mut emitted_hashes = [0u32; 16];
    let mut emitted_cnt = 0usize;

    let mut push_role = |role: &[u8], ws: &mut Workspace, out_len: &mut usize| {
        let h = tag_hash_lower(role);
        for k in 0..emitted_cnt {
            if emitted_hashes[k] == h {
                return;
            }
        }
        if emitted_cnt < 16 {
            emitted_hashes[emitted_cnt] = h;
            emitted_cnt += 1;
        }
        let need = role.len() + 1 + if *out_len > 0 { 1 } else { 0 };
        if *out_len + need > MAX_FROM_CHARS {
            return;
        }
        if *out_len > 0 {
            ws.from_chars[*out_len] = ' ';
            *out_len += 1;
        }
        ws.from_chars[*out_len] = '@';
        *out_len += 1;
        for &b in role {
            ws.from_chars[*out_len] = b as char;
            *out_len += 1;
        }
    };

    while i < bytes.len() {
        while i < bytes.len() && !bytes[i].is_ascii_alphanumeric() {
            i += 1;
        }
        let s = i;
        while i < bytes.len() && bytes[i].is_ascii_alphanumeric() {
            i += 1;
        }
        if i <= s {
            break;
        }
        let tlen = (i - s).min(24);
        let mut buf = [0u8; 24];
        for k in 0..tlen {
            let b = bytes[s + k];
            buf[k] = if b.is_ascii_uppercase() { b + 32 } else { b };
        }
        let tok = &buf[..tlen];
        if tok == b"example" || (tok.len() >= 8 && tok.iter().all(|b| b.is_ascii_hexdigit())) {
            prev_no = false;
            prev_sign = false;
            continue;
        }
        if prev_no && tok == b"reply" {
            push_role(b"noreply", ws, &mut out_len);
            prev_no = false;
            prev_sign = false;
            continue;
        }
        if prev_sign && tok == b"in" {
            push_role(b"signin", ws, &mut out_len);
            prev_no = false;
            prev_sign = false;
            continue;
        }
        if is_sender_role(tok) {
            push_role(tok, ws, &mut out_len);
        }
        prev_no = tok == b"no";
        prev_sign = tok == b"sign";
    }
    ws.from_len = out_len;
}

pub fn is_same_lower(chars: &[char], pat_lower: &[u8]) -> bool {
    if chars.len() != pat_lower.len() {
        return false;
    }
    for i in 0..pat_lower.len() {
        let lc = ascii_lower(chars[i]);
        if !lc.is_ascii() || (lc as u8) != pat_lower[i] {
            return false;
        }
    }
    true
}

pub fn is_alnum_char(c: char) -> bool {
    is_ascii_alnum(c)
}

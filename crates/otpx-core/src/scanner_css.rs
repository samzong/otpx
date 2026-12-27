use crate::scanner::{
    CODE_TAG_NONE, FLAG_BOLD, FLAG_LARGE_FONT, FLAG_LETTER_SPACE, FLAG_LINK, FLAG_MONO,
    FLAG_XLARGE_FONT, MAX_HIDDEN_CLASSES,
};

#[derive(Clone, Copy)]
pub(crate) struct StackFrame {
    pub(crate) tag_hash: u32,
    pub(crate) flags: u8,
    pub(crate) hidden: bool,
    pub(crate) font_px: f32,
    pub(crate) is_block: bool,
    pub(crate) code_tag: u8,
    pub(crate) code_start: u16,
    pub(crate) first_block: usize,
    pub(crate) column: usize,
    pub(crate) headers: [u16; 16],
}

impl StackFrame {
    pub(crate) const EMPTY: Self = Self {
        tag_hash: 0,
        flags: 0,
        hidden: false,
        font_px: 16.0,
        is_block: false,
        code_tag: CODE_TAG_NONE,
        code_start: 0,
        first_block: 0,
        column: 0,
        headers: [0; 16],
    };
}

pub(crate) fn tag_hash_lower(bytes: &[u8]) -> u32 {
    let mut h: u32 = 0x811c_9dc5;
    for &b in bytes {
        let lb = if b.is_ascii_uppercase() { b + 32 } else { b };
        h = (h ^ lb as u32).wrapping_mul(0x0100_0193);
    }
    h
}

pub(crate) fn eq_ignore_ascii_case(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    for i in 0..a.len() {
        let x = if a[i].is_ascii_uppercase() { a[i] + 32 } else { a[i] };
        let y = if b[i].is_ascii_uppercase() { b[i] + 32 } else { b[i] };
        if x != y {
            return false;
        }
    }
    true
}

pub(crate) fn contains_ignore_case(haystack: &[u8], needle: &[u8]) -> bool {
    if needle.is_empty() || needle.len() > haystack.len() {
        return false;
    }
    let last = haystack.len() - needle.len();
    for i in 0..=last {
        if eq_ignore_ascii_case(&haystack[i..i + needle.len()], needle) {
            return true;
        }
    }
    false
}

pub(crate) fn is_void_tag(name: &[u8]) -> bool {
    matches!(
        name,
        b"br" | b"hr" | b"img" | b"meta" | b"link" | b"input" | b"area" | b"base" | b"col"
            | b"embed" | b"param" | b"source" | b"track" | b"wbr" | b"o:p"
    )
}

pub(crate) fn is_block_tag(name: &[u8]) -> bool {
    matches!(
        name,
        b"div" | b"p" | b"td" | b"th" | b"tr" | b"li" | b"ul" | b"ol" | b"h1" | b"h2" | b"h3"
            | b"h4" | b"h5" | b"h6" | b"br" | b"hr" | b"table" | b"thead" | b"tbody" | b"tfoot"
            | b"section" | b"article" | b"header" | b"footer" | b"pre" | b"center" | b"blockquote"
            | b"dd" | b"dt" | b"dl" | b"caption"
    )
}

pub(crate) fn is_xml_ns_tag(name: &[u8]) -> bool {
    if name == b"o:p" {
        return false;
    }
    name.contains(&b':')
}

pub(crate) fn is_hidden_tag(name: &[u8]) -> bool {
    is_xml_ns_tag(name)
        || matches!(
            name,
            b"script"
                | b"style"
                | b"head"
                | b"title"
                | b"template"
                | b"svg"
                | b"xml"
                | b"noscript"
                | b"iframe"
                | b"object"
                | b"canvas"
                | b"math"
        )
}

pub(crate) fn decode_entity(raw: &[u8]) -> Option<(char, bool)> {
    if raw.is_empty() {
        return None;
    }
    if raw[0] == b'#' {
        if raw.len() >= 2 && (raw[1] == b'x' || raw[1] == b'X') {
            let mut val: u32 = 0;
            if raw.len() == 2 || raw.len() > 10 {
                return None;
            }
            for &b in &raw[2..] {
                let d = match b {
                    b'0'..=b'9' => (b - b'0') as u32,
                    b'a'..=b'f' => (b - b'a' + 10) as u32,
                    b'A'..=b'F' => (b - b'A' + 10) as u32,
                    _ => return None,
                };
                val = val.checked_mul(16)?.checked_add(d)?;
            }
            let c = char::from_u32(val)?;
            return Some((c, true));
        } else {
            let mut val: u32 = 0;
            if raw.len() == 1 || raw.len() > 9 {
                return None;
            }
            for &b in &raw[1..] {
                let d = match b {
                    b'0'..=b'9' => (b - b'0') as u32,
                    _ => return None,
                };
                val = val.checked_mul(10)?.checked_add(d)?;
            }
            let c = char::from_u32(val)?;
            return Some((c, true));
        }
    }
    if [b"nbsp".as_slice(), b"ensp", b"emsp", b"thinsp"].iter().any(|s| raw.eq_ignore_ascii_case(s)) {
        Some((' ', true))
    } else if eq_ignore_ascii_case(raw, b"amp") {
        Some(('&', true))
    } else if eq_ignore_ascii_case(raw, b"lt") {
        Some(('<', true))
    } else if eq_ignore_ascii_case(raw, b"gt") {
        Some(('>', true))
    } else if eq_ignore_ascii_case(raw, b"quot") {
        Some(('"', true))
    } else if eq_ignore_ascii_case(raw, b"apos") {
        Some(('\'', true))
    } else if eq_ignore_ascii_case(raw, b"copy") {
        Some(('©', true))
    } else if eq_ignore_ascii_case(raw, b"reg") {
        Some(('®', true))
    } else if eq_ignore_ascii_case(raw, b"trade") {
        Some(('™', true))
    } else if eq_ignore_ascii_case(raw, b"ndash") || eq_ignore_ascii_case(raw, b"mdash") {
        Some(('-', true))
    } else if eq_ignore_ascii_case(raw, b"hellip") {
        Some(('…', true))
    } else if eq_ignore_ascii_case(raw, b"lsquo") || eq_ignore_ascii_case(raw, b"rsquo") {
        Some(('\'', true))
    } else if eq_ignore_ascii_case(raw, b"ldquo") || eq_ignore_ascii_case(raw, b"rdquo") {
        Some(('"', true))
    } else if eq_ignore_ascii_case(raw, b"bull") {
        Some(('•', true))
    } else if eq_ignore_ascii_case(raw, b"zwnj")
        || eq_ignore_ascii_case(raw, b"zwj")
        || eq_ignore_ascii_case(raw, b"shy")
        || eq_ignore_ascii_case(raw, b"lrm")
        || eq_ignore_ascii_case(raw, b"rlm")
    {
        Some(('\u{200B}', true))
    } else if eq_ignore_ascii_case(raw, b"eacute") {
        Some(('é', true))
    } else {
        None
    }
}

fn parse_css_number(val: &[u8]) -> Option<(f32, &[u8], &[u8])> {
    let mut i = 0;
    while i < val.len() && (val[i] == b' ' || val[i] == b'\t') {
        i += 1;
    }
    let neg = if i < val.len() && val[i] == b'-' {
        i += 1;
        true
    } else if i < val.len() && val[i] == b'+' {
        i += 1;
        false
    } else {
        false
    };
    let start = i;
    let mut int_part: f32 = 0.0;
    let mut saw_digit = false;
    while i < val.len() && val[i].is_ascii_digit() {
        int_part = int_part * 10.0 + (val[i] - b'0') as f32;
        i += 1;
        saw_digit = true;
    }
    let mut frac_part: f32 = 0.0;
    let mut frac_scale: f32 = 0.1;
    if i < val.len() && val[i] == b'.' {
        i += 1;
        while i < val.len() && val[i].is_ascii_digit() {
            frac_part += (val[i] - b'0') as f32 * frac_scale;
            frac_scale *= 0.1;
            i += 1;
            saw_digit = true;
        }
    }
    if !saw_digit || i == start {
        return None;
    }
    let mut num = int_part + frac_part;
    if neg {
        num = -num;
    }
    let ustart = i;
    while i < val.len() && (val[i].is_ascii_alphabetic() || val[i] == b'%') {
        i += 1;
    }
    Some((num, &val[ustart..i], &val[i..]))
}

fn split_css(input: &[u8], delimiter: u8) -> (&[u8], Option<&[u8]>) {
    let mut end = 0;
    let mut i = 0;
    while i < input.len() {
        if input[i] == delimiter {
            return (&input[..end], Some(trim_css_start(&input[i + 1..])));
        }
        if input[i..].starts_with(b"/*") {
            let Some(len) = input[i + 2..].windows(2).position(|pair| pair == b"*/") else {
                break;
            };
            i += len + 4;
            continue;
        }
        if !input[i].is_ascii_whitespace() {
            end = i + 1;
        }
        i += 1;
    }
    (&input[..end], None)
}

fn trim_css_start(mut value: &[u8]) -> &[u8] {
    value = trim_ascii(value);
    while let Some(rest) = value.strip_prefix(b"/*") {
        let Some(end) = rest.windows(2).position(|pair| pair == b"*/") else {
            return &[];
        };
        value = trim_ascii(&rest[end + 2..]);
    }
    value
}

fn font_pixels(value: &[u8], parent: f32) -> Option<f32> {
    let (size, unit, rest) = parse_css_number(value)?;
    if size < 0.0 || !rest.is_empty() {
        return None;
    }
    let scale = if unit.eq_ignore_ascii_case(b"px") || (unit.is_empty() && size == 0.0) {
        1.0
    } else if unit.eq_ignore_ascii_case(b"pt") {
        4.0 / 3.0
    } else if unit.eq_ignore_ascii_case(b"em") {
        parent
    } else if unit.eq_ignore_ascii_case(b"rem") {
        16.0
    } else if unit == b"%" {
        parent / 100.0
    } else {
        return None;
    };
    Some(size * scale)
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub(crate) enum FontPriority {
    #[default]
    Unset,
    Normal,
    Important,
}

#[derive(Clone, Copy, PartialEq, Default)]
pub(crate) struct HiddenClass {
    hash: u32,
    subtree: bool,
    font: FontPriority,
}

fn apply_style_attr(style_val: &[u8], flags: &mut u8, hidden: &mut bool, font_px: &mut f32) -> FontPriority {
    let parent = *font_px;
    let mut font = FontPriority::Unset;
    let mut rest = Some(trim_css_start(style_val));
    while let Some(style) = rest {
        let (decl, next) = split_css(style, b';');
        rest = next;
        let (prop, Some(val)) = split_css(decl, b':') else {
            continue;
        };
        if eq_ignore_ascii_case(prop, b"display") {
            let v = first_token(val);
            if eq_ignore_ascii_case(v, b"none") {
                *hidden = true;
            }
        } else if eq_ignore_ascii_case(prop, b"visibility") {
            let v = first_token(val);
            if eq_ignore_ascii_case(v, b"hidden") {
                *hidden = true;
            }
        } else if eq_ignore_ascii_case(prop, b"opacity") {
            if let Some((n, _, _)) = parse_css_number(val) {
                if n < 0.05 && n >= 0.0 {
                    *hidden = true;
                }
            }
        } else if eq_ignore_ascii_case(prop, b"height") || eq_ignore_ascii_case(prop, b"max-height") {
            if let Some((n, _, _)) = parse_css_number(val) {
                if n == 0.0 && !contains_ignore_case(val, b"none") && !contains_ignore_case(val, b"auto") {
                    *hidden = true;
                }
            }
        } else if eq_ignore_ascii_case(prop, b"color") {
            if eq_ignore_ascii_case(first_token(val), b"transparent") {
                *hidden = true;
            }
        } else if eq_ignore_ascii_case(prop, b"left") || eq_ignore_ascii_case(prop, b"text-indent") {
            if let Some((n, _, _)) = parse_css_number(val) {
                if n <= -1000.0 {
                    *hidden = true;
                }
            }
        } else if prop.eq_ignore_ascii_case(b"font") || prop.eq_ignore_ascii_case(b"font-size") {
            let (value, suffix) = split_css(val, b'!');
            let priority = match suffix {
                Some(p) if p.eq_ignore_ascii_case(b"important") => FontPriority::Important,
                Some(_) => continue,
                None => FontPriority::Normal,
            };
            if priority < font {
                continue;
            }
            let mut pixels = None;
            if prop.eq_ignore_ascii_case(b"font-size") {
                pixels = font_pixels(value, parent);
            } else {
                for token in value.split(|b| b.is_ascii_whitespace()) {
                    if token.eq_ignore_ascii_case(b"bold") || token.eq_ignore_ascii_case(b"bolder")
                        || matches!(token, b"600" | b"700" | b"800" | b"900")
                    {
                        *flags |= FLAG_BOLD;
                    } else if contains_ignore_case(token, b"mono") || contains_ignore_case(token, b"courier") {
                        *flags |= FLAG_MONO;
                    } else if pixels.is_none() {
                        pixels = font_pixels(token.split(|&b| b == b'/').next().unwrap_or_default(), parent);
                    }
                }
            }
            if let Some(px) = pixels {
                font = priority;
                *font_px = px;
                if px >= 20.0 {
                    *flags |= FLAG_LARGE_FONT;
                }
                if px >= 26.0 {
                    *flags |= FLAG_XLARGE_FONT;
                }
            }
        } else if eq_ignore_ascii_case(prop, b"letter-spacing") {
            if let Some((n, unit, _)) = parse_css_number(val) {
                let px = if eq_ignore_ascii_case(unit, b"em") || eq_ignore_ascii_case(unit, b"rem") {
                    n * 16.0
                } else if eq_ignore_ascii_case(unit, b"pt") {
                    n * 1.333
                } else {
                    n
                };
                if px > 1.0 {
                    *flags |= FLAG_LETTER_SPACE;
                }
            }
        } else if eq_ignore_ascii_case(prop, b"font-weight") {
            let v = first_token(val);
            if eq_ignore_ascii_case(v, b"bold") || eq_ignore_ascii_case(v, b"bolder") {
                *flags |= FLAG_BOLD;
            } else if let Some((n, _, _)) = parse_css_number(v) {
                if n >= 600.0 {
                    *flags |= FLAG_BOLD;
                }
            }
        } else if eq_ignore_ascii_case(prop, b"font-family") {
            if contains_ignore_case(val, b"mono")
                || contains_ignore_case(val, b"courier")
                || contains_ignore_case(val, b"consolas")
                || contains_ignore_case(val, b"menlo")
                || contains_ignore_case(val, b"monaco")
                || contains_ignore_case(val, b"fira code")
                || contains_ignore_case(val, b"source code")
            {
                *flags |= FLAG_MONO;
            }
        }
    }
    font
}

pub(crate) fn trim_ascii(s: &[u8]) -> &[u8] {
    let mut a = 0;
    let mut b = s.len();
    while a < b && (s[a] == b' ' || s[a] == b'\t' || s[a] == b'\r' || s[a] == b'\n') {
        a += 1;
    }
    while b > a && (s[b - 1] == b' ' || s[b - 1] == b'\t' || s[b - 1] == b'\r' || s[b - 1] == b'\n') {
        b -= 1;
    }
    &s[a..b]
}

pub(crate) fn first_token(s: &[u8]) -> &[u8] {
    let mut i = 0;
    while i < s.len() && s[i] != b' ' && s[i] != b'\t' && s[i] != b'!' {
        i += 1;
    }
    &s[..i]
}

pub(crate) fn collect_hidden_css_classes(css: &[u8], out: &mut [HiddenClass; MAX_HIDDEN_CLASSES], count: &mut usize) {
    let mut i = 0;
    let n = css.len();
    while i < n && *count < MAX_HIDDEN_CLASSES {
        let Some(lb_rel) = css[i..].iter().position(|&b| b == b'{') else {
            break;
        };
        let sel = trim_ascii(&css[i..i + lb_rel]);
        let body_start = i + lb_rel + 1;
        let Some(rb_rel) = css[body_start..].iter().position(|&b| b == b'}') else {
            break;
        };
        let decls = &css[body_start..body_start + rb_rel];
        i = body_start + rb_rel + 1;
        let mut st_flags = 0u8;
        let mut st_hidden = false;
        let mut font_px = 16.0;
        let font = apply_style_attr(decls, &mut st_flags, &mut st_hidden, &mut font_px);
        if !st_hidden && font_px >= 2.0 {
            continue;
        }
        for part in sel.split(|&b| b == b',') {
            let p = trim_ascii(part);
            if p.len() >= 2
                && p[0] == b'.'
                && p[1..].iter().all(|&b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
            {
                let h = HiddenClass { hash: tag_hash_lower(&p[1..]), subtree: st_hidden, font };
                if *count < MAX_HIDDEN_CLASSES && !out[..*count].contains(&h) {
                    out[*count] = h;
                    *count += 1;
                }
            }
        }
    }
}

pub(crate) fn parse_tag_attrs(
    attr_bytes: &[u8],
    tag_name: &[u8],
    flags: &mut u8,
    hidden: &mut bool,
    font_px: &mut f32,
    hidden_classes: &[HiddenClass],
) -> bool {
    let mut i = 0;
    let n = attr_bytes.len();
    let mut class_font = FontPriority::Unset;
    let mut inline = None;
    while i < n {
        while i < n && (attr_bytes[i].is_ascii_whitespace() || attr_bytes[i] == b'/') {
            i += 1;
        }
        if i >= n {
            break;
        }
        let name_start = i;
        while i < n && !attr_bytes[i].is_ascii_whitespace() && attr_bytes[i] != b'=' && attr_bytes[i] != b'/' {
            i += 1;
        }
        let aname = &attr_bytes[name_start..i];
        while i < n && attr_bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if i >= n || attr_bytes[i] != b'=' {
            if eq_ignore_ascii_case(aname, b"hidden") {
                *hidden = true;
            }
            continue;
        }
        i += 1;
        while i < n && attr_bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if i >= n {
            break;
        }
        let val = if attr_bytes[i] == b'"' || attr_bytes[i] == b'\'' {
            let q = attr_bytes[i];
            i += 1;
            let vs = i;
            while i < n && attr_bytes[i] != q {
                i += 1;
            }
            let slice = &attr_bytes[vs..i];
            if i < n {
                i += 1;
            }
            slice
        } else {
            let vs = i;
            while i < n && !attr_bytes[i].is_ascii_whitespace() {
                i += 1;
            }
            &attr_bytes[vs..i]
        };
        if eq_ignore_ascii_case(aname, b"id")
            && (val.eq_ignore_ascii_case(b"divRplyFwdMsg") || val.eq_ignore_ascii_case(b"appendonsend"))
        {
            return true;
        }
        if eq_ignore_ascii_case(aname, b"style") {
            inline = Some(val);
        } else if eq_ignore_ascii_case(aname, b"class") {
            if contains_ignore_case(val, b"gmail_quote")
                || contains_ignore_case(val, b"gmail_signature")
                || contains_ignore_case(val, b"moz-cite-prefix")
                || contains_ignore_case(val, b"divrplyfwdmsg")
                || contains_ignore_case(val, b"yahoo_quoted")
                || contains_ignore_case(val, b"preheader")
                || contains_ignore_case(val, b"preview-text")
            {
                *hidden = true;
            }
            for cls in val.split(|&b| b.is_ascii_whitespace()) {
                let hash = tag_hash_lower(cls);
                for class in hidden_classes {
                    if class.hash == hash {
                        *hidden |= class.subtree;
                        class_font = class_font.max(class.font);
                    }
                }
            }
        } else if eq_ignore_ascii_case(aname, b"href") && eq_ignore_ascii_case(tag_name, b"a") {
            *flags |= FLAG_LINK;
        } else if eq_ignore_ascii_case(aname, b"hidden") {
            *hidden = true;
        } else if eq_ignore_ascii_case(aname, b"aria-hidden") && eq_ignore_ascii_case(val, b"true") {
            *hidden = true;
        } else if eq_ignore_ascii_case(aname, b"size") && eq_ignore_ascii_case(tag_name, b"font") {
            let v = trim_ascii(val);
            if matches!(v, b"5" | b"6" | b"7" | b"+2" | b"+3" | b"+4") {
                *flags |= FLAG_LARGE_FONT;
            }
            if matches!(v, b"6" | b"7" | b"+3" | b"+4") {
                *flags |= FLAG_XLARGE_FONT;
            }
        }
    }
    let font = inline.map_or(FontPriority::Unset, |val| apply_style_attr(val, flags, hidden, font_px));
    if class_font > font {
        *font_px = 0.0;
    }
    false
}

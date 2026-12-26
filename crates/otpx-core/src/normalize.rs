pub fn normalize_scalar(c: char) -> Option<char> {
    let v = c as u32;
    match v {
        0x00AD | 0x034F | 0x061C | 0x180E | 0x200B..=0x200F | 0x202A..=0x202E | 0x2060..=0x206F | 0xFEFF => None,
        0x00A0 | 0x1680 | 0x2000..=0x200A | 0x202F | 0x205F | 0x3000 => Some(' '),
        0x2010..=0x2015 | 0x2212 | 0xFE58 | 0xFE63 | 0xFF0D => Some('-'),
        0x2018 | 0x2019 | 0xFF07 => Some('\''),
        0x201C | 0x201D | 0xFF02 => Some('"'),
        0x3002 | 0xFF0E => Some('.'),
        0xFF01..=0xFF5E => char::from_u32(v - 0xFEE0),
        0x1D7CE..=0x1D7FF => char::from_u32(b'0' as u32 + ((v - 0x1D7CE) % 10)),
        0x1D400..=0x1D6A3 => map_math_letter(v),
        _ => Some(c),
    }
}

fn map_math_letter(v: u32) -> Option<char> {
    let offset = v - 0x1D400;
    let block = offset / 26;
    let idx = offset % 26;
    match block {
        0 | 2 | 4 | 6 | 8 | 10 | 12 | 14 | 16 | 18 | 20 | 22 | 24 => char::from_u32(b'A' as u32 + idx),
        1 | 3 | 5 | 7 | 9 | 11 | 13 | 15 | 17 | 19 | 21 | 23 | 25 => char::from_u32(b'a' as u32 + idx),
        _ => char::from_u32(v),
    }
}

#[inline]
pub fn ascii_lower(c: char) -> char {
    if c.is_ascii_uppercase() {
        (c as u8 + 32) as char
    } else {
        c
    }
}

#[inline]
pub fn is_ascii_digit(c: char) -> bool {
    matches!(c, '0'..='9')
}

#[inline]
pub fn is_ascii_upper(c: char) -> bool {
    matches!(c, 'A'..='Z')
}

#[inline]
pub fn is_ascii_lower(c: char) -> bool {
    matches!(c, 'a'..='z')
}

#[inline]
pub fn is_ascii_alpha(c: char) -> bool {
    is_ascii_upper(c) || is_ascii_lower(c)
}

#[inline]
pub fn is_ascii_alnum(c: char) -> bool {
    is_ascii_alpha(c) || is_ascii_digit(c)
}

#[inline]
pub fn is_ascii_hex(c: char) -> bool {
    is_ascii_digit(c) || matches!(c, 'a'..='f' | 'A'..='F')
}

#[inline]
pub fn is_ws(c: char) -> bool {
    matches!(c, ' ' | '\t' | '\n' | '\r' | '\x0C' | '\x0B')
}

#[inline]
pub fn is_inline_ws(c: char) -> bool {
    matches!(c, ' ' | '\t' | '\x0C' | '\x0B')
}

#[inline]
pub fn is_punct_or_ws(c: char) -> bool {
    is_ws(c) || c.is_ascii_punctuation() || matches!(
        c as u32,
        0x3001 | 0x3002 | 0xFF1A | 0xFF1B | 0xFF0C | 0x2018..=0x201F | 0x2022 | 0x2026 | 0x00B7
    )
}

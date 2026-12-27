use super::{parse_style, split_css, trim_ascii, trim_css_start, Font};

fn class_name(selector: &[u8]) -> Option<&[u8]> {
    let name = trim_ascii(selector).strip_prefix(b".")?;
    if name.first()?.is_ascii_digit() || !name.iter().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_')) {
        return None;
    }
    Some(name)
}

const MAX_CLASS_RULES: usize = 64;
const HIDDEN_RESERVE: usize = 16;

#[derive(Clone, Copy, Default, PartialEq)]
struct ClassRule<'a> {
    name: &'a [u8],
    subtree: bool,
    font: Option<Font>,
    can_restore: bool,
}

pub(crate) struct ClassRules<'a> {
    rules: [ClassRule<'a>; MAX_CLASS_RULES],
    len: usize,
    overflow: bool,
}

impl<'a> ClassRules<'a> {
    pub(crate) fn new() -> Self {
        Self { rules: [ClassRule::default(); MAX_CLASS_RULES], len: 0, overflow: false }
    }

    pub(crate) fn collect(&mut self, css: &'a [u8], unconditional: bool) {
        let mut rest = trim_css_start(css);
        while let (mut selectors, Some(body)) = split_css(rest, b'{') {
            let (decls, Some(next)) = split_css(body, b'}') else {
                break;
            };
            rest = next;
            while let (_, Some(after)) = split_css(selectors, b';') {
                selectors = after;
            }
            if selectors.starts_with(b"@") {
                continue;
            }
            let nested = split_css(decls, b'{').1.is_some();
            let mut subtree = false;
            let font = parse_style(decls, &mut 0, &mut subtree);
            if !subtree && font.is_none() {
                continue;
            }
            let suppresses = subtree || font.is_some_and(|f| f.size.pixels(16.0) < 2.0);
            let parts = selectors.split(|&b| b == b',');
            let can_restore = unconditional && !nested && parts.clone().all(|part| class_name(part).is_some());
            if !suppresses && !can_restore {
                continue;
            }
            for part in parts {
                let Some(name) = class_name(part) else {
                    continue;
                };
                let rule = ClassRule { name, subtree, font, can_restore };
                let active = &mut self.rules[..self.len];
                if let Some(index) = active.iter().position(|r| *r == rule) {
                    active[index..].rotate_left(1);
                    continue;
                }
                if self.len == MAX_CLASS_RULES || (!suppresses && self.len >= MAX_CLASS_RULES - HIDDEN_RESERVE) {
                    self.overflow = true;
                    continue;
                }
                self.rules[self.len] = rule;
                self.len += 1;
            }
        }
    }

    pub(super) fn apply(
        &self,
        names: &[u8],
        parent: f32,
        hidden: &mut bool,
        cascade: &mut FontCascade,
    ) {
        for name in names.split(|&b| b.is_ascii_whitespace()) {
            for (index, rule) in self.rules[..self.len].iter().enumerate() {
                if !rule.name.eq_ignore_ascii_case(name) {
                    continue;
                }
                *hidden |= rule.subtree;
                if let Some(font) = rule.font {
                    let px = font.size.pixels(parent);
                    if px >= 2.0 && (self.overflow || !rule.can_restore || rule.name != name) {
                        continue;
                    }
                    cascade.consider(font.important, index, px);
                }
            }
        }
    }
}

#[derive(Default)]
pub(super) struct FontCascade {
    priority: (bool, usize),
    pixels: Option<f32>,
}

impl FontCascade {
    fn consider(&mut self, important: bool, order: usize, px: f32) {
        let priority = (important, order);
        if priority >= self.priority {
            self.priority = priority;
            self.pixels = Some(px);
        }
    }

    pub(super) fn resolve(mut self, inline: Option<Font>, parent: f32) -> Option<f32> {
        if let Some(font) = inline {
            self.consider(font.important, MAX_CLASS_RULES, font.size.pixels(parent));
        }
        self.pixels
    }
}

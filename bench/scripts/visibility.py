from __future__ import annotations

import re

from bs4 import BeautifulSoup, NavigableString, Tag

NON_VISIBLE_TAGS = {"script", "style", "head", "title", "template", "xml", "svg", "noscript", "blockquote"}
CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
HIDDEN_STYLE = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?)\s*(?:!important\s*)?(?:;|$)",
    re.I,
)
FONT_SIZE = re.compile(
    r"(?:^|;)\s*font-size\s*:\s*(\d*\.?\d+)(px|pt|em|rem|%)?\s*(!important)?\s*(?=;|$)",
    re.I,
)


def font_pixels(style: str, parent: float) -> float:
    pixels = parent
    important = False
    for match in FONT_SIZE.finditer(CSS_COMMENT.sub(" ", style)):
        value, unit, priority = match.groups()
        if important and not priority:
            continue
        size = float(value)
        if size and not unit:
            continue
        scale = {"pt": 4 / 3, "em": parent, "%": parent / 100, "rem": 16}
        pixels = size * scale.get((unit or "").lower(), 1)
        important = bool(priority)
    return pixels


def visible_strings(tag: Tag, parent: float):
    style = tag.get("style") or ""
    classes = " ".join(tag.get("class") or []).lower()
    if tag.name in NON_VISIBLE_TAGS or "gmail_quote" in classes or "otpbench-quote" in classes:
        return
    if tag.has_attr("hidden") or tag.get("aria-hidden") == "true" or HIDDEN_STYLE.search(style):
        return
    pixels = font_pixels(style, parent)
    for child in tag.children:
        if isinstance(child, Tag):
            yield from visible_strings(child, pixels)
        elif type(child) is NavigableString and pixels >= 2 and child.strip():
            yield child.strip()


def extract_visible_text(body: str, is_html: bool) -> str:
    if not is_html:
        return "\n".join(line for line in body.splitlines() if not line.lstrip().startswith(">"))
    return " ".join(visible_strings(BeautifulSoup(body, "html.parser"), 16))

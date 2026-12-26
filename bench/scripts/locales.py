from __future__ import annotations

from locale_aliases import LANGUAGES, LOCALE_ALIASES, normalize_lang
from locales_negative_a import NEG_PHRASES_A
from locales_negative_b import NEG_PHRASES_B
from locales_positive import OTP_PHRASES, get_otp_phrases

NEG_PHRASES: dict[str, dict[str, str]] = {**NEG_PHRASES_A, **NEG_PHRASES_B}


def get_neg_phrases(lang: str) -> dict[str, str]:
    return NEG_PHRASES.get(lang, NEG_PHRASES["en"])


__all__ = [
    "LANGUAGES",
    "LOCALE_ALIASES",
    "NEG_PHRASES",
    "OTP_PHRASES",
    "get_neg_phrases",
    "get_otp_phrases",
    "normalize_lang",
]

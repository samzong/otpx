from __future__ import annotations

LANGUAGES: tuple[str, ...] = (
    "en", "zh-CN", "zh-TW", "ja", "ko", "de", "fr", "es", "pt-BR", "it",
    "nl", "ru", "pl", "tr", "ar", "he", "hi", "vi", "th", "id",
    "sv", "da", "no", "fi", "cs", "sk", "uk", "ro", "hu", "el",
)

LOCALE_ALIASES: dict[str, str] = {
    "en": "en", "en_us": "en", "en-us": "en", "en_gb": "en", "en-gb": "en",
    "zh": "zh-CN", "zh_cn": "zh-CN", "zh-cn": "zh-CN", "zh_hans": "zh-CN", "zh-hans": "zh-CN",
    "zh_tw": "zh-TW", "zh-tw": "zh-TW", "zh_hant": "zh-TW", "zh-hant": "zh-TW", "zh_hk": "zh-TW",
    "ja": "ja", "ja_jp": "ja", "ja-jp": "ja",
    "ko": "ko", "ko_kr": "ko", "ko-kr": "ko",
    "de": "de", "de_de": "de", "de-de": "de", "de_at": "de", "de_ch": "de",
    "fr": "fr", "fr_fr": "fr", "fr-fr": "fr", "fr_ca": "fr",
    "es": "es", "es_es": "es", "es-es": "es",
    "pt": "pt-BR", "pt_br": "pt-BR", "pt-br": "pt-BR", "pt_pt": "pt-BR", "pt-pt": "pt-BR",
    "it": "it", "it_it": "it", "it-it": "it",
    "nl": "nl", "nl_nl": "nl", "nl-nl": "nl",
    "ru": "ru", "ru_ru": "ru", "ru-ru": "ru",
    "pl": "pl", "pl_pl": "pl", "pl-pl": "pl",
    "tr": "tr", "tr_tr": "tr", "tr-tr": "tr",
    "ar": "ar", "ar_ma": "ar", "ar-ma": "ar",
    "he": "he", "iw": "he",
    "hi": "hi", "hi_in": "hi",
    "vi": "vi", "vi_vn": "vi",
    "th": "th", "th_th": "th",
    "id": "id", "id_id": "id", "id-id": "id",
    "sv": "sv", "sv_se": "sv", "sv-se": "sv",
    "da": "da", "da_dk": "da",
    "no": "no", "nb": "no", "nn": "no", "nb_no": "no",
    "fi": "fi", "fi_fi": "fi", "fi-fi": "fi",
    "cs": "cs", "cs_cz": "cs", "cs-cz": "cs", "cz": "cs",
    "sk": "sk", "sk_sk": "sk",
    "uk": "uk", "uk_ua": "uk", "uk-ua": "uk", "ua": "uk",
    "ro": "ro", "ro_ro": "ro",
    "hu": "hu", "hu_hu": "hu", "hu-hu": "hu",
    "el": "el", "el_gr": "el", "el-gr": "el",
}


def normalize_lang(raw: str) -> str | None:
    key = raw.strip().lower().replace("-", "_")
    return LOCALE_ALIASES.get(key) or LOCALE_ALIASES.get(key.replace("_", "-"))

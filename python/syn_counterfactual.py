import random

from syn_helpers import BRANDS, Sample, rand_digits


LABELS = {
    "en": ("Verification code", "Request ID", "card ending in", "seconds", "Previous code {old} has expired"),
    "zh_cn": ("验证码", "请求编号", "卡号尾数", "秒", "上次的验证码 {old} 已失效"),
    "zh_tw": ("驗證碼", "請求編號", "卡號末四碼", "秒", "上次的驗證碼 {old} 已過期"),
    "ja": ("確認コード", "リクエスト番号", "カード下4桁", "秒", "前のコード {old} は期限切れです"),
    "ko": ("인증 코드", "요청 번호", "카드 끝자리", "초", "이전 코드 {old} 만료"),
    "de": ("Bestätigungscode", "Anfragenummer", "Kartenende", "Sekunden", "Der alte Code {old} ist abgelaufen"),
    "fr": ("Code de vérification", "Référence", "carte se terminant par", "secondes", "Le code précédent {old} a expiré"),
    "es": ("Código de verificación", "Solicitud", "tarjeta terminada en", "segundos", "El código anterior {old} caducó"),
    "pt": ("Código de verificação", "Referência", "cartão final", "segundos", "O código anterior {old} expirou"),
    "it": ("Codice di verifica", "Richiesta", "carta che termina con", "secondi", "Il codice precedente {old} è scaduto"),
    "ru": ("Код подтверждения", "Номер заявки", "Карта", "секунд", "Предыдущий код {old} истёк"),
    "ar": ("رمز التحقق", "رقم الطلب", "بطاقة تنتهي بـ", "ثانية", "انتهت صلاحية الرمز السابق {old}"),
    "hi": ("सत्यापन कोड", "अनुरोध संख्या", "कार्ड के आखिरी अंक", "सेकंड", "पिछला कोड {old} समाप्त हो गया"),
    "id": ("Kode verifikasi", "Nomor permintaan", "kartu berakhiran", "detik", "Kode lama {old} kedaluwarsa"),
    "vi": ("Mã xác minh", "Mã yêu cầu", "thẻ kết thúc bằng", "giây", "Mã cũ {old} đã hết hạn"),
    "tr": ("Doğrulama kodu", "Talep numarası", "Kart sonu", "saniye", "Önceki kodun süresi doldu ({old})"),
}


def make_pair(rng: random.Random, index: int) -> list[Sample]:
    brand, domain = rng.choice(BRANDS)
    family = ("card_tail", "ref_table", "expiry_seconds", "expired_code", "reply_old_code")[index % 5]
    languages = [*LABELS, "en", "en", "en", "en"]
    lang = languages[index // 5 % len(languages)]
    cue, ref, card, unit, stale = LABELS[lang]
    gold = rand_digits(rng, rng.choice([4, 6, 6, 6, 8]))
    old = rand_digits(rng, 6)
    while old == gold:
        old = rand_digits(rng, 6)
    subject = f"{brand} {cue}"
    fresh = f"{cue}: {gold}"
    if lang == "ko":
        fresh = f"{brand} 로그인 인증번호는 {gold} 입니다."
    html = family == "ref_table"
    if family == "card_tail":
        tail = rand_digits(rng, 4)
        while tail == gold:
            tail = rand_digits(rng, 4)
        negative = f"{card} {tail}"
        positive = f"{negative} — {fresh}"
        if lang == "en":
            positive = f"The {brand} security code for the {negative} is {gold}. Valid for ten minutes."
            if index % 2:
                positive = f"To confirm your {negative}, use passcode {gold}."
    elif family == "ref_table":
        request = rand_digits(rng, rng.choice([6, 8]))
        while request == gold:
            request = rand_digits(rng, 8)
        if index // (10 * len(languages)) % 2:
            request = f'<a href="https://{domain}/request">{request}</a>'
        cells = [(ref, request), (cue, gold)]
        rng.shuffle(cells)
        horizontal = index // (5 * len(languages)) % 2

        def table(code):
            if code == gold:
                code = f"<code>{gold}</code>"
            entries = [(key, code if key == cue else value) for key, value in cells]
            if horizontal:
                keys = "".join(f"<th>{key}</th>" for key, _ in entries)
                values = "".join(f"<td>{value}</td>" for _, value in entries)
                return f"<table><tr>{keys}</tr><tr>{values}</tr></table>"
            rows = "".join(f"<tr><td>{key}</td><td>{value}</td></tr>" for key, value in entries)
            return f"<table>{rows}</table>"

        positive, negative = table(gold), table("—")
    elif family == "expiry_seconds":
        duration = rng.randrange(1000, 7201)
        while str(duration) == gold:
            duration = rng.randrange(1000, 7201)
        if lang == "en":
            unit = ["seconds", "minutes", "hours", "days", "weeks"][index // 5 % 5]
        timer = f"{duration} {unit}"
        negative = f"{cue}: [••••] ({timer})"
        positive = f"{fresh} ({timer})"
        if lang == "en":
            negative = f"Check the app for your code. Valid for {timer}."
            positive = f"{fresh}. Valid for {timer}."
        if index % 2:
            positive = f"{timer}. {fresh}"
    elif family == "expired_code":
        negative = stale.format(old=old)
        positive = f"{negative}. {fresh}"
    else:
        subject = f"Re: {cue} {old}"
        html = index // (5 * len(languages)) % 2 == 1
        sender, date = {
            "zh_cn": ("发件人", "发送时间"), "zh_tw": ("寄件者", "寄件日期"),
            "de": ("Von", "Gesendet"), "fr": ("De", "Envoyé"),
            "es": ("De", "Enviado"), "ja": ("差出人", "送信日時"),
            "ko": ("보낸 사람", "보낸 날짜"), "pt": ("De", "Enviado"),
            "it": ("Da", "Inviato"), "ru": ("От", "Отправлено"),
            "ar": ("من", "تاريخ الإرسال"), "hi": ("प्रेषक", "दिनांक"),
            "id": ("Dari", "Dikirim"), "vi": ("Từ", "Đã gửi"),
            "tr": ("Kimden", "Gönderildi"), "en": ("From", "Date"),
        }[lang]
        lines = [f"{sender}: {brand}", f"{date}: 2026-01-01", f"{cue}: {old}"]
        if html:
            negative = "".join(f"<div>{line}</div>" for line in lines)
            positive = f"<div>{fresh}</div>{negative}"
        else:
            negative = "\n".join(lines)
            positive = f"{fresh}\n{negative}"

    return [
        Sample(id=f"pair_{index}_{kind}", group=domain, family=family, lang=lang, kind=kind,
               subject=subject, sender=f"security@{domain}", body=body,
               is_html=html, is_complete=True, gold_code=code)
        for kind, body, code in [("pos", positive, gold), ("neg", negative, None)]
    ]

from __future__ import annotations

import random

from syn_helpers import (
    BRANDS, POS_SENDER_LOCAL, Sample, make_noise, rand_alnum_upper, rand_alpha_mixed,
    rand_code, rand_digits, sha_hex, to_fullwidth, wrap_html,
)
from syn_templates import POS_TEMPLATES

def make_special_positive(rng: random.Random, idx: int) -> Sample:
    brand, dom = rng.choice(BRANDS)
    gold, shown, ctype = rand_code(rng)
    m = rng.choice([5, 10, 15])
    mode = rng.choice(["sms_forward", "subject_only", "bilingual_long", "high_k_footer"])

    if mode == "sms_forward":
        area = rand_digits(rng, 3, False)
        p1 = rand_digits(rng, 3, False)
        p2 = rand_digits(rng, 4, False)
        short_num = rand_digits(rng, rng.choice([5, 6]), False)
        subj = rng.choice([
            f"New text message from ({area}) {p1}-{p2}",
            f"Text received from +1 ({area}) {p1}-{p2}",
            f"Google Voice — 收到來自 +1 {area}-{p1}-{p2} 的簡訊",
            f"転送されたSMS",
            f"New text message from {short_num}",
            f"SMS from {short_num}",
        ])
        sms_lang = rng.choices(
            ["zh_cn", "zh_tw", "en", "id", "ja", "ko", "es", "fr", "de", "pt", "vi"],
            weights=[26, 8, 20, 8, 8, 6, 5, 5, 5, 5, 4],
        )[0]
        if sms_lang == "zh_cn":
            msg = rng.choice([
                f"【{brand}】验证码 {shown}，有效期 {m} 分钟，请勿泄露。",
                f"【{brand}】{shown}（登录验证码，{m}分钟内有效，请勿告知他人）",
            ])
        elif sms_lang == "zh_tw":
            msg = rng.choice([
                f"【{brand}】您正在驗證手機號碼。請輸入簡訊驗證碼 {shown} 完成綁定。請勿將此號碼提供給他人。",
                f"【{brand}】登入驗證碼：{shown}，{m}分鐘內有效，請勿轉傳。",
            ])
        elif sms_lang == "id":
            msg = f"[{brand}] Kode OTP untuk masuk ke akun Anda adalah {shown}. Berlaku selama {m} menit. Jangan berikan kepada siapa pun."
        elif sms_lang == "ja":
            msg = rng.choice([
                f"【{brand}】ログイン用の一時番号は {shown} です。{m}分で無効。",
                f"[{brand}] 認証コード: {shown}（{m}分間有効）",
            ])
        elif sms_lang == "ko":
            msg = f"[{brand}] 로그인 일회용 인증번호 {shown}. {m}분 내 입력."
        elif sms_lang == "es":
            msg = f"[{brand}] Tu código de verificación es {shown}. Válido por {m} minutos."
        elif sms_lang == "fr":
            msg = f"[{brand}] Votre code de vérification est {shown}. Valable {m} minutes."
        elif sms_lang == "de":
            msg = f"[{brand}] Ihr Einmalcode lautet {shown}. Gültig für {m} Minuten."
        elif sms_lang == "pt":
            msg = f"[{brand}] Seu código de verificação é {shown}. Válido por {m} minutos."
        elif sms_lang == "vi":
            msg = f"[{brand}] Mã xác minh của bạn là {shown}. Có hiệu lực {m} phút."
        else:
            msg = rng.choice([
                f"{brand}: Your verification code is {shown}. Valid for {m} minutes.",
                f"[{brand}] {shown} is your one-time sign-in code. Expires in {m} minutes.",
            ])
        url1 = f"https://voice.{dom}/u/0/messages?id={rand_digits(rng, 6, False)}&t={sha_hex(rng, 10)}"
        url2 = f"https://voice.{dom}/u/0/settings?uid={rand_digits(rng, 6, False)}&k={rand_alnum_upper(rng, 6)}"
        hdr = rng.choice([
            f"<{url1}>\n",
            f"Google Voice • SMS\nFrom +1 ({area}) {p1}-{p2}\n\n{url1}\n\n",
            "",
        ])
        body = f"{hdr}{msg}\n\nTo respond to this text message, reply to this email or visit:\n{url2}\n{url1}\n"
        return Sample(
            id=f"syn_pos_{idx}", group=dom, family="pos_sms_forward", lang=sms_lang, kind="otp",
            subject=subj, sender=f"{rng.choice(['voice-noreply', 'sms', 'relay'])}@{dom}", body=body,
            is_html=False, is_complete=True, gold_code=gold,
        )

    if mode == "subject_only":
        subj_opts = [
            f"{brand} verification code: {shown}",
            f"Your {brand} login code is {shown}",
            f"【{brand}】验证码：{shown}",
            f"{shown} is your {brand} security code",
        ]
        subj = rng.choice(subj_opts)
        body = rng.choice([
            "",
            "<html><body><img src=\"https://cdn.example/logo.png\" alt=\"logo\"/></body></html>",
            "<html><body><p>Please open this message on your device.</p></body></html>",
        ])
        return Sample(
            id=f"syn_pos_{idx}", group=dom, family="pos_subject_only", lang="en", kind="otp",
            subject=subj, sender=f"noreply@{dom}", body=body,
            is_html=bool(body), is_complete=True, gold_code=gold,
        )

    if mode == "bilingual_long":
        filler = " ".join(
            f"This automated security notice confirms your recent login attempt from a recognized region and describes account safety steps for {brand} users."
            for _ in range(18)
        )
        subj = f"{brand} Security Verification / 安全验证"
        body = (
            f"<html><body><p>{filler}</p>"
            f"<p>Please use the verification code below / 请使用以下验证码完成登录：</p>"
            f"<table><tr><td style=\"font-size:28px;font-weight:700;letter-spacing:6px\">{shown}</td></tr></table>"
            f"<p>Valid for {m} minutes / {m}分钟内有效。</p>"
            f"<p>{make_noise(rng, brand, dom)}</p></body></html>"
        )
        return Sample(
            id=f"syn_pos_{idx}", group=dom, family="pos_bilingual_long", lang="en", kind="otp",
            subject=subj, sender=f"security@{dom}", body=body,
            is_html=True, is_complete=True, gold_code=gold,
        )

    noises = "\n".join(make_noise(rng, brand, dom) for _ in range(rng.randint(5, 8)))
    subj = f"{brand} verification code"
    body = (
        f"<html><body><p>Enter this verification code to sign in to {brand}:</p>"
        f"<div style=\"font-size:28px;font-weight:700\">{shown}</div>"
        f"<p>Code expires in {m} minutes.</p><p>{noises}</p></body></html>"
    )
    return Sample(
        id=f"syn_pos_{idx}", group=dom, family="pos_high_k_footer", lang="en", kind="otp",
        subject=subj, sender=f"verify@{dom}", body=body,
        is_html=True, is_complete=True, gold_code=gold,
    )


def make_positive(rng: random.Random, idx: int, force_family_pool: set[str] | None = None) -> Sample:
    if force_family_pool is None and rng.random() < 0.14:
        return make_special_positive(rng, idx)

    all_opts = []
    for lang, tpls in POS_TEMPLATES.items():
        for entry in tpls:
            if force_family_pool is None or entry[0] in force_family_pool:
                all_opts.append((lang, entry))
    lang, (fam, stpl, ptpl, etpl) = rng.choice(all_opts)
    brand, dom = rng.choice(BRANDS)
    gold, shown, ctype = rand_code(rng)
    m = rng.choice([3, 5, 10, 15, 30])
    if fam == "en_f07":
        if ctype != "digit":
            gold = rand_digits(rng, 6)
            shown = gold
        ptpl_fmt = f"G-{gold} is your verification code."
    else:
        ptpl_fmt = ptpl.format(brand=brand, gold=gold, shown=shown, m=m)
    subj = stpl.format(brand=brand, shown=shown, gold=gold)
    if rng.random() < 0.08 and ctype == "digit" and lang in ("zh_cn", "zh_tw", "ja"):
        shown_body = to_fullwidth(shown)
    elif rng.random() < 0.05 and ctype == "digit" and fam != "en_f07":
        shown_body = f"{shown[:3]}\u200c{shown[3:]}" if len(shown) == 6 else shown
    else:
        shown_body = shown
    extra = etpl.format(
        m=m, brand=brand,
        d4=rand_digits(rng, 4, False), d4b=rand_digits(rng, 4, False),
        d5n=rand_digits(rng, 5, False), d6n=rand_digits(rng, 6, False),
        zip5=rand_digits(rng, 5, True),
    )
    footer = make_noise(rng, brand, dom)
    is_html = False if fam in ("zh_f10", "zh_f11") else (rng.random() < 0.68)
    minimal_tail = (fam not in ("zh_f10", "zh_f11", "en_f15")) and (rng.random() < 0.18)
    if minimal_tail:
        extra = ""
        footer = ""
    preamble = ""
    if fam not in ("zh_f10", "zh_f11", "en_f15") and rng.random() < 0.20:
        if rng.random() < 0.30:
            uuid_str = f"{sha_hex(rng, 8)}-{sha_hex(rng, 4)}-4{sha_hex(rng, 3)}-9{sha_hex(rng, 3)}-{sha_hex(rng, 12)}"
            preamble = rng.choice([
                f"Session reference: {uuid_str}",
                f"Referencia de sesión: {uuid_str}",
                f"Request ID: {uuid_str}",
                f"Trace ref: {sha_hex(rng, 16)}",
            ])
        else:
            ref_d6 = rand_digits(rng, 6, False)
            while ref_d6 == gold:
                ref_d6 = rand_digits(rng, 6, False)
            preamble = rng.choice([
                f"Request ref: {ref_d6}",
                f"Session ID: {ref_d6}",
                f"Case #{ref_d6}",
                f"Protocolo: {ref_d6}",
                f"Référence: {ref_d6}",
                f"Referencia: {ref_d6}",
                f"工单号：{ref_d6}",
            ])
    if fam in ("zh_f10", "zh_f11"):
        extra_noise = "\n".join(make_noise(rng, brand, dom) for _ in range(rng.randint(2, 4)))
        body = f"{ptpl_fmt}\n\n{extra}\n{extra_noise}\n"
    elif fam == "en_f15":
        body = f"<html><body><p>{ptpl_fmt}</p><p>{extra}</p><p>{footer}</p></body></html>" if is_html else f"{ptpl_fmt}\n{extra}\n{footer}"
    elif is_html:
        if fam == "en_f07":
            body = wrap_html(rng, f"G-{gold}", "Sign-in verification:", extra, footer, rng.randint(0, 9), preamble=preamble)
        else:
            body = wrap_html(rng, shown_body, ptpl_fmt, extra, footer, rng.randint(0, 9), preamble=preamble)
    else:
        pre_txt = f"{preamble}\n\n" if preamble else ""
        tail_txt = f"\n\n{extra}\n\n{footer}\n" if (extra or footer) else ""
        if fam == "en_f07":
            body = f"{pre_txt}{ptpl_fmt}{tail_txt}"
        elif rng.random() < 0.5:
            body = f"{pre_txt}{ptpl_fmt}\n\n{shown_body}{tail_txt}"
        else:
            body = f"{pre_txt}{ptpl_fmt} {shown_body}{tail_txt}"
    is_complete = True
    if rng.random() < 0.05:
        is_complete = False
        body = body + " "
    sender = f"{rng.choice(POS_SENDER_LOCAL)}@{dom}"
    return Sample(
        id=f"syn_pos_{idx}", group=dom, family=fam, lang=lang, kind="otp",
        subject=subj, sender=sender, body=body,
        is_html=is_html, is_complete=is_complete, gold_code=gold,
    )

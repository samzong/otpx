from __future__ import annotations

import random

from syn_helpers import rand_alnum_upper, rand_digits, sha_hex


def build_negative_a(rng: random.Random, cat: str, brand: str, dom: str, y: int, d4: str, d5: str, d6: str, d6b: str, d8: str, amt: str, pct: int, ts: str, footer: str, is_html: bool, is_complete: bool, lang: str, sender: str):
    if cat == "billing":
        fam = f"neg_bill_{lang}"
        sender = f"billing@{dom}"
        if lang == "zh_cn":
            subj = f"{brand} 账单与发票 #{d6}"
            txt = f"您的订阅账单已生成。\n发票编号：INV-{y}-{d6}\n应付金额：¥{amt}\n扣款日期：{ts}\n订单号：{d8}"
        elif lang == "ja":
            subj = f"{brand} ご請求書 #{d6}"
            txt = f"今月のご請求金額は {amt} 円です。注文番号: {d8} 日付: {ts}"
        elif lang == "es":
            subj = f"Factura #{d6} de {brand}"
            txt = f"Gracias por tu pago. Importe: €{amt}. Código de pedido: {d6b}. Fecha: {ts}."
        else:
            subj = f"Your {brand} invoice #{d6} is ready"
            txt = f"Thank you for your payment.\nInvoice number: INV-{y}-{d6}\nOrder #{d5}\nAmount paid: ${amt} USD\nPaid on {ts}\nCard ending in {d4}."
        body = f"<html><body><h2>{subj}</h2><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "refund_multi":
        fam = f"neg_refund_{lang}"
        sender = f"{rng.choice(['refunds', 'noreply', 'no-reply'])}@{dom}"
        sole_ref = rng.random() < 0.55
        if lang == "es":
            subj = rng.choice([f"Reembolso aprobado para tu pedido #{d5}", "Verificación del reembolso completada"])
            if sole_ref:
                txt = f"Factura {d6b} · Importe €{amt}\nLa verificación ya terminó. Código de referencia del reembolso:\n{d6}\nConsérvalo para consultas."
            else:
                txt = f"Hemos procesado tu reembolso de €{amt} para el pedido #{d5}.\nEl dinero aparecerá en tu tarjeta en 3-5 días hábiles.\nCódigo de referencia: {d6}\nFecha: {ts}"
        elif lang == "fr":
            subj = f"Remboursement confirmé - Commande #{d5}"
            txt = f"Votre remboursement de €{amt} a été émis.\nCode de confirmation du remboursement :\n{d6}\nConservez cette référence." if sole_ref else f"Votre remboursement de €{amt} a été émis.\nCode de confirmation du remboursement : {d6}\nDate : {ts}"
        elif lang == "de":
            subj = f"Rückerstattung für Bestellung #{d5}"
            txt = f"Ihre Rückerstattung über €{amt} wurde bearbeitet.\nReferenzcode:\n{d6}\nBitte aufbewahren." if sole_ref else f"Ihre Rückerstattung über €{amt} wurde bearbeitet.\nReferenzcode: {d6}\nDatum: {ts}"
        elif lang == "pt":
            subj = f"Reembolso aprovado - Pedido #{d5}"
            txt = f"Seu reembolso de R${amt} foi aprovado.\nCódigo de referência:\n{d6}\nGuarde para consultas." if sole_ref else f"Seu reembolso de R${amt} foi aprovado.\nCódigo de referência: {d6}\nData: {ts}"
        elif lang == "zh_cn":
            subj = f"退款成功通知 #{d5}"
            txt = f"您的订单 #{d5} 退款已原路退回，金额 ¥{amt}。\n退款参考码：\n{d6}\n处理时间：{ts}" if sole_ref else f"您的订单 #{d5} 退款已原路退回，金额 ¥{amt}。\n退款参考码：{d6}\n处理时间：{ts}"
        elif lang == "ja":
            subj = f"返金手続き完了のお知らせ #{d5}"
            txt = f"ご注文 #{d5} の返金（{amt}円）が完了しました。\n返金参照番号:\n{d6}\n日時: {ts}" if sole_ref else f"ご注文 #{d5} の返金（{amt}円）が完了しました。\n確認コード（返金参照）: {d6}\n日時: {ts}"
        elif lang == "ko":
            subj = f"환불 처리 완료 안내 #{d5}"
            txt = f"주문 #{d5} 환불({amt}원)이 완료되었습니다.\n환불 참조 코드:\n{d6}\n일시: {ts}" if sole_ref else f"주문 #{d5} 환불({amt}원)이 완료되었습니다.\n환불 참조 코드: {d6}\n일시: {ts}"
        else:
            subj = f"Refund processed for order #{d5}"
            txt = f"We issued a refund of ${amt} for order #{d5}.\nRefund reference code:\n{d6}\nKeep this for your records." if sole_ref else f"We issued a refund of ${amt} for order #{d5}.\nRefund reference code: {d6}\nDate: {ts}"
        body = f"<html><body><h2>{subj}</h2><p>{txt}</p><p>{footer}</p></body></html>" if (is_html and not sole_ref) else (f"<html><body><h2>{subj}</h2><p>Refund reference:</p><div><b>{d6}</b></div><p>{txt}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
    elif cat == "promo":
        fam = f"neg_promo_{lang}"
        sender = f"promo@{dom}"
        pcode = rng.choice(["SAVE20", "SUMMER25", "FALL30", "FLASH15", "WELCOME10", "VIP50"])
        subj = f"Save {pct}% off your next {brand} plan" if lang == "en" else f"限时优惠：立减 {pct}%"
        txt = f"Use promo code {pcode} at checkout for {pct}% off orders over ${amt}.\nOffer expires {ts}." if lang == "en" else f"使用优惠码 {pcode} 即可享受 {pct}% 折扣，满 ¥{amt} 可用。"
        body = f"<html><body><h1>{pct}% OFF</h1><div style=\"font-size:24px;font-weight:bold\">{pcode}</div><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "promo_bold_alnum":
        fam = "neg_promo_bold_alnum"
        sender = f"marketing@{dom}"
        pcode = f"{rng.choice(['VIP', 'OFF', 'PRO', 'NEW', 'DEAL'])}{rng.randint(10, 99)}"
        subj = f"Use code {pcode} today — {pct}% discount"
        body = f"<html><body><p>Limited offer! Enter this code at checkout:</p><table><tr><td style=\"font-size:28px;font-weight:700;letter-spacing:4px\">{pcode}</td></tr></table><p>Save ${amt} before {ts}.</p><p>{footer}</p></body></html>"
        is_html = True
    elif cat == "promo_multi_styled":
        fam = f"neg_promo_styled_{lang}"
        sender = f"{rng.choice(['promo', 'kampanya', 'marketing'])}@{dom}"
        pcode = rand_alnum_upper(rng, 6)
        promo_mode = rng.choice(["fr", "es", "tr", "it", "de", "en"])
        if promo_mode == "fr":
            subj = f"Cadeau après vérification de votre compte {brand}"
            body = f"<html><body><p>Votre compte est vérifié. Code promo valable sur votre prochain panier:</p><div style=\"font-size:32px;font-weight:700;letter-spacing:4px\">{pcode}</div><p>Remise de {pct} % à la caisse.</p></body></html>"
        elif promo_mode == "es":
            subj = f"Descuento especial de {brand}"
            body = f"<html><body><p>Usa este cupón de descuento en el carrito:</p><div style=\"font-size:30px;font-weight:700\">{pcode}</div><p>{pct}% de descuento hoy.</p></body></html>"
        elif promo_mode == "tr":
            subj = f"{brand} üyelerine özel hafta sonu fırsatı"
            body = f"<html><body><h2>Sepetinizde {pct}% indirim</h2><p>Ödeme sırasında aşağıdaki kupon kodunu kullanın.</p><div style=\"font-family:monospace;font-size:36px;font-weight:700\">{pcode}</div></body></html>"
        elif promo_mode == "it":
            subj = f"Offerta speciale di {brand}"
            body = f"<html><body><p>Usa questo codice sconto nel carrello per il {pct}% di sconto:</p><div style=\"font-family:monospace;font-size:32px;font-weight:700\">{pcode}</div></body></html>"
        elif promo_mode == "de":
            subj = f"Wochenendangebot von {brand}"
            body = f"<html><body><p>Ihr Gutscheincode für {pct}% Rabatt im Warenkorb:</p><div style=\"font-family:monospace;font-size:32px;font-weight:700\">{pcode}</div></body></html>"
        else:
            subj = f"Weekend offer from {brand}"
            body = f"<html><body><p>Checkout only. This is a promo code, not a sign-in code.</p><div style=\"font-size:32px;letter-spacing:4px;font-weight:700;font-family:monospace\">{pcode}</div></body></html>"
        is_html = True
    elif cat == "booking_conf":
        fam = "neg_booking"
        sender = f"reservations@{dom}"
        ref = rand_alnum_upper(rng, 6)
        subj = f"Booking confirmation #{d6}"
        txt = f"Your hotel reservation is confirmed.\nConfirmation code: {ref}\nCheck-in: {ts}\nTotal charged: ${amt} USD\nRoom # {d4}"
        body = f"<html><body><h2>{subj}</h2><div><b>{ref}</b></div><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "shipping":
        fam = "neg_ship_en"
        sender = f"shipping@{dom}"
        subj = f"Your {brand} package #{d5} has shipped"
        txt = f"Order #{d6} is on the way.\nTracking number: 1Z{rand_alnum_upper(rng, 8)}{d6}\nPostal code: {d5}\nEstimated delivery: {ts}"
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "meeting":
        fam = "neg_meet_en"
        sender = f"calendar@{dom}"
        subj = f"Invitation: Weekly sync @ {ts}"
        txt = f"Meeting ID: {rand_digits(rng,3,False)} {rand_digits(rng,4,False)} {rand_digits(rng,4,False)}\nDial-in: +1 415 555 {d4}\nJoin: https://{dom}/j/{d8}"
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "zoom_passcode":
        fam = "neg_zoom_passcode"
        sender = f"meetings@zoom.{dom}"
        if lang == "zh_cn":
            subj = f"会议邀请：{brand} 周例会"
            txt = f"邀请您参加腾讯会议/Zoom 会议。\n时间：{ts}\n会议号：{rand_digits(rng,3,False)} {rand_digits(rng,3,False)} {rand_digits(rng,3,False)}\n入会密码：{d6}\n链接：https://zoom.example/j/{d8}"
        else:
            subj = f"Invitation: {brand} Architecture Review"
            txt = f"You are invited to a scheduled Zoom meeting.\nTime: {ts}\nMeeting ID: {rand_digits(rng,3,False)} {rand_digits(rng,4,False)} {rand_digits(rng,4,False)}\nPasscode: {d6}\nJoin URL: https://zoom.example/j/{d8}"
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "zoom_passcode_long":
        fam = "neg_zoom_passcode_long"
        sender = f"calendar@meetings.{dom}"
        agenda = "Agenda items include Q3 roadmap alignment, infrastructure capacity review, customer onboarding metrics, and release readiness sign-off across backend and mobile engineering teams."
        subj = f"Calendar Invite: {brand} Quarterly Sync"
        txt = f"Join Zoom Meeting: https://zoom.example/j/{d8}\n{agenda}\n{agenda}\nMeeting ID: {rand_digits(rng,3,False)} {rand_digits(rng,4,False)} {rand_digits(rng,4,False)}\nPasscode: {d6}\nOne tap mobile: +1 415-555-{d4}"
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "zoom_short_passcode":
        fam = "neg_zoom_short"
        sender = f"noreply@zoom.{dom}"
        subj = rng.choice(["Room is open", f"Zoom call with {brand}", "Webinar room link"])
        txt = rng.choice([
            f"Your Zoom passcode is {d6}. It only admits you to the room.",
            f"Join our Zoom room with room passcode: {d6}.",
            f"Webinar ID {d8} · Meeting passcode: {d6}.",
        ])
        body = f"<html><body><p>{txt}</p></body></html>" if is_html else txt
    else:
        return None
    return fam, sender, subj, body, is_html, is_complete

from __future__ import annotations

import random

from syn_helpers import rand_alnum_upper, rand_digits, sha_hex


def build_negative_b(rng: random.Random, cat: str, brand: str, dom: str, y: int, d4: str, d5: str, d6: str, d6b: str, d8: str, amt: str, pct: int, ts: str, footer: str, is_html: bool, is_complete: bool, lang: str, sender: str):
    if cat == "github":
        fam = "neg_gh"
        sender = f"notifications@github.{dom}"
        pr = rng.randint(100, 99999)
        sha = sha_hex(rng, 12)
        subj = f"[{brand.lower()}/core] Fix memory limit (PR #{pr})"
        txt = f"diff --git a/src/buf.rs b/src/buf.rs\n@@ -{rng.randint(10,500)},7 +{rng.randint(10,500)},9 @@\n- let cap = {rng.choice([4096, 8192])};\n+ let cap = {rng.choice([32768, 65536])};\ncommit {sha}\nIssue #{pr} closed with exit code 0."
        is_html = False
        body = f"{txt}\n\n{footer}"
    elif cat == "gh_otp_mention":
        fam = "neg_gh_otp_mention"
        sender = f"notifications@github.{dom}"
        pr = rng.randint(1000, 99999)
        subj = f"[{brand.lower()}/auth] Fix OTP verification code parser (#{pr})"
        txt = f"Reply to this email directly or view it on GitHub.\nIssue #{pr}: verification code parsing failed for test input {d6} when HTML exceeded {rng.choice([4096, 8192])} bytes.\n@@ -42,3 +42,5 @@\n- return nil\n+ return code"
        is_html = False
        body = f"{txt}\n\n{footer}"
    elif cat == "pr_comment_digits":
        fam = "neg_pr_comment"
        sender = f"notifications@github.{dom}"
        pr = rng.randint(100, 9999)
        subj = f"Re: [{brand.lower()}/api] Timeout after {d5}ms (PR #{pr})"
        txt = f"p99 latency dropped from {d4}ms to {rng.randint(100,999)}ms after commit {sha_hex(rng, 10)}.\nStatus code 502 count fell by {pct}%."
        is_html = False
        body = f"{txt}\n\n{footer}"
    elif cat == "error":
        fam = "neg_err"
        sender = f"alerts@sentry.{dom}"
        err = rng.choice(["500", "502", "503", "504", "401", "403", "404", "429"])
        errno = rand_digits(rng, 5, False)
        subj = f"[Alert] {brand} job failed (status {err})"
        txt = f"Pipeline build #{d6} failed.\nError code: E{errno}\nHTTP status {err}\nTraceback (most recent call last):\n  File \"/app/worker.py\", line {d4}, in run\n    raise RuntimeError(code={d6})\nTrace ID: {sha_hex(rng, 16)}"
        body = f"<html><body><pre>{txt}</pre><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "code_dump_fence_json":
        fam = "neg_code_dump"
        sender = f"ci@deploy.{dom}"
        subj = f"[{brand}] Webhook payload failure #{d5}"
        if is_html:
            body = f"<html><body><p>Sample payload for OTP handler test:</p><pre>{{\"verification_code\": \"{d6}\", \"status\": 200, \"retries\": 3}}</pre><p>{footer}</p></body></html>"
        else:
            body = f"Payload sample:\n```json\n{{\n  \"verification_code\": \"{d6}\",\n  \"passcode\": \"{d6b}\"\n}}\n```\n{footer}"
    elif cat == "sms_invoice":
        fam = "neg_sms_invoice"
        sender = f"billing@{dom}"
        subj = f"Invoice for OTP SMS usage ({d6})"
        txt = f"Monthly billing for verification code SMS delivery.\nUsage: {d5} messages\nInvoice #{d6}\nAmount due: ${amt} USD\nDue {ts}."
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "support_login_code":
        fam = "neg_support_login_code"
        sender = f"support@{dom}"
        subj = f"Support ticket #{d6}: Trouble receiving login code"
        txt = f"Thanks for contacting {brand} support regarding your login code delay.\nYour ticket number is {d6}. Our team will respond within 24 hours."
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "helpdesk_case_ref":
        fam = "neg_helpdesk_case"
        sender = f"support@{dom}"
        subj = f"Case #{d6}: Verification email delivery question"
        txt = f"We received your helpdesk inquiry about verification codes.\nYour case number is {d6}. Reply with this reference to follow up."
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "one_click_ref":
        fam = "neg_one_click_ref"
        sender = f"noreply@{dom}"
        subj = f"Sign in to {brand} with one click"
        body = f"<html><body><p>Use this link to verify your login. No typing required.</p><a href=\"https://{dom}/continue?r={d6}\">Sign in</a><p>Support reference: <b>{d6}</b></p></body></html>"
        is_html = True
    elif cat == "2fa_enabled_alert":
        fam = "neg_2fa_enabled_alert"
        sender = f"security@{dom}"
        subj = f"Two-factor authentication enabled for your {brand} account"
        txt = f"2FA was turned on at {ts}.\nActivity ID: {d6}\nIf you did not make this change, contact support and cite case #{d6b}."
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "magic_link":
        fam = f"neg_magic_{lang}"
        subj = f"Verify your {brand} email address" if lang != "zh_cn" else f"点击链接验证您的 {brand} 邮箱"
        txt = f"Click the link below to confirm your account:\nhttps://{dom}/magic?t={d8}&code={d6}\nThis link expires in 24 hours." if lang != "zh_cn" else f"请点击下方链接完成邮箱验证：\nhttps://{dom}/verify?token={rand_alnum_upper(rng,8)}&code={d6}\n24小时后失效。"
        body = f"<html><body><p>{txt}</p><p><a href=\"https://{dom}/magic?t={d8}\">Verify Email</a></p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "magic_with_ref":
        fam = "neg_magic_with_ref"
        subj = f"Confirm your {brand} email address"
        txt = f"Tap the button to verify your email address. Reference ID: {d6}.\nLink expires in 2 hours.\nhttps://{dom}/confirm?id={d8}"
        body = f"<html><body><p>{txt}</p><p><a href=\"https://{dom}/confirm?id={d8}\">Confirm Email</a></p><p>{footer}</p></body></html>"
        is_html = True
    elif cat == "newsletter":
        fam = "neg_news"
        sender = f"newsletter@{dom}"
        subj = f"{brand} Weekly Digest — Issue #{rng.randint(100, 9999)}"
        txt = f"Highlights from {y}:\n- Revenue grew {pct}% reaching ${amt}M\n- Over {rand_digits(rng,5,False)} teams upgraded"
        body = f"<html><body><h2>Issue #{d4}</h2><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"
    elif cat == "recovery_multi":
        fam = "neg_recovery"
        codes = [rand_digits(rng, 8) for _ in range(rng.randint(4, 8))]
        subj = f"Your {brand} two-factor recovery codes"
        joined = "\n".join(codes)
        body = f"<html><body><p>Store these backup recovery codes:</p><pre>{joined}</pre><p>{footer}</p></body></html>" if is_html else f"Store these backup recovery codes:\n{joined}\n\n{footer}"
    elif cat == "quote_old_otp":
        fam = "neg_quote_otp"
        subj = f"Re: Your {brand} verification code"
        if is_html:
            body = f"<html><body><p>Got it, thanks for confirming!</p><div class=\"gmail_quote\"><p>Your verification code is:</p><b>{d6}</b></div></body></html>"
        else:
            body = f"Got it, thanks!\n\nOn {ts}, support wrote:\n> Your verification code is {d6}\n"
    elif cat == "truncated_cut":
        fam = "neg_trunc"
        subj = f"Your {brand} verification code"
        is_html = False
        is_complete = False
        body = f"Your verification code is {d4}"
    elif cat == "negated_otp_cue":
        fam = f"neg_negated_{lang}"
        sender = f"security@{dom}"
        styled_hero = is_html and rng.random() < 0.55
        if lang == "zh_cn":
            if rng.random() < 0.45:
                sender = f"orders@{dom}"
                subj = "订单已出库"
                txt = f"订单 {d6} 已出库，物流稍后更新。这封邮件里没有登录验证码。"
                body = f"<html><body><p>订单已出库，不含验证码。</p><p>订单编号</p><h2 style=\"font-size:26px\">{d6}</h2></body></html>" if styled_hero else txt
            else:
                subj = "账户安全提醒"
                txt = f"本次登录已通过可信设备或通行密钥自动验证，无需输入验证码。\n安全事件编号：{d6}\n如非本人操作请修改密码。"
                body = f"<html><body><div><p>本次使用的是通行密钥，无需输入验证码。</p><p>安全事件编号</p><h2 style=\"font-size:26px\">{d6}</h2><p>向客服反馈时请提供上述编号。</p></div></body></html>" if styled_hero else (f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
        elif lang == "ja":
            if rng.random() < 0.45:
                sender = f"reserve@{dom}"
                subj = "予約が確定しました"
                txt = f"ご予約が確定しました。予約番号は {d6} です。ログイン用の確認コードは書かれていません。"
                body = f"<html><body><p>ご予約が確定しました。確認コードは記載されていません。</p><p>予約番号</p><h2 style=\"font-size:26px\">{d6}</h2></body></html>" if styled_hero else txt
            else:
                subj = "セキュリティ通知"
                txt = f"信頼済み端末のため認証コードは不要です。\n端末ID: {d6}\n心当たりがない場合は設定をご確認ください。"
                body = f"<html><body><p>認証コードは不要です。</p><p>イベント番号</p><h2 style=\"font-size:26px\">{d6}</h2></body></html>" if styled_hero else (f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
        elif lang == "ko":
            subj = f"{brand} 보안 알림"
            txt = rng.choice([
                f"신뢰할 수 있는 기기로 자동 로그인되었습니다. 인증번호가 없습니다.\n사건 번호: {d6}",
                f"등록된 패스키로 본인 확인을 완료했습니다.\n추가 인증번호를 입력할 필요가 없습니다.\n\n기기 관리 번호: {d6}",
            ])
            body = f"<html><body><p>추가 인증번호를 입력할 필요가 없습니다.</p><p>기기 관리 번호</p><h2 style=\"font-size:26px\">{d6}</h2></body></html>" if styled_hero else (f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
        elif lang == "fr":
            subj = f"Alerte de sécurité {brand}"
            txt = f"Connexion confirmée par clé d'accès. Aucun code requis. Ce message ne contient pas de code.\nNuméro de référence : {d6}"
            body = f"<html><body><p>Aucun code requis.</p><p>Référence</p><h2 style=\"font-size:26px\">{d6}</h2></body></html>" if styled_hero else (f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
        elif lang == "de":
            subj = f"Sicherheitsbenachrichtigung von {brand}"
            txt = f"Anmeldung automatisch bestätigt. Kein Code erforderlich. Diese E-Mail enthält keinen Code.\nGeräte-ID: {d6}"
            body = f"<html><body><p>Kein Code erforderlich.</p><p>Vorgangsnummer</p><h2 style=\"font-size:26px\">{d6}</h2></body></html>" if styled_hero else (f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
        elif lang == "es":
            subj = f"Aviso de seguridad de {brand}"
            txt = f"Inicio de sesión verificado automáticamente. No se requiere código. Este mensaje no contiene código.\nID de dispositivo: {d6}"
            body = f"<html><body><p>No se requiere código.</p><p>Referencia</p><h2 style=\"font-size:26px\">{d6}</h2></body></html>" if styled_hero else (f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
        elif lang == "pt":
            subj = f"Aviso de segurança da {brand}"
            txt = f"Login confirmado automaticamente. Não é necessário código. Esta mensagem vem sem código.\nProtocolo: {d6}"
            body = f"<html><body><p>Não é necessário código.</p><p>Protocolo</p><h2 style=\"font-size:26px\">{d6}</h2></body></html>" if styled_hero else (f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
        else:
            subj = f"Security notification from {brand}"
            txt = f"Sign-in verified automatically via passkey. No verification code is required. This email contains no code.\nEvent ID: {d6}\nIf this was not you, review your devices."
            body = f"<html><body><p>Sign-in verified via passkey. No verification code is required.</p><p>Event ID</p><table><tr><td style=\"font-size:26px;font-weight:700\">{d6}</td></tr></table><p>{footer}</p></body></html>" if styled_hero else (f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}")
    elif cat == "gh_issue_otp_repro":
        fam = "neg_gh_repro"
        sender = f"notifications@github.{dom}"
        pr = rng.randint(1000, 99999)
        subj = f"[GitHub] Issue #{pr} · OTP parser test fixture"
        if rng.random() < 0.65:
            body = rng.choice([
                f"<html><body><p>Reproduction steps for {brand} OTP form</p><pre>Enter verification code: {d6}</pre><p>The test fixture drops leading zeros.</p></body></html>",
                f"<html><body><p>Steps to reproduce bug #{pr}:</p><pre>Your one-time code is {d6}</pre><p>The fixture should keep all digits.</p></body></html>",
            ])
        else:
            body = f"<html><body><p>Reproduction steps for {brand} OTP bug:</p><pre>const fixture = \"Your verification code: {d6}\";\nassert(parse(fixture) == \"{d6}\");</pre><p>Expected parser to keep leading zeros.</p></body></html>"
        is_html = True
    else:
        fam = "neg_sec_alert"
        sender = f"security@{dom}"
        subj = f"New sign-in to your {brand} account"
        txt = f"We noticed a new sign-in from Chrome on macOS.\nTime: {ts}\nCase ID: {d6}\nIf this was you, no action is needed."
        body = f"<html><body><p>{txt}</p><p>{footer}</p></body></html>" if is_html else f"{txt}\n\n{footer}"

    return fam, sender, subj, body, is_html, is_complete

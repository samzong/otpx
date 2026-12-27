import Foundation


let idPrefixPats: [[UInt32]] = [
    "order", "ticket", "ticket number", "issue", "pull request", "pr ", "case", "case number",
    "reference", "support reference", "ref ", "ref:", "protocolo",
    "invoice", "receipt", "booking", "reservation", "tracking", "meeting id", "webinar id",
    "room id", "error", "status", "port", "line ", "commit", "build", "pedido", "factura",
    "reembolso", "referencia", "message from", "sms from", "text from", "call from", "voicemail from",
    "订单", "单号", "工单", "退款", "发票", "账单", "会议",
    "注文", "予約", "주문", "주문번호", "예약번호", "사건번호", "접수번호",
    "관리번호", "관리 번호", "사건 번호", "주문 번호", "예약 번호", "접수 번호", "참조 번호", "일련번호", "일련 번호",
    "编号", "序列号", "参考号", "流水号", "事件号", "予約番号", "注文番号", "受付番号", "管理番号", "照会番号"
].map { $0.unicodeScalars.map { otpxASCIILower($0.value) } }

let negationPats: [[UInt32]] = [
    "no code required", "no code is required", "no verification code", "not required",
    "no passcode needed", "no passcode required", "without a code", "without entering",
    "no need to enter", "no typing required", "not a sign-in code", "not a verification code",
    "no sign-in code", "no one-time code", "sign in with one click",
    "无需输入", "无需验证码", "无需填写", "不需要输入", "不需要验证码",
    "不用输入", "不用填", "不要输入", "コード不要", "コードは不要", "인증번호가 필요",
    "kein code erforderlich", "aucun code requis", "no se requiere", "não é necessário código",
    "no code in this", "contains no code", "does not contain a code",
    "没有验证码", "没有登录验证码", "没有校验码", "没有动态码", "不含验证码", "不包含验证码", "并无验证码", "未包含验证码",
    "書かれていません", "記載されていません", "含まれていません", "コードはありません", "番号はありません", "番号は不要",
    "코드가 없습니다", "인증번호가 없습니다", "필요하지 않습니다",
    "필요가 없습니다", "필요 없습니다", "입력하지 않아도", "입력하실 필요", "不是验证码", "不是登录验证码",
    "pas de code", "ne contient pas de code", "no contiene código", "no contiene codigo",
    "sem código", "sem codigo", "enthält keinen code"
].map { $0.unicodeScalars.map { otpxASCIILower($0.value) } }

let meetingPats: [[UInt32]] = [
    "zoom", "meeting id", "join zoom", "join meeting", "microsoft teams", "webex",
    "google meet", "calendar invite", "invitation:", "webinar", "会议号", "入会密码",
    "腾讯会议", "飞书会议", "ミーティング", "회의 id"
].map { $0.unicodeScalars.map { otpxASCIILower($0.value) } }

let commerceDevPats: [[UInt32]] = [
    "refund", "reembolso", "remboursement", "rückerstattung", "invoice", "receipt",
    "your order", "order confirmation", "shipment", "delivered", "tracking number",
    "booking confirmed", "reservation", "pull request", "merged", "workflow run",
    "pipeline failed", "stack trace", "traceback",
    "support ticket", "ticket #", "ticket number", "case #", "case number", "helpdesk", "trouble receiving",
    "promo", "coupon", "discount", "checkout", "% off", "remise", "panier", "rabatt",
    "gutschein", "descuento", "cupón", "desconto", "cupom",
    "账单", "发票", "退款", "订单", "收据", "优惠", "折扣",
    "請求書", "領収書", "返金", "クーポン", "割引", "환불", "영수증", "주문", "할인", "쿠폰",
    "github]", "gitlab]", "sentry]", "issue #", "pr #", "bug #", "reproduction",
    "steps to reproduce", "test fixture", "error code", "status code", "exit code", "exception:",
    "予約", "注文", "発送", "出荷", "出库", "发货", "物流", "运单", "预订", "行程",
    "failure", "webhook", "certificate", "nota fiscal", "fatura", "factura", "pedido", "bestellung", "commande",
    "kupon", "indirim", "kampanya", "sconto", "buono", "скидк", "купон", "промокод", "mã giảm", "khuyến mãi", "خصم", "قسيمة"
].map { $0.unicodeScalars.map { otpxASCIILower($0.value) } }

let immFromPats: [[UInt32]] = [
    "from ", "来自"
].map { $0.unicodeScalars.map { otpxASCIILower($0.value) } }

let otpCuePats: [[UInt32]] = [
    "verification code", "verification pin", "verification number", "verification token",
    "verification:", "verify code", "code to verify", "verify with code",
    "security code", "login code", "sign-in code", "sign in code",
    "one-time", "one time", "otp", "2fa", "mfa", "auth code", "authentication code",
    "confirmation code", "access code", "your code", "this code", "code below", "code expires",
    "is your ", "sign-in token", "login token",
    "验证码", "驗證碼", "校验码", "校驗碼", "动态码", "安全码", "一次性", "登录码", "口令",
    "認証コード", "確認コード", "セキュリティコード", "ワンタイム", "暗証", "一時番号", "一時コード", "ログインコード",
    "인증번호", "인증 코드", "보안 코드", "확인 코드", "일회용",
    "bestätigungscode", "sicherheitscode", "einmal", "anmeldecode", "zugangscode",
    "código de verificación", "código de seguridad", "un solo uso", "código único", "codigo unico",
    "code de vérification", "code de sécurité", "usage unique", "code unique",
    "codice di verifica", "monouso",
    "código de verificação", "uso único", "uso unico", "codigo de uso", "codigo alfanumerico",
    "код подтверждения", "одноразов",
    "رمز التحقق", "مرة واحدة",
    "सत्यापन कोड", "kode verifikasi", "sekali pakai", "mã xác minh", "một lần",
    "doğrulama kodu", "tek kullanımlık",
    "kode otp", "kode masuk", "kode keamanan", "codigo de verificacao", "dogrulama kodu"
].map { $0.unicodeScalars.map { otpxASCIILower($0.value) } }

let passcodePat: [UInt32] = "passcode".unicodeScalars.map { otpxASCIILower($0.value) }

let unitPats: [[UInt32]] = [
    "px", "em", "pt", "ms", "kb", "mb", "gb", "utc", "gmt", "usd", "eur", "gbp", "jpy",
    "cny", "rmb", "am", "pm", "hr", "hrs", "min", "mins", "sec", "days", "years",
    "second", "seconds", "minute", "minutes", "hour", "hours", "day", "week", "weeks",
    "秒", "分钟", "分鐘", "分", "小时", "小時", "時間", "天", "周", "초", "분", "시간",
    "sekunde", "sekunden", "minuten", "seconde", "secondes", "segundo", "segundos",
    "minuto", "minutos", "secondi", "minuti", "секунд", "минут", "ثانية", "دقيقة",
    "सेकंड", "मिनट", "detik", "menit", "giây", "phút", "saniye", "dakika"
].map { $0.unicodeScalars.map { otpxASCIILower($0.value) } }

func sliceContainsPat(_ chars: [UInt32], _ s: Int, _ e: Int, _ pat: [UInt32]) -> Bool {
    let plen = pat.count
    if plen == 0 || s + plen > e { return false }
    let last = e - plen
    for i in s...last {
        var ok = true
        for k in 0..<plen {
            if otpxASCIILower(chars[i + k]) != pat[k] { ok = false; break }
        }
        if ok { return true }
    }
    return false
}

func sliceContainsAny(_ chars: [UInt32], _ s: Int, _ e: Int, _ pats: [[UInt32]]) -> Bool {
    for p in pats where sliceContainsPat(chars, s, e, p) { return true }
    return false
}

func hasAdjacentAmountUnitTime(_ chars: [UInt32], _ n: Int, _ start: Int, _ end: Int) -> Bool {
    var left = start
    while left > 0 && chars[left - 1] == 0x20 {
        left -= 1
    }
    if left > 0 {
        let ch = chars[left - 1]
        if ch == 0x24 || ch == 0x20AC || ch == 0xA3 || ch == 0xA5 || ch == 0x20B9 || ch == 0x20A9 || ch == 0x20BD {
            return true
        }
    }
    var r = end
    while r < n && chars[r] == 0x20 {
        r += 1
    }
    if r < n {
        let ch = chars[r]
        if ch == 0x25 || ch == 0x5143 || ch == 0x5186 || ch == 0xC6D0 || ch == 0x5E74 || ch == 0x6708 || ch == 0x65E5 {
            return true
        }
        for u in unitPats {
            let ulen = u.count
            if r + ulen <= n && sliceContainsPat(chars, r, r + ulen, u) {
                if r + ulen == n || !otpxIsAlpha(chars[r + ulen]) {
                    return true
                }
            }
        }
    }
    return false
}


extension OTPXExtractor {
    func buildStructFeatures(
        _ c: SwiftCandidate,
        ws: OTPXWorkspace,
        kRaw: Float,
        bodyDenom: Float,
        isHTML: Bool,
        isComplete: Bool,
        docHasNeg: Bool,
        docHasMeeting: Bool,
        docHasCommDev: Bool,
        subjHasOTP: Bool,
        headHasOTP: Bool,
        maxSal: Int
    ) -> [Float] {
        var f = [Float](repeating: 0, count: OTPXConst.numDense)
        let len = c.bytes.count
        let lenF = Float(len)
        var digits = 0
        var seen = [Bool](repeating: false, count: 128)
        var uniq = 0
        var switches = 0
        var prevCls = 0
        var numVal: UInt32 = 0
        for idx in 0..<len {
            let b = c.bytes[idx]
            let sc = UInt32(b)
            if otpxIsDigit(sc) {
                digits += 1
                numVal = numVal &* 10 &+ UInt32(b - 48)
            }
            if b < 128 && !seen[Int(b)] { seen[Int(b)] = true; uniq += 1 }
            let cls = otpxIsDigit(sc) ? 1 : (otpxIsUpper(sc) ? 2 : (otpxIsLower(sc) ? 3 : 0))
            if idx > 0 && cls != prevCls { switches += 1 }
            prevCls = cls
        }
        let isPureDigit = c.kind == OTPXConst.kindDigit || c.kind == OTPXConst.kindGrouped
        let looksYearOrRound = isPureDigit
            && ((len == 4 && numVal >= 1900 && numVal <= 2099)
                || (len >= 4 && (numVal % 1000 == 0 || (len == 4 && numVal % 100 == 0))))
        let blockNonWS: Float = (c.seenInBody && c.blockID < ws.blockCount) ? Float(ws.blockNonWS[c.blockID]) : lenF
        let st = c.bestStyle
        let inHeading: Float = (st & OTPXConst.flagHeading) != 0 ? 1 : 0
        let inLarge: Float = (st & OTPXConst.flagLargeFont) != 0 ? 1 : 0
        let inXLarge: Float = (st & OTPXConst.flagXLargeFont) != 0 ? 1 : 0
        let hasLS: Float = (st & OTPXConst.flagLetterSpace) != 0 ? 1 : 0
        let isBold: Float = (st & OTPXConst.flagBold) != 0 ? 1 : 0
        let isMono: Float = (st & OTPXConst.flagMono) != 0 ? 1 : 0
        let inLink: Float = (st & OTPXConst.flagLink) != 0 ? 1 : 0
        let inCodeDump: Float = (st & OTPXConst.flagCodeDump) != 0 ? 1 : 0
        let soleBlock: Float = c.soleBlock ? 1 : 0
        let soleLine: Float = c.soleLine ? 1 : 0
        let isIsolatedHero: Float = (c.soleBlock && (inLarge > 0 || inXLarge > 0 || inHeading > 0 || hasLS > 0 || isBold > 0)) ? 1 : 0
        let isTopSalience: Float = (maxSal > 0 && c.salienceScore() == maxSal) ? 1 : 0

        let adjID: Bool
        let adjAmt: Bool
        let localNeg: Bool
        let localOTP: Bool
        if c.seenInBody {
            let bs = min(c.bodyStart, ws.bodyLen)
            let be = min(c.bodyEnd, ws.bodyLen)
            let idStart = max(0, bs - 36)
            let immStart = max(0, bs - 8)
            let wStart = max(0, bs - 96)
            let wEnd = min(ws.bodyLen, be + 96)
            adjID = c.precededByHash || sliceContainsAny(ws.bodyChars, idStart, bs, idPrefixPats) || sliceContainsAny(ws.bodyChars, immStart, bs, immFromPats)
            adjAmt = hasAdjacentAmountUnitTime(ws.bodyChars, ws.bodyLen, bs, be)
            localNeg = docHasNeg || sliceContainsAny(ws.bodyChars, wStart, wEnd, negationPats)
            let hdrOTPOk = !docHasMeeting && !docHasCommDev && (bs < 520 || isIsolatedHero > 0 || c.seenInSubject)
            localOTP = !localNeg && !adjID && ((hdrOTPOk && (subjHasOTP || headHasOTP))
                || sliceContainsAny(ws.bodyChars, wStart, wEnd, otpCuePats)
                || (!docHasMeeting && sliceContainsPat(ws.bodyChars, wStart, wEnd, passcodePat)))
        } else {
            let ss = min(c.subjStart, ws.subjLen)
            let se = min(c.subjEnd, ws.subjLen)
            let idStart = max(0, ss - 36)
            let immStart = max(0, ss - 8)
            adjID = c.precededByHash || sliceContainsAny(ws.subjChars, idStart, ss, idPrefixPats) || sliceContainsAny(ws.subjChars, immStart, ss, immFromPats)
            adjAmt = hasAdjacentAmountUnitTime(ws.subjChars, ws.subjLen, ss, se)
            localNeg = docHasNeg
            localOTP = !docHasNeg && !adjID && subjHasOTP
        }

        f[11] = lenF
        f[12] = lenF >= 6.0 ? (lenF - 6.0) : (6.0 - lenF)
        f[13] = isPureDigit ? 1 : 0
        f[14] = c.kind == OTPXConst.kindGrouped ? 1 : 0
        f[15] = c.kind == OTPXConst.kindAlnumUpper ? 1 : 0
        f[16] = c.kind == OTPXConst.kindAlphaMixed ? 1 : 0
        f[17] = c.isTitleCase ? 1 : 0
        f[18] = (len > 0 && c.bytes[0] == 48) ? 1 : 0
        f[19] = len > 0 ? Float(uniq) / lenF : 0
        f[20] = len > 1 ? Float(switches) / Float(len - 1) : 0
        f[21] = len > 0 ? Float(digits) / lenF : 0
        f[22] = looksYearOrRound ? 1 : 0
        f[23] = len == 6 ? 1 : 0
        f[24] = len == 4 ? 1 : 0
        f[25] = len == 5 ? 1 : 0
        f[26] = len == 8 ? 1 : 0

        f[27] = soleBlock
        f[28] = soleLine
        f[29] = otpxLn1pApprox(blockNonWS)
        f[30] = inHeading
        f[31] = inLarge
        f[32] = inXLarge
        f[33] = hasLS
        f[34] = isBold
        f[35] = isMono
        f[36] = inLink
        f[37] = inCodeDump
        f[38] = isIsolatedHero
        f[39] = soleBlock + inHeading + inLarge + hasLS + isBold + isMono
        f[40] = isTopSalience

        f[41] = c.seenInSubject ? 1 : 0
        f[42] = c.seenInBody ? 1 : 0
        f[43] = (c.seenInSubject && c.seenInBody) ? 1 : 0
        f[44] = Float(min(c.occurrenceCount, 5))
        f[45] = c.seenInBody ? min(1.0, Float(c.bodyStart) / bodyDenom) : 0
        f[46] = otpxLn1pApprox(kRaw)
        f[47] = c.precededByGDash ? 1 : 0
        f[48] = adjID ? 1 : 0
        f[49] = adjAmt ? 1 : 0
        f[50] = localNeg ? 1 : 0
        f[51] = docHasMeeting ? 1 : 0
        f[52] = docHasCommDev ? 1 : 0
        f[53] = localOTP ? 1 : 0
        f[54] = isHTML ? 1 : 0
        f[55] = isComplete ? 1 : 0
        return f
    }
}

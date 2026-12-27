import Foundation

final class OTPXWorkspace {
    var bodyChars = [UInt32](repeating: 0, count: OTPXConst.maxTextChars)
    var bodyStyles = [UInt8](repeating: 0, count: OTPXConst.maxTextChars)
    var bodyBlocks = [UInt16](repeating: 0, count: OTPXConst.maxTextChars)
    var bodyLen = 0
    var bodyTruncated = false
    var blockStart = [UInt16](repeating: 0, count: OTPXConst.maxBlocks)
    var blockEnd = [UInt16](repeating: 0, count: OTPXConst.maxBlocks)
    var blockNonWS = [UInt16](repeating: 0, count: OTPXConst.maxBlocks)
    var blockLabel = [Int](repeating: -1, count: OTPXConst.maxBlocks)
    var blockCount = 0
    var bodyMask = [UInt8](repeating: 0, count: OTPXConst.maxTextChars / 8)

    var subjChars = [UInt32](repeating: 0, count: OTPXConst.maxSubjChars)
    var subjLen = 0
    var subjTruncated = false
    var subjMask = [UInt8](repeating: 0, count: OTPXConst.maxSubjChars / 8)

    var fromChars = [UInt32](repeating: 0, count: OTPXConst.maxFromChars)
    var fromLen = 0
}

let codeTagNone: UInt8 = 0
let codeTagInline: UInt8 = 1
let codeTagPre: UInt8 = 2

struct StackFrame {
    var tagHash: UInt32 = 0
    var flags: UInt8 = 0
    var hidden: Bool = false
    var isBlock: Bool = false
    var codeTag: UInt8 = 0
    var codeStart: UInt16 = 0
    var firstBlock = 0
    var column = 0
    var headers: [Int] = []
}

let senderRoles: Set<String> = [
    "noreply", "donotreply", "verify", "verification", "auth", "authentication",
    "security", "login", "signin", "account", "accounts", "otp", "code", "passcode",
    "mfa", "2fa", "sso", "identity", "id", "access", "confirm", "confirmation",
    "sms", "voice", "alert", "alerts", "notify", "notification", "notifications",
    "service", "support", "team", "hello", "info", "mail", "mailer", "automated",
    "system", "billing", "invoice", "invoices", "receipt", "receipts", "order",
    "orders", "payment", "payments", "refund", "refunds", "store", "shop",
    "shipping", "delivery", "booking", "reservations", "travel", "zoom", "calendar",
    "meet", "meeting", "meetings", "teams", "invite", "invites", "github", "gitlab",
    "bitbucket", "jira", "linear", "sentry", "ci", "build", "deploy", "newsletter",
    "marketing", "promo"
]

func tagHashLower(_ bytes: ArraySlice<UInt8>) -> UInt32 {
    var h: UInt32 = 0x811C_9DC5
    for b in bytes {
        let lb = (b >= 65 && b <= 90) ? (b + 32) : b
        h = (h ^ UInt32(lb)) &* 0x0100_0193
    }
    return h
}

func eqCI(_ a: ArraySlice<UInt8>, _ b: [UInt8]) -> Bool {
    if a.count != b.count { return false }
    var ai = a.startIndex
    for x in b {
        let av = a[ai]
        let al = (av >= 65 && av <= 90) ? (av + 32) : av
        if al != x { return false }
        ai += 1
    }
    return true
}

func containsCI(_ hay: ArraySlice<UInt8>, _ needle: [UInt8]) -> Bool {
    if needle.isEmpty || needle.count > hay.count { return false }
    let start = hay.startIndex
    let last = hay.count - needle.count
    for i in 0...last {
        if eqCI(hay[(start + i)..<(start + i + needle.count)], needle) {
            return true
        }
    }
    return false
}

func trimASCII(_ s: ArraySlice<UInt8>) -> ArraySlice<UInt8> {
    var a = s.startIndex
    var b = s.endIndex
    while a < b && (s[a] == 32 || s[a] == 9 || s[a] == 13 || s[a] == 10) { a += 1 }
    while b > a && (s[b - 1] == 32 || s[b - 1] == 9 || s[b - 1] == 13 || s[b - 1] == 10) { b -= 1 }
    return s[a..<b]
}

func firstToken(_ s: ArraySlice<UInt8>) -> ArraySlice<UInt8> {
    var i = s.startIndex
    while i < s.endIndex && s[i] != 32 && s[i] != 9 && s[i] != 33 { i += 1 }
    return s[s.startIndex..<i]
}

func isASCIIWS(_ b: UInt8) -> Bool {
    b == 32 || b == 9 || b == 10 || b == 13 || b == 12 || b == 11
}

func isASCIIAlnumByte(_ b: UInt8) -> Bool {
    (b >= 48 && b <= 57) || (b >= 65 && b <= 90) || (b >= 97 && b <= 122)
}

func isASCIIHexByte(_ b: UInt8) -> Bool {
    (b >= 48 && b <= 57) || (b >= 65 && b <= 70) || (b >= 97 && b <= 102)
}

let voidTags: Set<String> = [
    "br", "hr", "img", "meta", "link", "input", "area", "base", "col", "embed", "param", "source", "track", "wbr", "o:p"
]

let blockTags: Set<String> = [
    "div", "p", "td", "th", "tr", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
    "br", "hr", "table", "thead", "tbody", "tfoot", "section", "article", "header", "footer",
    "pre", "center", "blockquote", "dd", "dt", "dl", "caption"
]

let hiddenTags: Set<String> = [
    "script", "style", "head", "title", "template", "svg", "xml",
    "noscript", "iframe", "object", "canvas", "math"
]

func isXMLNSTag(_ name: String) -> Bool {
    if name == "o:p" { return false }
    return name.utf8.contains(58)
}

func isHiddenTag(_ name: String) -> Bool {
    isXMLNSTag(name) || hiddenTags.contains(name)
}

func isCodeSyntaxScalar(_ v: UInt32) -> Bool {
    v == 0x7B || v == 0x7D || v == 0x3B || v == 0x3D || v == 0x3C || v == 0x3E || v == 0x28 || v == 0x29 || v == 0x2F || v == 0x5C
}

func isStrongCodeSyntaxScalar(_ v: UInt32) -> Bool {
    v == 0x7B || v == 0x7D || v == 0x3B || v == 0x3D || v == 0x3C || v == 0x3E || v == 0x2F || v == 0x5C
}

func charsContainsCI(_ chars: [UInt32], _ s: Int, _ e: Int, _ pat: [UInt8]) -> Bool {
    if pat.isEmpty || s + pat.count > e { return false }
    let last = e - pat.count
    for i in s...last {
        var ok = true
        for k in 0..<pat.count {
            let lc = otpxASCIILower(chars[i + k])
            if lc > 127 || UInt8(lc) != pat[k] { ok = false; break }
        }
        if ok { return true }
    }
    return false
}

func hasCodeDumpMarker(_ chars: [UInt32], _ s: Int, _ e: Int) -> Bool {
    charsContainsCI(chars, s, e, Array("diff --git".utf8))
        || charsContainsCI(chars, s, e, Array("@@ -".utf8))
        || charsContainsCI(chars, s, e, Array("traceback (most recent".utf8))
        || charsContainsCI(chars, s, e, Array("exception in thread".utf8))
        || charsContainsCI(chars, s, e, Array("\":".utf8))
        || charsContainsCI(chars, s, e, Array(":=".utf8))
        || charsContainsCI(chars, s, e, Array("=>".utf8))
}

func finalizeCodeSpan(_ ws: OTPXWorkspace, _ start: Int, _ end: Int, _ codeTag: UInt8) {
    let s = min(start, ws.bodyLen)
    let e = min(end, ws.bodyLen)
    if s >= e { return }
    var ts = s
    while ts < e && ws.bodyChars[ts] == 0x20 { ts += 1 }
    var te = e
    while te > ts && ws.bodyChars[te - 1] == 0x20 { te -= 1 }
    var hasNewline = false
    var nonWS = 0
    var syntaxCnt = 0
    var strongSyntaxCnt = 0
    for i in ts..<te {
        let ch = ws.bodyChars[i]
        if ch == 0x0A { hasNewline = true }
        else if ch != 0x20 { nonWS += 1 }
        if isCodeSyntaxScalar(ch) { syntaxCnt += 1 }
        if isStrongCodeSyntaxScalar(ch) { strongSyntaxCnt += 1 }
    }
    let isSingleToken = !hasNewline && nonWS >= 1 && nonWS <= 12 && (te - ts) <= 14 && syntaxCnt == 0
    if isSingleToken { return }
    let isDump: Bool
    if codeTag == codeTagPre {
        isDump = strongSyntaxCnt >= 2 || (hasNewline && syntaxCnt >= 2) || hasCodeDumpMarker(ws.bodyChars, ts, te)
    } else {
        isDump = strongSyntaxCnt >= 2 || (hasNewline && syntaxCnt >= 1) || hasCodeDumpMarker(ws.bodyChars, ts, te)
    }
    for i in s..<e {
        ws.bodyStyles[i] &= ~OTPXConst.flagMono
        if isDump {
            ws.bodyStyles[i] |= OTPXConst.flagCodeDump
        }
    }
}

func decodeEntity(_ raw: ArraySlice<UInt8>) -> UInt32? {
    guard let first = raw.first else { return nil }
    if first == 35 {
        let s = raw.startIndex
        if raw.count >= 2 && (raw[s + 1] == 120 || raw[s + 1] == 88) {
            if raw.count == 2 || raw.count > 10 { return nil }
            var val: UInt32 = 0
            for idx in (s + 2)..<raw.endIndex {
                let b = raw[idx]
                let d: UInt32
                if b >= 48 && b <= 57 { d = UInt32(b - 48) }
                else if b >= 97 && b <= 102 { d = UInt32(b - 87) }
                else if b >= 65 && b <= 70 { d = UInt32(b - 55) }
                else { return nil }
                val = val &* 16 &+ d
            }
            return Unicode.Scalar(val) != nil ? val : nil
        } else {
            if raw.count == 1 || raw.count > 9 { return nil }
            var val: UInt32 = 0
            for idx in (s + 1)..<raw.endIndex {
                let b = raw[idx]
                guard b >= 48 && b <= 57 else { return nil }
                val = val &* 10 &+ UInt32(b - 48)
            }
            return Unicode.Scalar(val) != nil ? val : nil
        }
    }
    let name = String(decoding: raw.map { ($0 >= 65 && $0 <= 90) ? ($0 + 32) : $0 }, as: UTF8.self)
    switch name {
    case "nbsp", "ensp", "emsp", "thinsp": return 0x20
    case "amp": return 0x26
    case "lt": return 0x3C
    case "gt": return 0x3E
    case "quot": return 0x22
    case "apos": return 0x27
    case "copy": return 0xA9
    case "reg": return 0xAE
    case "trade": return 0x2122
    case "ndash", "mdash": return 0x2D
    case "hellip": return 0x2026
    case "lsquo", "rsquo": return 0x27
    case "ldquo", "rdquo": return 0x22
    case "bull": return 0x2022
    case "zwnj", "zwj", "shy", "lrm", "rlm": return 0x200B
    case "eacute": return 0xE9
    default: return nil
    }
}


func parseCSSNumber(_ val: ArraySlice<UInt8>) -> (Float, ArraySlice<UInt8>)? {
    var i = val.startIndex
    while i < val.endIndex && (val[i] == 32 || val[i] == 9) { i += 1 }
    var neg = false
    if i < val.endIndex && val[i] == 45 { neg = true; i += 1 }
    else if i < val.endIndex && val[i] == 43 { i += 1 }
    let start = i
    var intPart: Float = 0
    var saw = false
    while i < val.endIndex && val[i] >= 48 && val[i] <= 57 {
        intPart = intPart * 10 + Float(val[i] - 48)
        i += 1; saw = true
    }
    var fracPart: Float = 0
    var fracScale: Float = 0.1
    if i < val.endIndex && val[i] == 46 {
        i += 1
        while i < val.endIndex && val[i] >= 48 && val[i] <= 57 {
            fracPart += Float(val[i] - 48) * fracScale
            fracScale *= 0.1
            i += 1; saw = true
        }
    }
    guard saw, i != start else { return nil }
    var num = intPart + fracPart
    if neg { num = -num }
    let ustart = i
    while i < val.endIndex && ((val[i] >= 65 && val[i] <= 90) || (val[i] >= 97 && val[i] <= 122) || val[i] == 37) {
        i += 1
    }
    return (num, val[ustart..<i])
}

func applyStyleAttr(_ styleVal: ArraySlice<UInt8>, _ flags: inout UInt8, _ hidden: inout Bool) {
    for decl in styleVal.split(separator: 59, omittingEmptySubsequences: false) {
        guard let colon = decl.firstIndex(of: 58) else { continue }
        let prop = trimASCII(decl[decl.startIndex..<colon])
        let val = trimASCII(decl[(colon + 1)..<decl.endIndex])
        if eqCI(prop, Array("display".utf8)) {
            if eqCI(firstToken(val), Array("none".utf8)) { hidden = true }
        } else if eqCI(prop, Array("visibility".utf8)) {
            if eqCI(firstToken(val), Array("hidden".utf8)) { hidden = true }
        } else if eqCI(prop, Array("opacity".utf8)) {
            if let (n, _) = parseCSSNumber(val), n < 0.05 && n >= 0 { hidden = true }
        } else if eqCI(prop, Array("height".utf8)) || eqCI(prop, Array("max-height".utf8)) {
            if let (n, _) = parseCSSNumber(val), n == 0, !containsCI(val, Array("none".utf8)), !containsCI(val, Array("auto".utf8)) {
                hidden = true
            }
        } else if eqCI(prop, Array("color".utf8)) {
            if eqCI(firstToken(val), Array("transparent".utf8)) { hidden = true }
        } else if eqCI(prop, Array("left".utf8)) || eqCI(prop, Array("text-indent".utf8)) {
            if let (n, _) = parseCSSNumber(val), n <= -1000.0 { hidden = true }
        } else if eqCI(prop, Array("font".utf8)) {
            for tok in val.split(whereSeparator: { $0 == 32 || $0 == 9 || $0 == 47 }) {
                if tok.isEmpty { continue }
                if eqCI(tok, Array("bold".utf8)) || eqCI(tok, Array("bolder".utf8)) {
                    flags |= OTPXConst.flagBold
                } else if containsCI(tok, Array("mono".utf8)) || containsCI(tok, Array("courier".utf8)) {
                    flags |= OTPXConst.flagMono
                } else if let (n, unit) = parseCSSNumber(tok) {
                    if unit.isEmpty && n >= 600 && n <= 900 {
                        flags |= OTPXConst.flagBold
                    } else if !unit.isEmpty {
                        let px: Float
                        if eqCI(unit, Array("pt".utf8)) { px = n * 1.333 }
                        else if eqCI(unit, Array("em".utf8)) || eqCI(unit, Array("rem".utf8)) { px = n * 16 }
                        else if unit.count == 1 && unit.first == 37 { px = n * 0.16 }
                        else { px = n }
                        if px >= 20.0 { flags |= OTPXConst.flagLargeFont }
                        if px >= 26.0 { flags |= OTPXConst.flagXLargeFont }
                    }
                }
            }
        } else if eqCI(prop, Array("font-size".utf8)) {
            if let (n, unit) = parseCSSNumber(val) {
                let px: Float
                if eqCI(unit, Array("pt".utf8)) { px = n * 1.333 }
                else if eqCI(unit, Array("em".utf8)) || eqCI(unit, Array("rem".utf8)) { px = n * 16 }
                else if unit.count == 1 && unit.first == 37 { px = n * 0.16 }
                else { px = n }
                if px < 2.0 && n >= 0 { hidden = true }
                if px >= 20.0 { flags |= OTPXConst.flagLargeFont }
                if px >= 26.0 { flags |= OTPXConst.flagXLargeFont }
            }
        } else if eqCI(prop, Array("letter-spacing".utf8)) {
            if let (n, unit) = parseCSSNumber(val) {
                let px: Float
                if eqCI(unit, Array("em".utf8)) || eqCI(unit, Array("rem".utf8)) { px = n * 16 }
                else if eqCI(unit, Array("pt".utf8)) { px = n * 1.333 }
                else { px = n }
                if px > 1.0 { flags |= OTPXConst.flagLetterSpace }
            }
        } else if eqCI(prop, Array("font-weight".utf8)) {
            let v = firstToken(val)
            if eqCI(v, Array("bold".utf8)) || eqCI(v, Array("bolder".utf8)) {
                flags |= OTPXConst.flagBold
            } else if let (n, _) = parseCSSNumber(v), n >= 600 {
                flags |= OTPXConst.flagBold
            }
        } else if eqCI(prop, Array("font-family".utf8)) {
            if containsCI(val, Array("mono".utf8))
                || containsCI(val, Array("courier".utf8))
                || containsCI(val, Array("consolas".utf8))
                || containsCI(val, Array("menlo".utf8))
                || containsCI(val, Array("monaco".utf8))
                || containsCI(val, Array("fira code".utf8))
                || containsCI(val, Array("source code".utf8)) {
                flags |= OTPXConst.flagMono
            }
        }
    }
}

func collectHiddenCSSClasses(_ css: ArraySlice<UInt8>, _ out: inout [UInt32]) {
    var i = css.startIndex
    let end = css.endIndex
    while i < end && out.count < OTPXConst.maxHiddenClasses {
        guard let lb = css[i..<end].firstIndex(of: 123) else { break }
        let sel = trimASCII(css[i..<lb])
        let bs = lb + 1
        guard let rb = css[bs..<end].firstIndex(of: 125) else { break }
        let decls = css[bs..<rb]
        i = rb + 1
        var st: UInt8 = 0
        var hid = false
        applyStyleAttr(decls, &st, &hid)
        guard hid else { continue }
        for part in sel.split(separator: 44, omittingEmptySubsequences: false) {
            let p = trimASCII(part)
            if p.count >= 2 && p.first == 46 {
                let name = p[(p.startIndex + 1)..<p.endIndex]
                let ok = name.allSatisfy { ($0 >= 48 && $0 <= 57) || ($0 >= 65 && $0 <= 90) || ($0 >= 97 && $0 <= 122) || $0 == 45 || $0 == 95 }
                if ok {
                    let h = tagHashLower(name)
                    if out.count < OTPXConst.maxHiddenClasses && !out.contains(h) { out.append(h) }
                }
            }
        }
    }
}

func parseTagAttrs(_ attr: ArraySlice<UInt8>, _ tagName: String, _ flags: inout UInt8, _ hidden: inout Bool, _ hiddenClasses: [UInt32]) -> Bool {
    var i = attr.startIndex
    let n = attr.endIndex
    while i < n {
        while i < n && (isASCIIWS(attr[i]) || attr[i] == 47) { i += 1 }
        if i >= n { break }
        let ns = i
        while i < n && !isASCIIWS(attr[i]) && attr[i] != 61 && attr[i] != 47 { i += 1 }
        let aname = attr[ns..<i]
        while i < n && isASCIIWS(attr[i]) { i += 1 }
        if i >= n || attr[i] != 61 {
            if eqCI(aname, Array("hidden".utf8)) { hidden = true }
            continue
        }
        i += 1
        while i < n && isASCIIWS(attr[i]) { i += 1 }
        if i >= n { break }
        let val: ArraySlice<UInt8>
        if attr[i] == 34 || attr[i] == 39 {
            let q = attr[i]; i += 1
            let vs = i
            while i < n && attr[i] != q { i += 1 }
            val = attr[vs..<i]
            if i < n { i += 1 }
        } else {
            let vs = i
            while i < n && !isASCIIWS(attr[i]) { i += 1 }
            val = attr[vs..<i]
        }
        if eqCI(aname, Array("id".utf8)) &&
            (eqCI(val, Array("divrplyfwdmsg".utf8)) || eqCI(val, Array("appendonsend".utf8))) {
            return true
        }
        if eqCI(aname, Array("style".utf8)) {
            applyStyleAttr(val, &flags, &hidden)
        } else if eqCI(aname, Array("class".utf8)) {
            if containsCI(val, Array("gmail_quote".utf8))
                || containsCI(val, Array("gmail_signature".utf8))
                || containsCI(val, Array("moz-cite-prefix".utf8))
                || containsCI(val, Array("divrplyfwdmsg".utf8))
                || containsCI(val, Array("yahoo_quoted".utf8))
                || containsCI(val, Array("preheader".utf8))
                || containsCI(val, Array("preview-text".utf8)) {
                hidden = true
            }
            for cls in val.split(whereSeparator: isASCIIWS) {
                if !cls.isEmpty && hiddenClasses.contains(tagHashLower(cls)) {
                    hidden = true
                    break
                }
            }
        } else if eqCI(aname, Array("href".utf8)) && tagName == "a" {
            flags |= OTPXConst.flagLink
        } else if eqCI(aname, Array("hidden".utf8)) {
            hidden = true
        } else if eqCI(aname, Array("aria-hidden".utf8)) && eqCI(val, Array("true".utf8)) {
            hidden = true
        } else if eqCI(aname, Array("size".utf8)) && tagName == "font" {
            let v = String(decoding: trimASCII(val), as: UTF8.self)
            if ["5", "6", "7", "+2", "+3", "+4"].contains(v) { flags |= OTPXConst.flagLargeFont }
            if ["6", "7", "+3", "+4"].contains(v) { flags |= OTPXConst.flagXLargeFont }
        }
    }
    return false
}

import Foundation

private func isUnicodeWS(_ sc: Unicode.Scalar) -> Bool {
    sc.properties.isWhitespace || sc.value == 0x20 || sc.value == 0x09 || sc.value == 0x0D || sc.value == 0x0A || sc.value == 0xA0 || sc.value == 0x3000
}

private func trimStartScalars(_ s: String) -> String {
    String(s.unicodeScalars.drop(while: isUnicodeWS))
}

private func trimEndScalars(_ s: String) -> String {
    var scalars = Array(s.unicodeScalars)
    while let last = scalars.last, isUnicodeWS(last) {
        scalars.removeLast()
    }
    return String(String.UnicodeScalarView(scalars))
}

private func isDashedReplyDivider(_ t: String) -> Bool {
    let te = trimEndScalars(t)
    let byteLen = te.utf8.count
    guard byteLen >= 14 && byteLen <= 72 && te.hasPrefix("-----") && te.hasSuffix("-----") else {
        return false
    }
    let innerStart = te.index(te.startIndex, offsetBy: 5)
    let innerEnd = te.index(te.endIndex, offsetBy: -5)
    return te[innerStart..<innerEnd].unicodeScalars.contains(where: { $0.properties.isAlphabetic })
}

private func isReplyCutoff(_ line: String) -> Bool {
    let t = trimStartScalars(line)
    return isDashedReplyDivider(t)
        || t.hasPrefix("-----Original Message-----")
        || t.hasPrefix("---------- Forwarded message")
        || t == "--"
}

private func lineStartsQuote(_ line: String) -> Bool {
    let t = trimStartScalars(line)
    return t.hasPrefix(">") || t == "--" || t.hasPrefix("Sent from my ") || isReplyCutoff(line)
}

private func isAttributionStart(_ line: String) -> Bool {
    let t = trimStartScalars(line)
    return t.hasPrefix("On ") || t.hasPrefix("Am ") || t.hasPrefix("Le ") || t.hasPrefix("El ")
}

private let attributionEnds = [
    "wrote:", "wrote：", "schrieb:", "写道：", "写道:", "a écrit :", "a écrit:", "escribió:",
    "a e\u{301}crit :", "a e\u{301}crit:", "escribio\u{301}:",
]

private func isAttributionEnd(_ line: String) -> Bool {
    let t = trimStartScalars(line).trimmingCharacters(in: .whitespacesAndNewlines)
    return attributionEnds.contains { t.utf8.elementsEqual($0.utf8) }
}

private func isFenceLine(_ line: String) -> Bool {
    let t = trimStartScalars(line)
    return t.hasPrefix("```") || t.hasPrefix("~~~")
}

private func isDiffStartLine(_ line: String) -> Bool {
    let bytes = Array(line.utf8)
    if bytes.count >= 11 && eqCI(bytes[0..<11], Array("diff --git ".utf8)) { return true }
    return line.hasPrefix("@@ -") || line.hasPrefix("--- a/") || line.hasPrefix("+++ b/")
}

private func isPlainCodeDumpLine(_ line: String) -> Bool {
    let t = trimStartScalars(line)
    if t.isEmpty { return false }
    if t.hasPrefix("Traceback (most recent call last)") || t.hasPrefix("Exception in thread ") || t.hasPrefix("Caused by:") {
        return true
    }
    if t.hasPrefix("at ") && t.contains("(") && t.contains(")") { return true }
    if t.hasPrefix("File \"") && t.contains(", line ") { return true }
    if t.hasPrefix("\"") && t.contains("\":") { return true }
    if (t.hasPrefix("{") || t.hasPrefix("[")) && t.contains("\":") { return true }
    let b = Array(t.utf8)
    if b[0] == 60 && b.count > 2 && (b[1] == 47 || (b[1] >= 65 && b[1] <= 90) || (b[1] >= 97 && b[1] <= 122))
        && t.contains(">") && (t.contains("</") || t.contains("=\"")) {
        return true
    }
    return false
}

private func scanPlainLine(_ line: String, _ ws: OTPXWorkspace, _ style: UInt8, _ curBlock: inout UInt16, _ blockOpen: inout Bool) -> Bool {
    let bytes = Array(line.utf8)
    let slice = bytes[...]
    var i = 0
    while i < bytes.count {
        if ws.bodyLen >= OTPXConst.maxTextChars { return true }
        if matchURLPrefixBytes(slice, i) {
            let nextI = skipURLBytes(slice, i)
            pushCharBody(ws, OTPXConst.urlPlaceholder, style, &curBlock, &blockOpen)
            i = nextI
            continue
        }
        if bytes[i] < 0x80 {
            pushCharBody(ws, UInt32(bytes[i]), style, &curBlock, &blockOpen)
            i += 1
        } else {
            var nb = i + 1
            while nb < bytes.count && bytes[nb] >= 0x80 { nb += 1 }
            let s = String(decoding: bytes[i..<nb], as: UTF8.self)
            for sc in s.unicodeScalars {
                if ws.bodyLen >= OTPXConst.maxTextChars { return true }
                pushCharBody(ws, sc.value, style, &curBlock, &blockOpen)
            }
            i = nb
        }
    }
    return false
}

func stripReply(_ ws: OTPXWorkspace) {
    var previous = (start: 0, sender: false, date: false)
    for i in 0..<ws.blockCount {
        if i + 1 < ws.blockCount && ws.blockLabel[i + 1] == i {
            continue
        }
        let paired = i > 0 && ws.blockLabel[i] == i - 1
        let start = paired ? i - 1 : i
        let line = ws.bodyChars[Int(ws.blockStart[i])..<Int(ws.blockEnd[i])]
        let label = ws.bodyChars[Int(ws.blockStart[start])..<Int(ws.blockEnd[start])]
        let key = label.prefix(while: { $0 != 58 })
        let value = paired ? line : line.dropFirst(key.count + 1)
        let field = (1...16).contains(key.count) && !value.isEmpty
        let numbers = line.split(whereSeparator: { !otpxIsDigit($0) })
        let dated = numbers.count >= 2 && numbers.contains { digits in
            digits.count == 4 && (digits.starts(with: [49, 57]) || digits.starts(with: [50, 48]))
        }
        let header = key.lazy.map(otpxASCIILower)
        let date = field && (dated || header.elementsEqual("sent".utf8.map(UInt32.init))
            || header.elementsEqual("date".utf8.map(UInt32.init)))
        let sender = field && !date && !value.contains(OTPXConst.urlPlaceholder) && value.count <= 96
            && (value.contains(64) || !value.contains(where: otpxIsDigit))
        let envelope = (previous.sender && date) || (previous.date && sender)
        let shortIntro = line.starts(with: "On ".utf8.map(UInt32.init)) && line.count(where: { $0 == 32 }) <= 3
        let attribution = line.last == 58 && (dated || ((!numbers.isEmpty || line.contains(64) || shortIntro)
            && attributionEnds.contains { end in
                line.suffix(end.unicodeScalars.count).elementsEqual(end.unicodeScalars.lazy.map(\.value))
            }))
        if envelope || attribution {
            ws.blockCount = envelope ? previous.start : start
            ws.bodyLen = Int(ws.blockStart[ws.blockCount])
            ws.bodyTruncated = false
            break
        }
        previous = (start, sender, date)
    }
}

func otpxScanPlain(_ input: String, _ ws: OTPXWorkspace) {
    var curBlock: UInt16 = 0
    var blockOpen = false
    let lines = input.unicodeScalars.split(separator: Unicode.Scalar(10), omittingEmptySubsequences: false)
    var pendingAttribution = false
    var inFence = false
    var inDiff = false
    for (idx, rawSlice) in lines.enumerated() {
        let hasNext = idx + 1 < lines.count
        var slice = rawSlice
        if slice.last == Unicode.Scalar(13) { slice = slice.dropLast() }
        let line = String(slice)
        if isFenceLine(line) {
            inFence = !inFence
            if hasNext { emitBlockBreak(ws, &curBlock, &blockOpen) }
            continue
        }
        if !inFence {
            if hasNext && trimStartScalars(line).hasPrefix("From:") {
                let next = trimStartScalars(String(lines[idx + 1]))
                if next.hasPrefix("Sent:") || next.hasPrefix("Date:") {
                    break
                }
            }
            if isReplyCutoff(line) || (pendingAttribution && isAttributionEnd(line)) { break }
            if isAttributionStart(line) {
                if hasNext {
                    var nxt = lines[idx + 1]
                    if nxt.last == Unicode.Scalar(13) { nxt = nxt.dropLast() }
                    if isAttributionEnd(String(nxt)) { break }
                }
                pendingAttribution = true
            } else {
                pendingAttribution = false
            }
            if lineStartsQuote(line) { continue }
        }
        if line.unicodeScalars.allSatisfy(isUnicodeWS) {
            inDiff = false
            if hasNext { emitBlockBreak(ws, &curBlock, &blockOpen) }
            continue
        }
        if isDiffStartLine(line) {
            inDiff = true
        } else if inDiff {
            let first = line.utf8.first ?? 0
            if first != 43 && first != 45 && first != 32 && first != 64 && !line.hasPrefix("index ") {
                inDiff = false
            }
        }
        let lineStyle: UInt8 = (inFence || inDiff || isPlainCodeDumpLine(line)) ? OTPXConst.flagCodeDump : 0
        let overflowed = scanPlainLine(line, ws, lineStyle, &curBlock, &blockOpen)
        if overflowed {
            ws.bodyTruncated = true
            break
        }
        if hasNext && ws.bodyLen < OTPXConst.maxTextChars { emitBlockBreak(ws, &curBlock, &blockOpen) }
        if ws.bodyLen >= OTPXConst.maxTextChars {
            if hasNext { ws.bodyTruncated = true }
            break
        }
    }
    closeBlock(ws, &curBlock, &blockOpen)
}

func otpxScanSubject(_ input: String, _ ws: OTPXWorkspace) {
    var subject = input.unicodeScalars.drop(while: isUnicodeWS)
    while subject.first == "[", let end = subject.firstIndex(of: "]") {
        subject = subject[subject.index(after: end)...].drop(while: isUnicodeWS)
    }
    if let colon = subject.firstIndex(where: { $0 == ":" || $0 == "：" }) {
        let prefix = trimEndScalars(String(subject[..<colon]))
        if ["re", "fwd", "fw", "aw", "antw", "sv", "vs", "res", "enc", "答复", "回复", "转发"]
            .contains(where: { eqCI(Array(prefix.utf8)[...], Array($0.utf8)) }) {
            return
        }
    }
    let bytes = Array(input.utf8)
    let slice = bytes[...]
    var len = 0
    var i = 0
    while i < bytes.count {
        if len >= OTPXConst.maxSubjChars {
            ws.subjTruncated = true
            break
        }
        if matchURLPrefixBytes(slice, i) {
            let nextI = skipURLBytes(slice, i)
            ws.subjChars[len] = OTPXConst.urlPlaceholder
            len += 1
            i = nextI
            continue
        }
        if bytes[i] < 0x80 {
            let raw = UInt32(bytes[i])
            i += 1
            guard let nc = otpxNormalizeScalar(raw) else { continue }
            let out: UInt32 = otpxIsWS(nc) ? 0x20 : nc
            if out == 0x20 && (len == 0 || ws.subjChars[len - 1] == 0x20) { continue }
            ws.subjChars[len] = out
            len += 1
        } else {
            var nb = i + 1
            while nb < bytes.count && bytes[nb] >= 0x80 { nb += 1 }
            let s = String(decoding: bytes[i..<nb], as: UTF8.self)
            for sc in s.unicodeScalars {
                if len >= OTPXConst.maxSubjChars {
                    ws.subjTruncated = true
                    break
                }
                guard let nc = otpxNormalizeScalar(sc.value) else { continue }
                let out: UInt32 = otpxIsWS(nc) ? 0x20 : nc
                if out == 0x20 && (len == 0 || ws.subjChars[len - 1] == 0x20) { continue }
                ws.subjChars[len] = out
                len += 1
            }
            i = nb
        }
    }
    while len > 0 && ws.subjChars[len - 1] == 0x20 { len -= 1 }
    ws.subjLen = len
}

func otpxScanFromRoles(_ from: String, _ ws: OTPXWorkspace) {
    let bytes = Array(from.utf8)
    var outLen = 0
    var i = 0
    var prevNo = false
    var prevSign = false
    var emittedHashes: [UInt32] = []

    func pushRole(_ role: String) {
        let rb = Array(role.utf8)
        let h = tagHashLower(rb[...])
        if emittedHashes.contains(h) { return }
        if emittedHashes.count < 16 { emittedHashes.append(h) }
        let need = rb.count + 1 + (outLen > 0 ? 1 : 0)
        if outLen + need > OTPXConst.maxFromChars { return }
        if outLen > 0 { ws.fromChars[outLen] = 0x20; outLen += 1 }
        ws.fromChars[outLen] = 0x40; outLen += 1
        for b in rb { ws.fromChars[outLen] = UInt32(b); outLen += 1 }
    }

    while i < bytes.count {
        while i < bytes.count && !isASCIIAlnumByte(bytes[i]) { i += 1 }
        let s = i
        while i < bytes.count && isASCIIAlnumByte(bytes[i]) { i += 1 }
        if i <= s { break }
        let tlen = min(i - s, 24)
        let lowerBytes = bytes[s..<(s + tlen)].map { ($0 >= 65 && $0 <= 90) ? ($0 + 32) : $0 }
        let tok = String(decoding: lowerBytes, as: UTF8.self)
        if tok == "example" || (lowerBytes.count >= 8 && lowerBytes.allSatisfy(isASCIIHexByte)) {
            prevNo = false; prevSign = false
            continue
        }
        if prevNo && tok == "reply" {
            pushRole("noreply")
            prevNo = false; prevSign = false
            continue
        }
        if prevSign && tok == "in" {
            pushRole("signin")
            prevNo = false; prevSign = false
            continue
        }
        if senderRoles.contains(tok) {
            pushRole(tok)
        }
        prevNo = tok == "no"
        prevSign = tok == "sign"
    }
    ws.fromLen = outLen
}

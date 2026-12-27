import Foundation

extension OTPXExtractor {
    func checkSoleLine(_ c: [UInt32], _ n: Int, _ start: Int, _ end: Int) -> Bool {
        var l = start
        while l > 0 && c[l - 1] != 0x0A {
            if !otpxIsPunctOrWS(c[l - 1]) { return false }
            l -= 1
        }
        var r = end
        while r < n && c[r] != 0x0A {
            if !otpxIsPunctOrWS(c[r]) { return false }
            r += 1
        }
        return true
    }

    func checkSoleBlock(_ ws: OTPXWorkspace, _ blockID: Int, _ start: Int, _ end: Int) -> Bool {
        if blockID >= ws.blockCount || blockID >= OTPXConst.maxBlocks {
            return checkSoleLine(ws.bodyChars, ws.bodyLen, start, end)
        }
        let bs = min(Int(ws.blockStart[blockID]), ws.bodyLen)
        let be = min(Int(ws.blockEnd[blockID]), ws.bodyLen)
        if start < bs || end > be {
            return checkSoleLine(ws.bodyChars, ws.bodyLen, start, end)
        }
        for i in bs..<start where !otpxIsPunctOrWS(ws.bodyChars[i]) { return false }
        for i in end..<be where !otpxIsPunctOrWS(ws.bodyChars[i]) { return false }
        return true
    }

    func checkPrefixMarkers(_ c: [UInt32], _ start: Int) -> (Bool, Bool) {
        let hash = start >= 1 && c[start - 1] == 0x23
        let gDash = start >= 2
            && c[start - 1] == 0x2D
            && (c[start - 2] == 0x47 || c[start - 2] == 0x67)
            && (start == 2 || !otpxIsAlnum(c[start - 3]))
        return (gDash, hash)
    }

    func tryGrouped(_ c: [UInt32], _ n: Int, _ i: Int) -> (Int, [UInt8])? {
        for g in [3, 4] {
            guard i + g < n, otpxIsDigit(c[i]) else { continue }
            var second = i + g
            while second < n && c[second] == 0x20 {
                second += 1
            }
            guard second < n else { continue }
            let ambiguous = c[second] == 0x2F || c[second] == 0x7C
            if ambiguous || c[second] == 0x2D {
                second += 1
                while second < n && c[second] == 0x20 {
                    second += 1
                }
            }
            let total = second + g - i
            if second > i + g && i + total <= n {
                if i > 0 && (otpxIsAlnum(c[i - 1]) || c[i - 1] == 0x2D) { continue }
                if i + total < n && (otpxIsAlnum(c[i + total]) || c[i + total] == 0x2D) { continue }
                var ok = true
                for k in 0..<g {
                    if !otpxIsDigit(c[i + k]) || !otpxIsDigit(c[second + k]) { ok = false; break }
                }
                if ok && ambiguous {
                    return (second + g, [])
                }
                if ok {
                    var out: [UInt8] = []
                    out.reserveCapacity(g * 2)
                    for k in 0..<g { out.append(UInt8(c[i + k])) }
                    for k in 0..<g { out.append(UInt8(c[second + k])) }
                    return (i + total, out)
                }
            }
        }
        return nil
    }

    func isWordPlusDigits(_ bytes: [UInt8]) -> Bool {
        let n = bytes.count
        var i = 0
        var u1 = 0
        while i < n && bytes[i] >= 65 && bytes[i] <= 90 { u1 += 1; i += 1 }
        var l1 = 0
        while i < n && bytes[i] >= 97 && bytes[i] <= 122 { l1 += 1; i += 1 }
        var d1 = 0
        while i < n && bytes[i] >= 48 && bytes[i] <= 57 { d1 += 1; i += 1 }
        if u1 >= 1 && u1 <= 2 && l1 >= 2 && d1 >= 1 && i == n { return true }

        if n >= 5 && bytes[0] >= 97 && bytes[0] <= 122 && bytes[1] >= 65 && bytes[1] <= 90 {
            var j = 2
            var l2 = 0
            while j < n && bytes[j] >= 97 && bytes[j] <= 122 { l2 += 1; j += 1 }
            var d2 = 0
            while j < n && bytes[j] >= 48 && bytes[j] <= 57 { d2 += 1; j += 1 }
            if l2 >= 2 && d2 >= 1 && j == n { return true }
        }

        var k = 0
        var d0 = 0
        while k < n && bytes[k] >= 48 && bytes[k] <= 57 { d0 += 1; k += 1 }
        var u2 = 0
        while k < n && bytes[k] >= 65 && bytes[k] <= 90 { u2 += 1; k += 1 }
        var l3 = 0
        while k < n && bytes[k] >= 97 && bytes[k] <= 122 { l3 += 1; k += 1 }
        return d0 >= 1 && d0 <= 4 && u2 <= 1 && l3 >= 2 && k == n
    }

    func charClassSwitches(_ bytes: [UInt8]) -> Int {
        if bytes.count <= 1 { return 0 }
        var switches = 0
        var prev: UInt8 = (bytes[0] >= 48 && bytes[0] <= 57) ? 1 : ((bytes[0] >= 65 && bytes[0] <= 90) ? 2 : 3)
        for idx in 1..<bytes.count {
            let b = bytes[idx]
            let cur: UInt8 = (b >= 48 && b <= 57) ? 1 : ((b >= 65 && b <= 90) ? 2 : 3)
            if cur != prev { switches += 1 }
            prev = cur
        }
        return switches
    }

    func classifyToken(_ c: [UInt32], _ start: Int, _ end: Int) -> ([UInt8], UInt8, Bool)? {
        let len = end - start
        if len < 4 || len > 8 { return nil }
        var hasD = false, hasU = false, hasL = false
        var bytes: [UInt8] = []
        var lower: [UInt8] = []
        bytes.reserveCapacity(len)
        lower.reserveCapacity(len)
        for idx in start..<end {
            let sc = c[idx]
            if otpxIsDigit(sc) { hasD = true }
            else if otpxIsUpper(sc) { hasU = true }
            else if otpxIsLower(sc) { hasL = true }
            else { return nil }
            bytes.append(UInt8(sc))
            lower.append(UInt8(otpxASCIILower(sc)))
        }
        if hasD && !hasU && !hasL { return (bytes, OTPXConst.kindDigit, false) }
        if hasD && hasU && !hasL && len >= 5 { return (bytes, OTPXConst.kindAlnumUpper, false) }
        if !hasD && hasU && hasL && len >= 5 {
            let restLower = ((start + 1)..<end).allSatisfy { otpxIsLower(c[$0]) }
            let isTitle = otpxIsUpper(c[start]) && restLower
            if isTitle { return nil }
            if otpxBloomContains(model.bytes, offset: model.bloomOffset, count: model.bloomLen, k: model.bloomK, word: lower) {
                return nil
            }
            return (bytes, OTPXConst.kindAlphaMixed, false)
        }
        if hasD && hasU && hasL && len >= 5 {
            if isWordPlusDigits(bytes) || charClassSwitches(bytes) < 2 {
                return nil
            }
            return (bytes, OTPXConst.kindAlphaMixed, false)
        }
        return nil
    }

    func upsert(
        _ cands: inout [SwiftCandidate],
        bytes: [UInt8],
        kind: UInt8,
        isSubject: Bool,
        start: Int,
        end: Int,
        style: UInt8,
        soleBlock: Bool,
        soleLine: Bool,
        blockID: Int,
        gDash: Bool,
        hashPref: Bool,
        isTitle: Bool
    ) {
        for idx in 0..<cands.count where cands[idx].bytes == bytes {
            cands[idx].occurrenceCount = min(255, cands[idx].occurrenceCount + 1)
            if isSubject {
                if !cands[idx].seenInSubject {
                    cands[idx].seenInSubject = true
                    cands[idx].subjStart = start
                    cands[idx].subjEnd = end
                }
                if gDash { cands[idx].precededByGDash = true }
                if hashPref { cands[idx].precededByHash = true }
            } else {
                var tmp = cands[idx]
                tmp.bestStyle = style
                tmp.soleBlock = soleBlock
                tmp.soleLine = soleLine
                if !cands[idx].seenInBody || tmp.salienceScore() > cands[idx].salienceScore() {
                    cands[idx].seenInBody = true
                    cands[idx].bodyStart = start
                    cands[idx].bodyEnd = end
                    cands[idx].bestStyle = style
                    cands[idx].soleBlock = soleBlock
                    cands[idx].soleLine = soleLine
                    cands[idx].blockID = blockID
                    cands[idx].precededByGDash = cands[idx].precededByGDash || gDash
                    cands[idx].precededByHash = hashPref
                }
            }
            return
        }
        guard cands.count < OTPXConst.maxCandidates else { return }
        var c = SwiftCandidate(bytes: bytes, kind: kind, precededByGDash: gDash, precededByHash: hashPref, isTitleCase: isTitle)
        if isSubject {
            c.seenInSubject = true
            c.subjStart = start
            c.subjEnd = end
        } else {
            c.seenInBody = true
            c.bodyStart = start
            c.bodyEnd = end
            c.bestStyle = style
            c.soleBlock = soleBlock
            c.soleLine = soleLine
            c.blockID = blockID
        }
        cands.append(c)
    }

    func extractCandidates(ws: OTPXWorkspace, isSubject: Bool, isComplete: Bool, cands: inout [SwiftCandidate]) {
        let chars = isSubject ? ws.subjChars : ws.bodyChars
        let mask = isSubject ? ws.subjMask : ws.bodyMask
        let n = isSubject ? ws.subjLen : ws.bodyLen
        let truncEnd = isSubject ? ws.subjTruncated : (!isComplete || ws.bodyTruncated)
        var i = 0
        while i < n {
            if !otpxIsAlnum(chars[i]) { i += 1; continue }
            if let (end, gb) = tryGrouped(chars, n, i) {
                if gb.isEmpty || otpxAnyMasked(mask, i, end) || (truncEnd && end >= n) {
                    i = end
                    continue
                }
                var st: UInt8 = 0
                var sb = false, sl = false, bid = 0
                let (gd, hp) = checkPrefixMarkers(chars, i)
                if !isSubject {
                    for k in i..<end { st |= ws.bodyStyles[k] }
                    if (st & OTPXConst.flagCodeDump) != 0 { i = end; continue }
                    bid = Int(ws.bodyBlocks[i])
                    sb = checkSoleBlock(ws, bid, i, end)
                    sl = checkSoleLine(chars, n, i, end)
                }
                upsert(&cands, bytes: gb, kind: OTPXConst.kindGrouped, isSubject: isSubject, start: i, end: end, style: st, soleBlock: sb, soleLine: sl, blockID: bid, gDash: gd, hashPref: hp, isTitle: false)
                i = end
                continue
            }
            let start = i
            while i < n && otpxIsAlnum(chars[i]) { i += 1 }
            let end = i
            if otpxAnyMasked(mask, start, end) || (truncEnd && end >= n) { continue }
            guard let (cb, kind, isTitle) = classifyToken(chars, start, end) else { continue }
            var st: UInt8 = 0
            var sb = false, sl = false, bid = 0
            let (gd, hp) = checkPrefixMarkers(chars, start)
            if !isSubject {
                for k in start..<end { st |= ws.bodyStyles[k] }
                if (st & OTPXConst.flagCodeDump) != 0 { continue }
                bid = Int(ws.bodyBlocks[start])
                sb = checkSoleBlock(ws, bid, start, end)
                sl = checkSoleLine(chars, n, start, end)
            }
            if kind == OTPXConst.kindAlphaMixed {
                let salientMask: UInt8 = OTPXConst.flagHeading | OTPXConst.flagLargeFont | OTPXConst.flagXLargeFont | OTPXConst.flagLetterSpace | OTPXConst.flagBold | OTPXConst.flagMono
                let unstyledInline = isSubject || (!sb && !sl && (st & salientMask) == 0)
                let hasD = cb.contains { $0 >= 48 && $0 <= 57 }
                if hasD {
                    if isSubject || (st & OTPXConst.flagLink) != 0 { continue }
                    if unstyledInline && charClassSwitches(cb) < 4 { continue }
                } else if unstyledInline {
                    var switches = 0
                    var prevU = cb[0] >= 65 && cb[0] <= 90
                    for idx in 1..<cb.count {
                        let curU = cb[idx] >= 65 && cb[idx] <= 90
                        if curU != prevU { switches += 1 }
                        prevU = curU
                    }
                    if switches < 4 { continue }
                }
            }
            upsert(&cands, bytes: cb, kind: kind, isSubject: isSubject, start: start, end: end, style: st, soleBlock: sb, soleLine: sl, blockID: bid, gDash: gd, hashPref: hp, isTitle: isTitle)
        }
    }

}

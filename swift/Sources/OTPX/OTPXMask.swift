import Foundation

@inline(__always)
func otpxSetMask(_ mask: inout [UInt8], _ start: Int, _ end: Int) {
    let cap = mask.count * 8
    let s = min(max(0, start), cap)
    let e = min(max(0, end), cap)
    if s >= e { return }
    for i in s..<e {
        mask[i >> 3] |= UInt8(1 << (i & 7))
    }
}

@inline(__always)
func otpxIsMasked(_ mask: [UInt8], _ idx: Int) -> Bool {
    let byte = idx >> 3
    if byte >= mask.count { return false }
    return (mask[byte] & UInt8(1 << (idx & 7))) != 0
}

@inline(__always)
func otpxAnyMasked(_ mask: [UInt8], _ start: Int, _ end: Int) -> Bool {
    for i in start..<end where otpxIsMasked(mask, i) { return true }
    return false
}

private func matchCI(_ c: [UInt32], _ n: Int, _ pos: Int, _ pat: [UInt8]) -> Bool {
    if pos + pat.count > n { return false }
    for i in 0..<pat.count {
        let ch = otpxASCIILower(c[pos + i])
        if ch > 127 || UInt8(ch) != pat[i] { return false }
    }
    return true
}

private func digitsCount(_ c: [UInt32], _ n: Int, _ pos: Int) -> Int {
    var i = pos
    while i < n && otpxIsDigit(c[i]) { i += 1 }
    return i - pos
}

private func parseU32Digits(_ c: [UInt32], _ pos: Int, _ len: Int) -> UInt32 {
    var v: UInt32 = 0
    for i in 0..<len { v = v * 10 + (c[pos + i] - 0x30) }
    return v
}

private let monthNames: [[UInt8]] = [
    "september", "november", "december", "february", "january", "october", "august",
    "april", "march", "july", "june", "may", "sept", "jan", "feb", "mar", "apr",
    "jun", "jul", "aug", "sep", "oct", "nov", "dec"
].map { Array($0.utf8) }

private let tzNames: [[UInt8]] = [
    "utc", "gmt", "pst", "pdt", "est", "edt", "cst", "cdt", "jst", "kst", "cet", "cest"
].map { Array($0.utf8) }

private let currPrefixes: [[UInt8]] = [
    "usd", "eur", "gbp", "jpy", "cny", "rmb", "sgd", "aud", "cad", "hkd"
].map { Array($0.utf8) }

private let currSuffixes: [[UInt8]] = [
    "usd", "eur", "gbp", "jpy", "cny", "rmb", "sgd", "aud", "cad"
].map { Array($0.utf8) }

private func matchMonth(_ c: [UInt32], _ n: Int, _ pos: Int) -> Int? {
    for m in monthNames where matchCI(c, n, pos, m) {
        let end = pos + m.count
        if end == n || !otpxIsAlpha(c[end]) { return end }
    }
    return nil
}

private func maskTZSuffix(_ c: [UInt32], _ n: Int, _ p0: Int) -> Int {
    var pos = p0
    while pos < n && c[pos] == 0x20 { pos += 1 }
    if matchCI(c, n, pos, [97, 109]) || matchCI(c, n, pos, [112, 109]) {
        let e = pos + 2
        if e == n || !otpxIsAlpha(c[e]) {
            pos = e
            while pos < n && c[pos] == 0x20 { pos += 1 }
        }
    }
    for tz in tzNames where matchCI(c, n, pos, tz) {
        var e = pos + tz.count
        if e < n && (c[e] == 0x2B || c[e] == 0x2D) {
            e += 1
            let d1 = digitsCount(c, n, e)
            if d1 >= 1 && d1 <= 2 {
                e += d1
                if e < n && c[e] == 0x3A {
                    if digitsCount(c, n, e + 1) == 2 { e += 3 }
                } else if digitsCount(c, n, e) == 2 { e += 2 }
            }
        }
        if e == n || !otpxIsAlpha(c[e]) { return e }
    }
    if pos < n && c[pos] == 0x5A { return pos + 1 }
    if pos < n && (c[pos] == 0x2B || c[pos] == 0x2D) {
        if digitsCount(c, n, pos + 1) == 2 {
            let e = pos + 3
            if e < n && c[e] == 0x3A && digitsCount(c, n, e + 1) == 2 { return e + 3 }
            if digitsCount(c, n, e) == 2 { return e + 2 }
        }
    }
    return pos
}

private func maskTimeAt(_ c: [UInt32], _ n: Int, _ pos: Int) -> Int? {
    let d1 = digitsCount(c, n, pos)
    if (d1 == 1 || d1 == 2) && pos + d1 + 2 < n && c[pos + d1] == 0x3A {
        if digitsCount(c, n, pos + d1 + 1) == 2 {
            var e = pos + d1 + 3
            if e < n && c[e] == 0x3A && digitsCount(c, n, e + 1) == 2 {
                e += 3
                if e < n && c[e] == 0x2E {
                    let df = digitsCount(c, n, e + 1)
                    if df > 0 && df <= 9 { e += 1 + df }
                }
            }
            let e2 = maskTZSuffix(c, n, e)
            return e2 > e ? e2 : e
        }
    }
    return nil
}

private func maskGitDiffLine(_ c: [UInt32], _ s: Int, _ e: Int, _ mask: inout [UInt8], _ inDiff: Bool) -> Bool {
    if e <= s { return false }
    if matchCI(c, e, s, Array("diff --git ".utf8)) { otpxSetMask(&mask, s, e); return true }
    if matchCI(c, e, s, Array("@@ -".utf8)) { otpxSetMask(&mask, s, e); return true }
    if inDiff && (c[s] == 0x2B || c[s] == 0x2D) { otpxSetMask(&mask, s, e); return true }
    if matchCI(c, e, s, Array("index ".utf8)) && e - s >= 15 { otpxSetMask(&mask, s, e); return true }
    if matchCI(c, e, s, Array("commit ".utf8)) && e - s >= 14 {
        var j = s + 7
        var hexOK = true
        var count = 0
        while j < e && !otpxIsWS(c[j]) {
            if !otpxIsHex(c[j]) { hexOK = false; break }
            count += 1; j += 1
        }
        if hexOK && count >= 7 { otpxSetMask(&mask, s, j) }
    }
    if c[s] == 0x2B || c[s] == 0x2D {
        var j = s + 1
        while j < e && c[j] == 0x20 { j += 1 }
        let d = digitsCount(c, e, j)
        if d >= 1 && d <= 6 && j + d < e && (c[j + d] == 0x3A || c[j + d] == 0x7C) {
            otpxSetMask(&mask, s, j + d + 1)
        }
    }
    let d1 = digitsCount(c, e, s)
    if d1 >= 1 && d1 <= 6 && s + d1 < e && c[s + d1] == 0x20 {
        var j = s + d1
        while j < e && c[j] == 0x20 { j += 1 }
        let d2 = digitsCount(c, e, j)
        if d2 >= 1 && d2 <= 6 && j + d2 < e && (c[j + d2] == 0x2B || c[j + d2] == 0x2D) {
            otpxSetMask(&mask, s, j + d2 + 1)
        }
    }
    return inDiff
}

private func matchCompositeID(_ c: [UInt32], _ n: Int, _ start: Int) -> Int? {
    var i = start
    var segs = 0
    var totalDigits = 0
    var lastEnd = start
    while true {
        let ss = i
        var sd = 0
        while i < n && otpxIsAlnum(c[i]) {
            if otpxIsDigit(c[i]) { sd += 1 }
            i += 1
        }
        if i == ss { break }
        segs += 1
        totalDigits += sd
        lastEnd = i
        if i + 1 < n && otpxIsAlnum(c[i + 1]) {
            let sep = c[i]
            if sep == 0x2D || sep == 0x2E || (sep == 0x3A && sd > 0) {
                i += 1; continue
            }
        }
        break
    }
    if segs >= 3 && totalDigits >= 4 { return lastEnd }
    if segs == 1 && totalDigits >= 9 { return lastEnd }
    return nil
}

private func matchCurrPrefix(_ c: [UInt32], _ n: Int, _ i: Int, _ leftBound: Bool) -> Bool {
    if !leftBound { return false }
    for p in currPrefixes where matchCI(c, n, i, p) {
        let e = i + p.count
        if e < n && (c[e] == 0x20 || otpxIsDigit(c[e])) { return true }
    }
    return matchCI(c, n, i, [117, 115, 36])
        || matchCI(c, n, i, [104, 107, 36])
        || (i + 3 <= n && otpxASCIILower(c[i]) == 99 && otpxASCIILower(c[i + 1]) == 110 && c[i + 2] == 0xA5)
}

private func matchCurrSuffix(_ c: [UInt32], _ n: Int, _ i: Int) -> Int? {
    if i >= n { return nil }
    if c[i] == 0x5143 || c[i] == 0x5186 || c[i] == 0xC6D0 { return i + 1 }
    for p in currSuffixes where matchCI(c, n, i, p) {
        let e = i + p.count
        if e == n || !otpxIsAlpha(c[e]) { return e }
    }
    return nil
}

func otpxBuildMask(_ c: [UInt32], _ n: Int, _ mask: inout [UInt8]) {
    var ls = 0
    var inDiff = false
    while ls < n {
        var le = ls
        while le < n && c[le] != 0x0A { le += 1 }
        inDiff = maskGitDiffLine(c, ls, le, &mask, inDiff)
        ls = le < n ? le + 1 : n
    }

    var i = 0
    while i < n {
        let ch = c[i]
        let lb = i == 0 || !otpxIsAlnum(c[i - 1])

        if lb && (matchCI(c, n, i, Array("https://".utf8))
            || matchCI(c, n, i, Array("http://".utf8))
            || matchCI(c, n, i, Array("ftp://".utf8))
            || matchCI(c, n, i, Array("mailto:".utf8))
            || matchCI(c, n, i, Array("www.".utf8))) {
            var j = i
            while j < n && !otpxIsWS(c[j]) && !([0x3C, 0x3E, 0x22, 0x27, 0x29, 0x5D, 0x7D, 0x2C] as [UInt32]).contains(c[j]) {
                j += 1
            }
            while j > i && ([0x2E, 0x3B, 0x3A, 0x21, 0x3F] as [UInt32]).contains(c[j - 1]) { j -= 1 }
            otpxSetMask(&mask, i, j)
            i = j; continue
        }

        if ch == 0x40 && i > 0 && i + 3 < n {
            var l = i
            while l > 0 && (otpxIsAlnum(c[l - 1]) || ([0x2E, 0x5F, 0x25, 0x2B, 0x2D] as [UInt32]).contains(c[l - 1])) { l -= 1 }
            var r = i + 1
            var hasDot = false
            while r < n && (otpxIsAlnum(c[r]) || c[r] == 0x2D || c[r] == 0x2E) {
                if c[r] == 0x2E { hasDot = true }
                r += 1
            }
            while r > i + 1 && c[r - 1] == 0x2E { r -= 1 }
            if l < i && hasDot && r > i + 3 {
                otpxSetMask(&mask, l, r)
                i = r; continue
            }
        }

        if ch == 0xA9 || (lb && matchCI(c, n, i, [40, 99, 41])) || (lb && matchCI(c, n, i, Array("copyright".utf8))) {
            var j = i + (ch == 0xA9 ? 1 : (matchCI(c, n, i, [40, 99, 41]) ? 3 : 9))
            let lim = min(n, j + 40)
            var lastYearEnd: Int? = nil
            while j < lim && c[j] != 0x0A {
                if otpxIsDigit(c[j]) && digitsCount(c, n, j) == 4 {
                    let y = parseU32Digits(c, j, 4)
                    if y >= 1970 && y <= 2099 {
                        j += 4; lastYearEnd = j
                        if j < lim && (c[j] == 0x2D || c[j] == 0x2F) && j + 5 <= n && digitsCount(c, n, j + 1) == 4 {
                            let y2 = parseU32Digits(c, j + 1, 4)
                            if y2 >= 1970 && y2 <= 2099 { j += 5; lastYearEnd = j }
                        }
                        continue
                    }
                }
                j += 1
            }
            if let end = lastYearEnd { otpxSetMask(&mask, i, end) }
        }

        if ch == 0x28 && i + 13 <= n {
            if digitsCount(c, n, i + 1) == 3 && c[i + 4] == 0x29 {
                var j = i + 5
                while j < n && c[j] == 0x20 { j += 1 }
                if digitsCount(c, n, j) == 3
                    && j + 3 < n
                    && (c[j + 3] == 0x2D || c[j + 3] == 0x20 || c[j + 3] == 0x2E)
                    && digitsCount(c, n, j + 4) == 4 {
                    let end = j + 8
                    if end == n || !otpxIsAlnum(c[end]) {
                        otpxSetMask(&mask, i, end)
                        i = end; continue
                    }
                }
            }
        }

        if ch == 0x2B && lb && i + 8 <= n && otpxIsDigit(c[i + 1]) {
            var j = i + 1
            var totalD = 0
            var seps = 0
            var lastDEnd = i
            while j < n && totalD <= 15 {
                let cc = c[j]
                if otpxIsDigit(cc) {
                    totalD += 1; lastDEnd = j + 1; j += 1
                } else if (cc == 0x20 || cc == 0x2D || cc == 0x2E || cc == 0x28 || cc == 0x29) && j + 1 < n {
                    seps += 1; j += 1
                } else {
                    break
                }
            }
            if seps >= 1 && totalD >= 7 && totalD <= 15 && (lastDEnd == n || !otpxIsAlnum(c[lastDEnd])) {
                otpxSetMask(&mask, i, lastDEnd)
                i = lastDEnd; continue
            }
        }

        if lb && otpxIsDigit(ch) {
            let d = digitsCount(c, n, i)
            if d == 4 && i + 5 < n && ([0x2D, 0x2F, 0x2E] as [UInt32]).contains(c[i + 4]) && otpxIsDigit(c[i + 5]) {
                let sep = c[i + 4]
                let d2 = digitsCount(c, n, i + 5)
                if (d2 == 1 || d2 == 2) && i + 5 + d2 < n && c[i + 5 + d2] == sep {
                    let d3 = digitsCount(c, n, i + 6 + d2)
                    if d3 == 1 || d3 == 2 {
                        let y = parseU32Digits(c, i, 4)
                        let mo = parseU32Digits(c, i + 5, d2)
                        let da = parseU32Digits(c, i + 6 + d2, d3)
                        if y >= 1970 && y <= 2099 && mo >= 1 && mo <= 12 && da >= 1 && da <= 31 {
                            var e = i + 6 + d2 + d3
                            if e < n && (c[e] == 0x54 || c[e] == 0x74 || c[e] == 0x20), let te = maskTimeAt(c, n, e + 1) {
                                e = te
                            }
                            otpxSetMask(&mask, i, e)
                            i = e; continue
                        }
                    }
                }
            }
            if (d == 1 || d == 2) && i + d < n && ([0x2D, 0x2F, 0x2E] as [UInt32]).contains(c[i + d]) {
                let sep = c[i + d]
                let d2 = digitsCount(c, n, i + d + 1)
                if (d2 == 1 || d2 == 2) && i + d + 1 + d2 < n && c[i + d + 1 + d2] == sep {
                    if digitsCount(c, n, i + d + 2 + d2) == 4 {
                        let a = parseU32Digits(c, i, d)
                        let b = parseU32Digits(c, i + d + 1, d2)
                        let y = parseU32Digits(c, i + d + 2 + d2, 4)
                        let validMD = (a >= 1 && a <= 12 && b >= 1 && b <= 31) || (a >= 1 && a <= 31 && b >= 1 && b <= 12)
                        if y >= 1970 && y <= 2099 && validMD {
                            var e = i + d + 2 + d2 + 4
                            if e < n && (c[e] == 0x54 || c[e] == 0x74 || c[e] == 0x20), let te = maskTimeAt(c, n, e + 1) {
                                e = te
                            }
                            otpxSetMask(&mask, i, e)
                            i = e; continue
                        }
                    }
                }
            }
            if d == 4 && i + 4 < n && c[i + 4] == 0x5E74 {
                var e = i + 5
                let dm = digitsCount(c, n, e)
                if dm >= 1 && dm <= 2 && e + dm < n && c[e + dm] == 0x6708 {
                    e += dm + 1
                    let dd = digitsCount(c, n, e)
                    if dd >= 1 && dd <= 2 && e + dd < n && c[e + dd] == 0x65E5 { e += dd + 1 }
                }
                otpxSetMask(&mask, i, e)
                i = e; continue
            }
            if let te = maskTimeAt(c, n, i) {
                otpxSetMask(&mask, i, te)
                i = te; continue
            }
            if d >= 1 && d <= 2 && i + d + 1 < n && c[i + d] == 0x20, let me = matchMonth(c, n, i + d + 1) {
                var e = me
                if e < n && (c[e] == 0x2C || c[e] == 0x20) {
                    var k = e + (c[e] == 0x2C ? 1 : 0)
                    while k < n && c[k] == 0x20 { k += 1 }
                    if digitsCount(c, n, k) == 4 { e = k + 4 }
                }
                otpxSetMask(&mask, i, e)
                i = e; continue
            }
            if d == 4 && i + 5 <= n && c[i + 4] == 0x2D && digitsCount(c, n, i + 5) == 4 {
                let y1 = parseU32Digits(c, i, 4)
                let y2 = parseU32Digits(c, i + 5, 4)
                let after = i + 9
                if y1 >= 1990 && y1 <= 2040 && y2 >= 1990 && y2 <= 2040 && (after == n || !otpxIsAlnum(c[after])) {
                    otpxSetMask(&mask, i, after)
                    i = after; continue
                }
            }
        }

        if lb && otpxIsAlpha(ch), let me = matchMonth(c, n, i) {
            var k = me
            while k < n && (c[k] == 0x20 || c[k] == 0x2E) { k += 1 }
            let dd = digitsCount(c, n, k)
            if dd >= 1 && dd <= 2 {
                var e = k + dd
                if e < n && c[e] == 0x2C {
                    var ky = e + 1
                    while ky < n && c[ky] == 0x20 { ky += 1 }
                    if digitsCount(c, n, ky) == 4 { e = ky + 4 }
                } else if e + 5 <= n && c[e] == 0x20 && digitsCount(c, n, e + 1) == 4 {
                    e += 5
                }
                otpxSetMask(&mask, i, e)
                i = e; continue
            }
        }

        if lb && otpxIsAlnum(ch), let end = matchCompositeID(c, n, i) {
            otpxSetMask(&mask, i, end)
            i = end; continue
        }

        if lb && otpxIsDigit(ch) {
            var e = i
            while e < n && (otpxIsDigit(c[e]) || c[e] == 0x2C || c[e] == 0x2E) {
                if c[e] == 0x2C || c[e] == 0x2E {
                    if e + 1 < n && otpxIsDigit(c[e + 1]) { e += 1; continue }
                    break
                }
                e += 1
            }
            if e < n && c[e] == 0x25 { otpxSetMask(&mask, i, e + 1); i = e + 1; continue }
            var k = e
            if k < n && c[k] == 0x20 { k += 1 }
            if e > i, let end = matchCurrSuffix(c, n, k) {
                otpxSetMask(&mask, i, end); i = end; continue
            }
        }

        if ([0x24, 0x20AC, 0xA3, 0xA5, 0x20B9, 0x20A9, 0x20BD] as [UInt32]).contains(ch) || matchCurrPrefix(c, n, i, lb) {
            var j = i + (([0x24, 0x20AC, 0xA3, 0xA5, 0x20B9, 0x20A9, 0x20BD] as [UInt32]).contains(ch) ? 1 : 3)
            while j < n && c[j] == 0x20 { j += 1 }
            let sn = j
            while j < n && (otpxIsDigit(c[j]) || c[j] == 0x2C || c[j] == 0x2E) { j += 1 }
            if j > sn && otpxIsDigit(c[sn]) { otpxSetMask(&mask, i, j); i = j; continue }
        }

        if ch == 0x23 && i + 4 <= n {
            var j = i + 1
            var hasLetter = false
            while j < n && otpxIsHex(c[j]) {
                if otpxIsAlpha(c[j]) { hasLetter = true }
                j += 1
            }
            let hlen = j - (i + 1)
            let rightOK = j == n || !otpxIsAlnum(c[j])
            if rightOK && [3, 4, 6, 8].contains(hlen) && hasLetter {
                let cssCtx = (i >= 6 && matchCI(c, n, i - 6, Array("color:".utf8)))
                    || (i >= 7 && matchCI(c, n, i - 7, Array("color: ".utf8)))
                    || (i >= 1 && (c[i - 1] == 0x3D || c[i - 1] == 0x3A))
                let lowerHex = ((i + 1)..<j).allSatisfy { otpxIsDigit(c[$0]) || (c[$0] >= 0x61 && c[$0] <= 0x66) }
                if cssCtx || lowerHex || hlen == 3 {
                    otpxSetMask(&mask, i, j); i = j; continue
                }
            }
        }

        if lb && matchCI(c, n, i, [48, 120]) {
            var j = i + 2
            while j < n && otpxIsHex(c[j]) { j += 1 }
            if j > i + 2 { otpxSetMask(&mask, i, j); i = j; continue }
        }

        if lb && otpxIsHex(ch) && (otpxIsDigit(ch) || (ch >= 0x61 && ch <= 0x66)) {
            var j = i
            var hasD = false
            var hasA = false
            while j < n && (otpxIsDigit(c[j]) || (c[j] >= 0x61 && c[j] <= 0x66)) {
                if otpxIsDigit(c[j]) { hasD = true } else { hasA = true }
                j += 1
            }
            let hlen = j - i
            let rightOK = j == n || !otpxIsAlnum(c[j])
            if rightOK && hlen >= 7 && hlen <= 40 && hasD && hasA {
                otpxSetMask(&mask, i, j); i = j; continue
            }
        }

        i += 1
    }
}

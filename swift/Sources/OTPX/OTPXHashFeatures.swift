import Foundation

extension OTPXExtractor {
    @inline(__always)
    func normCtxScalar(_ v: UInt32) -> UInt32 {
        if otpxIsDigit(v) { return 0x23 }
        return otpxASCIILower(v)
    }

    @inline(__always)
    func isWordScalar(_ v: UInt32) -> Bool {
        (v >= 0x61 && v <= 0x7A) || v == 0x40
            || (v >= 0xC0 && v < 0x2E80 && v != 0x00D7 && v != 0x00F7)
            || (v >= 0xAC00 && v <= 0xD7A3)
    }

    @inline(__always)
    func isHexUUIDScalar(_ v: UInt32) -> Bool {
        v == 0x23 || v == 0x2D || (v >= 0x61 && v <= 0x66)
    }

    func finalizeChanBuf(_ ch: UInt8, _ buf: inout [UInt32], _ rawLen: Int) -> Int {
        var w = 0
        for r in 0..<rawLen {
            let v = buf[r]
            if v == 0x23 && w > 0 && buf[w - 1] == 0x23 {
                continue
            }
            buf[w] = v
            w += 1
        }
        var w2 = 0
        var i = 0
        while i < w {
            if isHexUUIDScalar(buf[i]) {
                let s = i
                var hashes = 0
                var hexLetters = 0
                while i < w && isHexUUIDScalar(buf[i]) {
                    if buf[i] == 0x23 {
                        hashes += 1
                    } else if buf[i] >= 0x61 && buf[i] <= 0x66 {
                        hexLetters += 1
                    }
                    i += 1
                }
                if i - s >= 12 && hashes >= 2 && hexLetters >= 2 {
                    if w2 == 0 || buf[w2 - 1] != 0x23 {
                        buf[w2] = 0x23
                        w2 += 1
                    }
                } else {
                    for k in s..<i {
                        buf[w2] = buf[k]
                        w2 += 1
                    }
                }
            } else {
                buf[w2] = buf[i]
                w2 += 1
                i += 1
            }
        }
        if ch != OTPXConst.chMailIntent && w2 <= 1 {
            return 0
        }
        return w2
    }

    func fillMailIntent(_ ws: OTPXWorkspace, _ buf: inout [UInt32]) -> Int {
        var len = 0
        for i in 0..<ws.fromLen {
            if len >= OTPXConst.maxChanBuf { break }
            buf[len] = normCtxScalar(ws.fromChars[i]); len += 1
        }
        if len > 0 && len < OTPXConst.maxChanBuf { buf[len] = 0x0A; len += 1 }
        let subjCap = min(ws.subjLen, 148)
        for i in 0..<subjCap {
            if len >= OTPXConst.maxChanBuf { break }
            buf[len] = normCtxScalar(ws.subjChars[i]); len += 1
        }
        if len > 0 && len < OTPXConst.maxChanBuf { buf[len] = 0x0A; len += 1 }
        let bodyCap = min(ws.bodyLen, OTPXConst.intentBodyWin)
        for i in 0..<bodyCap {
            if len >= OTPXConst.maxChanBuf { break }
            buf[len] = normCtxScalar(ws.bodyChars[i]); len += 1
        }
        return finalizeChanBuf(OTPXConst.chMailIntent, &buf, len)
    }

    func fillChannel(_ ch: UInt8, ws: OTPXWorkspace, cand: SwiftCandidate, buf: inout [UInt32]) -> Int {
        var len = 0
        if cand.seenInBody && ws.blockLabel[cand.blockID] >= 0 {
            let index = ws.blockLabel[cand.blockID]
            if ch == OTPXConst.chRight || ch == OTPXConst.chSurroundBlocks {
                return 0
            }
            if ch == OTPXConst.chLeft {
                let end = Int(ws.blockEnd[index])
                let start = max(Int(ws.blockStart[index]), end - OTPXConst.leftWin)
                for i in start..<end {
                    buf[i - start] = normCtxScalar(ws.bodyChars[i])
                }
                buf[end - start] = OTPXConst.placeholderScalar
                return finalizeChanBuf(ch, &buf, end - start + 1)
            }
        }
        switch ch {
        case OTPXConst.chSubject:
            var i = 0
            while i < ws.subjLen && len < OTPXConst.subjChanMax {
                if cand.seenInSubject && i == cand.subjStart {
                    buf[len] = OTPXConst.placeholderScalar; len += 1
                    i = max(cand.subjEnd, i + 1)
                    continue
                }
                buf[len] = normCtxScalar(ws.subjChars[i]); len += 1; i += 1
            }
        case OTPXConst.chLeft:
            if cand.seenInBody {
                let cs = min(cand.bodyStart, ws.bodyLen)
                let ls = max(0, cs - OTPXConst.leftWin)
                for i in ls..<cs {
                    if len + 1 >= OTPXConst.maxChanBuf { break }
                    buf[len] = normCtxScalar(ws.bodyChars[i]); len += 1
                }
                buf[len] = OTPXConst.placeholderScalar; len += 1
            } else if cand.seenInSubject {
                let cs = min(cand.subjStart, ws.subjLen)
                let ls = max(0, cs - OTPXConst.leftWin)
                for i in ls..<cs {
                    if len + 1 >= OTPXConst.maxChanBuf { break }
                    buf[len] = normCtxScalar(ws.subjChars[i]); len += 1
                }
                buf[len] = OTPXConst.placeholderScalar; len += 1
            }
        case OTPXConst.chRight:
            if cand.seenInBody {
                let ce = min(cand.bodyEnd, ws.bodyLen)
                let re = min(ws.bodyLen, ce + OTPXConst.rightWin)
                buf[0] = OTPXConst.placeholderScalar; len = 1
                for i in ce..<re {
                    if len >= OTPXConst.maxChanBuf { break }
                    buf[len] = normCtxScalar(ws.bodyChars[i]); len += 1
                }
            } else if cand.seenInSubject {
                let ce = min(cand.subjEnd, ws.subjLen)
                let re = min(ws.subjLen, ce + OTPXConst.rightWin)
                buf[0] = OTPXConst.placeholderScalar; len = 1
                for i in ce..<re {
                    if len >= OTPXConst.maxChanBuf { break }
                    buf[len] = normCtxScalar(ws.subjChars[i]); len += 1
                }
            }
        case OTPXConst.chSurroundBlocks:
            guard cand.seenInBody else { return 0 }
            let bi = cand.blockID
            if bi >= 1 && bi - 1 < ws.blockCount && bi - 1 < OTPXConst.maxBlocks {
                let p1s = min(Int(ws.blockStart[bi - 1]), ws.bodyLen)
                let p1e = min(Int(ws.blockEnd[bi - 1]), ws.bodyLen)
                let p1Len = max(0, p1e - p1s)
                if p1Len < OTPXConst.surroundSideWin && bi >= 2 && bi - 2 < ws.blockCount && bi - 2 < OTPXConst.maxBlocks {
                    let rem = max(0, OTPXConst.surroundSideWin - (p1Len + 1))
                    if rem > 0 {
                        let p2s = min(Int(ws.blockStart[bi - 2]), ws.bodyLen)
                        let p2e = min(Int(ws.blockEnd[bi - 2]), ws.bodyLen)
                        let start2 = max(p2s, p2e - rem)
                        for i in start2..<p2e {
                            buf[len] = normCtxScalar(ws.bodyChars[i]); len += 1
                        }
                        if len > 0 { buf[len] = 0x0A; len += 1 }
                    }
                }
                let start1 = max(p1s, p1e - OTPXConst.surroundSideWin)
                for i in start1..<p1e {
                    if len >= OTPXConst.surroundSideWin { break }
                    buf[len] = normCtxScalar(ws.bodyChars[i]); len += 1
                }
                if len > 0 { buf[len] = 0x0A; len += 1 }
            }
            buf[len] = OTPXConst.placeholderScalar; len += 1
            var nextWritten = 0
            for offset in [1, 2] {
                let nb = bi + offset
                if nb >= ws.blockCount || nb >= OTPXConst.maxBlocks || nextWritten >= OTPXConst.surroundSideWin { break }
                let nbs = min(Int(ws.blockStart[nb]), ws.bodyLen)
                let nbe = min(Int(ws.blockEnd[nb]), ws.bodyLen)
                if nbe <= nbs { continue }
                buf[len] = 0x0A; len += 1
                if offset == 2 { nextWritten += 1 }
                for i in nbs..<nbe {
                    if nextWritten >= OTPXConst.surroundSideWin || len >= OTPXConst.maxChanBuf { break }
                    buf[len] = normCtxScalar(ws.bodyChars[i]); len += 1
                    nextWritten += 1
                }
            }
            return finalizeChanBuf(ch, &buf, len <= 1 ? 0 : len)
        default:
            guard cand.seenInBody else { return 0 }
            let bi = cand.blockID
            let bs: Int
            let be: Int
            if bi < ws.blockCount && bi < OTPXConst.maxBlocks {
                bs = min(Int(ws.blockStart[bi]), ws.bodyLen)
                be = min(Int(ws.blockEnd[bi]), ws.bodyLen)
            } else {
                bs = cand.bodyStart; be = cand.bodyEnd
            }
            let cs = min(cand.bodyStart, ws.bodyLen)
            let ce = min(cand.bodyEnd, ws.bodyLen)
            let s = max(bs, cs - OTPXConst.inBlockHalf)
            let e = min(be, ce + OTPXConst.inBlockHalf)
            var i = s
            while i < e && len < OTPXConst.maxChanBuf {
                if i == cs {
                    buf[len] = OTPXConst.placeholderScalar; len += 1
                    i = max(ce, i + 1)
                    continue
                }
                buf[len] = normCtxScalar(ws.bodyChars[i]); len += 1; i += 1
            }
        }
        return finalizeChanBuf(ch, &buf, len)
    }

    func scoreChannelBuf(_ ch: UInt8, _ buf: [UInt32], _ len: Int) -> Float {
        if len == 0 { return 0 }
        let mask = model.hashBuckets - 1
        var sum: Float = 0
        var cnt: UInt32 = 0

        for i in 0..<len {
            let c0 = buf[i]
            let c1: UInt32 = (i + 1 < len) ? buf[i + 1] : 0
            let cjkOrSpec = c0 >= 0x2E80 || c0 == OTPXConst.placeholderScalar || c0 == OTPXConst.urlPlaceholder
                || c1 >= 0x2E80 || c1 == OTPXConst.placeholderScalar || c1 == OTPXConst.urlPlaceholder
            let minG = cjkOrSpec ? 2 : 3
            let maxG = cjkOrSpec ? 4 : 5
            let lim = min(maxG, len - i)
            if lim < minG { continue }
            var h = otpxFNV32Byte(otpxFNV32Init(), ch)
            for g in 0..<lim {
                h = otpxFNV32U32(h, buf[i + g])
                if g + 1 >= minG {
                    let bucket = Int(h & mask)
                    let sign: Float = ((h >> 31) & 1) == 0 ? 1.0 : -1.0
                    sum += model.hashWeight(bucket) * sign
                    cnt += 1
                }
            }
        }

        var prev: (Int, Int)? = nil
        var i = 0
        while i < len {
            let ts: Int
            let te: Int
            if buf[i] == OTPXConst.placeholderScalar || buf[i] == OTPXConst.urlPlaceholder || buf[i] == 0x23 {
                ts = i; i += 1; te = i
            } else if isWordScalar(buf[i]) {
                let s = i
                while i < len && isWordScalar(buf[i]) { i += 1 }
                let e = min(i, s + 24)
                if e - s < 2 { continue }
                ts = s; te = e
            } else {
                i += 1
                continue
            }

            var hu = otpxFNV32Byte(otpxFNV32Init(), ch | 0x40)
            for k in ts..<te { hu = otpxFNV32U32(hu, buf[k]) }
            let sU: Float = ((hu >> 31) & 1) == 0 ? 1.0 : -1.0
            sum += model.hashWeight(Int(hu & mask)) * sU
            cnt += 1

            if let (ps, pe) = prev {
                var hb = otpxFNV32Byte(otpxFNV32Init(), ch | 0x80)
                for k in ps..<pe { hb = otpxFNV32U32(hb, buf[k]) }
                hb = otpxFNV32U32(hb, 0x1F)
                for k in ts..<te { hb = otpxFNV32U32(hb, buf[k]) }
                let sB: Float = ((hb >> 31) & 1) == 0 ? 1.0 : -1.0
                sum += model.hashWeight(Int(hb & mask)) * sB
                cnt += 1
            }
            prev = (ts, te)
        }

        let denom: Float = cnt <= 1 ? 1.0 : otpxSqrtApprox(Float(cnt))
        return sum * model.hashScale / denom
    }

    func computeMailIntentScore(ws: OTPXWorkspace, buf: inout [UInt32]) -> Float {
        let len = fillMailIntent(ws, &buf)
        return scoreChannelBuf(OTPXConst.chMailIntent, buf, len)
    }

    func computeCandidateHashScores(ws: OTPXWorkspace, cand: SwiftCandidate, intentScore: Float, buf: inout [UInt32]) -> [Float] {
        var out: [Float] = [0, intentScore, 0, 0, 0, 0]
        for ch in [OTPXConst.chSubject, OTPXConst.chLeft, OTPXConst.chRight, OTPXConst.chSurroundBlocks, OTPXConst.chInBlock] {
            let len = fillChannel(ch, ws: ws, cand: cand, buf: &buf)
            out[Int(ch)] = scoreChannelBuf(ch, buf, len)
        }
        return out
    }

}

import Foundation

func openBlock(_ ws: OTPXWorkspace, _ curBlock: inout UInt16, _ blockOpen: inout Bool) {
    if blockOpen { return }
    if ws.blockCount < OTPXConst.maxBlocks {
        let bi = ws.blockCount
        ws.blockStart[bi] = UInt16(ws.bodyLen)
        ws.blockEnd[bi] = UInt16(ws.bodyLen)
        ws.blockNonWS[bi] = 0
        ws.blockLabel[bi] = -1
        curBlock = UInt16(bi)
        ws.blockCount += 1
        blockOpen = true
    }
}

func closeBlock(_ ws: OTPXWorkspace, _ curBlock: inout UInt16, _ blockOpen: inout Bool) {
    if blockOpen {
        let bi = Int(curBlock)
        if bi < OTPXConst.maxBlocks && ws.blockEnd[bi] < ws.blockStart[bi] {
            ws.blockEnd[bi] = ws.blockStart[bi]
        }
        blockOpen = false
    }
}

func emitBlockBreak(_ ws: OTPXWorkspace, _ curBlock: inout UInt16, _ blockOpen: inout Bool) {
    if ws.bodyLen > 0 && ws.bodyChars[ws.bodyLen - 1] != 0x0A && ws.bodyLen < OTPXConst.maxTextChars {
        ws.bodyChars[ws.bodyLen] = 0x0A
        ws.bodyStyles[ws.bodyLen] = 0
        ws.bodyBlocks[ws.bodyLen] = curBlock
        ws.bodyLen += 1
    }
    closeBlock(ws, &curBlock, &blockOpen)
}

func pushCharBody(_ ws: OTPXWorkspace, _ raw: UInt32, _ style: UInt8, _ curBlock: inout UInt16, _ blockOpen: inout Bool) {
    if ws.bodyLen >= OTPXConst.maxTextChars { return }
    guard let nc = otpxNormalizeScalar(raw) else { return }
    if nc == 0x0D { return }
    if nc == 0x0A {
        if ws.bodyLen > 0 && ws.bodyChars[ws.bodyLen - 1] != 0x0A {
            ws.bodyChars[ws.bodyLen] = 0x0A
            ws.bodyStyles[ws.bodyLen] = 0
            ws.bodyBlocks[ws.bodyLen] = curBlock
            ws.bodyLen += 1
        }
        closeBlock(ws, &curBlock, &blockOpen)
        return
    }
    let out: UInt32 = otpxIsInlineWS(nc) ? 0x20 : nc
    if out == 0x20 {
        if ws.bodyLen == 0 || ws.bodyChars[ws.bodyLen - 1] == 0x20 || ws.bodyChars[ws.bodyLen - 1] == 0x0A {
            return
        }
    } else if !blockOpen {
        openBlock(ws, &curBlock, &blockOpen)
    }
    ws.bodyChars[ws.bodyLen] = out
    ws.bodyStyles[ws.bodyLen] = style
    ws.bodyBlocks[ws.bodyLen] = curBlock
    if blockOpen && out != 0x20 {
        let bi = Int(curBlock)
        if bi < OTPXConst.maxBlocks {
            ws.blockNonWS[bi] = ws.blockNonWS[bi] &+ (ws.blockNonWS[bi] == UInt16.max ? 0 : 1)
            ws.blockEnd[bi] = UInt16(ws.bodyLen + 1)
        }
    }
    ws.bodyLen += 1
}


func isURLByteStop(_ b: UInt8) -> Bool {
    isASCIIWS(b) || b == 60 || b == 62 || b == 34 || b == 39 || b == 41 || b == 93 || b == 125 || b == 44
}

let httpsBytes: [UInt8] = Array("https://".utf8)
let httpBytes: [UInt8] = Array("http://".utf8)

func matchURLPrefixBytes(_ bytes: ArraySlice<UInt8>, _ pos: Int) -> Bool {
    if pos > bytes.startIndex && isASCIIAlnumByte(bytes[pos - 1]) { return false }
    if pos + 8 <= bytes.endIndex && eqCI(bytes[pos..<(pos + 8)], httpsBytes) { return true }
    if pos + 7 <= bytes.endIndex && eqCI(bytes[pos..<(pos + 7)], httpBytes) { return true }
    return false
}

func skipURLBytes(_ bytes: ArraySlice<UInt8>, _ pos: Int) -> Int {
    var j = pos
    while j < bytes.endIndex && !isURLByteStop(bytes[j]) { j += 1 }
    while j > pos && (bytes[j - 1] == 46 || bytes[j - 1] == 59 || bytes[j - 1] == 58 || bytes[j - 1] == 33 || bytes[j - 1] == 63) {
        j -= 1
    }
    return j
}

func scanTextBytes(_ bytes: ArraySlice<UInt8>, _ ws: OTPXWorkspace, _ style: UInt8, _ curBlock: inout UInt16, _ blockOpen: inout Bool) {
    var i = bytes.startIndex
    let end = bytes.endIndex
    while i < end && ws.bodyLen < OTPXConst.maxTextChars {
        if matchURLPrefixBytes(bytes, i) {
            let nextI = skipURLBytes(bytes, i)
            pushCharBody(ws, OTPXConst.urlPlaceholder, style, &curBlock, &blockOpen)
            i = nextI
            continue
        }
        if bytes[i] == 38 {
            var j = i + 1
            let lim = min(end, i + 16)
            while j < lim && bytes[j] != 59 && bytes[j] != 38 && !isASCIIWS(bytes[j]) { j += 1 }
            if j < lim && bytes[j] == 59, let dc = decodeEntity(bytes[(i + 1)..<j]) {
                pushCharBody(ws, dc, style, &curBlock, &blockOpen)
                i = j + 1
                continue
            }
            pushCharBody(ws, 38, style, &curBlock, &blockOpen)
            i += 1
            continue
        }
        let b0 = bytes[i]
        if b0 < 0x80 {
            pushCharBody(ws, UInt32(b0), style, &curBlock, &blockOpen)
            i += 1
        } else {
            var nextBreak = i + 1
            while nextBreak < end && bytes[nextBreak] >= 0x80 { nextBreak += 1 }
            let seg = bytes[i..<nextBreak]
            let s = String(decoding: seg, as: UTF8.self)
            for sc in s.unicodeScalars {
                pushCharBody(ws, sc.value, style, &curBlock, &blockOpen)
                if ws.bodyLen >= OTPXConst.maxTextChars { break }
            }
            i = nextBreak
        }
    }
}

func findSubBytes(_ hay: [UInt8], from: Int, needle: [UInt8]) -> Int? {
    if needle.isEmpty || from + needle.count > hay.count { return nil }
    let last = hay.count - needle.count
    var i = from
    while i <= last {
        var ok = true
        for k in 0..<needle.count {
            if hay[i + k] != needle[k] { ok = false; break }
        }
        if ok { return i }
        i += 1
    }
    return nil
}

private func bindCell(_ ws: OTPXWorkspace, _ stack: inout [StackFrame], _ cell: Int, header: Bool) {
    guard cell > 0, stack[cell - 1].tagHash == tagHashLower(Array("tr".utf8)[...]) else { return }
    let row = cell - 1
    let column = stack[row].column
    stack[row].column += 1
    guard column < 16 else { return }
    let first = stack[cell].firstBlock
    let tableHash = tagHashLower(Array("table".utf8)[...])
    let table = stack[..<row].lastIndex(where: { $0.tagHash == tableHash }) ?? OTPXConst.maxStack
    let single = first + 1 == ws.blockCount
    if header {
        if stack[table].headers.isEmpty {
            stack[table].headers = Array(repeating: -1, count: 16)
        }
        stack[table].headers[column] = single ? first : -1
    } else if single {
        let label = stack[table].headers.isEmpty ? -1 : stack[table].headers[column]
        if label < 0 && column == 1 && first == stack[row].firstBlock + 1 {
            ws.blockLabel[first] = first - 1
        } else {
            ws.blockLabel[first] = label
        }
    }
}

func otpxScanHTML(_ input: String, _ ws: OTPXWorkspace) {
    let bytes = Array(input.utf8)
    let n = bytes.count
    var i = 0
    var stack = [StackFrame](repeating: StackFrame(), count: OTPXConst.maxStack + 1)
    var sp = 0
    var overflowDepth = 0
    var overflowHidden = 0
    var curBlock: UInt16 = 0
    var blockOpen = false
    var hiddenTagHash: UInt32? = nil
    var hiddenTagExitOnBody = false
    var styleStart: Int? = nil
    var hiddenClasses: [UInt32] = []
    let headHash = tagHashLower(Array("head".utf8)[...])
    let bodyHash = tagHashLower(Array("body".utf8)[...])
    let styleHash = tagHashLower(Array("style".utf8)[...])
    let commentStart: [UInt8] = [60, 33, 45, 45]
    let commentEnd: [UInt8] = [45, 45, 62]

    while i < n && ws.bodyLen < OTPXConst.maxTextChars {
        let curFlags: UInt8 = sp > 0 ? stack[sp - 1].flags : 0
        let curHidden = overflowHidden > 0 || (sp > 0 && stack[sp - 1].hidden)
        let hidden = hiddenTagHash != nil || curHidden

        if bytes[i] != 60 {
            let start = i
            while i < n && bytes[i] != 60 { i += 1 }
            if !hidden {
                let text = trimASCII(bytes[start..<i])
                if text.starts(with: "On ".utf8) &&
                    (text.suffix(6).elementsEqual("wrote:".utf8) || text.suffix(8).elementsEqual("wrote：".utf8)) {
                    break
                }
                scanTextBytes(bytes[start..<i], ws, curFlags, &curBlock, &blockOpen)
                if ws.bodyLen >= OTPXConst.maxTextChars && i < n { ws.bodyTruncated = true }
            }
            continue
        }

        if i + 4 <= n && bytes[i] == commentStart[0] && bytes[i + 1] == commentStart[1] && bytes[i + 2] == commentStart[2] && bytes[i + 3] == commentStart[3] {
            if let endIdx = findSubBytes(bytes, from: i + 4, needle: commentEnd) {
                i = endIdx + 3
                continue
            } else {
                ws.bodyTruncated = true
                break
            }
        }

        let tagOpenPos = i
        var j = i + 1
        var quote: UInt8 = 0
        var foundGT = false
        while j < n {
            let b = bytes[j]
            if quote != 0 {
                if b == quote { quote = 0 }
            } else if b == 34 || b == 39 {
                quote = b
            } else if b == 62 {
                foundGT = true
                break
            }
            j += 1
        }
        if !foundGT {
            ws.bodyTruncated = true
            break
        }

        let rawTag = trimASCII(bytes[(i + 1)..<j])
        i = j + 1
        guard let first = rawTag.first, first != 33, first != 63 else { continue }
        let isClose = first == 47
        let bodyTag = isClose ? rawTag[(rawTag.startIndex + 1)..<rawTag.endIndex] : rawTag
        var nameEnd = bodyTag.startIndex
        while nameEnd < bodyTag.endIndex && !isASCIIWS(bodyTag[nameEnd]) && bodyTag[nameEnd] != 47 {
            nameEnd += 1
        }
        let nameRaw = bodyTag[bodyTag.startIndex..<nameEnd]
        if nameRaw.isEmpty { continue }
        let lowerBytes = nameRaw.prefix(32).map { ($0 >= 65 && $0 <= 90) ? ($0 + 32) : $0 }
        let nameStr = String(decoding: lowerBytes, as: UTF8.self)
        let th = tagHashLower(lowerBytes[...])

        if let hh = hiddenTagHash {
            if isClose && th == hh {
                if (hh == styleHash || hh == headHash), let ss = styleStart {
                    collectHiddenCSSClasses(bytes[ss..<tagOpenPos], &hiddenClasses)
                    styleStart = nil
                }
                hiddenTagHash = nil
                hiddenTagExitOnBody = false
                continue
            } else if hh == headHash && !isClose && th == styleHash && bodyTag.last != 47 {
                styleStart = i
                continue
            } else if hh == headHash && isClose && th == styleHash {
                if let ss = styleStart {
                    collectHiddenCSSClasses(bytes[ss..<tagOpenPos], &hiddenClasses)
                    styleStart = nil
                }
                continue
            } else if hiddenTagExitOnBody && !isClose && th == bodyHash {
                if let ss = styleStart {
                    collectHiddenCSSClasses(bytes[ss..<tagOpenPos], &hiddenClasses)
                    styleStart = nil
                }
                hiddenTagHash = nil
                hiddenTagExitOnBody = false
            } else {
                continue
            }
        }

        if isClose {
            if nameStr == "o:p" { continue }
            if overflowDepth > 0 {
                overflowDepth -= 1
                if overflowHidden > overflowDepth { overflowHidden = overflowDepth }
                if blockTags.contains(nameStr) && overflowHidden == 0 { emitBlockBreak(ws, &curBlock, &blockOpen) }
                continue
            }
            var matchIdx: Int? = nil
            var k = sp - 1
            while k >= 0 {
                if stack[k].tagHash == th { matchIdx = k; break }
                k -= 1
            }
            if let m = matchIdx {
                let endLen = ws.bodyLen
                var mm = sp - 1
                while mm >= m {
                    if stack[mm].codeTag != codeTagNone {
                        finalizeCodeSpan(ws, Int(stack[mm].codeStart), endLen, stack[mm].codeTag)
                    }
                    mm -= 1
                }
                if stack[m].isBlock { emitBlockBreak(ws, &curBlock, &blockOpen) }
                if nameStr == "td" || nameStr == "th" {
                    bindCell(ws, &stack, m, header: nameStr == "th")
                }
                sp = m
            } else if blockTags.contains(nameStr) {
                emitBlockBreak(ws, &curBlock, &blockOpen)
            }
            continue
        }

        let selfClose = bodyTag.last == 47
        if isHiddenTag(nameStr) {
            if !selfClose {
                hiddenTagHash = th
                hiddenTagExitOnBody = th == headHash || isXMLNSTag(nameStr)
                if th == styleHash { styleStart = i }
            }
            continue
        }

        let isVoid = selfClose || voidTags.contains(nameStr)
        let isBlk = blockTags.contains(nameStr)
        if isBlk && !hidden { emitBlockBreak(ws, &curBlock, &blockOpen) }
        if isVoid { continue }

        var flags = curFlags
        var frameHidden = curHidden
        var codeTag = codeTagNone
        if nameStr == "h1" || nameStr == "h2" || nameStr == "h3" {
            flags |= OTPXConst.flagHeading | OTPXConst.flagLargeFont
            if nameStr == "h1" { flags |= OTPXConst.flagXLargeFont }
        } else if nameStr == "b" || nameStr == "strong" || nameStr == "th" {
            flags |= OTPXConst.flagBold
        } else if nameStr == "pre" {
            flags |= OTPXConst.flagMono
            codeTag = codeTagPre
        } else if nameStr == "code" || nameStr == "kbd" || nameStr == "tt" {
            flags |= OTPXConst.flagMono
            codeTag = codeTagInline
        } else if nameStr == "blockquote" {
            frameHidden = true
        }

        if nameEnd < bodyTag.endIndex {
            var attrs = bodyTag[nameEnd..<bodyTag.endIndex]
            if attrs.last == 47 { attrs = attrs[attrs.startIndex..<(attrs.endIndex - 1)] }
            if parseTagAttrs(attrs, nameStr, &flags, &frameHidden, hiddenClasses) && !hidden {
                break
            }
        }

        if sp < OTPXConst.maxStack {
            stack[sp] = StackFrame(
                tagHash: th,
                flags: flags,
                hidden: frameHidden,
                isBlock: isBlk,
                codeTag: codeTag,
                codeStart: UInt16(ws.bodyLen),
                firstBlock: ws.blockCount
            )
            sp += 1
        } else {
            overflowDepth += 1
            if frameHidden && overflowHidden == 0 { overflowHidden = overflowDepth }
        }
    }
    let finalLen = ws.bodyLen
    var mm = sp - 1
    while mm >= 0 {
        if stack[mm].codeTag != codeTagNone {
            finalizeCodeSpan(ws, Int(stack[mm].codeStart), finalLen, stack[mm].codeTag)
        }
        mm -= 1
    }
    if ws.bodyLen >= OTPXConst.maxTextChars && i < n { ws.bodyTruncated = true }
    closeBlock(ws, &curBlock, &blockOpen)
}

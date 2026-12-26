import Foundation

struct SwiftCandidate {
    var bytes: [UInt8]
    var kind: UInt8
    var seenInSubject: Bool = false
    var seenInBody: Bool = false
    var subjStart: Int = 0
    var subjEnd: Int = 0
    var bodyStart: Int = 0
    var bodyEnd: Int = 0
    var bestStyle: UInt8 = 0
    var soleBlock: Bool = false
    var soleLine: Bool = false
    var blockID: Int = 0
    var occurrenceCount: Int = 1
    var precededByGDash: Bool = false
    var precededByHash: Bool = false
    var isTitleCase: Bool = false

    func salienceScore() -> Int {
        if (bestStyle & OTPXConst.flagCodeDump) != 0 { return 0 }
        var s = 0
        if soleBlock { s += 4 }
        if soleLine { s += 2 }
        if (bestStyle & OTPXConst.flagXLargeFont) != 0 { s += 3 }
        else if (bestStyle & OTPXConst.flagLargeFont) != 0 { s += 2 }
        if (bestStyle & OTPXConst.flagHeading) != 0 { s += 2 }
        if (bestStyle & OTPXConst.flagLetterSpace) != 0 { s += 2 }
        if (bestStyle & OTPXConst.flagBold) != 0 { s += 1 }
        if (bestStyle & OTPXConst.flagMono) != 0 { s += 1 }
        if (bestStyle & OTPXConst.flagLink) != 0 { s = max(0, s - 2) }
        return s
    }
}

public struct OTPXModel: Sendable {
    public let modelKind: UInt8
    public let hashBuckets: UInt32
    public let numDense: UInt32
    public let numTrees: UInt16
    public let maxDepth: UInt16
    public let hashScale: Float
    public let baseScore: Float
    public let nullLogit: Float
    public let probThreshold: Float
    public let marginThreshold: Float
    public let bloomOffset: Int
    public let bloomLen: Int
    public let bloomK: UInt16
    public let hashWeightsOffset: Int
    public let payloadOffset: Int
    let bytes: [UInt8]

    public init(bytes: [UInt8]) throws {
        guard bytes.count >= OTPXConst.headerSize else { throw OTPXModelError.tooShort }
        guard bytes[0] == 79 && bytes[1] == 84 && bytes[2] == 80 && bytes[3] == 88 else {
            throw OTPXModelError.badMagic
        }
        let version = Self.readU16(bytes, 4)
        guard version == OTPXConst.modelVersion else { throw OTPXModelError.badVersion }
        let kind = bytes[6]
        guard kind <= OTPXConst.modelGBDT else { throw OTPXModelError.badKind }
        let hb = Self.readU32(bytes, 8)
        guard hb > 0 && (hb & (hb - 1)) == 0 else { throw OTPXModelError.invalidLayout }
        let nd = Self.readU32(bytes, 12)
        guard Int(nd) == OTPXConst.numDense else { throw OTPXModelError.invalidLayout }
        let nt = Self.readU16(bytes, 16)
        let md = Self.readU16(bytes, 18)
        let hs = Self.readF32(bytes, 20)
        let bs = Self.readF32(bytes, 24)
        let nl = Self.readF32(bytes, 28)
        let pt = Self.readF32(bytes, 32)
        let mt = Self.readF32(bytes, 36)
        guard hs.isFinite && bs.isFinite && nl.isFinite && pt.isFinite && mt.isFinite else {
            throw OTPXModelError.invalidLayout
        }
        let bBytes = Int(Self.readU16(bytes, 40))
        let bK = Self.readU16(bytes, 42)
        let bOff = OTPXConst.headerSize
        let hwOff = bOff + bBytes
        let pOff = hwOff + Int(hb)
        guard bytes.count >= pOff else { throw OTPXModelError.tooShort }

        let expected: Int
        switch kind {
        case OTPXConst.modelLinear:
            expected = (OTPXConst.numDense + 1) * 4
        case OTPXConst.modelMLP12:
            expected = (OTPXConst.mlpHidden * OTPXConst.numDense + OTPXConst.mlpHidden * 2 + 1) * 4
        case OTPXConst.modelGBDT:
            guard md > 0 && md <= 6 else { throw OTPXModelError.invalidLayout }
            let internalCnt = (1 << Int(md)) - 1
            let leafCnt = 1 << Int(md)
            expected = Int(nt) * (internalCnt * 6 + leafCnt * 4)
        default:
            throw OTPXModelError.badKind
        }
        guard bytes.count - pOff >= expected else { throw OTPXModelError.tooShort }

        self.modelKind = kind
        self.hashBuckets = hb
        self.numDense = nd
        self.numTrees = nt
        self.maxDepth = md
        self.hashScale = hs
        self.baseScore = bs
        self.nullLogit = nl
        self.probThreshold = pt
        self.marginThreshold = mt
        self.bloomOffset = bOff
        self.bloomLen = bBytes
        self.bloomK = bK
        self.hashWeightsOffset = hwOff
        self.payloadOffset = pOff
        self.bytes = bytes
    }

    @inline(__always)
    static func readU16(_ b: [UInt8], _ off: Int) -> UInt16 {
        UInt16(b[off]) | (UInt16(b[off + 1]) << 8)
    }

    @inline(__always)
    static func readU32(_ b: [UInt8], _ off: Int) -> UInt32 {
        UInt32(b[off]) | (UInt32(b[off + 1]) << 8) | (UInt32(b[off + 2]) << 16) | (UInt32(b[off + 3]) << 24)
    }

    @inline(__always)
    static func readF32(_ b: [UInt8], _ off: Int) -> Float {
        Float(bitPattern: readU32(b, off))
    }

    func hashWeight(_ bucket: Int) -> Float {
        Float(Int8(bitPattern: bytes[hashWeightsOffset + bucket]))
    }

    func scoreFeatures(_ f: [Float]) -> Float {
        switch modelKind {
        case OTPXConst.modelLinear:
            var s = baseScore
            for i in 0..<OTPXConst.numDense {
                s += Self.readF32(bytes, payloadOffset + i * 4) * f[i]
            }
            return s + Self.readF32(bytes, payloadOffset + OTPXConst.numDense * 4)
        case OTPXConst.modelMLP12:
            let w1Bytes = OTPXConst.mlpHidden * OTPXConst.numDense * 4
            let b1Off = payloadOffset + w1Bytes
            let w2Off = b1Off + OTPXConst.mlpHidden * 4
            let b2Off = w2Off + OTPXConst.mlpHidden * 4
            var out = baseScore + Self.readF32(bytes, b2Off)
            for h in 0..<OTPXConst.mlpHidden {
                var z = Self.readF32(bytes, b1Off + h * 4)
                let row = h * OTPXConst.numDense
                for i in 0..<OTPXConst.numDense {
                    z += Self.readF32(bytes, payloadOffset + (row + i) * 4) * f[i]
                }
                if z > 0 {
                    out += z * Self.readF32(bytes, w2Off + h * 4)
                }
            }
            return out
        case OTPXConst.modelGBDT:
            let md = Int(maxDepth)
            let internalCnt = (1 << md) - 1
            let leafCnt = 1 << md
            let stride = internalCnt * 6 + leafCnt * 4
            var s = baseScore
            for t in 0..<Int(numTrees) {
                let base = payloadOffset + t * stride
                var node = 0
                for _ in 0..<md {
                    let noff = base + node * 6
                    let feat = Int(bytes[noff])
                    let thr = Self.readF32(bytes, noff + 2)
                    let val = feat < OTPXConst.numDense ? f[feat] : 0
                    node = val <= thr ? (node * 2 + 1) : (node * 2 + 2)
                }
                let leafIdx = node - internalCnt
                s += Self.readF32(bytes, base + internalCnt * 6 + leafIdx * 4)
            }
            return s
        default:
            return -.infinity
        }
    }
}

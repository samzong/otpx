import Foundation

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
}

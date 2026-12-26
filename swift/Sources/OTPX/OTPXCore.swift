import Foundation

public struct OTPXResult: Sendable, Equatable {
    public let code: String?
    public let abstained: Bool
    public let s1: Float
    public let s2: Float
    public let margin: Float
    public let prob: Float
    public let candidateCount: Int
    public let candidates: [String]
    public let firstDense: [Float]

    public init(
        code: String?,
        abstained: Bool,
        s1: Float,
        s2: Float,
        margin: Float,
        prob: Float,
        candidateCount: Int,
        candidates: [String],
        firstDense: [Float]
    ) {
        self.code = code
        self.abstained = abstained
        self.s1 = s1
        self.s2 = s2
        self.margin = margin
        self.prob = prob
        self.candidateCount = candidateCount
        self.candidates = candidates
        self.firstDense = firstDense
    }
}

public enum OTPXModelError: Error, Sendable, Equatable {
    case tooShort
    case badMagic
    case badVersion
    case badKind
    case invalidLayout
}

enum OTPXConst {
    static let maxTextChars = 6144
    static let maxSubjChars = 256
    static let maxFromChars = 128
    static let maxBlocks = 512
    static let maxStack = 64
    static let maxHiddenClasses = 16
    static let maxCandidates = 48
    static let maxCodeLen = 12
    static let numDense = 56
    static let numChannels = 6
    static let headerSize = 64
    static let mlpHidden = 12
    static let modelVersion: UInt16 = 2

    static let flagHeading: UInt8 = 1 << 0
    static let flagLargeFont: UInt8 = 1 << 1
    static let flagXLargeFont: UInt8 = 1 << 2
    static let flagLetterSpace: UInt8 = 1 << 3
    static let flagBold: UInt8 = 1 << 4
    static let flagMono: UInt8 = 1 << 5
    static let flagLink: UInt8 = 1 << 6
    static let flagCodeDump: UInt8 = 1 << 7

    static let kindDigit: UInt8 = 0
    static let kindGrouped: UInt8 = 1
    static let kindAlnumUpper: UInt8 = 2
    static let kindAlphaMixed: UInt8 = 3

    static let modelLinear: UInt8 = 0
    static let modelMLP12: UInt8 = 1
    static let modelGBDT: UInt8 = 2

    static let chSubject: UInt8 = 0
    static let chMailIntent: UInt8 = 1
    static let chLeft: UInt8 = 2
    static let chRight: UInt8 = 3
    static let chSurroundBlocks: UInt8 = 4
    static let chInBlock: UInt8 = 5

    static let subjChanMax = 160
    static let intentBodyWin = 320
    static let leftWin = 96
    static let rightWin = 96
    static let surroundSideWin = 96
    static let inBlockHalf = 48
    static let maxChanBuf = 600
    static let placeholderScalar: UInt32 = 0xE000
    static let urlPlaceholder: UInt32 = 0xE001
}

@inline(__always)
func otpxNormalizeScalar(_ v: UInt32) -> UInt32? {
    switch v {
    case 0x00AD, 0x034F, 0x061C, 0x180E, 0x200B...0x200F, 0x202A...0x202E, 0x2060...0x206F, 0xFEFF:
        return nil
    case 0x00A0, 0x1680, 0x2000...0x200A, 0x202F, 0x205F, 0x3000:
        return 0x20
    case 0x2010...0x2015, 0x2212, 0xFE58, 0xFE63, 0xFF0D:
        return 0x2D
    case 0x2018, 0x2019, 0xFF07:
        return 0x27
    case 0x201C, 0x201D, 0xFF02:
        return 0x22
    case 0x3002, 0xFF0E:
        return 0x2E
    case 0xFF01...0xFF5E:
        return v - 0xFEE0
    case 0x1D7CE...0x1D7FF:
        return 0x30 + ((v - 0x1D7CE) % 10)
    case 0x1D400...0x1D6A3:
        let offset = v - 0x1D400
        let block = offset / 26
        let idx = offset % 26
        if block % 2 == 0 {
            return 0x41 + idx
        } else {
            return 0x61 + idx
        }
    default:
        return v
    }
}

@inline(__always)
func otpxASCIILower(_ v: UInt32) -> UInt32 {
    (v >= 0x41 && v <= 0x5A) ? (v + 32) : v
}

@inline(__always)
func otpxIsDigit(_ v: UInt32) -> Bool {
    v >= 0x30 && v <= 0x39
}

@inline(__always)
func otpxIsUpper(_ v: UInt32) -> Bool {
    v >= 0x41 && v <= 0x5A
}

@inline(__always)
func otpxIsLower(_ v: UInt32) -> Bool {
    v >= 0x61 && v <= 0x7A
}

@inline(__always)
func otpxIsAlpha(_ v: UInt32) -> Bool {
    otpxIsUpper(v) || otpxIsLower(v)
}

@inline(__always)
func otpxIsAlnum(_ v: UInt32) -> Bool {
    otpxIsAlpha(v) || otpxIsDigit(v)
}

@inline(__always)
func otpxIsHex(_ v: UInt32) -> Bool {
    otpxIsDigit(v) || (v >= 0x61 && v <= 0x66) || (v >= 0x41 && v <= 0x46)
}

@inline(__always)
func otpxIsWS(_ v: UInt32) -> Bool {
    v == 0x20 || v == 0x09 || v == 0x0A || v == 0x0D || v == 0x0C || v == 0x0B
}

@inline(__always)
func otpxIsInlineWS(_ v: UInt32) -> Bool {
    v == 0x20 || v == 0x09 || v == 0x0C || v == 0x0B
}

@inline(__always)
func otpxIsASCIIPunct(_ v: UInt32) -> Bool {
    (v >= 0x21 && v <= 0x2F) || (v >= 0x3A && v <= 0x40) || (v >= 0x5B && v <= 0x60) || (v >= 0x7B && v <= 0x7E)
}

@inline(__always)
func otpxIsPunctOrWS(_ v: UInt32) -> Bool {
    otpxIsWS(v) || otpxIsASCIIPunct(v)
        || v == 0x3001 || v == 0x3002 || v == 0xFF1A || v == 0xFF1B || v == 0xFF0C
        || (v >= 0x2018 && v <= 0x201F) || v == 0x2022 || v == 0x2026 || v == 0x00B7
}

@inline(__always)
func otpxFNV32Init() -> UInt32 { 0x811C_9DC5 }

@inline(__always)
func otpxFNV32Byte(_ h: UInt32, _ b: UInt8) -> UInt32 {
    (h ^ UInt32(b)) &* 0x0100_0193
}

@inline(__always)
func otpxFNV32U32(_ h0: UInt32, _ v: UInt32) -> UInt32 {
    var h = otpxFNV32Byte(h0, UInt8(v & 0xFF))
    h = otpxFNV32Byte(h, UInt8((v >> 8) & 0xFF))
    h = otpxFNV32Byte(h, UInt8((v >> 16) & 0xFF))
    return otpxFNV32Byte(h, UInt8((v >> 24) & 0xFF))
}

func otpxFNV64(_ bytes: [UInt8]) -> UInt64 {
    var h: UInt64 = 0xCBF2_9CE4_8422_2325
    for b in bytes {
        h = (h ^ UInt64(b)) &* 0x0100_0000_01B3
    }
    return h
}

func otpxBloomContains(_ bloom: [UInt8], offset: Int, count: Int, k: UInt16, word: [UInt8]) -> Bool {
    if count == 0 || k == 0 { return false }
    let m = UInt64(count) * 8
    let h = otpxFNV64(word)
    let h1 = h & 0xFFFF_FFFF
    let h2 = (h >> 32) | 1
    for i in 0..<UInt64(k) {
        let bit = h1 &+ (i &* h2)
        let idx = Int(bit % m)
        let byteIdx = offset + (idx >> 3)
        let bitMask = UInt8(1 << (idx & 7))
        if (bloom[byteIdx] & bitMask) == 0 {
            return false
        }
    }
    return true
}

func otpxSqrtApprox(_ x: Float) -> Float {
    if x <= 0 { return 0 }
    var g = x > 1 ? x * 0.5 : x
    for _ in 0..<8 {
        g = 0.5 * (g + x / g)
    }
    return g
}

func otpxLn1pApprox(_ x: Float) -> Float {
    let v: Float = 1.0 + x
    if v <= 1.0 { return 0 }
    var y = v
    var exp = 0
    while y >= 2.0 {
        y *= 0.5
        exp += 1
    }
    let t = (y - 1.0) / (y + 1.0)
    let t2 = t * t
    let lnY = 2.0 * t * (1.0 + t2 / 3.0 + (t2 * t2) / 5.0 + (t2 * t2 * t2) / 7.0)
    return lnY + Float(exp) * 0.6931471805599453
}

func otpxExpApprox(_ x: Float) -> Float {
    guard x.isFinite else { return 0 }
    if x < -20.0 { return 0 }
    if x >= 0.0 { return 1.0 }
    let invLn2: Float = 1.4426950408889634
    let ln2: Float = 0.6931471805599453
    let kf = x * invLn2
    let k = Int32(kf >= 0 ? (kf + 0.5) : (kf - 0.5))
    let r = x - Float(k) * ln2
    let poly: Float = 1.0 + r * (1.0 + r * (0.5 + r * (0.16666667 + r * (0.041666668 + r * 0.008333334))))
    let expBits = UInt32(max(1, 127 + k)) << 23
    return poly * Float(bitPattern: expBits)
}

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
    static let maxCandidates = 48
    static let maxCodeLen = 12
    static let numDense = 56
    static let headerSize = 64
    static let mlpHidden = 12
    static let modelVersion: UInt16 = 2

    static let modelLinear: UInt8 = 0
    static let modelMLP12: UInt8 = 1
    static let modelGBDT: UInt8 = 2
}

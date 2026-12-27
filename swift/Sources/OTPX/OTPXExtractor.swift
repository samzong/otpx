internal import COTPX
import Foundation

public enum OTPXWeights {
    public static let modelBytes = Array(UnsafeBufferPointer(start: otpx_model_data(), count: otpx_model_size()))
    public static let modelBase64 = Data(modelBytes).base64EncodedString()
}

public struct OTPXExtractor: Sendable {
    public let model: OTPXModel

    public init(modelBytes: [UInt8] = OTPXWeights.modelBytes) throws {
        model = try OTPXModel(bytes: modelBytes)
    }

    public func extract(
        subject: String,
        from: String = "",
        body: String,
        isHTML: Bool,
        isComplete: Bool
    ) -> OTPXResult {
        let workspace = UnsafeMutableRawPointer.allocate(
            byteCount: otpx_workspace_size(), alignment: otpx_workspace_alignment()
        )
        defer { workspace.deallocate() }
        otpx_workspace_init(workspace)
        var result = OtpxResult()
        var subject = subject
        var from = from
        var body = body
        let status = model.bytes.withUnsafeBufferPointer { weights in
            subject.withUTF8 { title in
                from.withUTF8 { sender in
                    body.withUTF8 { text in
                        otpx_extract(
                            workspace, weights.baseAddress, weights.count,
                            title.baseAddress, title.count, sender.baseAddress, sender.count,
                            text.baseAddress, text.count, isHTML ? 1 : 0, isComplete ? 1 : 0, &result
                        )
                    }
                }
            }
        }
        let count = Int(result.candidate_count)
        guard status == 0, count <= OTPXConst.maxCandidates, result.code_len <= OTPXConst.maxCodeLen else {
            return Self.empty
        }
        var first = [Float](repeating: 0, count: count == 0 ? 0 : OTPXConst.numDense)
        var candidates: [String] = []
        candidates.reserveCapacity(count)
        var bytes = [UInt8](repeating: 0, count: OTPXConst.maxCodeLen)
        for index in 0..<count {
            let length = first.withUnsafeMutableBufferPointer { features in
                Int(otpx_get_candidate(workspace, index, &bytes, index == 0 ? features.baseAddress : nil))
            }
            guard (1...OTPXConst.maxCodeLen).contains(length) else { return Self.empty }
            candidates.append(String(decoding: bytes.prefix(length), as: UTF8.self))
        }
        let code = withUnsafeBytes(of: result.code) {
            String(decoding: $0.prefix(Int(result.code_len)), as: UTF8.self)
        }
        return OTPXResult(
            code: result.abstained == 0 ? code : nil, abstained: result.abstained != 0,
            s1: result.s1, s2: result.s2, margin: result.margin, prob: result.prob,
            candidateCount: count, candidates: candidates, firstDense: first
        )
    }

    private static let empty = OTPXResult(
        code: nil, abstained: true, s1: -.infinity, s2: -.infinity, margin: 0,
        prob: 0, candidateCount: 0, candidates: [], firstDense: []
    )
}

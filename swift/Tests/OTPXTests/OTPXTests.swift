import Foundation
import XCTest
@testable import OTPX

final class OTPXTests: XCTestCase {
    private struct GoldenFile: Decodable {
        let cases: [GoldenCase]
    }
    private struct GoldenCase: Decodable {
        let id: String
        let subject: String
        let from: String
        let body: String
        let is_html: Bool
        let is_complete: Bool
        let expect_candidates: [String]?
    }
    private struct RustDump: Decodable {
        let model_bytes: Int
        let cases: [RustCase]
    }
    private struct RustCase: Decodable {
        let id: String
        let code: String?
        let abstained: Bool
        let k: Int
        let candidates: [String]
        let s1: Float?
        let s2: Float?
        let margin: Float?
        let prob: Float?
        let first_dense: [Float]
    }

    func testCrossLanguageParityWithRust() throws {
        let pkgRoot = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
        let model = try Data(contentsOf: pkgRoot.appendingPathComponent("artifacts/otpx.bin"))
        XCTAssertTrue(model.elementsEqual(OTPXWeights.modelBytes))
        let goldenURL = pkgRoot.appendingPathComponent("tests/golden_vectors.json")
        let goldenData = try Data(contentsOf: goldenURL)
        let golden = try JSONDecoder().decode(GoldenFile.self, from: goldenData)

        let rustDumpURL = pkgRoot.appendingPathComponent("contracts/rust_reference.json")
        let rustDump = try JSONDecoder().decode(RustDump.self, from: Data(contentsOf: rustDumpURL))
        XCTAssertEqual(rustDump.cases.count, golden.cases.count, "reference case count mismatch")
        let rustByID = Dictionary(uniqueKeysWithValues: rustDump.cases.map { ($0.id, $0) })

        let extractor = try OTPXExtractor()
        for c in golden.cases {
            let res = extractor.extract(
                subject: c.subject,
                from: c.from,
                body: c.body,
                isHTML: c.is_html,
                isComplete: c.is_complete
            )
            guard let ref = rustByID[c.id] else {
                XCTFail("missing rust reference for \(c.id)")
                continue
            }
            XCTAssertEqual(res.candidates, ref.candidates, "candidates mismatch for \(c.id)")
            XCTAssertEqual(res.code, ref.code, "code mismatch for \(c.id)")
            XCTAssertEqual(res.abstained, ref.abstained, "abstained mismatch for \(c.id)")
            XCTAssertEqual(res.candidateCount, ref.k, "k mismatch for \(c.id)")
            if let rs1 = ref.s1 {
                XCTAssertEqual(res.s1, rs1, accuracy: 1e-4, "s1 mismatch for \(c.id)")
            }
            if let rs2 = ref.s2 {
                XCTAssertEqual(res.s2, rs2, accuracy: 1e-4, "s2 mismatch for \(c.id)")
            }
            if let rm = ref.margin {
                XCTAssertEqual(res.margin, rm, accuracy: 1e-4, "margin mismatch for \(c.id)")
            }
            if let rp = ref.prob {
                XCTAssertEqual(res.prob, rp, accuracy: 1e-4, "prob mismatch for \(c.id)")
            }
            XCTAssertEqual(res.firstDense.count, ref.first_dense.count, "dense len mismatch for \(c.id)")
            for i in 0..<min(res.firstDense.count, ref.first_dense.count) {
                XCTAssertEqual(res.firstDense[i], ref.first_dense[i], accuracy: 1e-4, "dense[\(i)] mismatch for \(c.id)")
            }
        }
    }

    func testCustomModelControlsAbstention() throws {
        var bytes = OTPXWeights.modelBytes
        bytes.replaceSubrange(32..<36, with: withUnsafeBytes(of: Float(2).bitPattern.littleEndian, Array.init))
        let custom = try OTPXExtractor(modelBytes: bytes)
        let standard = try OTPXExtractor()
        let body = "Your verification code is 482913."
        XCTAssertEqual(standard.extract(subject: "", body: body, isHTML: false, isComplete: true).code, "482913")
        XCTAssertNil(custom.extract(subject: "", body: body, isHTML: false, isComplete: true).code)
    }

    func testSubMillisecondLatency() throws {
        let extractor = try OTPXExtractor()
        let subject = "Your verification code is 482913"
        let from = "noreply@auth.example.com"
        let body = "<html><head><style>body{margin:0;color:#112233}</style></head><body><div style=\"display:none\">preheader 991122</div><p>Enter this code to sign in:</p><table><tr><td style=\"font-size:28px;letter-spacing:6px;font-weight:700\">482913</td></tr></table><p>Expires at 2026-07-28 15:03:09 UTC+08:00. © 2015-2025 Example. Order SOP.3338-4455-6677-88990 Total $19.99</p></body></html>"
        for _ in 0..<200 {
            _ = extractor.extract(subject: subject, from: from, body: body, isHTML: true, isComplete: true)
        }
        var timesUS: [Double] = []
        let iters = 2000
        timesUS.reserveCapacity(iters)
        for _ in 0..<iters {
            let t0 = DispatchTime.now().uptimeNanoseconds
            _ = extractor.extract(subject: subject, from: from, body: body, isHTML: true, isComplete: true)
            let dt = DispatchTime.now().uptimeNanoseconds - t0
            timesUS.append(Double(dt) / 1000.0)
        }
        timesUS.sort()
        let p50 = timesUS[iters / 2]
        let p99 = timesUS[(iters * 99) / 100]
        print("SWIFT_BENCH p50_us=\(String(format: "%.2f", p50)) p99_us=\(String(format: "%.2f", p99)) model_bytes=\(OTPXWeights.modelBytes.count)")
        XCTAssertLessThan(p99, 100.0)
    }

    func testStage1AndEdgeGuards() throws {
        let extractor = try OTPXExtractor()
        let crlfQuote = extractor.extract(
            subject: "Re: login",
            body: "Done.\r\n-----Original Message-----\r\nYour verification code is 627318.",
            isHTML: false,
            isComplete: true
        )
        XCTAssertNil(crlfQuote.code)
        XCTAssertEqual(crlfQuote.candidateCount, 0)

        let nbspQuote = extractor.extract(
            subject: "Re: code",
            body: "Thanks\n\u{00A0}> Your verification code is 482913",
            isHTML: false,
            isComplete: true
        )
        XCTAssertNil(nbspQuote.code)
        XCTAssertEqual(nbspQuote.candidateCount, 0)

        let truncGrouped = extractor.extract(
            subject: "Code",
            body: "Your verification code is 7351-8629",
            isHTML: false,
            isComplete: false
        )
        XCTAssertNil(truncGrouped.code)
        XCTAssertEqual(truncGrouped.candidateCount, 0)

        let styleHid = extractor.extract(
            subject: "Notice",
            body: "<html><head><style>.hid{display:none}</style></head><body><div class=\"hid\">Your verification code is 991122.</div></body></html>",
            isHTML: true,
            isComplete: true
        )
        XCTAssertNil(styleHid.code)

        let xmlNs = extractor.extract(
            subject: "Verify",
            body: "<html><o:OfficeDocumentSettings><o:PixelsPerInch>960012</o:PixelsPerInch></o:OfficeDocumentSettings><body><p>Your verification code is <o:p></o:p><b>519283</b></p></body></html>",
            isHTML: true,
            isComplete: true
        )
        XCTAssertEqual(xmlNs.candidates, ["519283"])

        let preDump = extractor.extract(
            subject: "Build alert",
            body: "<html><body><pre>const port = 8080;\nconst token = 482913;</pre></body></html>",
            isHTML: true,
            isComplete: true
        )
        XCTAssertEqual(preDump.candidateCount, 0)
    }
}

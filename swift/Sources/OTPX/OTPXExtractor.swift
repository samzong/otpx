import Foundation

public struct OTPXExtractor: Sendable {
    public let model: OTPXModel

    public init(modelBytes: [UInt8] = OTPXWeights.modelBytes) throws {
        self.model = try OTPXModel(bytes: modelBytes)
    }

    public func extract(
        subject: String,
        from: String = "",
        body: String,
        isHTML: Bool,
        isComplete: Bool
    ) -> OTPXResult {
        let ws = OTPXWorkspace()
        ws.bodyTruncated = !isComplete
        otpxScanFromRoles(from, ws)
        otpxScanSubject(subject, ws)
        if isHTML {
            otpxScanHTML(body, ws)
        } else {
            otpxScanPlain(body, ws)
        }
        stripReply(ws)
        otpxBuildMask(ws.subjChars, ws.subjLen, &ws.subjMask)
        otpxBuildMask(ws.bodyChars, ws.bodyLen, &ws.bodyMask)

        var cands: [SwiftCandidate] = []
        extractCandidates(ws: ws, isSubject: true, isComplete: true, cands: &cands)
        extractCandidates(ws: ws, isSubject: false, isComplete: isComplete, cands: &cands)

        let candNames = cands.map { String(decoding: $0.bytes, as: UTF8.self) }
        if cands.isEmpty {
            return OTPXResult(
                code: nil,
                abstained: true,
                s1: -.infinity,
                s2: -.infinity,
                margin: 0,
                prob: 0,
                candidateCount: 0,
                candidates: [],
                firstDense: []
            )
        }

        let kRaw = Float(min(cands.count, 48))
        let bodyDenom: Float = ws.bodyLen > 0 ? Float(ws.bodyLen) : 1.0
        let bodyHeadLen = min(ws.bodyLen, 420)
        let docHasNeg = sliceContainsAny(ws.subjChars, 0, ws.subjLen, negationPats)
            || sliceContainsAny(ws.bodyChars, 0, bodyHeadLen, negationPats)
        let docHasMeeting = sliceContainsAny(ws.subjChars, 0, ws.subjLen, meetingPats)
            || sliceContainsAny(ws.bodyChars, 0, bodyHeadLen, meetingPats)
        let docHasCommDev = sliceContainsAny(ws.subjChars, 0, ws.subjLen, commerceDevPats)
            || sliceContainsAny(ws.bodyChars, 0, bodyHeadLen, commerceDevPats)
        let subjHasOTP = sliceContainsAny(ws.subjChars, 0, ws.subjLen, otpCuePats)
            || (!docHasMeeting && sliceContainsPat(ws.subjChars, 0, ws.subjLen, passcodePat))
        let headHasOTP = !docHasMeeting && !docHasCommDev && !docHasNeg
            && (sliceContainsAny(ws.bodyChars, 0, bodyHeadLen, otpCuePats)
                || sliceContainsPat(ws.bodyChars, 0, bodyHeadLen, passcodePat))
        var maxSal = 0
        for c in cands {
            let s = c.salienceScore()
            if s > maxSal { maxSal = s }
        }

        var buf = [UInt32](repeating: 0, count: OTPXConst.maxChanBuf)
        let intentScore = computeMailIntentScore(ws: ws, buf: &buf)

        var featuresList: [[Float]] = []
        featuresList.reserveCapacity(cands.count)
        var maxLocal: Float = -.infinity

        for i in 0..<cands.count {
            var f = buildStructFeatures(
                cands[i], ws: ws, kRaw: kRaw, bodyDenom: bodyDenom,
                isHTML: isHTML, isComplete: isComplete,
                docHasNeg: docHasNeg, docHasMeeting: docHasMeeting,
                docHasCommDev: docHasCommDev, subjHasOTP: subjHasOTP, headHasOTP: headHasOTP, maxSal: maxSal
            )
            let hs = computeCandidateHashScores(ws: ws, cand: cands[i], intentScore: intentScore, buf: &buf)
            let localSum = hs[0] + hs[2] + hs[3] + hs[4] + hs[5]
            f[0] = hs[0]
            f[1] = hs[1]
            f[2] = hs[2]
            f[3] = hs[3]
            f[4] = hs[4]
            f[5] = hs[5]
            f[6] = localSum
            f[7] = localSum + hs[1]
            if localSum > maxLocal { maxLocal = localSum }
            featuresList.append(f)
        }

        let k = cands.count
        for i in 0..<k {
            let cur = featuresList[i][6]
            var bestOther: Float = -.infinity
            var better: Float = 0
            for j in 0..<k where j != i {
                let oj = featuresList[j][6]
                if oj > bestOther { bestOther = oj }
                better += min(1, max(0, oj - cur))
            }
            featuresList[i][8] = 1 - min(1, maxLocal - cur)
            if k <= 1 {
                featuresList[i][9] = 0.0
                featuresList[i][10] = 0.0
            } else {
                let g = cur - bestOther
                featuresList[i][9] = g > 6.0 ? 6.0 : (g < -6.0 ? -6.0 : g)
                featuresList[i][10] = better / Float(k - 1)
            }
        }

        var scores = [Float](repeating: 0, count: k)
        var bestIdx = 0
        var s1: Float = -.infinity
        var s2: Float = -.infinity
        for i in 0..<k {
            let sc = model.scoreFeatures(featuresList[i])
            scores[i] = sc
            if sc > s1 {
                s2 = s1
                s1 = sc
                bestIdx = i
            } else if sc > s2 {
                s2 = sc
            }
        }

        let maxLogit = model.nullLogit > s1 ? model.nullLogit : s1
        var z = otpxExpApprox(model.nullLogit - maxLogit)
        for i in 0..<k {
            z += otpxExpApprox(scores[i] - maxLogit)
        }
        let prob: Float = z > 0 ? (otpxExpApprox(s1 - maxLogit) / z) : 0.0

        let margin: Float = k <= 1 ? .infinity : (s1 - s2)
        let leader = featuresList[bestIdx]
        let quantity = leader[13] > 0 && leader[49] > 0 && leader[27] == 0
        let accepted = prob >= model.probThreshold && (k <= 1 || margin >= model.marginThreshold) && !quantity
        let code: String? = accepted ? candNames[bestIdx] : nil
        return OTPXResult(
            code: code,
            abstained: !accepted,
            s1: s1,
            s2: s2,
            margin: margin,
            prob: prob,
            candidateCount: k,
            candidates: candNames,
            firstDense: featuresList[0]
        )
    }

}

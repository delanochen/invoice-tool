import Foundation
import UIKit
import Vision

struct RecognitionResult {
    var candidates: [String]
    var equipmentModel: String
    var containerNumber: String
    var positionNumber: String
    var source: String
    var checkDigitOK: Bool
}

enum EquipmentRecognizer {
    static func recognize(image: UIImage, mode: String) async -> RecognitionResult {
        let text = await recognizeText(image)
        switch mode {
        case "container":
            let numbers = containerCandidates(in: text)
            let first = numbers.first ?? ""
            return RecognitionResult(candidates: numbers, equipmentModel: "", containerNumber: first, positionNumber: "", source: "vision", checkDigitOK: iso6346Valid(first))
        case "position":
            let value = positionCandidate(in: text)
            return RecognitionResult(candidates: value.isEmpty ? [] : [value], equipmentModel: "", containerNumber: "", positionNumber: value, source: "vision", checkDigitOK: false)
        default:
            let numbers = nameplateCandidates(in: text)
            return RecognitionResult(candidates: numbers, equipmentModel: modelCandidate(in: text), containerNumber: "", positionNumber: "", source: "vision", checkDigitOK: false)
        }
    }

    static func recognizeText(_ image: UIImage) async -> String {
        guard let cgImage = image.cgImage else { return "" }
        return await withCheckedContinuation { continuation in
            let request = VNRecognizeTextRequest { request, _ in
                let lines = (request.results as? [VNRecognizedTextObservation] ?? []).compactMap { $0.topCandidates(1).first?.string }
                continuation.resume(returning: lines.joined(separator: "\n"))
            }
            request.recognitionLevel = .accurate
            request.usesLanguageCorrection = false
            request.recognitionLanguages = ["en-US", "zh-Hans"]
            let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
            do {
                try handler.perform([request])
            } catch {
                continuation.resume(returning: "")
            }
        }
    }

    static func nameplateCandidates(in text: String) -> [String] {
        let pattern = #"[A-Z0-9][A-Z0-9\-]{4,}"#
        return matches(pattern, in: text.uppercased()).filter { $0.rangeOfCharacter(from: .decimalDigits) != nil }
    }

    static func modelCandidate(in text: String) -> String {
        let lines = text.split(separator: "\n").map(String.init)
        if let line = lines.first(where: { $0.localizedCaseInsensitiveContains("model") }) {
            return line.replacingOccurrences(of: "Model", with: "", options: .caseInsensitive).trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return ""
    }

    static func containerCandidates(in text: String) -> [String] {
        matches(#"[A-Z]{4}\d{7}"#, in: text.uppercased().replacingOccurrences(of: " ", with: ""))
    }

    static func positionCandidate(in text: String) -> String {
        matches(#"[A-Z0-9\-]{2,20}"#, in: text.uppercased()).first ?? ""
    }

    static func iso6346Valid(_ value: String) -> Bool {
        let chars = Array(value.uppercased())
        guard chars.count == 11 else { return false }
        let letters = Array("0123456789A BCDEFGHIJK LMNOPQRSTU VWXYZ".replacingOccurrences(of: " ", with: ""))
        var sum = 0
        for (index, char) in chars.prefix(10).enumerated() {
            guard let position = letters.firstIndex(of: char) else { return false }
            sum += position * (1 << index)
        }
        let check = sum % 11 % 10
        return String(chars[10]) == String(check)
    }

    private static func matches(_ pattern: String, in text: String) -> [String] {
        guard let regex = try? NSRegularExpression(pattern: pattern) else { return [] }
        let range = NSRange(text.startIndex..., in: text)
        return regex.matches(in: text, range: range).compactMap { match in
            guard let swiftRange = Range(match.range, in: text) else { return nil }
            return String(text[swiftRange])
        }
    }
}

import Foundation
import AVFoundation
#if LT_HAS_TRANSLATION
import Translation
#endif

@main struct AssistRuntime {
    struct Request: Decodable {
        let text: String
        let source: String?
        let target: String
        let slow: Bool?
    }

    @MainActor static func main() async {
        guard let request = try? JSONDecoder().decode(Request.self, from: FileHandle.standardInput.readDataToEndOfFile()) else {
            exit(2)
        }
        switch CommandLine.arguments.dropFirst().first {
        case "translate":
            #if LT_HAS_TRANSLATION
            if #available(macOS 26.0, *), let text = try? await translate(request) {
                print(text)
                return
            }
            #endif
            exit(3)
        case "speak":
            let synth = AVSpeechSynthesizer()
            let phrase = AVSpeechUtterance(string: request.text)
            phrase.voice = AVSpeechSynthesisVoice(language: request.target)
            phrase.rate = AVSpeechUtteranceDefaultSpeechRate * (request.slow == true ? 0.68 : 1)
            synth.speak(phrase)
            while synth.isSpeaking { try? await Task.sleep(for: .milliseconds(60)) }
        default:
            exit(2)
        }
    }

    #if LT_HAS_TRANSLATION
    @available(macOS 26.0, *)
    static func translate(_ request: Request) async throws -> String? {
        guard let language = request.source else { return nil }
        let source = Locale.Language(identifier: language)
        let target = Locale.Language(identifier: String(request.target.prefix(2)))
        #if LT_HAS_TRANSLATION_STRATEGY
        if #available(macOS 26.4, *) {
            let availability = LanguageAvailability(preferredStrategy: .lowLatency)
            guard await availability.status(from: source, to: target) == .installed else { return nil }
            return try await TranslationSession(installedSource: source, target: target, preferredStrategy: .lowLatency)
                .translate(request.text).targetText
        }
        #endif
        guard await LanguageAvailability().status(from: source, to: target) == .installed else { return nil }
        return try await TranslationSession(installedSource: source, target: target).translate(request.text).targetText
    }
    #endif
}

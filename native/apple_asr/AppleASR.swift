import Foundation
import AVFoundation
import Speech
import CoreMedia
import Darwin

// stdin is signed little-endian PCM16, 16 kHz, mono. stdout is JSONL only.
func emit(_ value: [String: Any]) {
    let data = try! JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
    FileHandle.standardOutput.write(data + Data([10]))
}

func diagnostic(_ message: String) {
    FileHandle.standardError.write(Data((message + "\n").utf8))
}

// --locale picks the lecture language (v0.2.4): en-AU (default) or ja-JP.
let speechLocale: String = {
    let args = CommandLine.arguments
    if let i = args.firstIndex(of: "--locale"), i + 1 < args.count { return args[i + 1] }
    return "en-AU"
}()

// --context-file: course glossary, one phrase per line (v0.4.0). Biases recognition toward these spellings.
let contextualTerms: [String] = {
    let args = CommandLine.arguments
    guard let i = args.firstIndex(of: "--context-file"), i + 1 < args.count,
          let text = try? String(contentsOfFile: args[i + 1], encoding: .utf8) else { return [] }
    return text.split(whereSeparator: \.isNewline).map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
}()

struct ASRError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

let sourceFormat = AVAudioFormat(commonFormat: .pcmFormatFloat32,
                                sampleRate: 16000, channels: 1, interleaved: false)!

func pcmBuffer(_ data: Data) -> AVAudioPCMBuffer {
    let count = data.count / 2
    let buffer = AVAudioPCMBuffer(pcmFormat: sourceFormat, frameCapacity: AVAudioFrameCount(count))!
    buffer.frameLength = AVAudioFrameCount(count)
    data.withUnsafeBytes { bytes in
        for i in 0..<count {
            buffer.floatChannelData![0][i] = Float(Int16(littleEndian: bytes.loadUnaligned(fromByteOffset: i * 2, as: Int16.self))) / 32768
        }
    }
    return buffer
}

// POSIX read returns available bytes without waiting for a full stdio buffer.
func readPCM() throws -> Data? {
    var bytes = [UInt8](repeating: 0, count: 960)
    var count: Int
    repeat { count = Darwin.read(STDIN_FILENO, &bytes, bytes.count) } while count < 0 && errno == EINTR
    if count < 0 { throw ASRError(message: "stdin read failed: \(errno)") }
    if count == 0 { return nil }
    return Data(bytes.prefix(count))
}

#if LIVETRANS_MODERN_SPEECH && compiler(>=6.2)
@available(macOS 26.0, *)
func modernModule(install: Bool = false) async throws -> SpeechTranscriber? {
    guard SpeechTranscriber.isAvailable,
          let locale = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: speechLocale)) else { return nil }
    let module = SpeechTranscriber(locale: locale, transcriptionOptions: [],
                                   reportingOptions: [.volatileResults, .fastResults],
                                   attributeOptions: [.audioTimeRange])
    var status = await AssetInventory.status(forModules: [module])
    diagnostic("SpeechTranscriber locale=\(locale.identifier) assets=\(status)")
    if install && status != .installed && status != .unsupported {
        if let request = try await AssetInventory.assetInstallationRequest(supporting: [module]) {
            diagnostic("Installing Apple speech assets for \(speechLocale)")
            try await request.downloadAndInstall()
        }
        status = await AssetInventory.status(forModules: [module])
    }
    return status == .installed ? module : nil
}

final class ModernState {
    var hasStarted = false
}

@available(macOS 26.0, *)
func runModern(_ transcriber: SpeechTranscriber, state: ModernState) async throws {
    let formats = await transcriber.availableCompatibleAudioFormats
    guard let format = formats.first(where: { $0.sampleRate == 16000 }) ?? formats.first,
          let converter = AVAudioConverter(from: sourceFormat, to: format) else {
        throw ASRError(message: "No compatible analyzer PCM format")
    }
    let analyzer = SpeechAnalyzer(modules: [transcriber])
    try await analyzer.prepareToAnalyze(in: format)
    if !contextualTerms.isEmpty {
        let context = AnalysisContext()
        context.contextualStrings[.general] = contextualTerms
        try await analyzer.setContext(context)
        diagnostic("AnalysisContext contextualStrings=\(contextualTerms.count)")
    }
    let (stream, continuation) = AsyncStream<AnalyzerInput>.makeStream()
    let results = Task {
        for try await result in transcriber.results {
            let wordRanges = result.text.runs.compactMap { $0.audioTimeRange }
            let start = wordRanges.map { CMTimeGetSeconds($0.start) }.min() ?? CMTimeGetSeconds(result.range.start)
            let end = wordRanges.map { CMTimeGetSeconds(CMTimeRangeGetEnd($0)) }.max() ?? CMTimeGetSeconds(CMTimeRangeGetEnd(result.range))
            emit(["type": result.isFinal ? "final" : "partial",
                  "text": String(result.text.characters),
                  "start": start, "end": end])
        }
    }
    try await analyzer.start(inputSequence: stream)
    state.hasStarted = true
    emit(["type": "ready", "backend": "SpeechAnalyzer", "rate": format.sampleRate])
    // A dedicated input task keeps blocking stdin reads off the result consumer.
    let input = Task.detached {
        var pending = Data()
        var outputFrames: Int64 = 0
        while let data = try readPCM() {
            pending.append(data)
            let evenCount = pending.count - pending.count % 2
            if evenCount == 0 { continue }
            let buffer = pcmBuffer(Data(pending.prefix(evenCount)))
            pending.removeFirst(evenCount)
            let capacity = AVAudioFrameCount(ceil(Double(buffer.frameLength) * format.sampleRate / 16000) + 64)
            let converted = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: capacity)!
            var supplied = false
            var error: NSError?
            converter.convert(to: converted, error: &error) { _, status in
                if supplied { status.pointee = .noDataNow; return nil }
                supplied = true
                status.pointee = .haveData
                return buffer
            }
            if let error { throw error }
            if converted.frameLength > 0 {
                continuation.yield(AnalyzerInput(buffer: converted,
                    bufferStartTime: CMTime(value: outputFrames, timescale: CMTimeScale(format.sampleRate))))
                outputFrames += Int64(converted.frameLength)
            }
        }
        continuation.finish()
    }
    do {
        try await input.value
        try await analyzer.finalizeAndFinishThroughEndOfInput()
        try await results.value
    } catch {
        continuation.finish()
        await analyzer.cancelAndFinishNow()
        results.cancel()
        throw error
    }
}

#endif

// One request per utterance, capped at 45 s, keeps legacy sessions below their
// one-minute limit. Absolute offsets remain continuous across renewals.
final class LegacySession: @unchecked Sendable {
    let recognizer: SFSpeechRecognizer
    let request = SFSpeechAudioBufferRecognitionRequest()
    let lock = NSLock()
    let finished = DispatchSemaphore(value: 0)
    var task: SFSpeechRecognitionTask?
    var latest: SFSpeechRecognitionResult?
    var failure: Error?
    var committed = false
    let offset: Double

    init(recognizer: SFSpeechRecognizer, offset: Double) {
        self.recognizer = recognizer
        self.offset = offset
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = true
        request.addsPunctuation = true
        if !contextualTerms.isEmpty { request.contextualStrings = Array(contextualTerms.prefix(100)) }
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            guard let self else { return }
            self.lock.lock()
            defer { self.lock.unlock() }
            if let result, !self.committed {
                self.latest = result
                self.output(result, final: result.isFinal)
                if result.isFinal { self.committed = true }
            }
            if let error { self.failure = error }
            if result?.isFinal == true || error != nil { self.finished.signal() }
        }
    }

    func output(_ result: SFSpeechRecognitionResult, final: Bool) {
        let transcription = result.bestTranscription
        guard let first = transcription.segments.first, let last = transcription.segments.last else { return }
        emit(["type": final ? "final" : "partial", "text": transcription.formattedString,
              "start": offset + first.timestamp, "end": offset + last.timestamp + last.duration])
    }

    func close() throws {
        request.endAudio()
        let timedOut = finished.wait(timeout: .now() + 6) == .timedOut
        lock.lock()
        if !committed, let latest {
            output(latest, final: true)
            committed = true
        }
        let error = failure
        let hasResult = latest != nil
        lock.unlock()
        task?.cancel()
        if timedOut { diagnostic("Legacy endpoint timeout; latest partial committed") }
        // No-speech (1110) is expected for a silent utterance.
        if let error, !hasResult, (error as NSError).code != 1110 { throw error }
    }

    var hasFinished: Bool {
        lock.lock()
        defer { lock.unlock() }
        return committed || failure != nil
    }
}

func runLegacy() async throws {
    let auth = SFSpeechRecognizer.authorizationStatus()
    if auth != .authorized {
        if auth == .notDetermined {
            diagnostic("PERMISSION_REQUIRED speech-recognition app=LiveTrans Speech (responsible terminal may be shown)")
            // Issue one request, then exit so a classroom test never waits/retries.
            SFSpeechRecognizer.requestAuthorization { _ in }
            try await Task.sleep(for: .seconds(1))
        }
        throw ASRError(message: "Speech permission required. Allow the system prompt, then restart explicitly.")
    }
    guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: speechLocale)),
          recognizer.isAvailable, recognizer.supportsOnDeviceRecognition else {
        throw ASRError(message: "\(speechLocale) on-device SFSpeechRecognizer unavailable")
    }
    recognizer.queue = OperationQueue()
    recognizer.queue.maxConcurrentOperationCount = 1
    emit(["type": "ready", "backend": "SFSpeechRecognizer", "rate": 16000])
    try await Task.detached {
        var position = 0
        var sessionStart = 0
        var quiet = 0
        var voiced = 0
        var pending = Data()
        var session = LegacySession(recognizer: recognizer, offset: 0)
        while let data = try readPCM() {
            pending.append(data)
            let evenCount = pending.count - pending.count % 2
            if evenCount == 0 { continue }
            let buffer = pcmBuffer(Data(pending.prefix(evenCount)))
            pending.removeFirst(evenCount)
            if session.hasFinished {
                try session.close()
                sessionStart = position
                session = LegacySession(recognizer: recognizer, offset: Double(position) / 16000)
                quiet = 0
                voiced = 0
            }
            session.request.append(buffer)
            let count = Int(buffer.frameLength)
            let samples = UnsafeBufferPointer(start: buffer.floatChannelData![0], count: count)
            let rms = sqrt(samples.reduce(Float(0)) { $0 + $1 * $1 } / Float(count))
            quiet = rms < 0.012 ? quiet + count : 0
            if rms >= 0.012 { voiced += count }
            position += count
            if (quiet >= 16800 && voiced >= 3200) || position - sessionStart >= 720000 {
                try session.close()
                sessionStart = position
                session = LegacySession(recognizer: recognizer, offset: Double(position) / 16000)
                quiet = 0
                voiced = 0
            }
        }
        try session.close()
    }.value
}

@main struct AppleASR {
    static func main() async {
        signal(SIGPIPE, SIG_IGN)
        do {
            if CommandLine.arguments.contains("--probe") {
                var modern = false
                #if LIVETRANS_MODERN_SPEECH && compiler(>=6.2)
                if #available(macOS 26.0, *) { modern = try await modernModule(install: CommandLine.arguments.contains("--install-assets")) != nil }
                #endif
                let legacy = SFSpeechRecognizer(locale: Locale(identifier: speechLocale))
                emit(["type": "probe", "locale": speechLocale, "modernInstalled": modern,
                      "legacyOnDevice": legacy?.supportsOnDeviceRecognition ?? false,
                      "speechAuthorization": SFSpeechRecognizer.authorizationStatus().rawValue,
                      "microphoneAuthorization": AVCaptureDevice.authorizationStatus(for: .audio).rawValue])
                return
            }
            #if LIVETRANS_MODERN_SPEECH && compiler(>=6.2)
            if !CommandLine.arguments.contains("--legacy"), #available(macOS 26.0, *),
               let module = try await modernModule(install: CommandLine.arguments.contains("--install-assets")) {
                // Only startup failures can fall back. Replaying a consumed stream
                // after a runtime error would silently lose or duplicate audio.
                let state = ModernState()
                do {
                    try await runModern(module, state: state)
                } catch {
                    if state.hasStarted { throw error }
                    diagnostic("SpeechAnalyzer startup failed, trying legacy: \(error.localizedDescription)")
                    try await runLegacy()
                }
            } else {
                diagnostic("Using legacy on-device recognition")
                try await runLegacy()
            }
            #else
            diagnostic("Using legacy on-device recognition (older SDK)")
            try await runLegacy()
            #endif
        } catch {
            diagnostic("ERROR \(error.localizedDescription)")
            exit(1)
        }
    }
}

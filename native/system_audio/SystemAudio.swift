// LiveTrans system playback input. Independently implemented; see THIRD_PARTY_NOTICES.txt.
import AppKit
import AVFoundation
import CoreAudio
import Darwin

func emit(_ value: [String: Any], to output: FileHandle = .standardError) {
    if let data = try? JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]) {
        output.write(data); output.write(Data([10]))
    }
}
func address(_ selector: AudioObjectPropertySelector, _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: selector, mScope: scope, mElement: kAudioObjectPropertyElementMain)
}
func scalar<T>(_ object: AudioObjectID, _ selector: AudioObjectPropertySelector, _ initial: T,
               scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> T {
    var result = initial, size = UInt32(MemoryLayout<T>.size), a = address(selector, scope)
    _ = withUnsafeMutablePointer(to: &result) { AudioObjectGetPropertyData(object, &a, 0, nil, &size, $0) }
    return result
}
func objects(_ object: AudioObjectID, _ selector: AudioObjectPropertySelector) -> [AudioObjectID] {
    var a = address(selector), size: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(object, &a, 0, nil, &size) == noErr, size <= 65536 else { return [] }
    var result = [AudioObjectID](repeating: 0, count: Int(size) / 4)
    guard !result.isEmpty else { return [] }
    let ok = result.withUnsafeMutableBytes { AudioObjectGetPropertyData(object, &a, 0, nil, &size, $0.baseAddress!) }
    return ok == noErr ? Array(result.prefix(Int(size) / 4)) : []
}
func textProperty(_ object: AudioObjectID, _ selector: AudioObjectPropertySelector) -> String {
    var value: Unmanaged<CFString>?, size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size), a = address(selector)
    let ok = withUnsafeMutablePointer(to: &value) { AudioObjectGetPropertyData(object, &a, 0, nil, &size, $0) }
    guard ok == noErr, let value else { return "" }
    return value.takeRetainedValue() as String
}
func processPath(_ pid: pid_t) -> String {
    var bytes = [CChar](repeating: 0, count: 4096)
    let size = proc_pidpath(pid, &bytes, UInt32(bytes.count))
    return size > 0 ? String(cString: bytes) : ""
}
typealias Responsible = @convention(c) (pid_t) -> pid_t
let responsibleAPI: Responsible? = {
    guard let symbol = dlsym(UnsafeMutableRawPointer(bitPattern: -2), "responsibility_get_pid_responsible_for_pid") else { return nil }
    return unsafeBitCast(symbol, to: Responsible.self)
}()
func permission() -> String {
    typealias Preflight = @convention(c) (CFString, CFDictionary?) -> Int32
    guard let handle = dlopen("/System/Library/PrivateFrameworks/TCC.framework/Versions/A/TCC", RTLD_LAZY) else { return "unavailable" }
    defer { dlclose(handle) }
    guard let symbol = dlsym(handle, "TCCAccessPreflight") else { return "unavailable" }
    switch unsafeBitCast(symbol, to: Preflight.self)("kTCCServiceAudioCapture" as CFString, nil) {
    case 0: return "granted"
    case 1: return "denied"
    default: return "unknown"
    }
}
let systemObject = AudioObjectID(kAudioObjectSystemObject)

@available(macOS 14.4, *)
struct AudioProcess {
    let object: AudioObjectID
    let pid: pid_t
    let bundle: String
    let path: String
    let responsible: pid_t
    let playing: Bool
    static func all() -> [AudioProcess] {
        objects(systemObject, kAudioHardwarePropertyProcessObjectList).map { object in
            let pid = scalar(object, kAudioProcessPropertyPID, pid_t(0))
            return AudioProcess(object: object, pid: pid, bundle: textProperty(object, kAudioProcessPropertyBundleID),
                                path: processPath(pid), responsible: responsibleAPI?(pid) ?? 0,
                                playing: scalar(object, kAudioProcessPropertyIsRunningOutput, UInt32(0)) != 0)
        }
    }
}
struct AppIdentity {
    let id: String
    let pids: Set<pid_t>
    let paths: [String]
    init(_ id: String, apps: [NSRunningApplication]) {
        self.id = id
        let live = apps.filter { $0.bundleIdentifier == id && !$0.isTerminated }
        pids = Set(live.map(\.processIdentifier))
        paths = live.compactMap { $0.bundleURL?.path }
    }
    init(id: String, pids: Set<pid_t>, paths: [String]) { self.id = id; self.pids = pids; self.paths = paths }
    func owns(pid: pid_t, bundle: String, path: String, responsible: pid_t) -> Bool {
        // No shared WebKit bundle matching: its responsible host must be the selected app.
        !pids.isEmpty && (pids.contains(pid) || pids.contains(responsible) || bundle == id ||
                         paths.contains { path.hasPrefix($0 + "/") })
    }
}

@available(macOS 14.4, *)
func applicationList() -> [[String: Any]] {
    let apps = NSWorkspace.shared.runningApplications.filter { !$0.isTerminated }
    let processes = AudioProcess.all()
    var listed: [String: [String: Any]] = [:]
    let common = ["us.zoom.xos", "com.microsoft.teams2", "com.microsoft.teams", "com.apple.Safari", "com.google.Chrome", "com.microsoft.edgemac", "org.mozilla.firefox"]
    for app in apps where app.activationPolicy == .regular {
        guard let id = app.bundleIdentifier, !id.hasPrefix("local.livetrans.") else { continue }
        let identity = AppIdentity(id, apps: apps)
        let playing = processes.contains { $0.playing && identity.owns(pid: $0.pid, bundle: $0.bundle, path: $0.path, responsible: $0.responsible) }
        listed[id] = ["id": id, "name": app.localizedName ?? id, "running": true, "playing": playing]
    }
    for id in common where listed[id] == nil {
        if let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: id) {
            listed[id] = ["id": id, "name": FileManager.default.displayName(atPath: url.path).replacingOccurrences(of: ".app", with: ""), "running": false, "playing": false]
        }
    }
    return listed.values.sorted {
        let a = $0["playing"] as? Bool ?? false, b = $1["playing"] as? Bool ?? false
        return a != b ? a : String(describing: $0["name"]!) < String(describing: $1["name"]!)
    }
}

// A bounded, preallocated mono FIFO. The real-time callback never waits for the consumer or writes a pipe.
final class SampleFIFO {
    let lock = NSLock()
    var samples = [Float](repeating: 0, count: 192000)
    var readIndex = 0, count = 0, dropped = 0
    func receive(_ list: UnsafePointer<AudioBufferList>) {
        guard lock.try() else { return }
        defer { lock.unlock() }
        let buffers = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: list))
        guard buffers.count == 1, buffers[0].mNumberChannels == 1, let data = buffers[0].mData else { return }
        let n = Int(buffers[0].mDataByteSize) / 4
        guard count + n <= samples.count else { dropped += n; return }
        let input = data.assumingMemoryBound(to: Float.self)
        for i in 0..<n { samples[(readIndex + count + i) % samples.count] = input[i] }
        count += n
    }
    func take() -> [Float] {
        lock.lock(); defer { lock.unlock() }
        let n = count
        let result = (0..<n).map { samples[(readIndex + $0) % samples.count] }
        readIndex = (readIndex + n) % samples.count; count = 0
        return result
    }
}

enum CaptureError: Error { case status(String, OSStatus), format }
func check(_ code: OSStatus, _ stage: String) throws {
    if code != noErr { throw CaptureError.status(stage, code) }
}

@available(macOS 14.4, *)
final class PlaybackTap {
    var tap: AudioObjectID = 0, device: AudioObjectID = 0
    var io: AudioDeviceIOProcID?
    var input: AVAudioFormat?, converter: AVAudioConverter?
    let fifo = SampleFIFO()
    let destination = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 16000, channels: 1, interleaved: false)!
    func start(selected: [AudioObjectID], global: Bool) throws {
        stop()
        do {
            let description = global ? CATapDescription(monoGlobalTapButExcludeProcesses: selected) : CATapDescription(monoMixdownOfProcesses: selected)
            description.name = "LiveTrans playback"; description.isPrivate = true; description.muteBehavior = .unmuted
            try check(AudioHardwareCreateProcessTap(description, &tap), "create tap")
            var format = scalar(tap, kAudioTapPropertyFormat, AudioStreamBasicDescription())
            guard format.mFormatID == kAudioFormatLinearPCM, format.mChannelsPerFrame == 1,
                  format.mBitsPerChannel == 32, format.mFormatFlags & kAudioFormatFlagIsFloat != 0,
                  format.mSampleRate > 0 else { throw CaptureError.format }
            input = AVAudioFormat(streamDescription: &format)
            guard let input else { throw CaptureError.format }
            converter = AVAudioConverter(from: input, to: destination)
            guard converter != nil else { throw CaptureError.format }
            // Tap-only aggregate: no physical input subdevices, so headset microphones cannot leak into online classes.
            let aggregate: [String: Any] = [kAudioAggregateDeviceNameKey: "LiveTrans playback",
                kAudioAggregateDeviceUIDKey: "local.livetrans.tap." + UUID().uuidString,
                kAudioAggregateDeviceIsPrivateKey: true, kAudioAggregateDeviceIsStackedKey: false,
                kAudioAggregateDeviceTapAutoStartKey: false,
                kAudioAggregateDeviceTapListKey: [[kAudioSubTapUIDKey: description.uuid.uuidString, kAudioSubTapDriftCompensationKey: true]]]
            try check(AudioHardwareCreateAggregateDevice(aggregate as CFDictionary, &device), "create aggregate")
            let actual = scalar(device, kAudioDevicePropertyStreamFormat, AudioStreamBasicDescription(), scope: kAudioObjectPropertyScopeInput)
            guard actual.mChannelsPerFrame == 1, actual.mSampleRate == format.mSampleRate,
                  actual.mFormatID == format.mFormatID, actual.mFormatFlags == format.mFormatFlags,
                  actual.mBytesPerFrame == 4 else { throw CaptureError.format }
            try check(AudioDeviceCreateIOProcID(device, { _, _, data, _, _, _, context in
                if let context { Unmanaged<SampleFIFO>.fromOpaque(context).takeUnretainedValue().receive(data) }
                return noErr
            }, Unmanaged.passUnretained(fifo).toOpaque(), &io), "create IO")
            try check(AudioDeviceStart(device, io), "start IO")
            emit(["event": "tap_started", "rate": format.mSampleRate, "channels": 1, "output_rate": 16000])
        } catch { stop(); throw error }
    }
    func read() -> [Float] {
        let source = fifo.take()
        guard !source.isEmpty, let input, let converter,
              let buffer = AVAudioPCMBuffer(pcmFormat: input, frameCapacity: AVAudioFrameCount(source.count)),
              let target = AVAudioPCMBuffer(pcmFormat: destination, frameCapacity: AVAudioFrameCount(Double(source.count) * 16000 / input.sampleRate + 128)) else { return [] }
        buffer.frameLength = AVAudioFrameCount(source.count)
        _ = source.withUnsafeBufferPointer { memcpy(buffer.floatChannelData![0], $0.baseAddress!, source.count * 4) }
        var supplied = false, error: NSError?
        let status = converter.convert(to: target, error: &error) { _, state in
            if supplied { state.pointee = .noDataNow; return nil }
            supplied = true; state.pointee = .haveData; return buffer
        }
        guard status != .error, error == nil else { return [] }
        return Array(UnsafeBufferPointer(start: target.floatChannelData![0], count: Int(target.frameLength)))
    }
    func stop() {
        if device != 0, let io { AudioDeviceStop(device, io); AudioDeviceDestroyIOProcID(device, io) }
        io = nil
        if device != 0 { AudioHardwareDestroyAggregateDevice(device); device = 0 }
        if tap != 0 { AudioHardwareDestroyProcessTap(tap); tap = 0 }
        converter = nil; input = nil; _ = fifo.take()
    }
    deinit { stop() }
}

// Fingerprints are checked every 250 ms, covering default route, sample-rate/stream changes,
// and process replacement. A single owner serializes stop/start; no callback touches resource lifetime.
struct RebuildPolicy {
    var fingerprint = "", generation = 0
    mutating func update(_ next: String, force: Bool = false, rebuild: () throws -> Void) rethrows -> Bool {
        guard force || next != fingerprint else { return false }
        try rebuild(); fingerprint = next; generation += 1; return true
    }
}
// Cumulative counts of the 20 ms blocks written to the PCM pipe.
struct CaptureCounters {
    var frames = 0, signalFrames = 0, zeroFilledFrames = 0, paddingSamples = 0

    mutating func add(_ frame: [Float], padding: Int) {
        frames += 1
        if frame.contains(where: { abs($0) > 0.0001 }) { signalFrames += 1 }
        if padding > 0 { zeroFilledFrames += 1; paddingSamples += padding }
    }

    func event(generation: Int, device: AudioObjectID, selected: Int) -> [String: Any] {
        ["event": "capture_stats", "generation": generation, "output_device": device, "process_count": selected,
         "frames": frames, "signal_frames": signalFrames, "zero_filled_frames": zeroFilledFrames, "padding_samples": paddingSamples]
    }
}
var shouldStop = false
var forceRebuild = false

@available(macOS 14.4, *)
func capture(target: String?, requestOnly: Bool, seconds: Double?) throws {
    let tap = PlaybackTap(), parent = getppid(), started = ProcessInfo.processInfo.systemUptime
    defer { tap.stop() }
    var policy = RebuildPolicy(), queued: [Float] = [], emitted = 0, nextCheck = 0.0, nextPermission = 0.0, lastNotice = ""
    var lastSignal = started, quietNotice = false, lastError = ""
    var counters = CaptureCounters(), nextStats = started + 15, outputDevice: AudioObjectID = 0, processCount = 0
    let install = ProcessInfo.processInfo.environment["LIVETRANS_AUDIO_INSTALL"] ?? ""
    while !shouldStop && getppid() == parent {
        let now = ProcessInfo.processInfo.systemUptime, elapsed = now - started
        if let seconds, elapsed >= seconds { break }
        if now >= nextPermission {
            nextPermission = now + 1
            let access = permission()
            if access == "denied" || (!requestOnly && access != "granted") { emit(["event": "permission", "status": access]); break }
            if requestOnly && access == "granted" { break }
        }
        if now >= nextCheck {
            nextCheck = now + 0.25
            let all = AudioProcess.all(), apps = NSWorkspace.shared.runningApplications
            let out = scalar(systemObject, kAudioHardwarePropertyDefaultOutputDevice, AudioObjectID(0))
            let rate = scalar(out, kAudioDevicePropertyNominalSampleRate, Float64(0))
            let own = all.filter { p in
                p.pid == getpid() || p.bundle.hasPrefix("local.livetrans.") ||
                (!install.isEmpty && p.path.hasPrefix(install + "/")) ||
                p.path.contains("/LiveTrans.app/Contents/") || p.path.contains("/实时翻译.app/Contents/")
            }.map(\.object).sorted()
            let identity = target.map { AppIdentity($0, apps: apps) }
            let selected = identity.map { app in all.filter {
                !own.contains($0.object) && app.owns(pid: $0.pid, bundle: $0.bundle, path: $0.path, responsible: $0.responsible)
            }.map(\.object).sorted() } ?? own
            // No process for a selected app means waiting. Never replace an empty allowlist with a global tap.
            outputDevice = out
            processCount = selected.count
            let waiting = identity.map { $0.pids.isEmpty || selected.isEmpty } ?? false
            let state = out == 0 ? "output_disconnected" : waiting ? "app_waiting" : ""
            if state != lastNotice {
                emit(["event": "notice", "key": state.isEmpty ? "audio_reconnected" : state,
                      "reason": state.isEmpty ? "source_available" : state, "generation": policy.generation,
                      "output_device": out]); lastNotice = state
            }
            if !state.isEmpty { tap.stop(); policy.fingerprint = "" }
            else {
                let signature = "\(out):\(rate):\(selected)"
                do {
                    if try policy.update(signature, force: forceRebuild, rebuild: { try tap.start(selected: selected, global: target == nil) }) {
                        emit(["event": "rebuilt", "generation": policy.generation, "output_device": out, "process_count": selected.count,
                              "reason": policy.generation > 1 ? "capture_rebuilt" : "capture_started",
                              "key": policy.generation > 1 ? "audio_reconnected" : "audio_connected"])
                    }
                } catch {
                    policy.fingerprint = ""
                    let message = String(describing: error)
                    if message != lastError { emit(["event": "error", "key": "audio_capture_failed", "detail": message]); lastError = message }
                    nextCheck = now + 1
                    if requestOnly { throw error }
                }
                forceRebuild = false
            }
        }
        let block = tap.read()
        if !block.isEmpty { queued += block }
        if block.contains(where: { abs($0) > 0.0001 }) {
            lastSignal = now
            if quietNotice {
                quietNotice = false
                emit(["event": "notice", "key": "audio_reconnected", "reason": "signal_resumed",
                      "generation": policy.generation, "output_device": outputDevice])
            }
        } else if !requestOnly && !quietNotice && now - lastSignal >= 12 {
            quietNotice = true; emit(["event": "notice", "key": "audio_no_signal"])
        }
        if !requestOnly {
            // A fixed 200 ms jitter buffer preserves the class clock through silence, muted playback and rebuilds.
            // New audio never compresses gaps in the subtitle timeline.
            let due = max(0, Int((elapsed - 0.2) * 16000) / 320 * 320)
            while emitted + 320 <= due {
                let n = min(320, queued.count)
                var frame = Array(queued.prefix(n)); if n > 0 { queued.removeFirst(n) }
                if n < 320 { frame += [Float](repeating: 0, count: 320 - n) }
                counters.add(frame, padding: 320 - n)
                FileHandle.standardOutput.write(frame.withUnsafeBytes { Data($0) }); emitted += 320
            }
            if now >= nextStats {
                emit(counters.event(generation: policy.generation, device: outputDevice, selected: processCount))
                nextStats = now + 15
            }
            if queued.count > 16000 { queued.removeFirst(queued.count - 3200); emit(["event": "notice", "key": "audio_overrun"]) }
        }
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.01))
    }
    if !requestOnly { emit(counters.event(generation: policy.generation, device: outputDevice, selected: processCount)) }
    emit(["event": "stopped", "permission": permission(), "generations": policy.generation, "samples": emitted])
}

let args = CommandLine.arguments
func option(_ name: String) -> String? { guard let i = args.firstIndex(of: name), i + 1 < args.count else { return nil }; return args[i + 1] }
signal(SIGTERM) { _ in shouldStop = true }; signal(SIGINT) { _ in shouldStop = true }
signal(SIGUSR1) { _ in forceRebuild = true }; signal(SIGPIPE, SIG_IGN)
if args.contains("--self-test") {
    var policy = RebuildPolicy(), stops = 0, starts = 0
    for event in ["speaker:48000:1", "speaker:48000:1", "headphones:48000:1", "headphones:24000:1", "headphones:24000:2"] {
        _ = policy.update(event) { stops += 1; starts += 1 }
    }
    _ = policy.update(policy.fingerprint, force: true) { stops += 1; starts += 1 }
    let safari = AppIdentity("com.apple.Safari", apps: [])
    assert(!safari.owns(pid: 42, bundle: "com.apple.WebKit.GPU", path: "/System/Library/WebKit", responsible: 45))
    let browser = AppIdentity(id: "com.apple.Safari", pids: [101], paths: ["/Applications/Safari.app"])
    assert(browser.owns(pid: 101, bundle: "", path: "", responsible: 0))
    assert(browser.owns(pid: 222, bundle: "com.apple.WebKit.GPU", path: "/System/Library/WebKit", responsible: 101))
    assert(!browser.owns(pid: 223, bundle: "com.apple.WebKit.GPU", path: "/System/Library/WebKit", responsible: 102))
    assert(browser.owns(pid: 224, bundle: "helper", path: "/Applications/Safari.app/Contents/helper", responsible: 0))
    assert(!browser.owns(pid: 225, bundle: "helper", path: "/Applications/Safari.app-Other/Contents/helper", responsible: 0))
    if #available(macOS 14.4, *) {
        let tap = PlaybackTap()
        tap.input = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 48000, channels: 1, interleaved: false)!
        tap.converter = AVAudioConverter(from: tap.input!, to: tap.destination)
        let source = (0..<4800).map { Float(sin(Double($0) * 2 * Double.pi * 440 / 48000)) }
        source.withUnsafeBytes { raw in
            var buffer = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 1, mDataByteSize: UInt32(raw.count), mData: UnsafeMutableRawPointer(mutating: raw.baseAddress)))
            withUnsafePointer(to: &buffer) { tap.fifo.receive($0) }
        }
        let converted = tap.read()
        assert(converted.count >= 1400 && converted.count <= 1610)
        assert(converted.contains { abs($0) > 0.5 })
    }
    var counters = CaptureCounters()
    counters.add([0, 0.01], padding: 1)
    counters.add([0, 0], padding: 2)
    let measured = counters.event(generation: policy.generation, device: 42, selected: 1)
    assert(measured["signal_frames"] as? Int == 1 && measured["zero_filled_frames"] as? Int == 2
           && measured["padding_samples"] as? Int == 3 && measured["generation"] as? Int == 5)
    assert(policy.generation == 5 && starts == 5 && stops == 5)
    emit(["ok": true, "generations": policy.generation, "starts": starts, "stops": stops], to: .standardOutput)
} else if #available(macOS 14.4, *) {
    if args.contains("--status") { emit(["supported": true, "permission": permission()], to: .standardOutput) }
    else if args.contains("--list") { emit(["supported": true, "permission": permission(), "apps": applicationList()], to: .standardOutput) }
    else {
        let request = args.contains("--request"), access = permission()
        guard request || access == "granted" else {
            emit(["event": "permission", "status": access]); exit(3)
        }
        do { try capture(target: option("--app"), requestOnly: request, seconds: option("--seconds").flatMap(Double.init) ?? (request ? 45 : nil)) }
        catch { emit(["event": "error", "key": "audio_capture_failed", "detail": String(describing: error)]); exit(2) }
    }
} else { emit(["supported": false, "permission": "unsupported"], to: .standardOutput); exit(4) }

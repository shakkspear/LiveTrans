import Foundation

struct Caption: Equatable {
    var id: String
    var en: String
    var translation = ""
    var target = "zh-Hans"
}

struct Transcript {
    private(set) var lines: [Caption] = []
    private var indices: [String: Int] = [:]
    var partial = ""
    var ended = false
    func index(of id: String) -> Int? { indices[id] }

    private mutating func remove(_ id: String) {
        guard let index = indices.removeValue(forKey: id) else { return }
        lines.remove(at: index)
        for i in index..<lines.endIndex { indices[lines[i].id] = i }
    }

    mutating func accept(_ m: [String: Any]) {
        let kind = m["type"] as? String ?? ""
        let id = m["id"].map { String(describing: $0) } ?? ""
        switch kind {
        case "en", "final", "merge":
            guard !ended, !id.isEmpty, let en = m["en"] as? String else { return }
            if kind == "merge", let removed = m["removed"] as? String {
                remove(removed)
                if let i = indices[id] { lines[i].translation = "" }
            }
            let target = m["target"] as? String
            if let i = indices[id] { lines[i].en = en; if let target { lines[i].target = target } }
            else {
                indices[id] = lines.count
                lines.append(Caption(id: id, en: en, target: target ?? "zh-Hans"))
            }
            if kind == "final" { partial = "" }
        case "translation", "zh":
            if let i = indices[id],
               let text = (m["translation"] as? String) ?? (m["zh"] as? String) {
                lines[i].translation = text
                if let target = m["target"] as? String { lines[i].target = target }
            }
        case "discard": remove(id)
        case "partial": if !ended { partial = m["text"] as? String ?? "" }
        case "end": partial = ""; ended = true
        default: break // share and unknown future events are intentionally harmless.
        }
    }
}

extension Caption {
    func presented(translationOnly: Bool, source: String) -> Caption {
        guard translationOnly else { return self }
        var result = self
        result.en = ""
        if source == "en" {
            result.translation = result.translation
                .replacingOccurrences(of: #"[（(][^()（）]*[A-Za-z][^()（）]*[）)]"#, with: "", options: .regularExpression)
            if !["fr", "fr-FR", "fr-CA", "es", "es-419"].contains(result.target) {
                result.translation = result.translation
                    .replacingOccurrences(of: #"[A-Za-z]+(?:[.'’/-][A-Za-z]+)*\.?"#, with: "", options: .regularExpression)
            }
            result.translation = result.translation
                .replacingOccurrences(of: #" {2,}"#, with: " ", options: .regularExpression)
                .trimmingCharacters(in: .whitespaces)
        }
        return result
    }
}

// URLSession's delegate queue is the main queue: parsing and AppKit updates have one owner.
final class CaptionTransport: NSObject, URLSessionDataDelegate {
    let base: URL
    let forcePoll: Bool
    var sessionID: String?
    var onMessage: (([String: Any]) -> Void)?
    var onConnection: ((Bool, Bool) -> Void)? // connected, new complete-history stream
    var onLog: ((String) -> Void)?
    private var session: URLSession!
    private var stream: URLSessionDataTask?
    private var buffer = Data()
    private var retry: DispatchWorkItem?
    private var failures = 0
    private var polling = false
    private var stopped = false
    private var since = 0
    private var overlayRevision = -1
    private var pollGeneration = 0

    init(port: Int, poll: Bool) {
        base = URL(string: "http://127.0.0.1:\(port)")!
        forcePoll = poll
        super.init()
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 40 // SSE pings every 15 seconds; stale streams reconnect.
        config.timeoutIntervalForResource = 7 * 24 * 3600
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.connectionProxyDictionary = [:] // Loopback must never leave this machine.
        session = URLSession(configuration: config, delegate: self, delegateQueue: .main)
    }
    func start() {
        stopped = false
        fetchState()
        if forcePoll { polling = true; poll() } else { connect() }
    }
    func stop() {
        stopped = true; retry?.cancel(); stream?.cancel(); session.invalidateAndCancel()
    }
    private func overlayURL(_ path: String, query: [URLQueryItem] = []) -> URL {
        var url = URLComponents(url: base.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
        url.queryItems = [URLQueryItem(name: "overlay", value: "1")] + query
        if let sessionID { url.queryItems?.append(URLQueryItem(name: "session", value: sessionID)) }
        return url.url!
    }

    private func fetchState() {
        var request = URLRequest(url: overlayURL("state"))
        request.timeoutInterval = 3
        session.dataTask(with: request) { [weak self] data, response, _ in
            guard let self, !self.stopped, (response as? HTTPURLResponse)?.statusCode == 200,
                  let data, var state = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return }
            state["type"] = "state"; self.onMessage?(state)
        }.resume()
    }
    private func connect() {
        guard !stopped else { return }
        buffer.removeAll(keepingCapacity: true)
        eventLines.removeAll(keepingCapacity: true)
        var request = URLRequest(url: overlayURL("events"))
        request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        stream = session.dataTask(with: request); stream?.resume()
    }
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask,
                    didReceive response: URLResponse, completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        guard !stopped else { completionHandler(.cancel); return }
        guard dataTask === stream else { completionHandler(.allow); return }
        guard let http = response as? HTTPURLResponse, http.statusCode == 200,
              http.mimeType == "text/event-stream" else {
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            if code == 404 || code == 405 || code == 200 {
                onLog?("SSE unavailable; falling back to /poll")
                polling = true; completionHandler(.cancel); poll()
            } else { completionHandler(.cancel) }
            return
        }
        failures = 0; onLog?("SSE connected")
        onConnection?(true, true); completionHandler(.allow)
    }
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard !stopped, dataTask === stream else { return }
        buffer.append(data)
        // Consume complete UTF-8 lines only, including CRLF SSE and split multibyte characters.
        while !stopped, let end = buffer.range(of: Data([10])) {
            let bytes = buffer[..<end.lowerBound]
            buffer.removeSubrange(..<end.upperBound)
            let line = String(decoding: bytes, as: UTF8.self).trimmingCharacters(in: .newlines)
            consumeSSELine(line)
        }
        if buffer.count > 2_000_000 { stream?.cancel() }
    }
    private var eventLines: [String] = []
    private func consumeSSELine(_ line: String) {
        if line.isEmpty {
            if !eventLines.isEmpty {
                let text = eventLines.joined(separator: "\n"); eventLines.removeAll(keepingCapacity: true)
                if let data = text.data(using: .utf8),
                   let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] { onMessage?(msg) }
            }
        } else if line.hasPrefix("data:") {
            let value = String(line.dropFirst(5)); eventLines.append(value.hasPrefix(" ") ? String(value.dropFirst()) : value)
        }
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard task === stream, !stopped, !polling else { return }
        eventLines.removeAll(); onConnection?(false, false)
        onLog?("SSE disconnected: \(error?.localizedDescription ?? "EOF")")
        failures += 1
        schedule(after: min(8, pow(2, Double(min(failures - 1, 3))))) { [weak self] in self?.fetchState(); self?.connect() }
    }
    private func schedule(after seconds: Double, _ block: @escaping () -> Void) {
        retry?.cancel(); let item = DispatchWorkItem(block: block); retry = item
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: item)
    }
    private func poll() {
        guard !stopped else { return }
        let generation = pollGeneration
        var request = URLRequest(url: overlayURL("poll", query: [
            URLQueryItem(name: "since", value: String(since)),
            URLQueryItem(name: "overlay_revision", value: String(overlayRevision)),
        ]))
        request.timeoutInterval = 3
        session.dataTask(with: request) { [weak self] data, response, _ in
            DispatchQueue.main.async {
                guard let self, !self.stopped, generation == self.pollGeneration else { return }
                guard (response as? HTTPURLResponse)?.statusCode == 200, let data,
                      let j = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                      let messages = j["msgs"] as? [[String: Any]], let next = j["next"] as? Int else {
                    self.since = 0 // A restarted server may have a new history with reused indices.
                    self.onConnection?(false, false); self.fetchState()
                    self.schedule(after: 2) { [weak self] in self?.poll() }; return
                }
                if next < self.since { self.since = 0; self.pollGeneration += 1; self.poll(); return }
                self.onConnection?(true, self.since == 0)
                messages.forEach { self.onMessage?($0) }
                if let appearance = j["appearance"] as? [String: Any] {
                    self.onMessage?(["type": "appearance", "appearance": appearance])
                }
                if let display = j["overlay_display"] as? [String: Any] {
                    self.onMessage?(["type": "overlay_display", "overlay_display": display])
                }
                if let actions = j["overlay_actions"] as? [[String: Any]] {
                    actions.forEach { self.onMessage?($0) }
                }
                self.onMessage?(["type": "partial", "text": j["partial"] as? String ?? ""])
                self.since = next
                self.overlayRevision = j["overlay_revision"] as? Int ?? -1
                self.schedule(after: 0.7) { [weak self] in self?.poll() }
            }
        }.resume()
    }
    func heartbeat(sessionID: String?, completion: @escaping (String?, Bool?) -> Void) {
        var url = URLComponents(url: base.appendingPathComponent("overlay-health"), resolvingAgainstBaseURL: false)!
        if let sessionID { url.queryItems = [URLQueryItem(name: "session", value: sessionID)] }
        var request = URLRequest(url: url.url!)
        request.timeoutInterval = 1.5
        session.dataTask(with: request) { [weak self] data, response, _ in
            guard let self, !self.stopped else { return }
            guard (response as? HTTPURLResponse)?.statusCode == 200, let data,
                  let reply = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                  let identity = reply["session"] as? String, let active = reply["active"] as? Bool else {
                completion(nil, nil)
                return
            }
            completion(identity, active)
        }.resume()
    }

    /// v0.4.4: fire-and-forget POST /overlay, e.g. the lock state shown by the main App's menus.
    func overlay(_ body: [String: Any], completion: (() -> Void)? = nil) {
        var request = URLRequest(url: base.appendingPathComponent("overlay"))
        request.httpMethod = "POST"; request.timeoutInterval = 4
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        session.dataTask(with: request) { [weak self] _, response, _ in
            DispatchQueue.main.async {
                if (response as? HTTPURLResponse)?.statusCode != 200 { self?.onLog?("Overlay report failed: \(body)") }
                completion?()
            }
        }.resume()
    }

    func control(_ body: [String: String], completion: @escaping (Bool) -> Void) {
        var request = URLRequest(url: base.appendingPathComponent("control"))
        request.httpMethod = "POST"; request.timeoutInterval = 4
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        session.dataTask(with: request) { [weak self] data, response, _ in
            DispatchQueue.main.async {
                guard let self, !self.stopped else { return }
                guard (response as? HTTPURLResponse)?.statusCode == 200, let data,
                      let j = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                      j["ok"] as? Bool == true else { self.onLog?("Control failed: \(body)"); completion(false); return }
                if var state = j["state"] as? [String: Any] { state["type"] = "state"; self.onMessage?(state) }
                else { self.fetchState() }
                if self.polling && body["action"] == "set_overlay_translation_only" {
                    self.pollGeneration += 1
                    self.retry?.cancel()
                    self.poll()
                }
                completion(true)
            }
        }.resume()
    }
}

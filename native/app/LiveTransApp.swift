import AppKit
import AVFoundation
import CoreText
import Speech
import WebKit
import UniformTypeIdentifiers

// One AppKit window hosting a WKWebView and native classroom controls.
// A Python backend (host.py) is our child process; it serves the home page and supervises classes.
// The backend follows the lifetime of the app, including when its main window is closed.

let bundleVersion = (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "0.4.9"
let bundleCopyright = (Bundle.main.infoDictionary?["NSHumanReadableCopyright"] as? String) ?? "© 2026 Zephyr Chen"
let selfTestMode = ProcessInfo.processInfo.environment["LIVETRANS_APP_SELFTEST"]  // "1": scripted run; "hold": invisible, wait for signals
let selfTest = selfTestMode != nil

final class AppearanceWebView: WKWebView {
    var appearanceChanged: (() -> Void)?

    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        appearanceChanged?()
    }
}

private final class FontDownload: @unchecked Sendable {
    private let lock = NSLock()
    private var cancelled = false
    var percent = 0  // Main queue only.

    func cancel() { lock.withLock { cancelled = true } }
    var shouldContinue: Bool { lock.withLock { !cancelled } }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    let ui = UIStrings.shared
    var window: NSWindow!
    var web: WKWebView!
    var host: Process?
    var hostIn: Pipe?
    var hostURL: URL?
    var quitting = false
    var skipConfirm = false
    var signalSources: [DispatchSourceSignal] = []
    var activity: NSObjectProtocol?
    var appearanceMode = AppearanceMode.dark
    var effectiveMode = ""
    var accentName = "amber"
    var accentCustom: String?
    var accentButton: NSColor { ThemePalette.shared.accentButton(accentName, custom: accentCustom) }
    var preferences = NativePreferences()
    let toolbar = ClassroomToolbar()
    let status = LiveTransStatus()
    private var shortcuts: StudyShortcuts?
    private var lockObserver: Task<Void, Never>?
    private var observedLockURL: URL?
    private weak var lockMenuItem: NSMenuItem?
    private var pendingRecap: (URL, Int)?
    lazy var lookupPanel = LookupPanelController()
    var nativePoll: Timer?
    var nativeStatusPending = false
    var pendingResume = false
    private var downloadingFonts: [String: FontDownload] = [:]
    let localSession: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.timeoutIntervalForRequest = 4
        return URLSession(configuration: config)
    }()

    // MARK: launch
    func applicationDidFinishLaunching(_ notification: Notification) {
        let config = savedLiveTransConfig()
        if let lang = config["ui_lang"] as? String, ui.languageCodes.contains(lang) { ui.lang = lang }
        preferences.update(config)
        if !selfTest {
            shortcuts = StudyShortcuts { [weak self] shortcut in self?.performShortcut(shortcut) }
            let defaults = Dictionary(uniqueKeysWithValues: StudyShortcut.allCases.map { ($0.preference, true as Any) })
            shortcuts?.update(defaults.merging(config) { _, saved in saved })
        }
        accentName = config["accent"] as? String ?? "amber"
        accentCustom = config["accent_custom"] as? String
        status.owner = self
        toolbar.owner = self
        appearanceMode = AppearanceMode(rawValue: config["appearance"] as? String ?? "") ?? .dark
        if selfTest { NSApp.setActivationPolicy(.accessory) }  // verification runs: no Dock icon, never takes focus
        activity = ProcessInfo.processInfo.beginActivity(options: [.userInitiatedAllowingIdleSystemSleep], reason: "LiveTrans class session")
        buildWindow()
        buildMenu()
        installSignalHandlers()
        startBackend()
        if !selfTest {
            NSApp.activate(ignoringOtherApps: true)
            // After an install/update macOS treats the new build as unanswered: ask now, at launch, rather than
            // in the middle of the first class. Answered permissions are never requested again.
            Task { @MainActor in
                _ = await PermissionCenter.requestMissing(includeSystemAudio: false)
                self.pushPermissions()
            }
        }
    }

    /// The home page shows guidance only when the microphone (or speech, on macOS 14–25) is denied.
    func pushPermissions() {
        guard let home = hostURL, web.url?.port == home.port else { return }
        let values = ["microphone": PermissionCenter.microphone, "speech": PermissionCenter.speech]
        web.callAsyncJavaScript("window.LT?.permissions?.(values)", arguments: ["values": values], in: nil, in: .page, completionHandler: nil)
    }

    func installRoot() -> String {
        if let path = ProcessInfo.processInfo.environment["LIVETRANS_APP_ROOT"] { return path }
        return (Bundle.main.infoDictionary?["LiveTransInstallRoot"] as? String) ?? NSHomeDirectory() + "/Library/Application Support/实时翻译"
    }

    func buildWindow() {
        let configuration = WKWebViewConfiguration()
        configuration.userContentController.add(self, name: "lt")
        let content = AppearanceWebView(frame: .zero, configuration: configuration)
        web = content
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = false
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1100, height: 760),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        let contentView = NSView(frame: NSRect(origin: .zero, size: window.contentRect(forFrameRect: window.frame).size))
        web.frame = contentView.bounds
        web.autoresizingMask = [.width, .height]
        contentView.addSubview(web)
        toolbar.isHidden = true
        contentView.addSubview(toolbar)
        window.contentView = contentView
        window.minSize = NSSize(width: 760, height: 540)
        applyAppearance(appearanceMode)
        content.appearanceChanged = { [weak self] in self?.updateBackground() }
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.title = ui.text("app_title")
        if selfTest {
            window.alphaValue = 0; window.ignoresMouseEvents = true
            window.center(); window.orderFront(nil)
        } else {
            if !window.setFrameUsingName("LiveTransMain") { window.center() }
            window.setFrameAutosaveName("LiveTransMain")
            window.makeKeyAndOrderFront(nil)
        }
        showMessage(ui.text("starting"))
    }

    func applyAppearance(_ mode: AppearanceMode, resolved: String? = nil) {
        if mode != appearanceMode || effectiveMode.isEmpty {
            appearanceMode = mode
            NSApp.appearance = mode.native
            window.appearance = mode.native
        }
        updateBackground(resolved: resolved)
    }

    func updateBackground(resolved: String? = nil) {
        let mode = resolved ?? appearanceMode.resolved(for: window.effectiveAppearance)
        guard mode != effectiveMode else { return }
        let background = ThemePalette.shared.background(mode)
        window.backgroundColor = background
        web.underPageBackgroundColor = background
        if selfTestMode == "appearance" {
            print("SELFTEST native_appearance=\(appearanceMode.rawValue):\(mode)"); fflush(stdout)
        }
        effectiveMode = mode
        toolbar.refresh()
        if !selfTest { status.update(classroom: status.classroom, previous: status.previous, claude: status.claude, force: true) }
    }

    func showMessage(_ text: String) {
        let escaped = text.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
        let neutral = ThemePalette.shared.neutral
        let selected = neutral[appearanceMode == .system ? "light" : appearanceMode.rawValue]!
        let scheme = appearanceMode == .system ? "light dark" : appearanceMode.rawValue
        let dark = neutral["dark"]!
        let media = appearanceMode == .system ? """
            @media(prefers-color-scheme:dark){:root{--bg:\(dark["bg"]!);--muted:\(dark["muted"]!)}}
            """ : ""
        let page = """
        <!doctype html><html lang="\(ui.lang)"><meta charset="utf-8"><style>
        :root{color-scheme:\(scheme);--bg:\(selected["bg"]!);--muted:\(selected["muted"]!)}
        \(media)
        body{margin:0;background:var(--bg);color:var(--muted);font:16px -apple-system,system-ui;display:grid;place-items:center;height:100vh;text-align:center;padding:0 40px;box-sizing:border-box}
        p{max-width:520px;line-height:1.6}
        </style><body><p>\(escaped)</p></body></html>
        """
        web.loadHTMLString(page, baseURL: nil)
    }

    // MARK: backend
    func startBackend() {
        let root = installRoot()
        let process = Process()
        let python = ProcessInfo.processInfo.environment["LIVETRANS_PYTHON"] ?? root + "/.venv/bin/python"
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-B", root + "/host.py", "--root", root, "--watch-stdin"]
        process.currentDirectoryURL = URL(fileURLWithPath: root)
        var env = ProcessInfo.processInfo.environment
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        process.environment = env
        let input = Pipe(), output = Pipe(), errors = Pipe()
        process.standardInput = input
        process.standardOutput = output
        process.standardError = errors
        var buffer = ""
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil; return }
            buffer += String(decoding: data, as: UTF8.self)
            while let newline = buffer.firstIndex(of: "\n") {
                let line = String(buffer[buffer.startIndex..<newline])
                buffer.removeSubrange(buffer.startIndex...newline)
                if line.hasPrefix("LIVETRANS_HOME "), let url = URL(string: String(line.dropFirst(15)).trimmingCharacters(in: .whitespaces)) {
                    DispatchQueue.main.async { self?.backendReady(url) }
                }
            }
        }
        errors.fileHandleForReading.readabilityHandler = { handle in
            // Drain stderr so a chatty backend can never block on a full pipe; details live in the class .log files.
            if handle.availableData.isEmpty { handle.readabilityHandler = nil }
        }
        process.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                guard let self, !self.quitting else { return }
                self.showMessage(self.ui.text(self.hostURL == nil ? "backend_failed" : "backend_stopped"))
            }
        }
        do { try process.run() } catch {
            showMessage(ui.text("backend_failed")); return
        }
        host = process
        hostIn = input
        DispatchQueue.main.asyncAfter(deadline: .now() + 40) { [weak self] in
            if let self, self.hostURL == nil, !self.quitting { self.showMessage(self.ui.text("backend_failed")) }
        }
    }

    func backendReady(_ url: URL) {
        guard hostURL == nil else { return }
        hostURL = url
        web.load(URLRequest(url: url))
        if !selfTest {
            refreshNativeStatus()
            let timer = Timer(timeInterval: 1, repeats: true) { [weak self] _ in self?.refreshNativeStatus() }
            RunLoop.main.add(timer, forMode: .common)
            nativePoll = timer
        }
        if selfTest {
            skipConfirm = true
            print("SELFTEST host=\(url.absoluteString)"); fflush(stdout)
            if selfTestMode == "1" { Task { @MainActor in await self.runSelfTest() } }
            if selfTestMode == "appearance" {
                Task { @MainActor in
                    let loaded = await self.waitFor("document.getElementById('startform') && typeof B === 'object'")
                    self.report("home_loaded", String(loaded))
                    self.report("home_version_corner", await self.js("return document.querySelector('#side-footer span:last-child').textContent"))
                }
            }
        }
    }

    // MARK: built-in verification (LIVETRANS_APP_SELFTEST=1): drives the real window through home -> class -> end -> home
    @MainActor func js(_ source: String) async -> String {
        do {
            let value = try await web.callAsyncJavaScript(source, arguments: [:], in: nil, contentWorld: .page)
            if let text = value as? String { return text }
            if let value { return String(describing: value) }
            return "nil"
        } catch { return "ERR \(error.localizedDescription)" }
    }
    @MainActor func waitFor(_ condition: String, seconds: Double = 20) async -> Bool {
        let deadline = Date().addingTimeInterval(seconds)
        while Date() < deadline {
            if await js("try { return (\(condition)) ? 'yes' : 'no' } catch (e) { return 'no' }") == "yes" { return true }
            try? await Task.sleep(nanoseconds: 300_000_000)
        }
        return false
    }
    @MainActor func report(_ key: String, _ value: String) { print("SELFTEST \(key)=\(value)"); fflush(stdout) }
    @MainActor func runSelfTest() async {
        let home = hostURL!
        report("home_loaded", String(await waitFor("document.getElementById('startform') && typeof T === 'object'")))
        report("home_title", await js("return document.title"))
        report("home_ui_lang", await js("return UI_LANG"))
        report("home_version_corner", await js("return document.querySelector('#side-footer span:last-child').textContent"))
        report("menu_titles_initial", (NSApp.mainMenu?.items.map { $0.title } ?? []).joined(separator: "|"))
        report("tabs_initial", await js("return [...document.querySelectorAll('.tab span')].map(e=>e.textContent).join('|')"))
        _ = await js("await setUi('fr'); return 1")
        report("after_switch_fr_title", await js("return document.title"))
        report("after_switch_fr_tabs", await js("return [...document.querySelectorAll('.tab span')].map(e=>e.textContent).join('|')"))
        _ = await waitFor("true", seconds: 0.5)
        report("after_switch_fr_menu_titles", (NSApp.mainMenu?.items.map { $0.title } ?? []).joined(separator: "|"))
        report("after_switch_fr_window_title", window.title)
        _ = await js("await setUi('zh-Hant-HK'); return 1")
        report("after_switch_hk_menu_titles", (NSApp.mainMenu?.items.map { $0.title } ?? []).joined(separator: "|"))
        _ = await js("show('records'); return 1")
        report("records_view_visible", await js("return String(!document.getElementById('view-records').hidden)"))
        _ = await js("show('start'); document.getElementById('title').value = 'Selftest class'; document.getElementById('startform').requestSubmit(); return 1")
        let session = await waitFor("location.port !== '\(home.port ?? 0)' && typeof initialState === 'object'", seconds: 30)
        report("session_page_loaded", String(session))
        report("session_title", await js("return document.title"))
        report("session_version_corner", await js("return initialState.version"))
        report("session_ui_lang_follows", await js("return UI_LANG"))
        report("session_home_button_visible_while_live", await js("return String(!document.getElementById('homebtn').hidden)"))
        report("menu_go_home_from_session", String(await { () async -> Bool in
            navigate("records"); return await waitFor("location.port === '\(home.port ?? 0)'", seconds: 15) }()))
        report("running_banner_on_home", String(await waitFor("!document.getElementById('running').hidden", seconds: 10)))
        _ = await js("document.getElementById('running-go').click(); return 1")
        _ = await waitFor("location.port !== '\(home.port ?? 0)' && typeof initialState === 'object'", seconds: 15)
        _ = await js("await fetch('/control', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({action: 'end'})}); return 1")
        report("home_button_after_end", String(await waitFor("!document.getElementById('homebtn').hidden", seconds: 20)))
        _ = await js("document.getElementById('homebtn').click(); return 1")
        report("back_on_home", String(await waitFor("location.port === '\(home.port ?? 0)' && document.getElementById('startform')", seconds: 20)))
        report("home_hash_after_back", await js("return location.hash"))
        _ = await waitFor("true", seconds: 1)
        report("records_after_class", await js("const j = await (await fetch('/api/records')).json(); return j.records.map(r => r.title).join('|')"))
        report("backend_pid_alive", String(host?.isRunning ?? false))
        NSApp.terminate(nil)
    }

    func navigate(_ name: String) {
        guard let home = hostURL else { return }
        if let current = web.url, current.host == home.host, current.port == home.port {
            web.evaluateJavaScript("location.hash='#\(name)'", completionHandler: nil)
        } else if let url = URL(string: home.absoluteString + "#" + name) {
            web.load(URLRequest(url: url))
        }
    }

    // MARK: Native surfaces
    func positionToolbar() {
        guard let content = window.contentView else { return }
        toolbar.setFrameOrigin(NSPoint(x: floor((content.bounds.width - toolbar.frame.width) / 2), y: 26))
    }

    func windowDidResize(_ notification: Notification) { positionToolbar() }

    func showMainWindow() {
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        if !selfTest { NSApp.activate(ignoringOtherApps: true) }
    }

    func openView(_ name: String) {
        showMainWindow()
        navigate(name)
    }

    func showClass(_ url: URL) {
        showMainWindow()
        if web.url?.port != url.port { web.load(URLRequest(url: url)) }
    }

    func resumeLastClass() {
        showMainWindow()
        guard let home = hostURL else { return }
        if web.url?.port == home.port {
            web.evaluateJavaScript("window.LT?.resumeLast()", completionHandler: nil)
        } else {
            pendingResume = true
            web.load(URLRequest(url: home))
        }
    }

    private func reportShortcutStatus() {
        guard let shortcuts, web.url?.port == hostURL?.port else { return }
        web.callAsyncJavaScript("LT.shortcutStatus(keys)", arguments: ["keys": shortcuts.failures],
                                in: nil, in: .page, completionHandler: nil)
    }

    private func performShortcut(_ shortcut: StudyShortcut) {
        guard let minutes = shortcut.minutes else { showLookup(); return }
        guard status.claude, let active = status.classroom, !active.ended, !active.ending else { return }
        if active.overlay {
            let request = StudyHTTP.request(active.url, path: "recap-present", body: ["minutes": minutes])
            localSession.dataTask(with: request) { [weak self] _, response, _ in
                guard (response as? HTTPURLResponse)?.statusCode != 200 else { return }
                DispatchQueue.main.async { self?.showClassRecap(active.url, minutes) }
            }.resume()
        } else {
            showClassRecap(active.url, minutes)
        }
    }

    private func showClassRecap(_ url: URL, _ minutes: Int) {
        guard status.classroom?.url == url else { return }
        if web.url?.port == url.port && !toolbar.isHidden {
            showMainWindow()
            callClass("openRecap", minutes)
        } else {
            pendingRecap = (url, minutes)
            showClass(url)
        }
    }

    @objc func showLookup() {
        let active = status.classroom.flatMap { $0.ended || $0.ending ? nil : $0.url }
        openLookup(active ?? hostURL)
    }

    func openLookup(_ url: URL?) {
        guard !selfTest, let url else { return }
        lookupPanel.open(base: url, dark: effectiveMode == "dark")
    }

    func callClass(_ action: String, _ value: Any? = nil) {
        guard !toolbar.isHidden else { return }
        let arguments = value.map { ["value": $0] } ?? [:]
        let source = value == nil ? "return await LT.\(action)()" : "return await LT.\(action)(value)"
        web.callAsyncJavaScript(source, arguments: arguments, in: nil, in: .page, completionHandler: nil)
    }

    func refreshNativeStatus() {
        guard !nativeStatusPending, !quitting, let url = hostURL?.appendingPathComponent("api/native-status") else { return }
        nativeStatusPending = true
        localSession.dataTask(with: url) { [weak self] data, response, _ in
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.nativeStatusPending = false
                guard (response as? HTTPURLResponse)?.statusCode == 200, let data,
                      let reply = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return }
                if let values = reply["preferences"] as? [String: Any] { self.updatePreferences(values) }
                if let lang = reply["lang"] as? String { self.changeLanguage(lang) }
                if let appearance = reply["appearance"] as? [String: Any] { self.receiveAppearance(appearance) }
                var decoded: MenuClassroom?
                if let state = reply["classroom"] as? [String: Any], !state.isEmpty,
                   let bytes = try? JSONSerialization.data(withJSONObject: state) {
                    let decoder = JSONDecoder()
                    decoder.keyDecodingStrategy = .convertFromSnakeCase
                    decoded = try? decoder.decode(MenuClassroom.self, from: bytes)
                }
                if var next = decoded, let current = self.status.classroom, current.url == next.url,
                   (current.overlayLockRevision ?? -1) > (next.overlayLockRevision ?? -1) {
                    next.overlayLocked = current.overlayLocked
                    next.overlayLockRevision = current.overlayLockRevision
                    decoded = next
                }
                let hadClass = self.status.classroom.map { !$0.ended } ?? false
                let previous = reply["previous"] as? [String: Any]
                var resume: ResumeClassroom?
                if let title = previous?["title"] as? String, let start = previous?["started_at"] as? Double {
                    resume = ResumeClassroom(title: title, startedAt: start)
                }
                self.status.update(classroom: decoded, previous: resume, claude: reply["claude"] as? Bool ?? false)
                if hadClass != (decoded.map { !$0.ended } ?? false) { self.buildMenu() }
                self.updateLockMenu()
                self.observeLock(decoded.flatMap { $0.overlay && !$0.ended ? $0.url : nil })
            }
        }.resume()
    }

    private func updateLockMenu() {
        lockMenuItem?.title = ui.text(status.classroom?.overlayLocked == true ? "overlay_unlock" : "overlay_lock")
    }

    private func observeLock(_ url: URL?) {
        guard url != observedLockURL else { return }
        observedLockURL = url
        lockObserver?.cancel()
        guard let url else { return }
        lockObserver = Task { @MainActor [weak self] in
            while !Task.isCancelled {
                guard let active = self?.status.classroom, active.url == url else { break }
                guard var endpoint = URLComponents(url: url.appendingPathComponent("overlay-lock-state"), resolvingAgainstBaseURL: false) else { break }
                endpoint.queryItems = [.init(name: "since", value: String(active.overlayLockRevision ?? -1))]
                guard let address = endpoint.url else { break }
                do {
                    let (data, response) = try await StudyHTTP.session.data(from: address)
                    guard !Task.isCancelled, let self, self.observedLockURL == url,
                          (response as? HTTPURLResponse)?.statusCode == 200,
                          let changed = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                          let locked = changed["locked"] as? Bool, let revision = changed["revision"] as? Int,
                          var next = self.status.classroom, next.url == url else { break }
                    guard revision > (next.overlayLockRevision ?? -1) else { continue }
                    next.overlayLocked = locked
                    next.overlayLockRevision = revision
                    self.status.update(classroom: next, previous: self.status.previous, claude: self.status.claude)
                    self.updateLockMenu()
                } catch {
                    if !Task.isCancelled { try? await Task.sleep(for: .seconds(1)) }
                }
            }
        }
    }

    func updatePreferences(_ values: [String: Any]) {
        let previous = preferences
        preferences.update(values)
        shortcuts?.update(values)
        reportShortcutStatus()
        if previous.toolbarLevel != preferences.toolbarLevel || previous.toolbarMaterial != preferences.toolbarMaterial {
            toolbar.refresh()
        }
        if !selfTest && (previous.menuIcon != preferences.menuIcon || previous.menuTimer != preferences.menuTimer || previous.overlayStyle != preferences.overlayStyle) {
            status.update(classroom: status.classroom, previous: status.previous, claude: status.claude, force: true)
        }
    }

    func changeLanguage(_ lang: String) {
        guard lang != ui.lang, ui.languageCodes.contains(lang) else { return }
        ui.lang = lang
        buildMenu()
        window.title = ui.text("app_title")
        toolbar.refresh()
        if !selfTest { status.update(classroom: status.classroom, previous: status.previous, claude: status.claude, force: true) }
    }

    func receiveAppearance(_ values: [String: Any]) {
        guard let value = values["appearance"] as? String, let mode = AppearanceMode(rawValue: value),
              let resolved = values["mode"] as? String, ["dark", "light"].contains(resolved) else { return }
        applyAppearance(mode, resolved: mode == .system ? resolved : nil)
        let accent = values["accent"] as? String ?? accentName
        let custom = values["accent_custom"] as? String ?? accentCustom
        if accent != accentName || custom != accentCustom {
            accentName = accent
            accentCustom = custom
            toolbar.refresh()
            if !selfTest { status.update(classroom: status.classroom, previous: status.previous, claude: status.claude, force: true) }
        }
    }

    func menuClassAction(_ action: String, active: MenuClassroom) {
        guard status.classroom?.url == active.url else { return }
        let path: String
        let body: [String: Any]
        switch action {
        case "overlay": path = "overlay"; body = ["action": active.overlay ? "close" : "open"]
        case "copy": path = "copy-share"; body = [:]
        case "reset_window", "passthrough", "lock", "unlock", "bilingual", "english_only":
            path = "overlay"; body = ["action": action]
        case "translation": path = "control"; body = ["action": "set_overlay_translation_only", "overlay_translation_only": !active.translationOnly]
        default: path = "control"; body = ["action": action]
        }
        var request = URLRequest(url: active.url.appendingPathComponent(path))
        request.httpMethod = "POST"
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if action == "overlay" { request.timeoutInterval = 8 }
        localSession.dataTask(with: request) { [weak self] data, response, _ in
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                defer { self.refreshNativeStatus() }
                guard (response as? HTTPURLResponse)?.statusCode != 200 else { return }
                let error = data.flatMap { (try? JSONSerialization.jsonObject(with: $0)) as? [String: Any] }?["error_key"] as? String
                let alert = NSAlert()
                alert.messageText = self.ui.text(error ?? "operation_failed")
                self.showMainWindow()
                alert.beginSheetModal(for: self.window)
            }
        }.resume()
    }

    private let glassWrites = GlassWriteQueue()

    func updateOverlayGlass(_ value: Int, preview: Bool) {
        if !preview { preferences.overlayGlass = value }
        glassWrites.submit(value, preview: preview) { [weak self] value, preview, done in
            guard let self, let url = self.hostURL?.appendingPathComponent("api/overlay-glass") else { done(); return }
            var request = URLRequest(url: url)
            request.httpMethod = "POST"
            request.timeoutInterval = 2
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try? JSONSerialization.data(withJSONObject: ["value": value, "preview": preview])
            self.localSession.dataTask(with: request) { _, _, _ in
                DispatchQueue.main.async {
                    done()
                    if !preview { self.refreshNativeStatus() }
                }
            }.resume()
        }
    }

    func menuOverlayFont(_ value: Int, active: MenuClassroom) {
        guard status.classroom?.url == active.url else { return }
        var request = URLRequest(url: active.url.appendingPathComponent("control"))
        request.httpMethod = "POST"
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["action": "set_font", "overlay_font": min(64, max(16, value))])
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        localSession.dataTask(with: request) { [weak self] _, _, _ in
            DispatchQueue.main.async { self?.refreshNativeStatus() }
        }.resume()
    }

    func fontCatalog() {
        let available = LiveTransFonts.shared.all.filter(\.available).map(\.id)
        let progress = downloadingFonts.mapValues(\.percent)
        web.callAsyncJavaScript("LT.fontState(ids, progress)", arguments: ["ids": available, "progress": progress],
                                in: nil, in: .page, completionHandler: nil)
    }

    func reportFont(_ id: String, _ state: String, _ percent: Int = 0) {
        guard web.url?.port == hostURL?.port else { return }
        web.callAsyncJavaScript("LT.fontProgress(id,state,percent)", arguments: ["id": id, "state": state, "percent": percent],
                                in: nil, in: .page, completionHandler: nil)
    }

    func downloadFont(_ id: String) {
        guard let font = LiveTransFonts.shared.all.first(where: { $0.id == id && $0.downloadable == true }) else { return }
        if font.available { reportFont(id, "ready"); return }
        guard downloadingFonts[id] == nil else { return }
        let download = FontDownload()
        downloadingFonts[id] = download
        let descriptor = CTFontDescriptorCreateWithAttributes([kCTFontNameAttribute: font.postscript, kCTFontDownloadableAttribute: true] as CFDictionary)
        let accepted = CTFontDescriptorMatchFontDescriptorsWithProgressHandler([descriptor] as CFArray, nil) { [weak self] state, info in
            guard download.shouldContinue else { return false }
            let percent = ((info as NSDictionary)[kCTFontDescriptorMatchingPercentage] as? NSNumber)?.intValue ?? 0
            DispatchQueue.main.async { [weak self] in
                guard let self, self.downloadingFonts[id] === download else { return }
                switch state {
                case .willBeginDownloading, .downloading:
                    download.percent = min(100, max(download.percent, percent))
                    self.reportFont(id, "progress", download.percent)
                case .didFinish, .didFailWithError:
                    self.downloadingFonts.removeValue(forKey: id)
                    self.reportFont(id, state == .didFinish && font.available ? "ready" : "failed", 100)
                default: break
                }
            }
            return true
        }
        if !accepted {
            downloadingFonts.removeValue(forKey: id)
            reportFont(id, "failed")
        }
    }

    func cancelFontDownload(_ id: String) {
        guard let download = downloadingFonts.removeValue(forKey: id) else { return }
        download.cancel()
        reportFont(id, "cancelled")
    }

    // MARK: JS bridge
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let url = message.frameInfo.request.url,
              url.host == "127.0.0.1", url.port == web.url?.port,
              let body = message.body as? [String: Any], let kind = body["type"] as? String else { return }
        if kind == "ui_lang", let lang = body["lang"] as? String {
            changeLanguage(lang)
        } else if kind == "appearance" {
            receiveAppearance(body)
        } else if kind == "classroom", url.port != hostURL?.port,
                  let data = try? JSONSerialization.data(withJSONObject: body),
                  let state = try? JSONDecoder().decode(ClassroomControlsState.self, from: data) {
            changeLanguage(state.lang)
            toolbar.update(state)
            if toolbar.isHidden {
                toolbar.isHidden = false
                web.evaluateJavaScript("LT.useNativeToolbar(true)", completionHandler: nil)
            }
            if let (pendingURL, minutes) = pendingRecap, pendingURL.port == url.port {
                pendingRecap = nil
                callClass("openRecap", minutes)
            }
        } else if kind == "lookup", url.port != hostURL?.port {
            openLookup(url)
        } else if url.port != hostURL?.port {
            return
        } else if kind == "native_preferences", let values = body["preferences"] as? [String: Any] {
            updatePreferences(values)
        } else if kind == "open_privacy", let pane = body["pane"] as? String,
                  ["Privacy_Microphone", "Privacy_SpeechRecognition", "Privacy_AudioCapture"].contains(pane),
                  let link = URL(string: "x-apple.systempreferences:com.apple.preference.security?" + pane) {
            NSWorkspace.shared.open(link)
        } else if kind == "haptic_alignment", !selfTest {
            NSHapticFeedbackManager.defaultPerformer.perform(.alignment, performanceTime: .now)
        } else if kind == "permissions" {
            pushPermissions()
        } else if kind == "font_catalog" {
            fontCatalog()
        } else if kind == "font_download", let id = body["id"] as? String {
            downloadFont(id)
        } else if kind == "font_cancel", let id = body["id"] as? String {
            cancelFontDownload(id)
        } else if kind == "choose_folder" {
            let panel = NSOpenPanel()
            panel.canChooseFiles = false
            panel.canChooseDirectories = true
            panel.canCreateDirectories = true
            panel.allowsMultipleSelection = false
            if let current = body["current"] as? String, !current.isEmpty {
                panel.directoryURL = URL(fileURLWithPath: (current as NSString).expandingTildeInPath)
            }
            panel.beginSheetModal(for: window) { [weak self] response in
                guard response == .OK, let path = panel.url?.path,
                      let data = try? JSONEncoder().encode(path), let json = String(data: data, encoding: .utf8) else { return }
                self?.web.evaluateJavaScript("LT.folderChosen(\(json))", completionHandler: nil)
            }
        } else if kind == "choose_slides" {
            // v0.4.0: pick course slides; the backend extracts glossary terms from them.
            let panel = NSOpenPanel()
            panel.canChooseFiles = true
            panel.canChooseDirectories = false
            panel.allowsMultipleSelection = true
            panel.message = ui.text("glossary_pick")
            panel.allowedContentTypes = ["pdf", "pptx", "docx", "txt", "md"].compactMap { UTType(filenameExtension: $0) }
            panel.beginSheetModal(for: window) { [weak self] response in
                guard response == .OK, !panel.urls.isEmpty,
                      let data = try? JSONEncoder().encode(panel.urls.map { $0.path }),
                      let json = String(data: data, encoding: .utf8) else { return }
                self?.web.evaluateJavaScript("LT.slidesChosen(\(json))", completionHandler: nil)
            }
        }
    }

    // MARK: navigation policy: only our own backend may load in the window
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if ["about", "data"].contains(url.scheme ?? "") || url.host == "127.0.0.1" || url.host == "localhost" { decisionHandler(.allow); return }
        if ["http", "https"].contains(url.scheme ?? "") { NSWorkspace.shared.open(url) }
        decisionHandler(.cancel)
    }
    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        toolbar.reset()
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if !selfTest { pushPermissions() }
        if pendingResume, webView.url?.port == hostURL?.port {
            pendingResume = false
            webView.evaluateJavaScript("window.LT?.resumeLast()", completionHandler: nil)
        }
    }
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url, ["http", "https"].contains(url.scheme ?? "") { NSWorkspace.shared.open(url) }
        return nil
    }
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert(); alert.messageText = message
        alert.addButton(withTitle: "OK"); alert.addButton(withTitle: ui.text("cancel"))
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert(); alert.messageText = message; alert.runModal(); completionHandler()
    }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if hostURL != nil, !quitting, (error as NSError).code != NSURLErrorCancelled {
            if host?.isRunning == true { showMessage(ui.text("backend_stopped")) }
        }
    }

    // MARK: menus
    func buildMenu() {
        let app = ui.text("app_title")
        let main = NSMenu()
        func item(_ title: String, _ action: Selector?, _ key: String = "", _ mask: NSEvent.ModifierFlags = .command, target: AnyObject? = nil) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
            i.keyEquivalentModifierMask = mask; i.target = target; return i
        }
        func submenu(_ title: String, _ items: [NSMenuItem]) -> NSMenuItem {
            let holder = NSMenuItem(title: title, action: nil, keyEquivalent: ""); let menu = NSMenu(title: title)
            items.forEach { menu.addItem($0) }; holder.submenu = menu; return holder
        }
        let hideOthers = item(ui.text("menu_hide_others"), #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option])
        main.addItem(submenu(app, [
            item(ui.text("menu_about", ["app": app]), #selector(showAbout), target: self),
            .separator(),
            item(ui.text("menu_settings"), #selector(openSettings), ",", target: self),
            .separator(),
            item(ui.text("menu_hide", ["app": app]), #selector(NSApplication.hide(_:)), "h"),
            hideOthers,
            item(ui.text("menu_show_all"), #selector(NSApplication.unhideAllApplications(_:))),
            .separator(),
            item(ui.text("menu_quit", ["app": app]), #selector(NSApplication.terminate(_:)), "q"),
        ]))
        main.addItem(submenu(ui.text("menu_edit"), [
            item(ui.text("menu_undo"), Selector(("undo:")), "z"),
            item(ui.text("menu_redo"), Selector(("redo:")), "z", [.command, .shift]),
            .separator(),
            item(ui.text("menu_cut"), #selector(NSText.cut(_:)), "x"),
            item(ui.text("menu_copy"), #selector(NSText.copy(_:)), "c"),
            item(ui.text("menu_paste"), #selector(NSText.paste(_:)), "v"),
            item(ui.text("menu_select_all"), #selector(NSText.selectAll(_:)), "a"),
        ]))
        let views = ["start", "records", "features", "settings", "about"]
        let go = views.enumerated().map { index, name -> NSMenuItem in
            let key = name == "start" && status.classroom?.ended == false ? "menubar_show_class" : "nav_" + name
            let i = item(ui.text(key), #selector(goView(_:)), String(index + 1), target: self)
            i.representedObject = name; return i
        }
        main.addItem(submenu(ui.text("menu_go"), go))
        let windowMenu = submenu(ui.text("menu_window"), [
            item(ui.text("menu_minimize"), #selector(NSWindow.performMiniaturize(_:)), "m"),
            item(ui.text("menu_zoom"), #selector(NSWindow.performZoom(_:))),
            .separator(),
            item(ui.text("menu_close"), #selector(NSWindow.performClose(_:)), "w"),
        ])
        if let section = windowMenu.submenu {
            section.addItem(.separator())
            let overlay = submenu(ui.text("settings_overlay"), [
                item(ui.text("settings_overlay") + "…", #selector(openOverlaySettings), target: self),
                .separator(),
                item(ui.text("bilingual"), #selector(overlayCommand(_:)), target: self),
                item(ui.text("english_only"), #selector(overlayCommand(_:)), target: self),
                item(ui.text("overlay_lock"), #selector(overlayCommand(_:)), target: self),
                item(ui.text("reset_window"), #selector(overlayCommand(_:)), target: self),
            ])
            for (action, row) in zip(["bilingual", "english_only", "passthrough", "reset_window"], overlay.submenu?.items.suffix(4) ?? []) {
                row.representedObject = action
                if action == "passthrough" { lockMenuItem = row; updateLockMenu() }
            }
            section.addItem(overlay)
        }
        main.addItem(windowMenu)
        NSApp.mainMenu = main
        NSApp.windowsMenu = windowMenu.submenu
    }
    @objc func goView(_ sender: NSMenuItem) {
        guard let name = sender.representedObject as? String else { return }
        if name == "start", let live = status.classroom, !live.ended { showClass(live.url) }
        else { openView(name) }
    }
    @objc func openSettings() { openView("settings") }
    @objc func openOverlaySettings() { openView("settings-overlay") }
    @objc func overlayCommand(_ sender: NSMenuItem) {
        guard var action = sender.representedObject as? String, let active = status.classroom, active.overlay else { return }
        if action == "passthrough" { action = active.overlayLocked == true ? "unlock" : "lock" }
        menuClassAction(action, active: active)
    }
    @objc func validateMenuItem(_ item: NSMenuItem) -> Bool {
        if item.representedObject as? String == "passthrough" {
            // v0.4.4: "Lock floating captions" / "Unlock floating captions", as last reported by the overlay.
            item.title = ui.text(status.classroom?.overlayLocked == true ? "overlay_unlock" : "overlay_lock")
        }
        return item.action != #selector(overlayCommand(_:)) || status.classroom?.overlay == true
    }
    @objc func showAbout() {
        let style = NSMutableParagraphStyle(); style.alignment = .center
        let credits = NSAttributedString(string: ui.text("about_desc") + "\n\n" + ui.text("about_license"),
                                         attributes: [.font: NSFont.systemFont(ofSize: 11), .foregroundColor: NSColor.secondaryLabelColor, .paragraphStyle: style])
        NSApp.orderFrontStandardAboutPanel(options: [
            .applicationName: ui.text("app_title"), .applicationVersion: bundleVersion, .version: "",
            .credits: credits, NSApplication.AboutPanelOptionKey(rawValue: "Copyright"): bundleCopyright,
        ])
    }

    // MARK: quit and shutdown
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if preferences.keepRunning { return true }
        NSApp.terminate(nil)
        return false
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { !preferences.keepRunning }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if !quitting { showMainWindow() }
        return true
    }

    func liveSessionRunning() -> Bool {
        guard let home = hostURL, let url = URL(string: home.absoluteString + "api/session") else { return false }
        var running = false
        let done = DispatchSemaphore(value: 0)
        var request = URLRequest(url: url); request.timeoutInterval = 1.5
        URLSession.shared.dataTask(with: request) { data, _, _ in
            if let data, let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
                running = (json["running"] as? Bool ?? false) && !(json["ended"] as? Bool ?? false)
            }
            done.signal()
        }.resume()
        _ = done.wait(timeout: .now() + 2)
        return running
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if quitting { return .terminateLater }
        if !skipConfirm && liveSessionRunning() {
            let alert = NSAlert()
            alert.messageText = ui.text("quit_confirm_title")
            alert.informativeText = ui.text("quit_confirm_body")
            alert.addButton(withTitle: ui.text("quit_confirm_button")); alert.addButton(withTitle: ui.text("cancel"))
            if alert.runModal() != .alertFirstButtonReturn { return .terminateCancel }
        }
        quitting = true
        nativePoll?.invalidate()
        status.remove()
        window.orderOut(nil)
        guard let host, host.isRunning else { return .terminateNow }
        // SIGTERM: host.py asks the class process to finish saving its record, then exits.
        // The window is already hidden, so waiting here (bounded) is invisible; it also avoids
        // .terminateLater, whose nested run loop cannot service blocks queued on the main queue.
        host.terminate()
        // host.py allows the class 45 s to finish saving; 60 s here keeps that path from ever being cut short.
        let deadline = Date().addingTimeInterval(60)
        while host.isRunning && Date() < deadline { Thread.sleep(forTimeInterval: 0.05) }
        if host.isRunning { kill(host.processIdentifier, SIGKILL) }
        return .terminateNow
    }

    func installSignalHandlers() {
        for number in [SIGTERM, SIGINT, SIGHUP] {
            signal(number, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: number, queue: .main)
            source.setEventHandler { [weak self] in self?.skipConfirm = true; NSApp.terminate(nil) }
            source.resume()
            signalSources.append(source)
        }
    }
}

// MARK: privacy permissions (v0.4.1)
// macOS records microphone / speech / system-audio consent against the *responsible* process. The class runs in
// Python and helper children of this App, so TCC files every grant under this App (bundle local.livetrans.launcher,
// ad-hoc signature → identified by its cdhash). A new build has a new cdhash, so macOS asks again only after an
// install or update. These requests therefore run from the App itself: once from the installer
// (`--request-permissions`), and at launch only for a permission that was never answered. A granted or denied
// permission is never requested again.
enum PermissionCenter {
    static func name(_ status: AVAuthorizationStatus) -> String {
        switch status {
        case .authorized: return "granted"
        case .denied: return "denied"
        case .restricted: return "restricted"
        default: return "not_determined"
        }
    }
    static func name(_ status: SFSpeechRecognizerAuthorizationStatus) -> String {
        switch status {
        case .authorized: return "granted"
        case .denied: return "denied"
        case .restricted: return "restricted"
        default: return "not_determined"
        }
    }
    /// SpeechAnalyzer (macOS 26+) runs on device without the Speech Recognition permission;
    /// only the older SFSpeechRecognizer path (macOS 14–25) needs it.
    static var speechNeeded: Bool { ProcessInfo.processInfo.operatingSystemVersion.majorVersion < 26 }
    static var microphone: String { name(AVCaptureDevice.authorizationStatus(for: .audio)) }
    static var speech: String { speechNeeded ? name(SFSpeechRecognizer.authorizationStatus()) : "not_needed" }

    static func audioHelper() -> URL? {
        let helper = Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers/LiveTransAudio")
        return FileManager.default.isExecutableFile(atPath: helper.path) ? helper : nil
    }
    /// System-audio (Core Audio tap) consent, asked through our own helper so it is filed under this App.
    static func systemAudio(request: Bool, timeout: Double = 60) -> String {
        guard ProcessInfo.processInfo.isOperatingSystemAtLeast(OperatingSystemVersion(majorVersion: 14, minorVersion: 4, patchVersion: 0)),
              let helper = audioHelper() else { return "unsupported" }
        func status() -> String {
            let probe = Process(); let out = Pipe()
            probe.executableURL = helper; probe.arguments = ["--status"]; probe.standardOutput = out; probe.standardError = FileHandle.nullDevice
            guard (try? probe.run()) != nil else { return "unavailable" }
            probe.waitUntilExit()
            let json = (try? JSONSerialization.jsonObject(with: out.fileHandleForReading.readDataToEndOfFile())) as? [String: Any]
            return json?["permission"] as? String ?? "unavailable"
        }
        let now = status()
        guard request, now != "granted", now != "denied" else { return now }
        let asking = Process()
        asking.executableURL = helper
        asking.arguments = ["--request", "--seconds", String(Int(timeout))]
        asking.standardOutput = FileHandle.nullDevice; asking.standardError = FileHandle.nullDevice
        guard (try? asking.run()) != nil else { return now }
        asking.waitUntilExit()
        return status()
    }

    static func report() -> [String: String] {
        ["microphone": microphone, "speech": speech, "system_audio": systemAudio(request: false),
         "bundle": Bundle.main.bundleIdentifier ?? "", "version": bundleVersion]
    }

    /// Ask only for what has never been answered. `includeSystemAudio`: installer run (online classes need it too).
    static func requestMissing(includeSystemAudio: Bool) async -> [String: String] {
        if AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            _ = await AVCaptureDevice.requestAccess(for: .audio)
        }
        if speechNeeded && SFSpeechRecognizer.authorizationStatus() == .notDetermined {
            await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
                SFSpeechRecognizer.requestAuthorization { _ in done.resume() }
            }
        }
        guard includeSystemAudio else { return ["microphone": microphone, "speech": speech] }
        var result = report()
        result["system_audio"] = await Task.detached { systemAudio(request: true) }.value
        return result
    }

    /// `--permission-status` / `--request-permissions [--report FILE]`: no window, no backend.
    static func runCommandLine(_ arguments: [String]) -> Bool {
        let request = arguments.contains("--request-permissions")
        guard request || arguments.contains("--permission-status") else { return false }
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        var output: URL?
        if let index = arguments.firstIndex(of: "--report"), index + 1 < arguments.count {
            output = URL(fileURLWithPath: arguments[index + 1])
        }
        func finish(_ values: [String: String]) {
            let data = (try? JSONSerialization.data(withJSONObject: values, options: [.sortedKeys])) ?? Data("{}".utf8)
            if let output { try? data.write(to: output, options: .atomic) } else { FileHandle.standardOutput.write(data + Data("\n".utf8)) }
            exit(0)
        }
        if !request { finish(report()) }
        // Never wait forever on a dialog nobody answers; the installer moves on and the App asks at next launch.
        DispatchQueue.main.asyncAfter(deadline: .now() + 150) { finish(report().merging(["timeout": "true"]) { $1 }) }
        Task { @MainActor in
            NSApp.activate(ignoringOtherApps: true)
            finish(await requestMissing(includeSystemAudio: true))
        }
        app.run()
        return true
    }
}

@main
struct LiveTransApp {
    static func main() {
        if PermissionCenter.runCommandLine(CommandLine.arguments) { return }
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        app.run()
    }
}

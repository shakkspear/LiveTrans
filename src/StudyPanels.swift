import AppKit

enum StudyHTTP {
    static let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.timeoutIntervalForRequest = 18
        config.timeoutIntervalForResource = 20
        return URLSession(configuration: config)
    }()

    static func request(_ base: URL, path: String, body: [String: Any]) -> URLRequest {
        var request = URLRequest(url: base.appendingPathComponent(path))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        return request
    }

    @MainActor static func stream(_ base: URL, path: String, body: [String: Any],
                                  receive: ([String: Any]) -> Void) async throws {
        let (bytes, response) = try await session.bytes(for: request(base, path: path, body: body))
        for try await line in bytes.lines {
            try Task.checkCancellation()
            if let row = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any] {
                receive(row)
            }
        }
        if (response as? HTTPURLResponse)?.statusCode != 200 { throw URLError(.badServerResponse) }
    }

    static func send(_ base: URL, path: String, body: [String: Any]) {
        session.dataTask(with: request(base, path: path, body: body)).resume()
    }
}

final class StudyButton: InteractiveButton {
    var perform: () -> Void

    init(_ title: String, symbol: String? = nil, perform: @escaping () -> Void) {
        self.perform = perform
        super.init(frame: .zero)
        self.title = title
        if UIStrings.shared.lang == "ko" { font = UIStrings.shared.font(size: NSFont.systemFontSize) }
        if let symbol {
            image = NSImage(systemSymbolName: symbol, accessibilityDescription: title)
            imagePosition = .imageOnly
        }
        bezelStyle = .rounded
        target = self
        action = #selector(run)
    }

    required init?(coder: NSCoder) { nil }
    @objc private func run() { perform() }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

final class StudyPanel: NSPanel {
    var escape: (() -> Void)?
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
    override func cancelOperation(_ sender: Any?) { escape?() }

    init(size: NSSize) {
        super.init(contentRect: NSRect(origin: .zero, size: size), styleMask: [.borderless, .nonactivatingPanel],
                   backing: .buffered, defer: true)
        isOpaque = false
        backgroundColor = .clear
        hasShadow = true
        isReleasedWhenClosed = false
        hidesOnDeactivate = false
        level = .statusBar
        collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary, .transient]
    }
}

func studyStack(_ views: [NSView], vertical: Bool = false, spacing: CGFloat = 7) -> NSStackView {
    let stack = NSStackView(views: views)
    stack.orientation = vertical ? .vertical : .horizontal
    stack.alignment = vertical ? .leading : .centerY
    stack.spacing = spacing
    return stack
}

func studyLabel(_ text: String = "", size: CGFloat = 13, bold: Bool = false, width: CGFloat? = nil) -> NSTextField {
    let label = NSTextField(wrappingLabelWithString: text)
    label.font = UIStrings.shared.font(size: size, weight: bold ? .semibold : .regular)
    if let width { label.preferredMaxLayoutWidth = width }
    label.lineBreakMode = .byWordWrapping
    return label
}

func mountStudy(_ stack: NSView, on panel: StudyPanel, dark: Bool, frost: GlassLevel) {
    let content = NSView(frame: NSRect(origin: .zero, size: panel.frame.size))
    stack.translatesAutoresizingMaskIntoConstraints = false
    content.addSubview(stack)
    NSLayoutConstraint.activate([
        stack.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 16),
        stack.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -16),
        stack.topAnchor.constraint(equalTo: content.topAnchor, constant: 14),
        stack.bottomAnchor.constraint(lessThanOrEqualTo: content.bottomAnchor, constant: -14),
    ])
    panel.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
    panel.contentView = glassSurface(content: content, radius: 22, level: frost, dark: dark,
                                    material: dark ? .hudWindow : .popover, blending: .behindWindow)
}

final class LookupPanelController: NSObject, NSTextFieldDelegate {
    private let ui = UIStrings.shared
    private let panel = StudyPanel(size: NSSize(width: 540, height: 350))
    private let field = NSTextField()
    private let local = studyStack([], vertical: true, spacing: 4)
    private let layers = studyStack([], vertical: true, spacing: 4)
    private let term = studyLabel(size: 17, bold: true, width: 430)
    private let pronunciation = studyLabel(width: 490)
    private let example = studyLabel(width: 490)
    private let status = studyLabel(size: 11, width: 490)
    private let hint = studyLabel(size: 11, width: 490)
    private lazy var speaker = StudyButton("", symbol: "speaker.wave.2") { [weak self] in self?.speak() }
    private var work: Task<Void, Never>?
    private var base: URL?
    private var fields: [String: String] = [:]
    private var spoken = ""
    private var slow = false

    func open(base: URL, dark: Bool) {
        if panel.isVisible && self.base == base {
            panel.makeKeyAndOrderFront(nil)
            field.selectText(nil)
            return
        }
        dismiss()
        self.base = base
        field.stringValue = ""
        field.font = ui.font(size: 23)
        field.placeholderString = ui.text("lookup_placeholder")
        field.setAccessibilityLabel(ui.text("lookup"))
        field.focusRingType = .none
        field.bezelStyle = .roundedBezel
        field.delegate = self
        let dismiss = StudyButton("", symbol: "xmark") { [weak self] in self?.dismiss() }
        dismiss.toolTip = ui.text("close")
        let search = studyStack([field, dismiss])
        field.widthAnchor.constraint(greaterThanOrEqualToConstant: 453).isActive = true
        speaker.toolTip = ui.text("lookup_speak")
        speaker.setAccessibilityLabel(ui.text("lookup_speak"))
        speaker.isEnabled = false
        let answer = studyStack([term, speaker])
        answer.heightAnchor.constraint(equalToConstant: 27).isActive = true
        pronunciation.maximumNumberOfLines = 1
        example.maximumNumberOfLines = 2
        pronunciation.heightAnchor.constraint(greaterThanOrEqualToConstant: 16).isActive = true
        example.heightAnchor.constraint(greaterThanOrEqualToConstant: 33).isActive = true
        pronunciation.textColor = .secondaryLabelColor
        status.textColor = .secondaryLabelColor
        hint.textColor = .secondaryLabelColor
        let results = studyStack([answer, pronunciation, example, local, layers, status, hint], vertical: true)
        let scroll = NSScrollView()
        scroll.drawsBackground = false
        scroll.hasVerticalScroller = true
        let document = NSView()
        scroll.documentView = document
        results.translatesAutoresizingMaskIntoConstraints = false
        document.translatesAutoresizingMaskIntoConstraints = false
        document.addSubview(results)
        NSLayoutConstraint.activate([
            document.widthAnchor.constraint(equalTo: scroll.contentView.widthAnchor),
            document.heightAnchor.constraint(equalTo: results.heightAnchor, constant: 4),
            results.topAnchor.constraint(equalTo: document.topAnchor),
            results.leadingAnchor.constraint(equalTo: document.leadingAnchor),
            results.trailingAnchor.constraint(lessThanOrEqualTo: document.trailingAnchor, constant: -4),
            scroll.widthAnchor.constraint(equalToConstant: 506),
            scroll.heightAnchor.constraint(equalToConstant: 270),
        ])
        mountStudy(studyStack([search, scroll], vertical: true), on: panel, dark: dark, frost: .standard)
        panel.escape = { [weak self] in self?.dismiss() }
        if let screen = NSScreen.screens.first(where: { $0.frame.contains(NSEvent.mouseLocation) }) ?? NSScreen.main {
            let area = screen.visibleFrame
            panel.setFrameOrigin(NSPoint(x: area.midX - panel.frame.width / 2,
                                         y: area.maxY - area.height * 0.16 - panel.frame.height))
        }
        reset()
        panel.makeKeyAndOrderFront(nil)
        panel.makeFirstResponder(field)
    }

    func dismiss() {
        work?.cancel()
        panel.orderOut(nil)  // The non-activating panel releases keyboard focus to the original app.
    }

    private func reset() {
        fields.removeAll()
        term.stringValue = ""; pronunciation.stringValue = ""; example.stringValue = ""
        status.stringValue = ""; hint.stringValue = ""
        spoken = ""; slow = false
        speaker.isEnabled = false
        for view in local.arrangedSubviews { view.removeFromSuperview() }
        for view in layers.arrangedSubviews { view.removeFromSuperview() }
    }

    func controlTextDidChange(_ notification: Notification) { schedule(delay: true) }

    func control(_ control: NSControl, textView: NSTextView, doCommandBy command: Selector) -> Bool {
        if command == #selector(NSResponder.cancelOperation(_:)) { dismiss(); return true }
        if command == #selector(NSResponder.insertNewline(_:)) { schedule(delay: false); return true }
        return false
    }

    private func schedule(delay: Bool) {
        work?.cancel()
        reset()
        let text = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let base, !text.isEmpty else { return }
        work = Task { @MainActor [weak self] in
            do {
                if delay { try await Task.sleep(for: .milliseconds(300)) }
                guard let self else { return }
                self.status.stringValue = self.ui.text("lookup_searching")
                try await StudyHTTP.stream(base, path: "lookup", body: ["query": text]) { self.receive($0) }
                if self.status.stringValue == self.ui.text("lookup_searching") { self.status.stringValue = "" }
            } catch {
                if !Task.isCancelled { self?.status.stringValue = self?.ui.text("operation_failed") ?? "" }
            }
        }
    }

    private func useTerm(_ text: String) {
        if text != spoken { slow = false }
        spoken = text
        term.stringValue = text
        speaker.isEnabled = !text.isEmpty
    }

    private func receive(_ row: [String: Any]) {
        if let key = row["error_key"] as? String { status.stringValue = ui.text(key) }
        switch row["layer"] as? String {
        case "local":
            for item in row["items"] as? [[String: Any]] ?? [] {
                let word = item["term"] as? String ?? ""
                let excerpt = item["excerpt"] as? String ?? ""
                if !word.isEmpty && spoken.isEmpty { useTerm(word) }
                if let id = item["id"] as? String, let base {
                    let age = ui.text("lookup_ago", ["minutes": String(item["minutes"] as? Int ?? 0)])
                    let title = [word, age].filter { !$0.isEmpty }.joined(separator: " · ")
                    let jump = StudyButton(title) { [weak self] in
                        StudyHTTP.send(base, path: "jump", body: ["id": id])
                        self?.dismiss()
                    }
                    local.addArrangedSubview(jump)
                    local.addArrangedSubview(studyLabel(excerpt, width: 485))
                } else {
                    local.addArrangedSubview(studyLabel("\(ui.text("lookup_glossary")) · \(word)", width: 485))
                }
            }
        case "apple", "google":
            if let text = row["text"] as? String {
                if spoken.isEmpty { useTerm(text) }
                let key = row["layer"] as? String == "apple" ? "lookup_apple" : "lookup_google"
                layers.addArrangedSubview(studyLabel("\(ui.text(key)) · \(text)", size: 12, width: 490))
            }
            if let key = row["hint"] as? String { hint.stringValue = ui.text(key) }
        case "claude":
            guard let field = row["field"] as? String, let text = row["text"] as? String else { return }
            fields[field] = text
            if field == "term" { useTerm(text) }
            if let abbreviation = fields["abbreviation"], let original = fields["term"] {
                term.stringValue = "\(original) (\(abbreviation))"
            }
            pronunciation.stringValue = [fields["syllables"], fields["ipa"]].compactMap { $0 }.joined(separator: "  ·  ")
            example.stringValue = fields["example"] ?? ""
        default: break
        }
    }

    private func speak() {
        guard let base, !spoken.isEmpty else { return }
        StudyHTTP.send(base, path: "speak", body: ["text": spoken, "slow": slow])
        slow.toggle()
        speaker.toolTip = ui.text(slow ? "lookup_speak_slow" : "lookup_speak")
    }
}

final class RecapPanelController: NSObject {
    private let ui = UIStrings.shared
    private let panel = StudyPanel(size: NSSize(width: 480, height: 300))
    private let time = studyLabel(size: 12, bold: true, width: 440)
    private let status = studyLabel(size: 12, width: 440)
    private let important = studyStack([], vertical: true, spacing: 5)
    private let points = studyStack([], vertical: true, spacing: 5)
    private lazy var retry = StudyButton(ui.text("recap_retry")) { [weak self] in
        if let self, let minutes = self.minutes { self.load(minutes) }
    }
    private let segments = NSSegmentedControl()
    private var timer: Timer?
    private var lastHover = Date()
    private var work: Task<Void, Never>?
    private var base: URL?
    private var minutes: Int?
    private var motion = true
    private let choices = [1, 3, 5]

    static func placement(anchor: NSRect, screen: NSRect) -> NSRect? {
        let above = screen.maxY - anchor.maxY - 10
        let below = anchor.minY - screen.minY - 10
        let useAbove = above >= 300 || above >= below
        let height = min(300, useAbove ? above : below)
        guard height >= 135 else { return nil }
        let width = min(480, screen.width - 24)
        return NSRect(x: min(max(anchor.midX - width / 2, screen.minX + 12), screen.maxX - width - 12),
                      y: useAbove ? anchor.maxY + 10 : anchor.minY - 10 - height, width: width, height: height)
    }

    func open(base: URL, anchor: NSRect, screen: NSRect, dark: Bool, frost: GlassLevel, motion: Bool, minutes: Int? = nil) {
        guard let frame = Self.placement(anchor: anchor, screen: screen) else { return }
        dismiss()
        self.base = base; self.motion = motion; self.minutes = minutes
        panel.setFrame(frame, display: false)
        let close = StudyButton(ui.text("close"), symbol: "xmark") { [weak self] in self?.dismiss() }
        close.toolTip = ui.text("close")
        let heading = studyLabel(ui.text("recap"), size: 16, bold: true)
        let spacer = NSView()
        spacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let title = studyStack([heading, spacer, close])
        title.widthAnchor.constraint(equalToConstant: frame.width - 32).isActive = true
        segments.segmentCount = choices.count
        for (index, choice) in choices.enumerated() {
            segments.setLabel(ui.text("recap_minutes", ["minutes": String(choice)]), forSegment: index)
        }
        segments.selectedSegment = choices.firstIndex(of: minutes ?? 0) ?? -1
        segments.target = self; segments.action = #selector(choose)
        retry.title = ui.text("recap_retry")
        let results = studyStack([time, important, points, status, retry], vertical: true)
        let scroll = NSScrollView()
        scroll.drawsBackground = false; scroll.hasVerticalScroller = true
        let document = NSView()
        scroll.documentView = document
        document.translatesAutoresizingMaskIntoConstraints = false
        results.translatesAutoresizingMaskIntoConstraints = false
        document.addSubview(results)
        NSLayoutConstraint.activate([
            document.widthAnchor.constraint(equalTo: scroll.contentView.widthAnchor),
            document.heightAnchor.constraint(equalTo: results.heightAnchor, constant: 4),
            results.topAnchor.constraint(equalTo: document.topAnchor),
            results.leadingAnchor.constraint(equalTo: document.leadingAnchor),
            results.trailingAnchor.constraint(lessThanOrEqualTo: document.trailingAnchor, constant: -4),
            scroll.widthAnchor.constraint(equalToConstant: frame.width - 34),
            scroll.heightAnchor.constraint(equalToConstant: frame.height - 100),
        ])
        reset()
        mountStudy(studyStack([title, segments, scroll], vertical: true), on: panel, dark: dark, frost: frost)
        panel.escape = { [weak self] in self?.dismiss() }
        panel.orderFrontRegardless()
        lastHover = Date()
        let timer = Timer(timeInterval: 1, repeats: true) { [weak self] _ in
            guard let self else { return }
            if self.panel.frame.contains(NSEvent.mouseLocation) { self.lastHover = Date() }
            if Date().timeIntervalSince(self.lastHover) >= 60 { self.dismiss() }
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
        if let minutes { load(minutes) }
    }

    func dismiss() {
        work?.cancel(); timer?.invalidate()
        panel.orderOut(nil)
    }

    private func reset() {
        time.stringValue = ""; status.stringValue = ""; retry.isHidden = true
        for view in important.arrangedSubviews + points.arrangedSubviews { view.removeFromSuperview() }
    }

    @objc private func choose() {
        guard choices.indices.contains(segments.selectedSegment) else { return }
        load(choices[segments.selectedSegment])
    }

    private func load(_ minutes: Int) {
        guard let base else { return }
        work?.cancel(); reset()
        self.minutes = minutes
        status.stringValue = ui.text("recap_loading")
        work = Task { @MainActor [weak self] in
            guard let self else { return }
            do {
                try await StudyHTTP.stream(base, path: "recap", body: ["minutes": minutes]) { self.receive($0) }
                if self.status.stringValue == self.ui.text("recap_loading") { self.status.stringValue = "" }
            } catch {
                if !Task.isCancelled && self.status.stringValue == self.ui.text("recap_loading") {
                    self.fail("recap_failed")
                }
            }
        }
    }

    private func fail(_ key: String) {
        status.stringValue = ui.text(key)
        retry.isHidden = key == "recap_no_key"
    }

    private func receive(_ row: [String: Any]) {
        if let key = row["error_key"] as? String { fail(key); return }
        if row["layer"] as? String == "window", let start = row["start"] as? Double, let end = row["end"] as? Double {
            let formatter = DateFormatter()
            formatter.locale = Locale(identifier: ui.lang)
            formatter.timeStyle = .short
            let from = formatter.string(from: Date(timeIntervalSince1970: start))
            let to = formatter.string(from: Date(timeIntervalSince1970: end))
            let seconds = row["seconds"] as? Int ?? 0
            let requested = (row["minutes"] as? Int ?? 0) * 60
            let period = ui.text(seconds < requested ? "recap_actual" : "recap_period",
                                 ["minutes": String(seconds / 60), "seconds": String(seconds % 60)])
            time.stringValue = "\(period) · \(from)–\(to)"
        } else if row["layer"] as? String == "item", let text = row["text"] as? String,
                  let id = row["jump"] as? String, let base {
            let warning = row["kind"] as? String == "important"
            let stack = warning ? important : points
            if stack.arrangedSubviews.isEmpty {
                stack.addArrangedSubview(studyLabel(ui.text(warning ? "recap_important" : "recap_points"), bold: true))
            }
            let label = studyLabel(text, width: panel.frame.width - 62)
            let button = StudyButton("") { StudyHTTP.send(base, path: "jump", body: ["id": id]) }
            button.isBordered = false
            button.setAccessibilityLabel(text)
            label.translatesAutoresizingMaskIntoConstraints = false; button.addSubview(label)
            NSLayoutConstraint.activate([
                label.leadingAnchor.constraint(equalTo: button.leadingAnchor, constant: 5),
                label.trailingAnchor.constraint(equalTo: button.trailingAnchor, constant: -5),
                label.topAnchor.constraint(equalTo: button.topAnchor, constant: 3),
                label.bottomAnchor.constraint(equalTo: button.bottomAnchor, constant: -3),
                button.widthAnchor.constraint(equalToConstant: panel.frame.width - 50),
            ])
            stack.addArrangedSubview(button)
            if motion && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
                button.alphaValue = 0
                NSAnimationContext.runAnimationGroup { $0.duration = 0.3; button.animator().alphaValue = 1 }
            }
        }
    }
}

import AppKit
import CoreText

struct NativePreferences {
    var menuIcon = true
    var menuTimer = true
    var keepRunning = true
    var toolbarMaterial = "glass"
    var toolbarLevel = GlassLevel.standard
    var overlayStyle = "flat"
    var overlayGlass = 50

    mutating func update(_ values: [String: Any]) {
        if let value = values["menu_bar_icon"] as? Bool { menuIcon = value }
        if let value = values["menu_bar_timer"] as? Bool { menuTimer = value }
        if let value = values["menu_bar_keep_running"] as? Bool { keepRunning = value }
        if let value = values["toolbar_material"] as? String { toolbarMaterial = value }
        if let value = values["toolbar_blur"] { toolbarLevel = GlassLevel(value) }
        if let value = values["overlay_style"] as? String { overlayStyle = value }
        if let value = values["overlay_glass"] as? Int { overlayGlass = value }
    }
}

struct ClassroomControlsState: Decodable, Equatable {
    let ended: Bool
    let ending: Bool
    let paused: Bool
    let overlay: Bool
    let translationOnly: Bool
    let size: Int
    let target: String
    let lang: String
    let sharing: Bool
    let targets: [[String]]
    let summary: Bool
    let summaryCost: String
    let recapAvailable: Bool?
}

struct MenuClassroom: Decodable, Equatable {
    let url: URL
    let title: String
    let startedAt: Double
    let ended: Bool
    let ending: Bool
    let paused: Bool
    let sentences: Int
    let original: String
    let translation: String
    let sharing: Bool
    let overlay: Bool
    let translationOnly: Bool
    var overlayFont: Int? = nil  // v0.4.1: floating-caption size, stepped from the menu bar panel
    var overlayLockRevision: Int? = nil
    var overlayLocked: Bool? = nil  // v0.4.4: clicks pass through the floating captions

    var clock: String {
        let seconds = max(0, Int(Date().timeIntervalSince1970 - startedAt))
        return seconds >= 3600
            ? String(format: "%d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
            : String(format: "%d:%02d", seconds / 60, seconds % 60)
    }
}

struct ResumeClassroom: Decodable, Equatable {
    let title: String
    let startedAt: Double
}

private func translationIcon() -> NSImage {
    let icon = NSImage(size: NSSize(width: 19, height: 19), flipped: true) { _ in
        let path = NSBezierPath()
        path.lineWidth = 1.4
        path.lineCapStyle = .round
        path.lineJoinStyle = .round
        path.move(to: NSPoint(x: 6.3, y: 1.8)); path.line(to: NSPoint(x: 7.3, y: 3.4))
        path.move(to: NSPoint(x: 2, y: 4.6)); path.line(to: NSPoint(x: 11.5, y: 4.6))
        path.move(to: NSPoint(x: 4, y: 4.6))
        path.curve(to: NSPoint(x: 9.1, y: 11.9), controlPoint1: NSPoint(x: 4.8, y: 8), controlPoint2: NSPoint(x: 6.6, y: 10))
        path.move(to: NSPoint(x: 9.8, y: 4.6))
        path.curve(to: NSPoint(x: 3, y: 12.5), controlPoint1: NSPoint(x: 8.8, y: 8), controlPoint2: NSPoint(x: 6.5, y: 10.7))
        path.move(to: NSPoint(x: 10, y: 16.6)); path.line(to: NSPoint(x: 13.6, y: 8))
        path.line(to: NSPoint(x: 17.2, y: 16.6))
        path.move(to: NSPoint(x: 11.4, y: 13.6)); path.line(to: NSPoint(x: 15.8, y: 13.6))
        NSColor.black.setStroke()
        path.stroke()
        return true
    }
    icon.isTemplate = true
    return icon
}

final class ControlButton: InteractiveButton {
    var perform: (() -> Void)?

    init(_ title: String, symbol: String? = nil, tint: NSColor? = nil, fill: NSColor? = nil, perform: @escaping () -> Void) {
        super.init(frame: .zero)
        self.perform = perform
        self.title = title
        font = .systemFont(ofSize: 13, weight: .medium)
        isBordered = false
        if let symbol {
            image = symbol == "文A" ? translationIcon() :
                NSImage(systemSymbolName: symbol, accessibilityDescription: nil)?
                    .withSymbolConfiguration(.init(pointSize: 16, weight: .medium))
            imagePosition = title.isEmpty ? .imageOnly : .imageLeading
        }
        contentTintColor = tint
        wantsLayer = true
        layer?.cornerRadius = 22
        layer?.backgroundColor = fill?.cgColor
        target = self
        action = #selector(run)
        setAccessibilityLabel(title)
    }

    required init?(coder: NSCoder) { nil }
    @objc func run() { perform?() }
    override func hitTest(_ point: NSPoint) -> NSView? { super.hitTest(point).map { _ in self } }

    func centerImageAndTitle(cost: String = "") -> CGFloat {
        var views: [NSView] = []
        if let image {
            let icon = NSImageView(image: image)
            icon.contentTintColor = contentTintColor
            constrain(icon, width: 16, height: 16)
            views.append(icon)
        }
        let label = NSTextField(labelWithString: title)
        label.font = font
        label.textColor = contentTintColor
        views.append(label)
        if !cost.isEmpty {
            let price = NSTextField(labelWithString: cost)
            price.font = .systemFont(ofSize: 11)
            price.textColor = contentTintColor?.withAlphaComponent(0.79)
            views.append(price)
        }
        image = nil
        title = ""
        let group = NSStackView(views: views)
        group.alphaValue = isEnabled ? 1 : 0.48
        group.alignment = .centerY
        group.spacing = 5
        constrain(group)
        addSubview(group)
        NSLayoutConstraint.activate([
            group.centerXAnchor.constraint(equalTo: centerXAnchor),
            group.centerYAnchor.constraint(equalTo: centerYAnchor),
        ])
        return group.fittingSize.width + 22
    }
}

func constrain(_ view: NSView, width: CGFloat? = nil, height: CGFloat? = nil) {
    view.translatesAutoresizingMaskIntoConstraints = false
    if let width { view.widthAnchor.constraint(equalToConstant: width).isActive = true }
    if let height { view.heightAnchor.constraint(equalToConstant: height).isActive = true }
}

final class ClassroomToolbar: NSView {
    weak var owner: AppDelegate?
    private var state: ClassroomControlsState?
    private var surface: NSView?

    func update(_ next: ClassroomControlsState, force: Bool = false) {
        guard let owner, next != state || force else { return }
        let focused = (window?.firstResponder as? NSView)?.identifier
        state = next
        let ui = owner.ui
        let dark = owner.effectiveMode == "dark"
        let text = dark ? NSColor.white : .labelColor
        let neutral = (dark ? NSColor.white : .black).withAlphaComponent(dark ? 0.11 : 0.07)
        let red = dark ? NSColor.systemRed.blended(withFraction: 0.2, of: .white)! : .systemRed
        let stack = NSStackView()
        stack.orientation = .horizontal
        stack.alignment = .centerY
        stack.spacing = 6

        @discardableResult
        func action(_ key: String, symbol: String? = nil, _ name: String, iconOnly: Bool = false,
                    tint: NSColor? = nil, fill: NSColor? = nil, enabled: Bool = true,
                    value: Any? = nil, label: String? = nil, cost: String = "", in group: NSStackView? = nil) -> ControlButton {
            let title = label ?? ui.text(key)
            let button = ControlButton(iconOnly && symbol != nil ? "" : title, symbol: symbol, tint: tint ?? text, fill: fill) { [weak owner] in
                owner?.callClass(name, value)
            }
            button.identifier = NSUserInterfaceItemIdentifier(name == "resize" ? key : name)
            button.toolTip = name == "resize" ? ui.text(key) : [title, cost].filter { !$0.isEmpty }.joined(separator: " ")
            button.setAccessibilityLabel(button.toolTip)
            button.isEnabled = enabled
            let width = iconOnly ? 44 : button.centerImageAndTitle(cost: cost)
            constrain(button, width: width, height: 44)
            (group ?? stack).addArrangedSubview(button)
            return button
        }

        if next.ended {
            action("summarize_full", symbol: "sparkles", "requestSummary", tint: .black,
                   fill: owner.accentButton, enabled: next.summary,
                   cost: next.summaryCost)
            action("srt_export", symbol: "arrow.down.to.line", "exportSubtitle", fill: neutral)
            action("rec_reveal", symbol: "folder", "revealRecord", fill: neutral)
            action("back_home", symbol: "house", "home", fill: neutral)
        } else {
            action(next.paused ? "resume" : "pause", symbol: next.paused ? "play.fill" : "pause.fill",
                   "togglePause", fill: neutral, enabled: !next.ending)
            action("end", symbol: "stop.fill", "end", tint: red, fill: red.withAlphaComponent(0.13), enabled: !next.ending)
            action(next.overlay ? "overlay_close_btn" : "overlay_open_btn", symbol: "captions.bubble", "toggleOverlay",
                   iconOnly: true, fill: next.overlay ? neutral : nil, enabled: !next.ending)
            let recap = action("recap", symbol: "backward.fill", "openRecap", iconOnly: true,
                               enabled: next.recapAvailable == true && !next.ending)
            if next.recapAvailable != true { recap.toolTip = ui.text("recap_no_key") }
            action("lookup", symbol: "magnifyingglass", "lookup", iconOnly: true)
            let translated = action("overlay_translation_only", symbol: "文A", "toggleOnly", iconOnly: true,
                                    tint: next.translationOnly ? .black : nil, fill: next.translationOnly ? owner.accentButton : nil)
            translated.setAccessibilityValue(next.translationOnly)
            let sizes = NSStackView()
            sizes.spacing = 0
            sizes.alignment = .centerY
            sizes.wantsLayer = true
            sizes.layer?.cornerRadius = 22
            sizes.layer?.backgroundColor = neutral.cgColor
            stack.setCustomSpacing(8, after: translated)
            _ = action("font_smaller", "resize", iconOnly: true, value: -4, label: "A−", in: sizes)
            let size = NSTextField(labelWithString: String(next.size))
            size.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
            size.alignment = .center
            constrain(size, width: 22)
            sizes.addArrangedSubview(size)
            _ = action("font_larger", "resize", iconOnly: true, value: 4, label: "A+", in: sizes)
            stack.addArrangedSubview(sizes)
            stack.setCustomSpacing(8, after: sizes)
            let languages = NSPopUpButton(frame: .zero, pullsDown: false)
            languages.isBordered = false
            languages.toolTip = ui.text("target_language")
            languages.setAccessibilityLabel(ui.text("target_language"))
            for pair in next.targets where pair.count == 2 {
                languages.addItem(withTitle: pair[1])
                languages.lastItem?.representedObject = pair[0]
            }
            if let index = languages.itemArray.firstIndex(where: { $0.representedObject as? String == next.target }) {
                languages.selectItem(at: index)
            }
            languages.isEnabled = !next.ending
            languages.target = self
            languages.action = #selector(targetChanged)
            languages.controlSize = .large
            constrain(languages, height: 44)
            stack.addArrangedSubview(languages)
            let more = ControlButton("", symbol: "ellipsis", tint: text) {}
            more.toolTip = ui.text("more_actions")
            more.setAccessibilityLabel(ui.text("more_actions"))
            more.perform = { [weak self, weak more] in
                guard let self, let more else { return }
                self.showMore(at: more)
            }
            constrain(more, width: 44, height: 44)
            stack.addArrangedSubview(more)
            // v0.4.1: same house as "Back to Home" after class, at the same (trailing) end. The class keeps recording.
            action("back_home", symbol: "house", "home", iconOnly: true)
        }
        let content = NSView()
        content.addSubview(stack)
        constrain(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 8),
            stack.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -8),
            stack.centerYAnchor.constraint(equalTo: content.centerYAnchor),
        ])
        let mode = owner.preferences.toolbarMaterial
        let width = ceil(stack.fittingSize.width + 16)
        surface?.removeFromSuperview()
        let nextSurface: NSView
        if mode == "solid" {
            nextSurface = NSView()
            nextSurface.wantsLayer = true
            nextSurface.layer?.cornerRadius = 30
            nextSurface.layer?.backgroundColor = ThemePalette.shared.background(dark ? "dark" : "light").cgColor
            content.frame = nextSurface.bounds
            content.autoresizingMask = [.width, .height]
            nextSurface.addSubview(content)
        } else {
            nextSurface = glassSurface(content: content, radius: 30, level: owner.preferences.toolbarLevel, dark: dark,
                                       material: .hudWindow, blending: .withinWindow,
                                       interactive: true, useGlass: mode == "glass")
        }
        surface = nextSurface
        nextSurface.frame = bounds
        nextSurface.autoresizingMask = [.width, .height]
        addSubview(nextSurface)
        setFrameSize(NSSize(width: width, height: 60))
        owner.positionToolbar()
        if let focused, let button = stack.arrangedSubviews.flatMap({ ($0 as? NSStackView)?.arrangedSubviews ?? [$0] })
            .first(where: { $0.identifier == focused }) {
            window?.makeFirstResponder(button)
        }
    }

    func refresh() { if let state { update(state, force: true) } }
    func reset() { state = nil; isHidden = true }

    @objc private func targetChanged(_ sender: NSPopUpButton) {
        if let target = sender.selectedItem?.representedObject as? String { owner?.callClass("setTarget", target) }
    }

    private func showMore(at button: NSButton) {
        guard let owner, let state else { return }
        let menu = NSMenu()
        func item(_ text: String, action: String, value: String? = nil) -> NSMenuItem {
            let item = NSMenuItem(title: text, action: #selector(menuAction(_:)), keyEquivalent: "")
            item.representedObject = [action, value ?? ""]
            item.target = self
            return item
        }
        let language = NSMenuItem(title: owner.ui.text("ui_language"), action: nil, keyEquivalent: "")
        let choices = NSMenu()
        for (code, label) in owner.ui.languages {
            let option = item(label, action: "setUi", value: code)
            option.state = code == state.lang ? .on : .off
            choices.addItem(option)
        }
        language.submenu = choices
        menu.addItem(language)
        menu.addItem(item(owner.ui.text("latest"), action: "latest"))
        if state.sharing { menu.addItem(item(owner.ui.text("menubar_copy_link"), action: "copyShare")) }
        menu.popUp(positioning: nil, at: NSPoint(x: 0, y: button.bounds.maxY + 6), in: button)
    }

    @objc private func menuAction(_ item: NSMenuItem) {
        guard let values = item.representedObject as? [String], values.count == 2 else { return }
        owner?.callClass(values[0], values[1].isEmpty ? nil : values[1])
    }
}

final class MenuBarPanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}

final class LiveTransStatus: NSObject, NSWindowDelegate {
    weak var owner: AppDelegate?
    private var item: NSStatusItem?
    private var panel: MenuBarPanel?
    private var clockLabel: NSTextField?
    private weak var glassSlider: GlassSliderView?
    private var rebuildAfterGlassDrag = false
    private(set) var classroom: MenuClassroom?
    private(set) var previous: ResumeClassroom?
    private(set) var claude = false

    func update(classroom next: MenuClassroom?, previous: ResumeClassroom?, claude: Bool, force: Bool = false) {
        let changed = next != classroom || previous != self.previous || claude != self.claude || force
        classroom = next
        self.previous = previous
        self.claude = claude
        guard let owner, owner.preferences.menuIcon else { remove(); return }
        if item == nil {
            let new = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
            new.button?.target = self
            new.button?.action = #selector(toggle)
            new.button?.image = NSImage(systemSymbolName: "captions.bubble", accessibilityDescription: owner.ui.text("app_title"))
            new.button?.imagePosition = .imageLeading
            item = new
        }
        let clock = next.flatMap { $0.ended ? nil : $0.clock }
        let button = item?.button
        if owner.preferences.menuTimer, let clock {
            let label = NSMutableAttributedString(string: " ● ", attributes: [.foregroundColor: NSColor.systemRed, .font: NSFont.systemFont(ofSize: 9)])
            label.append(NSAttributedString(string: clock, attributes: [.font: NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium)]))
            button?.attributedTitle = label
        } else { button?.title = "" }
        button?.toolTip = owner.ui.text("app_title")
        clockLabel?.stringValue = clock ?? ""
        if glassSlider?.isTracking == true { rebuildAfterGlassDrag = rebuildAfterGlassDrag || changed }
        else if (changed || rebuildAfterGlassDrag), let panel { rebuild(panel) }
        else { glassSlider?.setValue(owner.preferences.overlayGlass) }
    }

    func remove() {
        close()
        if let item { NSStatusBar.system.removeStatusItem(item); self.item = nil }
    }

    func close() {
        panel?.orderOut(nil)
        panel = nil
        clockLabel = nil
    }

    @objc func toggle() {
        if panel != nil { close(); return }
        guard let button = item?.button, let window = button.window else { return }
        let frame = window.convertToScreen(button.convert(button.bounds, to: nil))
        show(anchor: frame)
    }

    func show(anchor: NSRect) {
        let window = MenuBarPanel(contentRect: NSRect(x: 0, y: 0, width: 322, height: 1),
                                  styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        window.delegate = self
        window.level = .popUpMenu
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = false
        window.isReleasedWhenClosed = false
        window.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary, .transient]
        window.appearance = owner?.window.appearance
        panel = window
        rebuild(window)
        let screen = NSScreen.screens.first { $0.frame.contains(NSPoint(x: anchor.midX, y: anchor.minY - 1)) } ?? NSScreen.main
        let bounds = screen?.visibleFrame ?? .zero
        let x = min(max(anchor.midX - window.frame.width / 2, bounds.minX + 8), bounds.maxX - window.frame.width - 8)
        window.setFrameTopLeftPoint(NSPoint(x: x, y: anchor.minY - 7))
        window.makeKeyAndOrderFront(nil)
    }

    func windowDidResignKey(_ notification: Notification) { close() }

    private func rebuild(_ panel: MenuBarPanel) {
        guard let owner else { return }
        let ui = owner.ui
        let dark = owner.effectiveMode == "dark"
        let accent = owner.accentButton
        let foreground = dark ? NSColor.white : .labelColor
        let neutral = (dark ? NSColor.white : .black).withAlphaComponent(0.10)
        let secondary = NSColor(calibratedWhite: dark ? 0.76 : 0.28, alpha: 1)
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 5
        clockLabel = nil
        glassSlider = nil
        rebuildAfterGlassDrag = false

        func command(_ key: String, symbol: String, shortcut: String = "", prominent: Bool = false,
                     subtitle: String? = nil, shownShortcut: String? = nil, _ operation: @escaping (AppDelegate) -> Void) {
            let title = ui.text(key, ["app": ui.text("app_title")])
            let fill = prominent ? accent : subtitle == nil ? nil : neutral.withAlphaComponent(0.06)
            let ink = prominent ? NSColor.black : foreground
            let button = ControlButton("", fill: fill) { [weak self, weak owner] in
                self?.close()
                if let owner { operation(owner) }
            }
            button.layer?.cornerRadius = 10
            button.setAccessibilityLabel([title, subtitle].compactMap { $0 }.joined(separator: " · "))
            if !shortcut.isEmpty { button.keyEquivalent = shortcut; button.keyEquivalentModifierMask = .command }
            let image = NSImageView()
            image.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)?
                .withSymbolConfiguration(.init(pointSize: 14, weight: .medium))
            image.contentTintColor = ink
            constrain(image, width: 18, height: 18)
            let label = NSTextField(labelWithString: title)
            label.font = ui.font(size: prominent ? 14 : 13, weight: prominent ? .semibold : .regular)
            label.textColor = ink
            let labels = NSStackView(views: [label])
            labels.orientation = .vertical
            labels.alignment = .leading
            labels.spacing = 1
            if let subtitle {
                let detail = NSTextField(labelWithString: subtitle)
                detail.font = .systemFont(ofSize: 11)
                detail.textColor = secondary
                detail.lineBreakMode = .byTruncatingTail
                constrain(detail, width: 240)
                labels.addArrangedSubview(detail)
            }
            let row = NSStackView(views: [image, labels])
            row.spacing = 7
            row.alignment = .centerY
            button.addSubview(row)
            constrain(row)
            constrain(button, width: 290, height: prominent ? 40 : subtitle == nil ? 28 : 40)
            NSLayoutConstraint.activate([
                row.centerYAnchor.constraint(equalTo: button.centerYAnchor),
                prominent ? row.centerXAnchor.constraint(equalTo: button.centerXAnchor)
                    : row.leadingAnchor.constraint(equalTo: button.leadingAnchor, constant: 8),
            ])
            if !shortcut.isEmpty || shownShortcut != nil {
                let hint = NSTextField(labelWithString: shownShortcut ?? "⌘ " + shortcut.uppercased())
                hint.textColor = secondary
                hint.font = .systemFont(ofSize: 12)
                constrain(hint)
                button.addSubview(hint)
                NSLayoutConstraint.activate([
                    hint.centerYAnchor.constraint(equalTo: button.centerYAnchor),
                    hint.trailingAnchor.constraint(equalTo: button.trailingAnchor, constant: -8),
                    row.trailingAnchor.constraint(lessThanOrEqualTo: hint.leadingAnchor, constant: -5),
                ])
            }
            stack.addArrangedSubview(button)
        }
        func divider() {
            let rule = NSBox()
            rule.boxType = .separator
            constrain(rule, width: 290)
            stack.addArrangedSubview(rule)
        }

        func heading(_ title: String, detail: NSView? = nil) {
            let icon = NSImageView(image: NSApp.applicationIconImage)
            icon.imageScaling = .scaleProportionallyUpOrDown
            constrain(icon, width: 30, height: 30)
            let name = NSTextField(labelWithString: title)
            name.font = .systemFont(ofSize: 14, weight: .semibold)
            name.lineBreakMode = .byTruncatingTail
            constrain(name, width: 247)
            let column = NSStackView(views: [name])
            column.orientation = .vertical
            column.alignment = .leading
            column.spacing = 2
            if let detail { column.addArrangedSubview(detail) }
            let row = NSStackView(views: [icon, column])
            row.spacing = 9
            row.alignment = .centerY
            stack.addArrangedSubview(row)
        }

        if let active = classroom, !active.ended {
            let engine = NSTextField(labelWithString: "●  " + ui.text(claude ? "menubar_engine_claude" : "menubar_engine_google"))
            engine.font = .systemFont(ofSize: 11)
            engine.textColor = claude ? (dark ? .systemGreen : NSColor(srgbRed: 0.14, green: 0.39, blue: 0.21, alpha: 1))
                : foreground.withAlphaComponent(0.77)
            heading(ui.text("app_title"), detail: engine)
            let clock = NSTextField(labelWithString: active.clock)
            clock.font = .monospacedDigitSystemFont(ofSize: 12, weight: .semibold)
            clock.textColor = active.paused ? .secondaryLabelColor : .systemRed
            clockLabel = clock
            let count = NSTextField(labelWithString: "· " + ui.text("menubar_sentences", ["count": String(active.sentences)]))
            count.font = .systemFont(ofSize: 12)
            count.textColor = secondary
            let title = NSTextField(labelWithString: active.title)
            title.font = .systemFont(ofSize: 13, weight: .semibold)
            title.lineBreakMode = .byTruncatingTail
            title.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
            let details = NSStackView(views: [title, clock, count])
            details.spacing = 6
            constrain(details, width: 290)
            stack.addArrangedSubview(details)
            let preview = NSStackView()
            preview.orientation = .vertical
            preview.alignment = .leading
            preview.spacing = 4
            for (text, translation) in [(active.original, false), (active.translation, true)] where !text.isEmpty {
                let label = NSTextField(wrappingLabelWithString: text == "[翻译失败]" ? ui.text("translation_failed") : text)
                label.font = .systemFont(ofSize: translation ? 12 : 13, weight: translation ? .regular : .medium)
                label.textColor = translation ? secondary : foreground
                label.maximumNumberOfLines = 2
                label.preferredMaxLayoutWidth = 266
                constrain(label, width: 266)
                preview.addArrangedSubview(label)
            }
            if !preview.arrangedSubviews.isEmpty {
                let card = NSView()
                card.wantsLayer = true
                card.layer?.cornerRadius = 12
                card.layer?.backgroundColor = neutral.withAlphaComponent(dark ? 0.055 : 0.045).cgColor
                card.addSubview(preview)
                constrain(preview)
                constrain(card, width: 290)
                NSLayoutConstraint.activate([
                    preview.leadingAnchor.constraint(equalTo: card.leadingAnchor, constant: 12),
                    preview.topAnchor.constraint(equalTo: card.topAnchor, constant: 9),
                    preview.bottomAnchor.constraint(equalTo: card.bottomAnchor, constant: -9),
                ])
                stack.addArrangedSubview(card)
            }
            let buttons = NSStackView()
            buttons.spacing = 0
            buttons.alignment = .top
            buttons.distribution = .fillEqually
            let actions: [(String, String, NSColor, NSColor, String)] = [
                (active.paused ? "resume" : "pause", active.paused ? "play.fill" : "pause.fill", foreground, neutral, active.paused ? "resume" : "pause"),
                ("end", "stop.fill", foreground, neutral, "end"),
                ("settings_overlay", "captions.bubble", active.overlay ? .black : foreground, active.overlay ? accent : neutral, "overlay"),
                ("overlay_translation_only", "文A", active.translationOnly ? .black : foreground, active.translationOnly ? accent : neutral, "translation"),
            ]
            for (key, icon, tint, fill, action) in actions {
                let b = ControlButton("", symbol: icon, tint: tint, fill: fill) { [weak owner] in owner?.menuClassAction(action, active: active) }
                b.toolTip = ui.text(key)
                b.setAccessibilityLabel(ui.text(key))
                b.isEnabled = !active.ending
                constrain(b, width: 44, height: 44)
                let caption = NSTextField(wrappingLabelWithString: ui.text(key))
                caption.font = ui.font(size: 12)
                caption.alignment = .center
                caption.maximumNumberOfLines = 2
                constrain(caption, width: 72)
                let cell = NSStackView(views: [b, caption])
                cell.orientation = .vertical
                cell.alignment = .centerX
                cell.spacing = 4
                buttons.addArrangedSubview(cell)
            }
            constrain(buttons, width: 290)
            stack.addArrangedSubview(buttons)
            if active.overlay {
                // v0.4.1: floating-caption size stepper (±2 pt, 16–64), same steps as the overlay's hover capsule.
                let size = active.overlayFont ?? 26
                let label = NSTextField(labelWithString: ui.text("overlay_font_size"))
                label.font = .systemFont(ofSize: 12); label.textColor = secondary
                let value = NSTextField(labelWithString: "\(size) pt")
                value.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium); value.textColor = foreground
                value.alignment = .center; constrain(value, width: 44)
                func step(_ title: String, _ delta: Int, _ key: String) -> ControlButton {
                    let b = ControlButton(title, fill: neutral) { [weak owner] in owner?.menuOverlayFont(size + delta, active: active) }
                    b.font = .systemFont(ofSize: 13, weight: .semibold); b.contentTintColor = foreground
                    b.attributedTitle = NSAttributedString(string: title, attributes: [.foregroundColor: foreground, .font: b.font!])
                    b.layer?.cornerRadius = 8; b.toolTip = ui.text(key); b.setAccessibilityLabel(ui.text(key))
                    b.isEnabled = !active.ending && (delta < 0 ? size > 16 : size < 64)
                    constrain(b, width: 36, height: 26)
                    return b
                }
                let spacer = NSView()
                spacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
                let row = NSStackView(views: [label, spacer, step("A−", -2, "font_smaller"), value, step("A+", 2, "font_larger")])
                row.spacing = 4; row.alignment = .centerY
                constrain(row, width: 290)
                stack.addArrangedSubview(row)
                if owner.preferences.overlayStyle == "glass" && !active.ending {
                    let control = GlassSliderView(width: 290, value: owner.preferences.overlayGlass) { [weak owner] value, preview in
                        owner?.updateOverlayGlass(value, preview: preview)
                    }
                    constrain(control, width: 290, height: 62)
                    stack.addArrangedSubview(control)
                    glassSlider = control
                }
                // v0.4.4: lock = clicks pass through the captions; the overlay's own ⌃⌥K does the same.
                let locked = active.overlayLocked == true
                command(locked ? "overlay_unlock" : "overlay_lock", symbol: locked ? "lock.open" : "lock",
                        shownShortcut: "⌃⌥K") { $0.menuClassAction(locked ? "unlock" : "lock", active: active) }
            }
            divider()
            command("menubar_show_class", symbol: "macwindow", shortcut: "1") { $0.showClass(active.url) }
            if active.sharing { command("menubar_copy_link", symbol: "link") { $0.menuClassAction("copy", active: active) } }
        } else {
            heading(ui.text("app_title"))
            command("nav_start", symbol: "play.fill", prominent: true) { $0.openView("start") }
            if let previous {
                let time = Date(timeIntervalSince1970: previous.startedAt).formatted(date: .omitted, time: .shortened)
                command("menubar_resume_last", symbol: "arrow.counterclockwise", subtitle: previous.title + " · " + time) { $0.resumeLastClass() }
            }
            divider()
            command("menubar_show_main", symbol: "macwindow") { $0.showMainWindow() }
            command("nav_records", symbol: "doc.text") { $0.openView("records") }
        }
        command("lookup", symbol: "magnifyingglass", shownShortcut: "⌃⌥L") { $0.showLookup() }
        command("menu_settings", symbol: "gearshape", shortcut: ",") { $0.openView("settings") }
        divider()
        command("menu_quit", symbol: "power", shortcut: "q") { _ in NSApp.terminate(nil) }

        let content = NSView()
        constrain(stack)
        content.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 16),
            stack.topAnchor.constraint(equalTo: content.topAnchor, constant: 14),
        ])
        let frame = NSRect(x: 0, y: 0, width: 322, height: ceil(stack.fittingSize.height + 28))
        let glass = glassSurface(content: content, radius: 22, level: .standard, dark: dark,
                                 material: .popover, blending: .behindWindow, useGlass: false)
        glass.frame = frame
        let top = NSPoint(x: panel.frame.minX, y: panel.frame.maxY)
        panel.contentView = glass
        panel.setContentSize(frame.size)
        panel.setFrameTopLeftPoint(top)
        panel.invalidateShadow()
    }
}

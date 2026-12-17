import AppKit
import Carbon.HIToolbox
import QuartzCore
import Darwin

// The class sends the targets allowed for its lecture language; the menu follows (v0.3.0).
var targets = UIStrings.shared.targets
let overlayVersion = (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "0.4.9"

struct Options {
    var port = 8765
    var ownerPID: pid_t?
    var hostPID: pid_t?
    var sessionID: String?
    var poll = false
    var qa: String?
    var smokeUI = false
    var probe: Double?
    var probeOpacity: Int?
    var probeResize = false
    var uiLang: String?
    init() {
        var args = Array(CommandLine.arguments.dropFirst())
        while !args.isEmpty {
            let flag = args.removeFirst()
            switch flag {
            case "--port":
                guard !args.isEmpty, let p = Int(args.removeFirst()), (1...65535).contains(p) else { Self.fail("--port requires 1...65535") }
                port = p
            case "--owner-pid", "--host-pid":
                guard !args.isEmpty, let pid = Int32(args.removeFirst()), pid > 0 else { Self.fail("Process ID must be positive") }
                if flag == "--owner-pid" { ownerPID = pid } else { hostPID = pid }
            case "--session-id":
                guard !args.isEmpty else { Self.fail("--session-id requires a value") }
                sessionID = args.removeFirst()
            case "--transport":
                guard !args.isEmpty else { Self.fail("--transport requires sse or poll") }
                let value = args.removeFirst(); guard ["sse", "poll"].contains(value) else { Self.fail("Unknown transport") }; poll = value == "poll"
            case "--qa": guard !args.isEmpty else { Self.fail("--qa requires an output directory") }; qa = args.removeFirst()
            case "--ui-lang":
                guard !args.isEmpty else { Self.fail("--ui-lang requires a code") }
                let code = args.removeFirst(); guard UIStrings.shared.languageCodes.contains(code) else { Self.fail("Invalid --ui-lang") }; uiLang = code
            case "--smoke-ui": smokeUI = true
            // Headless integration probe: invisible panel, isolated defaults, real transport.
            case "--probe": guard !args.isEmpty, let v = Double(args.removeFirst()), v > 0 else { Self.fail("--probe requires seconds") }; probe = v
            case "--probe-opacity": guard !args.isEmpty, let v = Int(args.removeFirst()) else { Self.fail("--probe-opacity requires a percent") }; probeOpacity = v
            case "--probe-resize": probeResize = true
            case "--version": print("livetrans overlay " + overlayVersion); exit(0)
            case "--help", "-h": print("LiveTransOverlay [--port 8765] [--transport sse|poll] [--owner-pid PID]\nVerification only: --qa <output-directory>"); exit(0)
            default: Self.fail("Unknown argument; use --help")
            }
        }
        if ProcessInfo.processInfo.environment["LIVETRANS_APP_SELFTEST"] != nil, qa == nil, probe == nil {
            probe = 120
        }
    }
    static func fail(_ text: String) -> Never { fputs(text + "\n", stderr); exit(2) }
}

final class SubtitlePanel: NSPanel {
    /// v0.4.1: key only while the pointer is over the captions, so ⌘= ⌘− ⌘0 reach it after a click there.
    var allowsKey = false
    var onFontKey: ((Int) -> Void)?
    /// v0.4.4: the real pointer and left button, injectable so tests can replay a drag without the mouse.
    var pointerLocation: () -> NSPoint = { NSEvent.mouseLocation }
    var mouseButtonDown: () -> Bool = { NSEvent.pressedMouseButtons & 1 != 0 }
    override init(contentRect: NSRect, styleMask: NSWindow.StyleMask, backing: NSWindow.BackingStoreType, defer flag: Bool) {
        super.init(contentRect: contentRect, styleMask: styleMask, backing: backing, defer: flag)
        // v0.4.4: only views that need the keyboard make the panel key (the captions do; capsule buttons don't).
        becomesKeyOnlyIfNeeded = true
    }
    override var canBecomeKey: Bool { allowsKey }
    override var canBecomeMain: Bool { false }
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        guard allowsKey, !ignoresMouseEvents else { return false }
        let flags = event.modifierFlags.intersection(.deviceIndependentFlagsMask)
        if flags.contains(.command), flags.isDisjoint(with: [.control, .option]), let key = event.charactersIgnoringModifiers {
            switch key {
            case "=", "+": onFontKey?(1); return true
            case "-", "−", "_": onFontKey?(-1); return true
            case "0": onFontKey?(0); return true
            default: break
            }
        }
        return super.performKeyEquivalent(with: event)
    }
    func releaseKeyboard() {
        allowsKey = false
        // Ordering out hands the keyboard back to the app underneath. While the window server is dragging
        // this panel it would cancel the drag and flash the window (v0.4.4), so never during a press.
        if isKeyWindow && !mouseButtonDown() { orderOut(nil); orderFrontRegardless() }
    }
    override func keyDown(with event: NSEvent) {}  // never beep at keys meant for the app underneath
}

/// A capsule button that works on the first click and never takes the keyboard from the app underneath.
final class CapsuleButton: InteractiveButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override var needsPanelToBecomeKey: Bool { false }
}

/// v0.4.4: the hover-only capsule, a row of one to three icon buttons (v0.4.1 held "A−  26  A+"; text size
/// now lives in the menus, ⌘= ⌘− ⌘0 and Settings). Hidden (not merely transparent) when the pointer is away,
/// so the captions draw exactly as before. The lock stays the rightmost button: the unlock badge appears there.
final class HoverCapsule: NSView {
    struct Item: Equatable {
        let id: String
        let symbol: String
        let label: String
        var enabled = true
        var tooltip: String? = nil
    }
    static let buttonWidth: CGFloat = 30, height: CGFloat = 30, inset: CGFloat = 4
    /// Room kept for three buttons, so "Back to latest" sits where it always did.
    static let reservedWidth = inset * 2 + buttonWidth * 3
    weak var owner: OverlayController?
    private(set) var buttons: [CapsuleButton] = []
    private(set) var items: [Item] = []
    private var dark = true
    private var surface: NSView?
    private var hideWork: DispatchWorkItem?
    override var isFlipped: Bool { true }

    static func width(for count: Int) -> CGFloat { inset * 2 + buttonWidth * CGFloat(max(1, min(3, count))) }

    func build(dark: Bool, items: [Item]? = nil) {
        self.dark = dark
        if let items { self.items = Array(items.prefix(3)) }
        surface?.removeFromSuperview()
        let ink = dark ? NSColor.white : NSColor.labelColor
        buttons = self.items.map { item in
            let image = NSImage(systemSymbolName: item.symbol, accessibilityDescription: item.label)?
                .withSymbolConfiguration(.init(pointSize: 14, weight: .semibold))
            let b = CapsuleButton(image: image ?? NSImage(), target: self, action: #selector(press(_:)))
            b.title = ""; b.isBordered = false; b.imagePosition = .imageOnly; b.contentTintColor = ink
            b.identifier = NSUserInterfaceItemIdentifier(item.id)
            b.toolTip = item.tooltip ?? item.label; b.setAccessibilityLabel(item.label)
            b.isEnabled = item.enabled
            return b
        }
        let width = Self.width(for: buttons.count)
        let row = NSView(frame: NSRect(x: 0, y: 0, width: width, height: Self.height))
        for (i, b) in buttons.enumerated() {
            b.frame = NSRect(x: Self.inset + CGFloat(i) * Self.buttonWidth, y: 1, width: Self.buttonWidth, height: 28)
            row.addSubview(b)
        }
        setFrameSize(NSSize(width: width, height: Self.height))
        let glass = glassSurface(content: row, radius: 15, level: .standard, dark: dark,
                                 material: dark ? .hudWindow : .popover, blending: .behindWindow)
        glass.frame = bounds; glass.autoresizingMask = [.width, .height]
        addSubview(glass); surface = glass
    }
    func setItems(_ next: [Item]) {
        guard next != items else { return }
        build(dark: dark, items: next)
    }
    func button(_ id: String) -> CapsuleButton? { buttons.first { $0.identifier?.rawValue == id } }
    @objc private func press(_ sender: NSButton) {
        guard let id = sender.identifier?.rawValue else { return }
        owner?.capsulePressed(id)
    }
    func show() {
        hideWork?.cancel(); hideWork = nil
        guard isHidden || alphaValue < 1 else { return }
        if isHidden { alphaValue = 0; isHidden = false }
        NSAnimationContext.runAnimationGroup { $0.duration = 0.18; animator().alphaValue = 1 }
    }
    func hide(after delay: Double) {
        hideWork?.cancel()
        let work = DispatchWorkItem { [weak self] in
            guard let self else { return }
            NSAnimationContext.runAnimationGroup({ $0.duration = 0.25; self.animator().alphaValue = 0 },
                                                 completionHandler: { [weak self] in
                if let self, self.alphaValue == 0 { self.isHidden = true }  // a show() during the fade wins
            })
        }
        hideWork = work
        if delay <= 0 { work.perform() } else { DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work) }
    }
}

/// v0.4.4: the tiny badge that unlocks locked captions. A separate panel, so it alone takes clicks while
/// the captions keep passing every click, scroll and drag to the app underneath.
final class UnlockPanel: NSPanel {
    static let side: CGFloat = 28
    let button: CapsuleButton
    init(dark: Bool, label: String, target: AnyObject, action: Selector) {
        let image = NSImage(systemSymbolName: "lock.fill", accessibilityDescription: label)?
            .withSymbolConfiguration(.init(pointSize: 12, weight: .semibold))
        button = CapsuleButton(image: image ?? NSImage(), target: target, action: action)
        super.init(contentRect: NSRect(x: 0, y: 0, width: Self.side, height: Self.side),
                   styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: true)
        isOpaque = false; backgroundColor = .clear; hasShadow = false
        becomesKeyOnlyIfNeeded = true; hidesOnDeactivate = false; isReleasedWhenClosed = false
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        isFloatingPanel = true
        level = .statusBar
        alphaValue = 0
        button.title = ""; button.isBordered = false; button.imagePosition = .imageOnly
        button.contentTintColor = dark ? .white : .labelColor
        button.toolTip = label; button.setAccessibilityLabel(label)
        button.frame = NSRect(x: 0, y: 0, width: Self.side, height: Self.side)
        button.autoresizingMask = [.width, .height]
        let surface = glassSurface(content: button, radius: Self.side / 2, level: .standard, dark: dark,
                                   material: dark ? .hudWindow : .popover, blending: .behindWindow)
        surface.frame = NSRect(x: 0, y: 0, width: Self.side, height: Self.side)
        contentView = surface
    }
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

/// v0.4.4: ⌃⌥K toggles the lock from any app. Carbon hot keys need no Accessibility permission.
final class LockHotKey {
    private static var action: (() -> Void)?
    private static var handler: EventHandlerRef?
    private var reference: EventHotKeyRef?
    static let signature: OSType = 0x4C544C4B  // 'LTLK'

    init?(_ action: @escaping () -> Void) {
        Self.action = action
        if Self.handler == nil {
            var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
            let status = InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
                var id = EventHotKeyID()
                GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID),
                                  nil, MemoryLayout<EventHotKeyID>.size, nil, &id)
                guard id.signature == LockHotKey.signature else { return OSStatus(eventNotHandledErr) }
                DispatchQueue.main.async { LockHotKey.action?() }
                return noErr
            }, 1, &spec, nil, &Self.handler)
            guard status == noErr else { return nil }
        }
        let status = RegisterEventHotKey(UInt32(kVK_ANSI_K), UInt32(controlKey | optionKey),
                                         EventHotKeyID(signature: Self.signature, id: 1),
                                         GetApplicationEventTarget(), 0, &reference)
        guard status == noErr, reference != nil else { return nil }
    }
    deinit {
        if let reference { UnregisterEventHotKey(reference) }
    }
}

struct CaptionTypography: Equatable {
    let original: String
    let translation: String
    let korean: String
    let weight: Int
    let originalHeight: CGFloat
    let translationHeight: CGFloat
    let translationGap: CGFloat
    let sentenceGap: CGFloat

    init(_ values: [String: Any] = [:]) {
        original = values["original_font"] as? String ?? "sf_pro"
        translation = values["translation_font"] as? String ?? "pingfang_sc"
        korean = values["translation_font_ko"] as? String ?? "apple_sd_gothic_neo"
        weight = values["original_weight"] as? Int ?? 600
        func number(_ key: String, fallback: Double) -> CGFloat {
            CGFloat((values[key] as? NSNumber)?.doubleValue ?? fallback)
        }
        originalHeight = number("original_line_height", fallback: 1.35)
        translationHeight = number("translation_line_height", fallback: 1.5)
        translationGap = number("translation_gap", fallback: 6)
        sentenceGap = number("sentence_gap", fallback: 24)
    }

    var keepsLegacySpacing: Bool {
        originalHeight == 1.35 && translationHeight == 1.5 && translationGap == 6 && sentenceGap == 24
    }

    func originalFont(size: CGFloat, fallback: NSFont) -> NSFont {
        guard original != "sf_pro" || weight != 600 else { return fallback }
        return LiveTransFonts.shared.original.first { $0.id == original }?.makeFont(size: size, weight: weight) ?? fallback
    }

    func translationFont(size: CGFloat, target: String = "", fallback: NSFont) -> NSFont {
        if target == "ko-KR" {
            guard let font = LiveTransFonts.shared.translation_ko?.first(where: { $0.id == korean && $0.available })
            else { return fallback }
            return font.makeFont(size: size, weight: 400)
        }
        guard translation != "pingfang_sc" else { return fallback }
        return LiveTransFonts.shared.translation.first { $0.id == translation }?.makeFont(size: size, weight: 400) ?? fallback
    }
}

func styledCaption(_ label: NSTextField, text: String, height: CGFloat?, shadow: NSShadow?) {
    if height == nil && shadow == nil {
        if label.stringValue != text || (label.attributedStringValue.length > 0 && [NSAttributedString.Key.paragraphStyle, .shadow].contains { label.attributedStringValue.attribute($0, at: 0, effectiveRange: nil) != nil }) {
            label.stringValue = text
        }
        return
    }
    let attributes: [NSAttributedString.Key: Any] = [
        .font: label.font ?? NSFont.systemFont(ofSize: 12), .foregroundColor: label.textColor ?? NSColor.labelColor,
    ]
    let styled = NSMutableAttributedString(string: text, attributes: attributes)
    if let height {
        let paragraph = NSMutableParagraphStyle()
        paragraph.lineHeightMultiple = height
        paragraph.lineBreakMode = .byWordWrapping
        styled.addAttribute(.paragraphStyle, value: paragraph, range: NSRange(location: 0, length: styled.length))
    }
    if let shadow { styled.addAttribute(.shadow, value: shadow, range: NSRange(location: 0, length: styled.length)) }
    label.attributedStringValue = styled
}

final class CaptionRow: NSView {
    let en = CaptionTextField(wrappingLabelWithString: "")
    let zh = CaptionTextField(wrappingLabelWithString: "")
    override var isFlipped: Bool { true }
    override init(frame: NSRect) {
        super.init(frame: frame)
        for label in [en, zh] {
            label.isSelectable = false; label.maximumNumberOfLines = 0
            label.lineBreakMode = .byWordWrapping; label.cell?.usesSingleLineMode = false
            addSubview(label)
        }
    }
    required init?(coder: NSCoder) { fatalError() }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
    func configure(_ caption: Caption, size: CGFloat, mode: Int, width: CGFloat, source: String = "en",
                   typography: CaptionTypography = .init(), glass: Bool = false, shadow: NSShadow? = nil,
                   originalColor: NSColor, translationColor: NSColor) -> CGFloat {
        // A Japanese lecture line needs a Japanese font, or kanji take Chinese glyph shapes on a Chinese-language Mac.
        let originalFont: NSFont = source == "ja"
            ? (NSFont(name: "HiraginoSans-W6", size: size) ?? .systemFont(ofSize: size, weight: .semibold))
            : .systemFont(ofSize: size, weight: .semibold)
        let small = size * 0.86
        let translatedFont: NSFont
        if caption.target.hasPrefix("fr") || caption.target.hasPrefix("es") {
            translatedFont = NSFont(name: "Helvetica Neue", size: small) ?? .systemFont(ofSize: small, weight: .regular)
        } else if caption.target == "ja-JP" {
            // Japanese glyph shapes: without an explicit Japanese font, kanji fall back to Chinese forms on a Chinese Mac.
            translatedFont = NSFont(name: "HiraginoSans-W3", size: small) ?? .systemFont(ofSize: small, weight: .regular)
        } else if caption.target == "ko-KR" {
            translatedFont = NSFont(name: "AppleSDGothicNeo-Regular", size: small) ?? .systemFont(ofSize: small, weight: .regular)
        } else {
            translatedFont = .systemFont(ofSize: small, weight: .regular)
        }
        let original = mode == 1 ? "" : caption.en
        let legacy = !glass && typography.keepsLegacySpacing
        en.setCaption(original, font: typography.originalFont(size: size, fallback: originalFont), color: originalColor,
                      height: legacy ? nil : typography.originalHeight, shadow: shadow)
        let text = caption.translation.isEmpty ? "…" : caption.translation == "[翻译失败]" ? "[" + UIStrings.shared.text("translation_failed") + "]" : caption.translation
        zh.setCaption(text, font: typography.translationFont(size: small, target: caption.target, fallback: translatedFont), color: translationColor,
                      height: legacy ? nil : typography.translationHeight, shadow: shadow)
        en.isHidden = mode == 1; zh.isHidden = mode == 2
        var y: CGFloat = 0
        for label in [en, zh] where !label.isHidden {
            let h = ceil(label.cell!.cellSize(forBounds: NSRect(x: 0, y: 0, width: width, height: 10000)).height)
            label.frame = NSRect(x: 0, y: y, width: width, height: h)
            y += h + (legacy ? 5 : label === en && !zh.isHidden ? typography.translationGap : 0)
        }
        return y + (legacy ? 10 : typography.sentenceGap)
    }
}

/// Which window edges a resize drag moves. The panel is borderless, so it implements the standard
/// macOS behaviour itself: every edge and corner resizes, the inside moves the window.
struct ResizeEdges: OptionSet {
    let rawValue: Int
    static let left = ResizeEdges(rawValue: 1), right = ResizeEdges(rawValue: 2)
    static let top = ResizeEdges(rawValue: 4), bottom = ResizeEdges(rawValue: 8)
}

final class SubtitleView: NSView {
    weak var owner: OverlayController?
    let viewport = NSView()
    let live = CaptionTextField(wrappingLabelWithString: "")
    var reduceMotion = { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }
    private var lastFollowingMode: Int?
    private var lastFollowingSize: NSSize?
    let stateLabel = NSTextField(labelWithString: "")
    let hoverCapsule = HoverCapsule(frame: NSRect(x: 0, y: 0, width: HoverCapsule.width(for: 1), height: HoverCapsule.height))
    private var hint: NSView?
    var rows: [String: CaptionRow] = [:]
    private let latestButton = CapsuleButton(title: "", target: nil, action: nil)
    private var latestCapsule: NSView?
    private(set) var historyID: String?
    private var historyIndex = 0
    private var historyOffset: CGFloat = 0
    private var heightLayout: HistoryLayout?
    private var heights: [String: (Caption, CGFloat)] = [:]
    private struct HistoryLayout: Equatable {
        let width: CGFloat
        let size: CGFloat
        let mode: Int
        let typography: CaptionTypography
        let source: String
        let glass: Bool
        let translationOnly: Bool
        let language: String
    }
    var opacity: CGFloat = 0.78 { didSet { needsDisplay = true } }
    private(set) var appearanceMode = "dark"
    private(set) var textChoice = "snow"
    private var glassPlate: NSView?
    fileprivate(set) var glassValue: Int?
    var glassLevel: GlassLevel? { glassValue.map { CaptionGlassMix($0).legacyLevel } }
    private var clearLayer: NSView?
    private var materialLayer: NSView?
    private var tintLayer: NSView?
    private let textBacking = CAGradientLayer()
    private let textBackingFeather = CAGradientLayer()
    private let backingView = NSView()

    var glassLayers: [NSView] { [clearLayer, materialLayer, tintLayer].compactMap { $0 } }
    /// v0.4.4: appearance keys of the class page (text_color, accent, translation_color, *_custom).
    private(set) var inkValues: [String: String] = [:]
    private var textShadow: NSShadow? {
        guard let glassValue else { return nil }
        let clear = 1 - CaptionGlassMix(glassValue).material
        let dark = appearanceMode == "dark"
        if clear == 0 && !dark { return nil }
        let shadow = NSShadow()
        shadow.shadowColor = dark ? NSColor.black.withAlphaComponent(0.45 + 0.25 * clear)
            : NSColor.white.withAlphaComponent(0.9 * clear)
        shadow.shadowOffset = NSSize(width: 0, height: dark ? clear - 1 : 0)
        shadow.shadowBlurRadius = dark ? 2 - 0.5 * clear : 1.5
        return shadow
    }

    /// Glass captions follow the class page: original in the user's text colour, translation in the
    /// theme's translation colour (or the text colour / a custom colour, per Settings).
    func setInk(_ values: [String: Any]) {
        let keys = ["text_color", "text_color_custom", "accent", "accent_custom", "translation_color", "translation_color_custom"]
        var next: [String: String] = [:]
        for key in keys { if let value = values[key] as? String { next[key] = value } }
        guard next != inkValues else { return }
        inkValues = next
        if glassValue != nil { render(animated: false) }
    }

    func applyStyle(glass: Bool, value: Int, rebuild: Bool = false) {
        let next = glass ? value : nil
        guard next != glassValue || rebuild else { return }
        let previous = glassValue
        glassValue = next
        if (previous == nil) != (next == nil) || rebuild {
            glassPlate?.removeFromSuperview()
            glassPlate = nil
            clearLayer = nil; materialLayer = nil; tintLayer = nil
            layer?.cornerRadius = glass ? 26 : 18
            layer?.masksToBounds = !glass
            if glass { buildGlassPlate() }
        }
        let mix = CaptionGlassMix(value)
        if !glass { textBacking.isHidden = true }
        if glass {
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            for (view, alpha) in zip(glassLayers, [1 - mix.material, mix.material, mix.tint]) {
                view.alphaValue = alpha
                view.isHidden = alpha == 0
            }
            CATransaction.commit()
        }
        if rebuild || previous == nil || next == nil || min(previous ?? 50, value) < 50 {
            needsDisplay = true
            render(animated: false)
        }
    }

    private func buildGlassPlate() {
        let dark = appearanceMode == "dark"
        func plateLayer(_ background: NSColor?) -> NSView {
            let view = NSView(frame: bounds)
            view.autoresizingMask = [.width, .height]
            view.wantsLayer = true
            view.layer?.cornerRadius = 26
            view.layer?.backgroundColor = background?.cgColor
            return view
        }
        let plate = NSView(frame: bounds)
        plate.autoresizingMask = [.width, .height]
        let clear = plateLayer((dark ? NSColor.black : .white).withAlphaComponent(0.23))
        clear.layer?.borderColor = (dark ? NSColor.white : .black).withAlphaComponent(0.15).cgColor
        clear.layer?.borderWidth = 1
        let material = glassSurface(content: NSView(frame: bounds), radius: 26, level: .standard, dark: dark,
                                    material: dark ? .hudWindow : .popover, blending: .behindWindow)
        material.frame = bounds
        material.autoresizingMask = [.width, .height]
        let tint = plateLayer(GlassLevel.frosted.overlayTint(dark: dark))
        for child in [clear, material, tint] { plate.addSubview(child) }
        addSubview(plate, positioned: .below, relativeTo: backingView)
        glassPlate = plate
        clearLayer = clear; materialLayer = material; tintLayer = tint
        let inkBackdrop = dark ? NSColor.black : .white
        textBacking.colors = [inkBackdrop.withAlphaComponent(0), inkBackdrop, inkBackdrop,
                              inkBackdrop.withAlphaComponent(0)].map(\.cgColor)
    }

    /// Captions leaving the top edge fade out gradually instead of being clipped.
    private let topFade = CAGradientLayer()
    private func updateTopFade() {
        guard let layer = viewport.layer else { return }
        let h = viewport.bounds.height
        guard h > 0 else { return }
        let band = min(h * 0.35, max(36, (owner?.fontSize ?? 26) * 2.6))
        CATransaction.begin(); CATransaction.setDisableActions(true)
        topFade.frame = viewport.bounds
        // The viewport is unflipped: y = 1 is the top edge.
        topFade.startPoint = CGPoint(x: 0.5, y: 1); topFade.endPoint = CGPoint(x: 0.5, y: 0)
        topFade.colors = [NSColor.clear, NSColor.black.withAlphaComponent(0.35), NSColor.black, NSColor.black].map(\.cgColor)
        let f = Double(band / h)
        topFade.locations = [0, NSNumber(value: f * 0.45), NSNumber(value: f), 1]
        if layer.mask !== topFade { layer.mask = topFade }
        CATransaction.commit()
    }
    private func placeTextBacking(y: CGFloat, height: CGFloat) {
        let strength = glassValue.map { CaptionGlassMix($0).textBacking } ?? 0
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        textBacking.isHidden = strength == 0 || height <= 0
        textBacking.opacity = Float(strength)
        if !textBacking.isHidden {
            let fade = min(23, height / 3)
            let fraction = fade / (height + 2 * fade)
            textBacking.frame = NSRect(x: 6, y: viewport.frame.minY + y - fade,
                                       width: max(0, bounds.width - 12), height: height + 2 * fade)
            textBacking.locations = [0, NSNumber(value: fraction), NSNumber(value: 1 - fraction), 1]
            let edge = min(0.13, 22 / max(1, textBacking.bounds.width))
            textBackingFeather.frame = textBacking.bounds
            textBackingFeather.locations = [0, NSNumber(value: edge), NSNumber(value: 1 - edge), 1]
        }
        CATransaction.commit()
    }

    func setAppearance(_ mode: String, text: String) {
        guard mode != appearanceMode || text != textChoice else { return }
        let changedMode = mode != appearanceMode
        appearanceMode = mode; textChoice = text
        appearance = NSAppearance(named: mode == "dark" ? .darkAqua : .aqua)
        if let value = glassValue, changedMode { applyStyle(glass: true, value: value, rebuild: true) }
        if changedMode {
            hoverCapsule.build(dark: mode == "dark")
            latestCapsule?.removeFromSuperview()
            latestCapsule = nil
        }
        needsDisplay = true
        render(animated: false)
    }

    private var legacyColors: Bool { appearanceMode == "dark" && textChoice == "snow" }
    private var captionColor: NSColor {
        if glassValue != nil { return ThemePalette.shared.originalInk(appearanceMode, inkValues) }
        return legacyColors ? .white : ThemePalette.shared.foreground(appearanceMode, textChoice)
    }
    private var translationColor: NSColor {
        glassValue != nil ? ThemePalette.shared.translationInk(appearanceMode, inkValues) : secondaryColor(0.84)
    }
    private func secondaryColor(_ strength: CGFloat) -> NSColor {
        if glassValue != nil { return captionColor.withAlphaComponent(max(strength, 0.75)) }
        if legacyColors { return NSColor(calibratedWhite: strength, alpha: 1) }
        let tint = ThemePalette.shared.background(appearanceMode)
        return captionColor.blended(withFraction: 1 - strength, of: tint) ?? captionColor
    }
    static let edgeBand: CGFloat = 7, cornerBand: CGFloat = 18
    static let minSize = NSSize(width: 360, height: 180), maxSize = NSSize(width: 2200, height: 1400)
    private(set) var resizing: ResizeEdges = []
    private var dragStart = NSPoint.zero
    private var originalFrame = NSRect.zero
    private var cursorShown = false
    /// v0.4.4: the window server moves the panel (`performDrag`); tests replace this to observe the call.
    var beginWindowDrag: (NSWindow, NSEvent) -> Void = { window, event in window.performDrag(with: event) }
    private var draggingWindow = false
    private var exitCheckPending = false
    override var isFlipped: Bool { true }
    // v0.4.4: the panel is key-capable while hovered, so without these the first press on a non-key panel
    // was spent making it key and the drag never started. Clicking the captions still takes the keyboard
    // (for ⌘= ⌘− ⌘0); capsule buttons do not.
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override var needsPanelToBecomeKey: Bool { true }
    /// True while a window drag started here and the button is still held (AppKit may not send its mouseUp).
    var isDraggingWindow: Bool {
        if draggingWindow, (window as? SubtitlePanel)?.mouseButtonDown() != true { draggingWindow = false }
        return draggingWindow
    }
    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true; layer?.cornerRadius = 18; layer?.masksToBounds = true
        viewport.wantsLayer = true; viewport.layer?.masksToBounds = true
        backingView.frame = bounds
        backingView.autoresizingMask = [.width, .height]
        backingView.wantsLayer = true
        backingView.layer?.addSublayer(textBacking)
        textBackingFeather.startPoint = CGPoint(x: 0, y: 0.5)
        textBackingFeather.endPoint = CGPoint(x: 1, y: 0.5)
        textBackingFeather.colors = [NSColor.clear, NSColor.black, NSColor.black, NSColor.clear].map(\.cgColor)
        textBacking.mask = textBackingFeather
        textBacking.isHidden = true
        addSubview(backingView)
        addSubview(viewport); addSubview(stateLabel); viewport.addSubview(live)
        hoverCapsule.isHidden = true; hoverCapsule.alphaValue = 0
        addSubview(hoverCapsule)
        // Edge/corner cursors work while another app is frontmost (the panel never becomes key).
        addTrackingArea(NSTrackingArea(rect: .zero, options: [.mouseMoved, .mouseEnteredAndExited, .activeAlways, .inVisibleRect], owner: self, userInfo: nil))
        live.maximumNumberOfLines = 0; live.isSelectable = false
        stateLabel.font = .systemFont(ofSize: 12, weight: .medium)
        setAccessibilityElement(true); setAccessibilityLabel(UIStrings.shared.text("overlay_title"))
    }
    required init?(coder: NSCoder) { fatalError() }
    override func hitTest(_ point: NSPoint) -> NSView? {
        // hitTest receives the point in the superview's coordinates; this view is flipped, the frame view is not.
        // (v0.2.2's × button compared that point with its own flipped frame, so clicks on the × never reached it.)
        let local = convert(point, from: superview)
        // Only the capsule's buttons take clicks; its glass background drags the window like the captions.
        if !hoverCapsule.isHidden, hoverCapsule.frame.contains(local), let hit = hoverCapsule.hitTest(local) as? NSButton { return hit }
        if let latestCapsule, !latestCapsule.isHidden, latestCapsule.frame.contains(local) { return latestButton }
        return bounds.contains(local) ? self : nil
    }
    func edges(at p: NSPoint) -> ResizeEdges {
        let w = bounds.width, h = bounds.height, band = Self.edgeBand, corner = Self.cornerBand
        let inLeft = p.x < band, inRight = p.x > w - band, inTop = p.y < band, inBottom = p.y > h - band
        let nearLeft = p.x < corner, nearRight = p.x > w - corner, nearTop = p.y < corner, nearBottom = p.y > h - corner
        var e: ResizeEdges = []
        if inLeft || (nearLeft && (inTop || inBottom)) { e.insert(.left) }
        if inRight || (nearRight && (inTop || inBottom)) { e.insert(.right) }
        if inTop || (nearTop && (inLeft || inRight)) { e.insert(.top) }
        if inBottom || (nearBottom && (inLeft || inRight)) { e.insert(.bottom) }
        return e
    }
    static func cursor(for e: ResizeEdges) -> NSCursor {
        if #available(macOS 15.0, *) {
            let position: NSCursor.FrameResizePosition
            switch (e.contains(.top), e.contains(.bottom), e.contains(.left), e.contains(.right)) {
            case (true, _, true, _): position = .topLeft
            case (true, _, _, true): position = .topRight
            case (_, true, true, _): position = .bottomLeft
            case (_, true, _, true): position = .bottomRight
            case (true, _, _, _): position = .top
            case (_, true, _, _): position = .bottom
            case (_, _, true, _): position = .left
            default: position = .right
            }
            return NSCursor.frameResize(position: position, directions: .all)
        }
        return e.contains(.left) || e.contains(.right) ? (e.contains(.top) || e.contains(.bottom) ? .crosshair : .resizeLeftRight) : .resizeUpDown
    }
    /// The new window frame (screen coordinates, origin bottom-left) for a resize drag of `delta` points.
    static func resized(_ original: NSRect, edges e: ResizeEdges, delta: NSPoint) -> NSRect {
        func clampW(_ v: CGFloat) -> CGFloat { min(maxSize.width, max(minSize.width, v)) }
        func clampH(_ v: CGFloat) -> CGFloat { min(maxSize.height, max(minSize.height, v)) }
        var f = original
        if e.contains(.right) { f.size.width = clampW(original.width + delta.x) }
        if e.contains(.left) { f.size.width = clampW(original.width - delta.x); f.origin.x = original.maxX - f.width }
        if e.contains(.top) { f.size.height = clampH(original.height + delta.y); f.origin.y = original.minY }
        if e.contains(.bottom) { f.size.height = clampH(original.height - delta.y); f.origin.y = original.maxY - f.height }
        return f
    }
    private func updateCursor(_ event: NSEvent) {
        guard resizing.isEmpty else { return }
        let e = edges(at: convert(event.locationInWindow, from: nil))
        if !e.isEmpty { Self.cursor(for: e).set(); cursorShown = true }
        else if cursorShown { NSCursor.arrow.set(); cursorShown = false }
    }
    override func mouseMoved(with event: NSEvent) { updateCursor(event) }
    override func mouseEntered(with event: NSEvent) {
        updateCursor(event)
        guard let panel = window as? SubtitlePanel, !panel.ignoresMouseEvents else { return }
        panel.allowsKey = true
        hoverCapsule.show()
    }
    override func mouseExited(with event: NSEvent) {
        if resizing.isEmpty && cursorShown { NSCursor.arrow.set(); cursorShown = false }
        pointerLeft()
    }
    /// v0.4.4: AppKit can report the pointer leaving while the window server drags the panel (the window
    /// trails the cursor). Acting on that ordered the key panel out mid-drag: the drag stopped and the window
    /// flashed. Wait until the button is up and the real pointer is outside the panel.
    func pointerLeft() {
        guard let panel = window as? SubtitlePanel else { return }
        if panel.mouseButtonDown() || panel.frame.contains(panel.pointerLocation()) {
            guard panel.mouseButtonDown(), !exitCheckPending else { return }
            exitCheckPending = true
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { [weak self] in
                self?.exitCheckPending = false
                self?.pointerLeft()
            }
            return
        }
        draggingWindow = false
        panel.releaseKeyboard()
        hoverCapsule.hide(after: 1)
    }
    override func draw(_ dirtyRect: NSRect) {
        guard glassValue == nil else { return }
        let background = appearanceMode == "dark"
            ? NSColor(calibratedRed: 0.045, green: 0.055, blue: 0.075, alpha: opacity)
            : ThemePalette.shared.background(appearanceMode, alpha: opacity)
        background.setFill()
        NSBezierPath(roundedRect: bounds, xRadius: 18, yRadius: 18).fill()
    }
    override func layout() {
        super.layout()
        hoverCapsule.setFrameOrigin(NSPoint(x: bounds.width - hoverCapsule.frame.width - 12, y: 10))
        if let hint { hint.setFrameOrigin(NSPoint(x: max(12, (bounds.width - hint.frame.width) / 2), y: 10)) }
        render(animated: false)
    }
    func render(animated: Bool) {
        guard let owner else { return }
        let width = max(100, bounds.width - 44)
        let shadow = textShadow
        let typography = owner.typography
        stateLabel.textColor = secondaryColor(0.72)
        let primaryColor = captionColor
        let translatedColor = translationColor
        stateLabel.frame = NSRect(x: 22, y: 10, width: width, height: 17)
        let quiet = owner.connected && !owner.paused && !owner.transcript.ended
            && (!owner.transcript.lines.isEmpty || !owner.transcript.partial.isEmpty)
        let status = owner.ui.text(owner.transcript.ended ? "ended" : owner.paused ? "paused" : "waiting")
        styledCaption(stateLabel, text: quiet ? "" : status, height: nil, shadow: shadow)
        viewport.frame = NSRect(x: 22, y: 35, width: width, height: max(70, bounds.height - 57))
        // The plain viewport is unflipped. Place rows using bottom-origin coordinates.
        let mode = owner.translationOnly ? 1 : owner.mode
        showLatestCapsule(historyID != nil)
        if historyID != nil {
            live.isHidden = true
            live.settleWordMotion()
            renderHistory()
            return
        }
        let presentationChanged = lastFollowingMode != mode || lastFollowingSize != bounds.size
        lastFollowingMode = mode; lastFollowingSize = bounds.size
        let enableWords = owner.captionMotion && !reduceMotion() && owner.connected && !owner.paused && !presentationChanged
        let allowNew = animated && enableWords
        let oldLive = live.stringValue
        let liveText = mode == 1 || owner.paused || !owner.connected ? "" : owner.transcript.partial
        let liveFont = glassValue == nil && typography.original == "sf_pro" && typography.weight == 600
            ? NSFont.systemFont(ofSize: owner.fontSize, weight: .medium)
            : typography.originalFont(size: owner.fontSize, fallback: .systemFont(ofSize: owner.fontSize, weight: glassValue == nil ? .medium : .semibold))
        live.setCaption(liveText, font: liveFont, color: secondaryColor(0.63),
                        height: glassValue == nil && typography.keepsLegacySpacing ? nil : typography.originalHeight, shadow: shadow)
        live.isHidden = liveText.isEmpty
        let liveHeight: CGFloat = liveText.isEmpty ? 0 : min(viewport.bounds.height * 0.38,
            ceil(live.cell!.cellSize(forBounds: NSRect(x: 0, y: 0, width: width, height: 10000)).height) + 8)
        live.frame = NSRect(x: 0, y: 0, width: width, height: liveHeight)
        // Fill the window's height (the old build always showed only the last 2 sentences), and let the
        // oldest visible sentence slide under the top fade instead of vanishing (Apple Music style).
        let captions = owner.transcript.lines.suffix(40).map {
            $0.presented(translationOnly: owner.translationOnly, source: owner.source)
        }
        var ids = Set<String>()
        var bottom = liveHeight
        var visibleContentHeight = liveHeight
        let rowsBefore = Set(rows.keys)
        for caption in captions.reversed() {
            if bottom >= viewport.bounds.height && !ids.isEmpty { break }
            ids.insert(caption.id)
            let existing = rows[caption.id]
            let row = existing ?? CaptionRow(frame: .zero)
            if existing == nil { rows[caption.id] = row; viewport.addSubview(row) }
            let waitingForTranslation = row.zh.stringValue.isEmpty || row.zh.stringValue == "…"
            let height = row.configure(caption, size: owner.fontSize, mode: mode, width: width, source: owner.source,
                                       typography: typography, glass: glassValue != nil, shadow: shadow,
                                       originalColor: primaryColor, translationColor: translatedColor)
            row.isHidden = false
            visibleContentHeight += height
            let target = NSRect(x: 0, y: bottom, width: width, height: height)
            if allowNew && existing != nil && row.frame.width == width && row.frame.origin.y != bottom {
                NSAnimationContext.runAnimationGroup { ctx in
                    ctx.duration = 0.35
                    ctx.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
                    row.animator().frame = target
                }
            } else {
                row.frame = target
            }
            let previousDraft = existing == nil && caption.id == captions.last?.id && !oldLive.isEmpty ? oldLive : nil
            row.en.updateWordMotion(existing == nil ? .sentence : .correction,
                                    enabled: enableWords && !row.isHidden, allowNew: allowNew, baseline: previousDraft)
            row.zh.updateWordMotion(waitingForTranslation ? .translation : .translationUpdate,
                                    enabled: enableWords && !row.isHidden,
                                    allowNew: allowNew && !caption.translation.isEmpty && caption.translation != "[翻译失败]",
                                    baseline: waitingForTranslation ? "" : nil)
            bottom += height
        }
        for key in rowsBefore where !ids.contains(key) { rows.removeValue(forKey: key)?.removeFromSuperview() }
        visibleContentHeight = min(visibleContentHeight, viewport.bounds.height)
        updateTopFade()
        live.updateWordMotion(.live, enabled: enableWords, allowNew: allowNew)
        if glassValue != nil {
            let offset = max(0, (viewport.bounds.height - visibleContentHeight) / 2)
            placeTextBacking(y: offset, height: min(visibleContentHeight, viewport.bounds.height))
            if offset > 0 {
                if !live.isHidden { live.frame.origin.y += offset }
                for row in rows.values where !row.isHidden { row.frame.origin.y += offset }
            }
        }
    }
    /// v0.4.4: a one-off tip at the top of the captions that fades out after three seconds.
    func showHint(_ text: String, seconds: Double = 3) {
        hint?.removeFromSuperview()
        let dark = appearanceMode == "dark"
        let label = NSTextField(wrappingLabelWithString: text)
        label.font = UIStrings.shared.font(size: 12, weight: .semibold)
        label.textColor = dark ? .white : .labelColor
        label.lineBreakMode = .byWordWrapping
        let ideal = ceil((text as NSString).size(withAttributes: [.font: label.font!]).width)
        let width = max(40, min(bounds.width - 24, ideal + 28))
        let textHeight = ceil(label.cell?.cellSize(forBounds: NSRect(x: 0, y: 0, width: width - 28, height: 200)).height ?? 18)
        let height = max(30, textHeight + 12)
        let content = NSView(frame: NSRect(x: 0, y: 0, width: width, height: height))
        label.frame = NSRect(x: 14, y: (height - textHeight) / 2, width: width - 28, height: textHeight)
        content.addSubview(label)
        let surface = glassSurface(content: content, radius: 15, level: .standard, dark: dark,
                                   material: dark ? .hudWindow : .popover, blending: .behindWindow)
        surface.frame = NSRect(x: max(12, (bounds.width - width) / 2), y: 10, width: width, height: height)
        surface.setAccessibilityLabel(text)
        addSubview(surface)
        hint = surface
        surface.alphaValue = 0
        NSAnimationContext.runAnimationGroup { $0.duration = 0.18; surface.animator().alphaValue = 1 }
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { [weak self, weak surface] in
            guard let surface else { return }
            NSAnimationContext.runAnimationGroup({ $0.duration = 0.4; surface.animator().alphaValue = 0 },
                                                 completionHandler: { [weak self, weak surface] in
                surface?.removeFromSuperview()
                if self?.hint === surface { self?.hint = nil }
            })
        }
    }
    var hintText: String? { hint?.accessibilityLabel() }

    private func showLatestCapsule(_ show: Bool) {
        if !show { latestCapsule?.isHidden = true; return }
        guard let owner else { return }
        let dark = appearanceMode == "dark"
        let title = owner.ui.text("latest")
        if latestCapsule == nil {
            let ink = dark ? NSColor.white : NSColor.labelColor
            latestButton.target = self; latestButton.action = #selector(jumpToLatest)
            latestButton.isBordered = false
            latestButton.font = owner.ui.font(size: 12, weight: .semibold)
            latestButton.contentTintColor = ink
            latestCapsule = glassSurface(content: latestButton, radius: 15, level: .standard, dark: dark,
                                        material: dark ? .hudWindow : .popover, blending: .behindWindow)
            addSubview(latestCapsule!)
        }
        latestButton.title = title; latestButton.setAccessibilityLabel(title)
        latestButton.sizeToFit()
        let width = min(bounds.width - 140, max(48, latestButton.frame.width + 20))
        let frame = NSRect(x: bounds.width - HoverCapsule.reservedWidth - 20 - width, y: 10, width: width, height: 30)
        latestCapsule?.frame = frame
        latestButton.frame = NSRect(origin: .zero, size: frame.size)
        latestCapsule?.isHidden = false
    }

    private func historyLayout() -> HistoryLayout {
        let owner = owner!
        let layout = HistoryLayout(width: viewport.bounds.width, size: owner.fontSize,
                                   mode: owner.translationOnly ? 1 : owner.mode, typography: owner.typography,
                                   source: owner.source, glass: glassValue != nil,
                                   translationOnly: owner.translationOnly, language: owner.ui.lang)
        if layout != heightLayout { heights.removeAll(keepingCapacity: true); heightLayout = layout }
        return layout
    }

    private func configureHistoryRow(_ row: CaptionRow, _ caption: Caption, _ layout: HistoryLayout) -> CGFloat {
        row.en.settleWordMotion(); row.zh.settleWordMotion()
        return row.configure(caption.presented(translationOnly: layout.translationOnly, source: layout.source),
                             size: layout.size, mode: layout.mode, width: layout.width, source: layout.source,
                             typography: layout.typography, glass: layout.glass, shadow: textShadow,
                             originalColor: captionColor, translationColor: translationColor)
    }

    private lazy var measuringRow = CaptionRow(frame: .zero)
    private func historyHeight(_ caption: Caption, _ layout: HistoryLayout) -> CGFloat {
        if let (cached, height) = heights[caption.id], cached == caption { return height }
        let height = configureHistoryRow(measuringRow, caption, layout)
        heights[caption.id] = (caption, height)
        return height
    }

    // The anchor is the row intersecting the bottom of the clip. Newer rows are outside it,
    // so appending a caption or adding its translation cannot move the reading position.
    private func renderHistory(clampTop: Bool = true) {
        guard let owner, let id = historyID else { return }
        let captions = owner.transcript.lines
        guard !captions.isEmpty else { jumpToLatest(); return }
        let layout = historyLayout()
        let index = owner.transcript.index(of: id) ?? min(historyIndex, captions.count - 1)
        historyIndex = index; historyID = captions[index].id
        var y = -historyOffset
        var visible: Set<String> = []
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        for i in stride(from: index, through: 0, by: -1) {
            let caption = captions[i]
            let row = rows[caption.id] ?? CaptionRow(frame: .zero)
            let height = configureHistoryRow(row, caption, layout)
            heights[caption.id] = (caption, height)
            if row.superview == nil { viewport.addSubview(row) }
            row.isHidden = false
            row.frame = NSRect(x: 0, y: y, width: layout.width, height: height)
            visible.insert(caption.id); rows[caption.id] = row
            y += height
            if y >= viewport.bounds.height { break }
        }
        for key in Array(rows.keys) where !visible.contains(key) { rows.removeValue(forKey: key)?.removeFromSuperview() }
        CATransaction.commit()
        updateTopFade()
        placeTextBacking(y: 0, height: max(0, min(y, viewport.bounds.height)))
        // A correction or width change may have reduced the anchor's height. Re-clamp the top edge.
        if clampTop && y < viewport.bounds.height { moveHistory(by: 0) }
    }

    func jumpToCaption(_ id: String) {
        guard let index = owner?.transcript.index(of: id) else { return }
        historyIndex = index; historyID = id; historyOffset = 0
        showLatestCapsule(true)
        renderHistory(clampTop: false)
    }

    func moveHistory(by points: CGFloat) {
        guard let owner, !owner.transcript.lines.isEmpty, points > 0 || historyID != nil else { return }
        let captions = owner.transcript.lines
        let latest = captions.count - 1
        let layout = historyLayout()
        var index = historyID.flatMap { owner.transcript.index(of: $0) }
            ?? (historyID == nil ? latest : min(historyIndex, latest))
        var offset = historyOffset + points
        while index > 0 {
            let height = historyHeight(captions[index], layout)
            if offset < height { break }
            offset -= height
            index -= 1
        }
        while index < latest && offset < 0 {
            index += 1
            offset += historyHeight(captions[index], layout)
        }
        if index == latest && offset <= 0 && points < 0 { jumpToLatest(); return }

        var topIndex = 0
        var topHeight = historyHeight(captions[0], layout)
        while topIndex < latest && topHeight < viewport.bounds.height {
            topIndex += 1
            topHeight += historyHeight(captions[topIndex], layout)
        }
        let topOffset = max(0, topHeight - viewport.bounds.height)
        if index < topIndex || (index == topIndex && offset > topOffset) {
            index = topIndex; offset = topOffset
        }
        historyIndex = index; historyID = captions[index].id; historyOffset = offset
        showLatestCapsule(true)
        live.isHidden = true
        live.settleWordMotion()
        renderHistory(clampTop: false)
    }

    @objc func jumpToLatest() {
        historyID = nil; historyOffset = 0
        heights.removeAll(keepingCapacity: true)
        render(animated: false)
    }

    override func scrollWheel(with event: NSEvent) {
        guard window?.ignoresMouseEvents != true, resizing.isEmpty, !isDraggingWindow else { return }
        let scale: CGFloat = event.hasPreciseScrollingDeltas ? 1 : 18
        moveHistory(by: event.scrollingDeltaY * scale)
    }

    override func mouseDown(with event: NSEvent) {
        owner?.overlayClicks += 1
        if owner?.options.qa != nil && event.cgEvent?.getIntegerValueField(.eventSourceUserData) == 0x4C545141 { return }
        guard let window else { return }
        let e = edges(at: convert(event.locationInWindow, from: nil))
        if e.isEmpty { draggingWindow = true; beginWindowDrag(window, event); return }
        resizing = e; originalFrame = window.frame
        dragStart = window.convertPoint(toScreen: event.locationInWindow)
        Self.cursor(for: e).set(); cursorShown = true
    }
    override func mouseDragged(with event: NSEvent) {
        guard !resizing.isEmpty, let window else { return }
        let point = window.convertPoint(toScreen: event.locationInWindow)
        window.setFrame(Self.resized(originalFrame, edges: resizing, delta: NSPoint(x: point.x - dragStart.x, y: point.y - dragStart.y)), display: true)
    }
    override func mouseUp(with event: NSEvent) {
        let wasResizing = !resizing.isEmpty
        resizing = []; draggingWindow = false; owner?.saveFrame()
        if wasResizing { updateCursor(event) }
    }
    override func rightMouseDown(with event: NSEvent) {
        if let menu = owner?.menu { NSMenu.popUpContextMenu(menu, with: event, for: self) }
    }
}

protocol OverlaySettings: AnyObject {
    func object(forKey: String) -> Any?
    func set(_ value: Any?, forKey: String)
    func removeObject(forKey: String)
    func string(forKey: String) -> String?
    func double(forKey: String) -> Double
    func integer(forKey: String) -> Int
    func bool(forKey: String) -> Bool
    @discardableResult func synchronize() -> Bool
}

extension UserDefaults: OverlaySettings {}

final class ProbeOverlaySettings: OverlaySettings {
    private var values: [String: Any] = [:]

    func object(forKey key: String) -> Any? { values[key] }
    func set(_ value: Any?, forKey key: String) { values[key] = value }
    func removeObject(forKey key: String) { values.removeValue(forKey: key) }
    func string(forKey key: String) -> String? { values[key] as? String }
    func double(forKey key: String) -> Double { values[key] as? Double ?? 0 }
    func integer(forKey key: String) -> Int { values[key] as? Int ?? 0 }
    func bool(forKey key: String) -> Bool { values[key] as? Bool ?? false }
    func synchronize() -> Bool { true }
}

final class OverlayController: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuDelegate {
    let options: Options
    static let probeSettings = ProbeOverlaySettings()
    let defaults: OverlaySettings
    var panel: SubtitlePanel!
    var canvas: SubtitleView!
    let menu = NSMenu()
    var pauseItem: NSMenuItem!
    var translationOnlyItem: NSMenuItem!
    var passItem: NSMenuItem!
    var transport: CaptionTransport!
    var transcript = Transcript()
    var replay: Transcript?
    var replayTimer: DispatchWorkItem?
    var renderPending = false
    private var pendingWordMotion = false
    var captionMotion = true
    var connected = false
    var paused = false
    var target = "zh-Hans"
    var source = "en"
    let ui = UIStrings.shared
    var fontSize: CGFloat
    var backgroundOpacity: CGFloat
    var mode: Int
    var typography = CaptionTypography()
    private var lastActionSerial = 0
    private var savedTranslationOnly = false
    private var requestedTranslationOnly: Bool?
    var translationOnly: Bool { savedTranslationOnly || requestedTranslationOnly == true }
    var controlBusy = false
    var overlayClicks = 0
    var verification: OverlayVerification?
    private var ownerSources: [DispatchSourceProcess] = []
    private var heartbeatTimer: Timer?
    private var heartbeatPending = false
    private var lastHeartbeat = ProcessInfo.processInfo.systemUptime
    private var activeSession: String?
    private var closing = false
    private lazy var recapPanel = RecapPanelController()
    private var recapAvailable = false
    private lazy var lookupPanel = LookupPanelController()
    private var invisible: Bool { options.probe != nil || options.smokeUI }
    private var checksSession: Bool { options.sessionID != nil || (!invisible && options.qa == nil) }
    var activity: NSObjectProtocol?
    var termSource: DispatchSourceSignal?
    /// v0.4.4 lock: every click, scroll and drag passes through to the app underneath. Remembered across launches.
    private(set) var locked = false
    private(set) var unlockPanel: UnlockPanel?
    private(set) var unlockShown = false
    private var lockHotKey: LockHotKey?
    private var hoverTimer: Timer?
    private var hoverSince: TimeInterval?
    private var leftSince: TimeInterval?
    var clock: () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }
    static let unlockDelay: TimeInterval = 0.4, unlockLinger: TimeInterval = 0.35

    init(_ options: Options) {
        self.options = options
        if let lang = options.uiLang { UIStrings.shared.lang = lang }
        // QA is isolated: never change the user's production position/preferences.
        defaults = options.qa == nil && !options.smokeUI && options.probe == nil ? UserDefaults.standard : Self.probeSettings
        fontSize = defaults.object(forKey: "fontSize") == nil ? 26 : CGFloat(defaults.double(forKey: "fontSize"))
        fontSize = min(64, max(16, fontSize))
        backgroundOpacity = defaults.object(forKey: "opacity") == nil ? 0.78 : CGFloat(defaults.double(forKey: "opacity"))
        backgroundOpacity = min(0.95, max(0.2, backgroundOpacity))
        mode = min(2, max(0, defaults.integer(forKey: "mode")))
        locked = defaults.bool(forKey: "locked")
        super.init()
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)
        // Timely captions in inactive/full-screen spaces; this does not prevent system sleep.
        activity = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep, reason: ui.text("app_title"))
        var frame = NSRect(x: 140, y: 160, width: 900, height: 340)
        if let saved = defaults.string(forKey: "frame") { frame = NSRectFromString(saved) }
        if options.qa != nil && defaults.string(forKey: "frame") == nil { frame = NSRect(x: 90, y: 150, width: 880, height: 340) }
        frame.size.width = min(2200, max(360, frame.width)); frame.size.height = min(1400, max(180, frame.height))
        let screens = NSScreen.screens
        let screen = screens.first(where: { $0.visibleFrame.intersects(frame) }) ?? NSScreen.main
        if let visible = screen?.visibleFrame {
            frame.size.width = min(visible.width, frame.width); frame.size.height = min(visible.height, frame.height)
            frame.origin.x = min(max(frame.minX, visible.minX), visible.maxX - frame.width)
            frame.origin.y = min(max(frame.minY, visible.minY), visible.maxY - frame.height)
        }
        panel = SubtitlePanel(contentRect: frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.title = ui.text("overlay_title"); panel.isOpaque = false; panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        panel.hidesOnDeactivate = false; panel.isFloatingPanel = true
        // isFloatingPanel changes level to .floating; set the explicit level afterwards.
        panel.level = .statusBar
        panel.isReleasedWhenClosed = false; panel.delegate = self
        canvas = SubtitleView(frame: NSRect(origin: .zero, size: frame.size)); canvas.owner = self
        canvas.hoverCapsule.owner = self
        panel.onFontKey = { [weak self] step in self?.stepFont(step) }
        panel.acceptsMouseMovedEvents = true
        canvas.opacity = backgroundOpacity; canvas.autoresizingMask = [.width, .height]
        panel.contentView = canvas
        let config = invisible && ProcessInfo.processInfo.environment["LIVETRANS_CONFIG"] == nil
            ? [:] : savedLiveTransConfig()
        applyDisplay(config)
        let mode = AppearanceMode(rawValue: config["appearance"] as? String ?? "") ?? .dark
        let text = config["text_color"] as? String ?? "snow"
        canvas.setInk(config)
        canvas.setAppearance(mode.resolved(for: panel.effectiveAppearance),
                             text: ThemePalette.shared.text[text] == nil ? "snow" : text)
        canvas.hoverCapsule.build(dark: canvas.appearanceMode == "dark", items: capsuleItems)
        buildMenu()
        // v0.4.4: the lock is remembered. Hovering the captions always offers the unlock badge, and ⌃⌥K
        // plus the menu bar unlock too, so a locked window can never trap the user.
        panel.ignoresMouseEvents = locked || invisible
        if invisible { panel.alphaValue = 0 }
        if locked { startLockHover() }
        if !invisible && options.qa == nil {
            lockHotKey = LockHotKey { [weak self] in self?.toggleLock() }
            if lockHotKey == nil { log("lock hot key unavailable") }
        }
        if !invisible && !checksSession { panel.orderFrontRegardless() }
        canvas.render(animated: false)
        transport = CaptionTransport(port: options.port, poll: options.poll)
        transport.onMessage = { [weak self] in self?.handle($0) }
        transport.onConnection = { [weak self] online, newHistory in
            guard let self, !self.closing else { return }
            self.connected = online
            if newHistory {
                self.replay = Transcript()
                self.replayTimer?.cancel()
                let timer = DispatchWorkItem { [weak self] in self?.commitReplay() }
                self.replayTimer = timer
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.6, execute: timer)
            }
            if !online { self.replayTimer?.cancel(); self.replay = nil }
            if online { self.reportLock() }
            self.requestRender(); self.refreshMenu()
            self.verification?.connectionChanged(online)
        }
        transport.onLog = { [weak self] in self?.log($0) }
        signal(SIGTERM, SIG_IGN)
        let term = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        term.setEventHandler { [weak self] in self?.quit() }
        term.resume(); termSource = term

        for pid in Set([options.ownerPID, options.hostPID].compactMap { $0 }) {
            if kill(pid, 0) == -1 && errno == ESRCH { quit(); return }
            let source = DispatchSource.makeProcessSource(identifier: pid, eventMask: .exit, queue: .main)
            source.setEventHandler { [weak self] in self?.quit() }
            source.resume()
            ownerSources.append(source)
        }
        if checksSession {
            activeSession = options.sessionID
            lastHeartbeat = ProcessInfo.processInfo.systemUptime
            let timer = Timer(timeInterval: 1, repeats: true) { [weak self] _ in self?.checkSession() }
            heartbeatTimer = timer
            RunLoop.main.add(timer, forMode: .common)
            checkSession()
        } else {
            transport.start()
        }
        if let directory = options.qa { verification = OverlayVerification(owner: self, directory: directory); verification?.start() }
        if let seconds = options.probe { runProbe(seconds) }
        NotificationCenter.default.addObserver(self, selector: #selector(screenChanged), name: NSApplication.didChangeScreenParametersNotification, object: nil)
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(displayAccessibilityChanged),
            name: NSWorkspace.accessibilityDisplayOptionsDidChangeNotification, object: nil)
    }
    private func checkSession() {
        guard !closing else { return }
        if ProcessInfo.processInfo.systemUptime - lastHeartbeat >= 5 { quit(); return }
        guard !heartbeatPending else { return }
        heartbeatPending = true
        transport.heartbeat(sessionID: activeSession) { [weak self] identity, active in
            guard let self, !self.closing else { return }
            self.heartbeatPending = false
            guard let identity, let active else { return }
            guard active, self.activeSession == nil || self.activeSession == identity else { self.quit(); return }
            self.activeSession = identity
            if self.transport.sessionID == nil {
                self.transport.sessionID = identity
                self.transport.start()
            }
            self.lastHeartbeat = ProcessInfo.processInfo.systemUptime
            if !self.invisible && !self.panel.isVisible { self.panel.orderFrontRegardless() }
        }
    }

    private var glassEnabled = false
    private var savedGlass = 50
    private var previewGlass: Int?
    private var glassPreviewReset: DispatchWorkItem?
    private var glassMenuItem: NSMenuItem?
    private var glassMenuSlider: GlassSliderView?
    private let glassWrites = GlassWriteQueue()

    private func receiveGlass(_ value: Int, preview: Bool) {
        glassPreviewReset?.cancel()
        previewGlass = preview ? value : nil
        if !preview { savedGlass = value }
        canvas.applyStyle(glass: glassEnabled, value: value)
        glassMenuSlider?.setValue(value)
        if preview {
            let reset = DispatchWorkItem { [weak self] in
                guard let self else { return }
                self.previewGlass = nil
                self.canvas.applyStyle(glass: self.glassEnabled, value: self.savedGlass)
                self.glassMenuSlider?.setValue(self.savedGlass)
            }
            glassPreviewReset = reset
            DispatchQueue.main.asyncAfter(deadline: .now() + 8, execute: reset)
        }
    }

    func applyDisplay(_ config: [String: Any]) {
        let next = CaptionTypography(config)
        let animation = config["overlay_caption_motion"] as? Bool ?? true
        let changed = next != typography || animation != captionMotion
        typography = next
        captionMotion = animation
        glassEnabled = config["overlay_style"] as? String == "glass"
        savedGlass = CaptionGlassMix(config["overlay_glass"], legacy: config["overlay_frost"]).value
        canvas.applyStyle(glass: glassEnabled, value: previewGlass ?? savedGlass)
        glassMenuItem?.isHidden = !glassEnabled
        menu.items.first(where: { $0.identifier?.rawValue == "flat-opacity" })?.isHidden = glassEnabled
        glassMenuSlider?.setValue(previewGlass ?? savedGlass)
        if changed { canvas.render(animated: false) }
    }

    func handle(_ message: [String: Any]) {
        guard !closing else { return }
        let kind = message["type"] as? String ?? ""
        let isTerminal = kind == "end" || (kind == "state" &&
            (message["ended"] as? Bool == true || message["ending"] as? Bool == true))
            || (kind == "overlay_snapshot" && (message["events"] as? [[String: Any]])?.contains {
                $0["type"] as? String == "end"
            } == true)
        if isTerminal && checksSession { quit(); return }
        if let display = message["overlay_display"] as? [String: Any] { applyDisplay(display) }
        if kind == "overlay_display" { return }
        if kind == "overlay_glass" {
            if let value = message["value"] as? Int, (0...100).contains(value),
               let preview = message["preview"] as? Bool { receiveGlass(value, preview: preview) }
            return
        }
        if kind == "overlay_action" {
            guard let action = message["action"] as? String, let serial = message["serial"] as? Int,
                  serial > lastActionSerial else { return }
            lastActionSerial = serial
            switch action {
            case "jump": if let id = message["id"] as? String { canvas.jumpToCaption(id) }
            case "recap":
                if let expires = message["expires"] as? Double, expires > Date().timeIntervalSince1970,
                   let minutes = message["minutes"] as? Int { showRecap(minutes) }
            case "reset_window": resetFrame()
            case "passthrough": toggleLock()
            case "lock", "unlock": setLocked(action == "lock")
            case "bilingual", "english_only":
                mode = action == "bilingual" ? 0 : 2
                defaults.set(mode, forKey: "mode"); canvas.render(animated: false); refreshMenu()
            default: break
            }
            return
        }
        if kind == "overlay_snapshot" {
            let only = message["translation_only"] as? Bool ?? false
            savedTranslationOnly = only
            if requestedTranslationOnly == only { requestedTranslationOnly = nil }
            var snapshot = Transcript()
            snapshot.ended = transcript.ended
            for event in message["events"] as? [[String: Any]] ?? [] { snapshot.accept(event) }
            replayTimer?.cancel()
            replay = nil
            transcript = snapshot
            canvas.render(animated: false)
            refreshMenu()
            return
        }
        if kind == "state", let available = message["recap_available"] as? Bool, recapAvailable != available {
            recapAvailable = available
            canvas.hoverCapsule.setItems(capsuleItems)
        }
        if kind == "appearance" {
            if let appearance = message["appearance"] as? [String: Any],
               let mode = appearance["mode"] as? String, ["dark", "light"].contains(mode),
               let text = appearance["text_color"] as? String {
                canvas.setInk(appearance)
                canvas.setAppearance(mode, text: text)
            }
            log("event \(String(data: (try? JSONSerialization.data(withJSONObject: message, options: [.sortedKeys])) ?? Data(), encoding: .utf8) ?? "?")")
            return
        }
        var liveCaptionEvent = false
        if kind == "state" {
            if let lang = message["ui_lang"] as? String, ui.languageCodes.contains(lang), ui.lang != lang {
                ui.lang = lang; rebuildMenu(); panel.title = ui.text("overlay_title"); canvas.setAccessibilityLabel(ui.text("overlay_title"))
            }
            if let f = (message["overlay_font"] as? NSNumber)?.doubleValue, options.qa == nil, CGFloat(f) != fontSize,
               Date() >= localFontUntil {  // an echo of an older value must not undo quick local steps
                fontSize = min(64, max(16, CGFloat(f))); defaults.set(Double(fontSize), forKey: "fontSize"); canvas.render(animated: false)
            }
            if let o = (message["overlay_opacity"] as? NSNumber)?.doubleValue, options.qa == nil {
                let value = min(0.95, max(0.2, CGFloat(o) / 100))
                if abs(value - backgroundOpacity) > 0.0005 {
                    backgroundOpacity = value; canvas.opacity = value; defaults.set(Double(value), forKey: "opacity")
                    log("opacity applied \(Int((value * 100).rounded()))")
                }
            }
            if let p = message["paused"] as? Bool { paused = p }
            if let src = message["source"] as? String, src != source { source = src; canvas.render(animated: false) }
            if let allowed = message["targets"] as? [String] {
                let next = UIStrings.shared.targets.filter { allowed.contains($0.0) }
                if !next.isEmpty && next.map(\.0) != targets.map(\.0) { targets = next; rebuildMenu() }
            }
            if let t = message["target"] as? String, targets.contains(where: { $0.0 == t }) { target = t }
            if let ended = message["ended"] as? Bool {
                if ended {
                    transcript.accept(["type": "end"]); replay?.accept(["type": "end"])
                }
            }
            refreshMenu()
        } else if replay != nil {
            replay?.accept(message)
            if kind == "partial" { commitReplay() }
        } else {
            transcript.accept(message)
            liveCaptionEvent = ["partial", "final", "en", "merge", "translation", "zh"].contains(kind)
        }
        log("event \(String(data: (try? JSONSerialization.data(withJSONObject: message, options: [.sortedKeys])) ?? Data(), encoding: .utf8) ?? "?")")
        requestRender(animateWords: liveCaptionEvent)
        verification?.messageReceived(message)
    }
    /// Headless probe (no visible window): applies a menu opacity and/or checks edge resizing and hit-testing.
    func runProbe(_ seconds: Double) {
        panel.alphaValue = 0; panel.ignoresMouseEvents = true
        func emit(_ v: [String: Any]) { log("PROBE " + String(decoding: (try? JSONSerialization.data(withJSONObject: v, options: [.sortedKeys])) ?? Data(), as: UTF8.self)) }
        if let percent = options.probeOpacity {
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { [self] in
                let menuItem = NSMenuItem(); menuItem.tag = percent; changeOpacity(menuItem)
                emit(["menuOpacity": percent, "backgroundOpacity": Double(backgroundOpacity)])
            }
        }
        if options.probeResize {
            // Drives the real mouse handlers with synthetic events (the invisible panel ignores the real mouse).
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { [self] in
                let b = canvas.bounds
                func e(_ p: NSPoint) -> [String] {
                    let v = canvas.edges(at: p); var out: [String] = []
                    if v.contains(.top) { out.append("top") }; if v.contains(.bottom) { out.append("bottom") }
                    if v.contains(.left) { out.append("left") }; if v.contains(.right) { out.append("right") }
                    return out
                }
                let samples: [String: [String]] = [
                    "center": e(NSPoint(x: b.midX, y: b.midY)), "rightEdge": e(NSPoint(x: b.maxX - 2, y: b.midY)),
                    "leftEdge": e(NSPoint(x: 2, y: b.midY)), "topEdge": e(NSPoint(x: b.midX, y: 2)), "bottomEdge": e(NSPoint(x: b.midX, y: b.maxY - 2)),
                    "topLeft": e(NSPoint(x: 3, y: 10)), "bottomRight": e(NSPoint(x: b.maxX - 10, y: b.maxY - 3)), "nearTopRightInside": e(NSPoint(x: b.maxX - 30, y: 30))]
                // Window-coordinate hit test exactly as AppKit calls it (point in the superview's coordinates).
                let topRightInWindow = NSPoint(x: b.maxX - 25, y: b.maxY - 20)
                let hit = canvas.superview.map { canvas.hitTest(canvas.convert(NSPoint(x: b.maxX - 25, y: 20), to: $0)) === canvas } ?? false
                func send(_ type: NSEvent.EventType, _ p: NSPoint) -> NSEvent {
                    NSEvent.mouseEvent(with: type, location: p, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                       windowNumber: panel.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: 1)!
                }
                let before = panel.frame
                // Drag the right edge 60 pt outward and the bottom edge 40 pt down (window coordinates: origin bottom-left).
                let right = NSPoint(x: b.maxX - 2, y: b.midY)
                canvas.mouseDown(with: send(.leftMouseDown, right)); let grabbed = !canvas.resizing.isEmpty
                canvas.mouseDragged(with: send(.leftMouseDragged, NSPoint(x: right.x + 60, y: right.y)))
                canvas.mouseUp(with: send(.leftMouseUp, NSPoint(x: right.x + 60, y: right.y)))
                let afterRight = panel.frame
                let bottom = NSPoint(x: canvas.bounds.midX, y: 2)
                canvas.mouseDown(with: send(.leftMouseDown, bottom))
                canvas.mouseDragged(with: send(.leftMouseDragged, NSPoint(x: bottom.x, y: bottom.y - 40)))
                canvas.mouseUp(with: send(.leftMouseUp, NSPoint(x: bottom.x, y: bottom.y - 40)))
                let afterBottom = panel.frame
                let clamp = SubtitleView.resized(before, edges: [.left, .top], delta: NSPoint(x: 5000, y: -5000))
                emit(["edges": samples, "insideHitsPanel": hit, "topRightWindowPoint": NSStringFromPoint(topRightInWindow),
                      "subviews": canvas.subviews.count, "grabbedRightEdge": grabbed,
                      "before": NSStringFromRect(before), "afterRightDrag": NSStringFromRect(afterRight), "afterBottomDrag": NSStringFromRect(afterBottom),
                      "rightGrewBy": Double(afterRight.width - before.width), "rightKeptOrigin": afterRight.minX == before.minX,
                      "bottomGrewBy": Double(afterBottom.height - afterRight.height), "bottomKeptTop": abs(afterBottom.maxY - afterRight.maxY) < 0.5,
                      "clampMin": NSStringFromSize(clamp.size), "cursorRight": SubtitleView.cursor(for: [.right]) != NSCursor.arrow])
                panel.setFrame(before, display: false)
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { NSApp.terminate(nil) }
    }
    func commitReplay() {
        guard let snapshot = replay else { return }
        replayTimer?.cancel(); replay = nil; transcript = snapshot
        pendingWordMotion = false
        canvas.render(animated: false)
        verification?.replayCommitted()
    }
    func requestRender(animateWords: Bool = false) {
        pendingWordMotion = pendingWordMotion || animateWords
        guard !renderPending else { return }; renderPending = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.035) { [weak self] in
            guard let self else { return }
            self.renderPending = false
            let animate = self.pendingWordMotion
            self.pendingWordMotion = false
            self.canvas?.render(animated: animate)
        }
    }
    @objc private func displayAccessibilityChanged() {
        DispatchQueue.main.async { [weak self] in self?.canvas?.render(animated: false) }
    }
    func log(_ text: String) {
        guard options.qa != nil || options.probe != nil else { return }
        print(String(format: "%.3f %@", Date().timeIntervalSince1970, text)); fflush(stdout)
    }
    private func item(_ title: String, _ action: Selector?, tag: Int = 0) -> NSMenuItem {
        let i = NSMenuItem(title: title, action: action, keyEquivalent: ""); i.target = self; i.tag = tag; return i
    }
    func rebuildMenu() {
        menu.removeAllItems(); buildMenu(); canvas?.render(animated: false)
    }
    func buildMenu() {
        menu.autoenablesItems = false; menu.delegate = self
        pauseItem = item(ui.text("pause"), #selector(togglePause)); menu.addItem(pauseItem)
        let language = item(ui.text("target_language"), nil); let languageMenu = NSMenu(); languageMenu.autoenablesItems = false
        for (i, pair) in targets.enumerated() { languageMenu.addItem(item(pair.1, #selector(setTarget(_:)), tag: i)) }
        language.submenu = languageMenu; menu.addItem(language)
        menu.addItem(.separator())
        menu.addItem(item(ui.text("font_size") + " A−", #selector(changeFont(_:)), tag: -2)); menu.addItem(item(ui.text("font_size") + " A+", #selector(changeFont(_:)), tag: 2))
        let alpha = item(ui.text("opacity"), nil); let alphaMenu = NSMenu(); alphaMenu.autoenablesItems = false
        for value in [20, 40, 60, 78, 90, 95] { alphaMenu.addItem(item(ui.text("opacity_value", ["value": String(value)]), #selector(changeOpacity(_:)), tag: value)) }
        alpha.submenu = alphaMenu; menu.addItem(alpha)
        alpha.identifier = NSUserInterfaceItemIdentifier("flat-opacity")
        alpha.isHidden = glassEnabled
        let glassItem = item(ui.text("overlay_glass"), nil)
        let glassContainer = NSView(frame: NSRect(x: 0, y: 0, width: 240, height: 68))
        let glassControl = GlassSliderView(width: 204, value: savedGlass) { [weak self] value, preview in
            guard let self else { return }
            self.receiveGlass(value, preview: true)
            self.glassWrites.submit(value, preview: preview) { [weak self] value, preview, done in
                guard let self, let transport = self.transport else { done(); return }
                transport.overlay(["action": "set_glass", "value": value, "preview": preview], completion: done)
            }
        }
        glassControl.setFrameOrigin(NSPoint(x: 18, y: 3))
        glassContainer.addSubview(glassControl)
        glassItem.view = glassContainer
        glassItem.isHidden = !glassEnabled
        glassMenuItem = glassItem
        glassMenuSlider = glassControl
        menu.addItem(glassItem)
        let display = item(ui.text("display"), nil); let displayMenu = NSMenu(); displayMenu.autoenablesItems = false
        for (i, name) in [ui.text("bilingual"), ui.text("translation_only"), ui.text("english_only")].enumerated()
            where i != 1 || options.qa != nil {
            displayMenu.addItem(item(name, #selector(changeMode(_:)), tag: i))
        }
        display.submenu = displayMenu; menu.addItem(display)
        translationOnlyItem = item(ui.text("overlay_translation_only"), #selector(toggleTranslationOnly))
        menu.addItem(translationOnlyItem)
        passItem = item(ui.text(locked ? "overlay_unlock" : "overlay_lock"), #selector(toggleLock))
        passItem.keyEquivalent = "k"; passItem.keyEquivalentModifierMask = [.control, .option]  // shown; the hot key acts
        menu.addItem(passItem)
        menu.addItem(item(ui.text("reset_window"), #selector(resetFrame)))
        menu.addItem(.separator())
        let versionItem = item("v" + overlayVersion, nil); versionItem.isEnabled = false; menu.addItem(versionItem)
        menu.addItem(item(ui.text("close_overlay"), #selector(quit)))
        refreshMenu()
    }
    func menuWillOpen(_ menu: NSMenu) { refreshMenu() }
    func refreshMenu() {
        guard pauseItem != nil else { return }
        pauseItem.title = paused ? ui.text("resume") : ui.text("pause")
        pauseItem.isEnabled = connected && !controlBusy
        translationOnlyItem.isEnabled = connected && !controlBusy
        translationOnlyItem.state = translationOnly ? .on : .off
        passItem.title = ui.text(locked ? "overlay_unlock" : "overlay_lock")
        for top in menu.items {
            for i in top.submenu?.items ?? [] {
                if i.action == #selector(setTarget(_:)) { i.state = targets[i.tag].0 == target ? .on : .off; i.isEnabled = connected && !controlBusy }
                if i.action == #selector(changeMode(_:)) { i.state = i.tag == mode ? .on : .off }
                if i.action == #selector(changeOpacity(_:)) { i.state = abs(CGFloat(i.tag) / 100 - backgroundOpacity) < 0.005 ? .on : .off }
            }
        }
    }
    func sendControl(_ body: [String: String], completion: ((Bool) -> Void)? = nil) {
        guard !controlBusy else { return }; controlBusy = true; refreshMenu()
        transport.control(body) { [weak self] success in
            guard let self else { return }; self.controlBusy = false
            self.refreshMenu()
            self.verification?.controlCompleted(success)
            completion?(success)
        }
    }
    @objc func toggleTranslationOnly() {
        guard connected, !controlBusy else { return }
        let enabled = !translationOnly
        requestedTranslationOnly = enabled
        canvas.render(animated: false)
        sendControl(["action": "set_overlay_translation_only", "overlay_translation_only": String(enabled)]) { [weak self] success in
            guard let self, !success else { return }
            self.requestedTranslationOnly = nil
            self.canvas.render(animated: false)
            self.refreshMenu()
        }
    }
    @objc func togglePause() { sendControl(["action": paused ? "resume" : "pause"]) }
    @objc func setTarget(_ sender: NSMenuItem) { sendControl(["action": "set_target", "target": targets[sender.tag].0]) }
    @objc func changeFont(_ sender: NSMenuItem) { setFont(fontSize + CGFloat(sender.tag)) }
    /// v0.4.1 quick size: ±2 pt per step (⌘= / ⌘−); 0 restores the default 26 pt (⌘0).
    func stepFont(_ step: Int) { setFont(step == 0 ? 26 : fontSize + CGFloat(step * 2)) }
    private var fontSync: DispatchWorkItem?
    private var localFontUntil = Date.distantPast
    func setFont(_ value: CGFloat) {
        let next = min(64, max(16, value.rounded()))
        guard next != fontSize else { return }
        fontSize = next
        defaults.set(Double(fontSize), forKey: "fontSize"); canvas.render(animated: false)
        guard options.qa == nil else { return }
        // Several quick clicks send one update; the class saves it to config (overlay_font) for Settings.
        localFontUntil = Date().addingTimeInterval(2)
        fontSync?.cancel()
        let work = DispatchWorkItem { [weak self] in self?.syncFont() }
        fontSync = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3, execute: work)
    }
    private func syncFont() {
        if controlBusy {
            let work = DispatchWorkItem { [weak self] in self?.syncFont() }
            fontSync = work; DispatchQueue.main.asyncAfter(deadline: .now() + 0.3, execute: work); return
        }
        localFontUntil = Date().addingTimeInterval(2)
        sendControl(["action": "set_font", "overlay_font": String(Int(fontSize))])
    }
    @objc func changeOpacity(_ sender: NSMenuItem) {
        backgroundOpacity = CGFloat(sender.tag) / 100; canvas.opacity = backgroundOpacity
        defaults.set(Double(backgroundOpacity), forKey: "opacity"); refreshMenu()
        if options.qa == nil { sendControl(["action": "set_font", "overlay_opacity": String(sender.tag)]) }
    }
    @objc func changeMode(_ sender: NSMenuItem) {
        mode = sender.tag; defaults.set(mode, forKey: "mode"); canvas.render(animated: false); refreshMenu()
    }
    var capsuleItems: [HoverCapsule.Item] {
        [HoverCapsule.Item(id: "recap", symbol: "backward.fill", label: ui.text("recap"),
                           enabled: recapAvailable, tooltip: recapAvailable ? nil : ui.text("recap_no_key")),
         HoverCapsule.Item(id: "lookup", symbol: "magnifyingglass", label: ui.text("lookup")),
         HoverCapsule.Item(id: "lock", symbol: "lock", label: ui.text("overlay_lock"))]
    }
    /// Capsule buttons by id; v0.4.4 phase two adds "recap" and "lookup" to the left of the lock.
    func capsulePressed(_ id: String) {
        switch id {
        case "lock": setLocked(true)
        case "recap": showRecap(nil)
        case "lookup":
            if !invisible, let url = URL(string: "http://127.0.0.1:\(options.port)/") {
                lookupPanel.open(base: url, dark: canvas.appearanceMode == "dark")
            }
        default: break
        }
    }
    private func showRecap(_ minutes: Int?) {
        guard !invisible, recapAvailable, let screen = panel.screen,
              let url = URL(string: "http://127.0.0.1:\(options.port)/") else { return }
        let config = savedLiveTransConfig()
        recapPanel.open(base: url, anchor: panel.frame, screen: screen.visibleFrame,
                        dark: canvas.appearanceMode == "dark", frost: canvas.glassLevel ?? .standard,
                        motion: config["overlay_caption_motion"] as? Bool ?? true, minutes: minutes)
    }

    @objc func toggleLock() { setLocked(!locked) }
    /// The QA menu test and older callers still name the v0.4.0 "click through" action.
    @objc func togglePassthrough() { toggleLock() }
    func setLocked(_ value: Bool) {
        let changed = value != locked
        locked = value
        panel.ignoresMouseEvents = value  // an invisible panel is never ordered on screen either way
        defaults.set(value, forKey: "locked")
        if value {
            panel.releaseKeyboard()
            canvas.hoverCapsule.hide(after: 0)
            if changed && !defaults.bool(forKey: "lockHintShown") {
                defaults.set(true, forKey: "lockHintShown")
                canvas.showHint(ui.text("overlay_lock_hint"))
            }
            startLockHover()
        } else {
            stopLockHover()
            if panel.frame.contains(panel.pointerLocation()) { panel.allowsKey = true; canvas.hoverCapsule.show() }
        }
        refreshMenu()
        if changed { reportLock() }
        log("locked=\(value)")
    }
    /// The main App's menus read the lock from the class (local-only POST /overlay).
    func reportLock() { transport?.overlay(["action": "report_lock", "locked": locked]) }

    private func startLockHover() {
        hoverSince = nil; leftSince = nil
        guard !invisible, hoverTimer == nil else { return }
        let timer = Timer(timeInterval: 0.1, repeats: true) { [weak self] _ in self?.tickLockHover() }
        hoverTimer = timer
        RunLoop.main.add(timer, forMode: .common)
    }
    private func stopLockHover() {
        hoverTimer?.invalidate(); hoverTimer = nil
        hoverSince = nil; leftSince = nil
        presentUnlock(false)
    }
    /// Polls the pointer (no global event monitor, so no Accessibility permission): ~0.4 s over the
    /// locked captions shows the unlock badge; leaving both fades it out.
    func tickLockHover() {
        guard locked, panel.isVisible || invisible else { return }
        let point = panel.pointerLocation(), now = clock()
        let overBadge = unlockShown && unlockFrame().insetBy(dx: -6, dy: -6).contains(point)
        if unlockShown, let badge = unlockPanel, badge.frame != unlockFrame() { badge.setFrame(unlockFrame(), display: false) }
        if panel.frame.contains(point) || overBadge {
            leftSince = nil
            let since = hoverSince ?? now
            hoverSince = since
            if !unlockShown && now - since >= Self.unlockDelay { presentUnlock(true) }
        } else {
            hoverSince = nil
            guard unlockShown else { return }
            let since = leftSince ?? now
            leftSince = since
            if now - since >= Self.unlockLinger { presentUnlock(false) }
        }
    }
    /// Screen frame of the badge: centred on the capsule's lock button (the capsule's rightmost slot).
    func unlockFrame() -> NSRect {
        let side = UnlockPanel.side
        let centerX = panel.frame.maxX - 12 - HoverCapsule.inset - HoverCapsule.buttonWidth / 2
        let centerY = panel.frame.maxY - 10 - HoverCapsule.height / 2
        return NSRect(x: (centerX - side / 2).rounded(), y: (centerY - side / 2).rounded(), width: side, height: side)
    }
    func presentUnlock(_ show: Bool) {
        guard show != unlockShown else { return }
        unlockShown = show
        if show {
            let dark = canvas.appearanceMode == "dark"
            if unlockPanel == nil || unlockPanel?.button.contentTintColor != (dark ? NSColor.white : .labelColor) {
                unlockPanel?.orderOut(nil)
                unlockPanel = UnlockPanel(dark: dark, label: ui.text("overlay_unlock"), target: self, action: #selector(unlockFromBadge))
            }
            guard let badge = unlockPanel else { return }
            badge.setFrame(unlockFrame(), display: false)
            guard !invisible else { return }  // tests and probes never put a window on screen
            badge.alphaValue = 0
            badge.orderFrontRegardless()
            NSAnimationContext.runAnimationGroup { $0.duration = 0.18; badge.animator().alphaValue = 1 }
        } else if let badge = unlockPanel, badge.isVisible {
            NSAnimationContext.runAnimationGroup({ $0.duration = 0.25; badge.animator().alphaValue = 0 },
                                                 completionHandler: { [weak self, weak badge] in
                if self?.unlockShown == false { badge?.orderOut(nil) }
            })
        }
    }
    @objc func unlockFromBadge() { setLocked(false) }
    @objc func resetFrame() {
        guard let screen = NSScreen.main else { return }; let visible = screen.visibleFrame
        panel.setFrame(NSRect(x: visible.midX - min(450, visible.width / 2), y: visible.minY + 70,
                              width: min(900, visible.width), height: min(340, visible.height)), display: true); saveFrame()
    }
    @objc func screenChanged() {
        // Never pull the window back while the window server is dragging it (v0.4.4).
        if canvas.isDraggingWindow {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in self?.screenChanged() }
            return
        }
        if !NSScreen.screens.contains(where: { $0.visibleFrame.intersects(panel.frame) }) { resetFrame() }
    }
    func saveFrame() { if let panel { defaults.set(NSStringFromRect(panel.frame), forKey: "frame") } }
    func windowDidMove(_ notification: Notification) { saveFrame() }
    func windowDidResize(_ notification: Notification) { saveFrame() }
    @objc func quit() {
        guard !closing else { return }
        closing = true
        unlockPanel?.orderOut(nil)
        panel?.orderOut(nil)
        transport?.stop()
        NSApp.terminate(nil)
    }
    func applicationWillTerminate(_ notification: Notification) {
        heartbeatTimer?.invalidate()
        ownerSources.forEach { $0.cancel() }
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        saveFrame(); transport?.stop(); verification?.stop(); defaults.synchronize()
        if let activity { ProcessInfo.processInfo.endActivity(activity) }
    }
}

@main struct LiveTransOverlay {
    static func main() {
        let options = Options()
        if let lang = options.uiLang { UIStrings.shared.lang = lang }
        if options.smokeUI {
            let app = NSApplication.shared; app.setActivationPolicy(.accessory)
            let owner = OverlayController(options); app.delegate = owner
            owner.applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
            owner.handle(["type":"state", "ui_lang": UIStrings.shared.lang, "target":"fr-CA", "paused":true])
            let names = owner.menu.items.map { $0.title }
            let value: [String:Any] = ["ui_lang": UIStrings.shared.lang, "menu": names, "status": owner.canvas.stateLabel.stringValue, "targets": targets.count]
            print(String(decoding: try! JSONSerialization.data(withJSONObject:value,options:[.sortedKeys]),as:UTF8.self))
            owner.panel.orderOut(nil); owner.applicationWillTerminate(Notification(name:NSApplication.willTerminateNotification)); return
        }
        if options.qa == nil && options.probe == nil && NSRunningApplication.runningApplications(withBundleIdentifier: "cn.livetrans.overlay").contains(where: { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier }) {
            fputs(UIStrings.shared.text("overlay_running") + "\n", stderr); return
        }
        let app = NSApplication.shared
        let delegate = OverlayController(options)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }
}

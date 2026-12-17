import AppKit

func savedLiveTransConfig() -> [String: Any] {
    let path = ProcessInfo.processInfo.environment["LIVETRANS_CONFIG"]
        ?? NSHomeDirectory() + "/Library/Application Support/实时翻译/config.json"
    guard let data = try? Data(contentsOf: URL(fileURLWithPath: path)) else { return [:] }
    return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
}

enum AppearanceMode: String {
    case dark, light, system

    var native: NSAppearance? {
        switch self {
        case .dark: NSAppearance(named: .darkAqua)
        case .light: NSAppearance(named: .aqua)
        case .system: nil
        }
    }

    func resolved(for appearance: NSAppearance) -> String {
        if self != .system { return rawValue }
        return appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? "dark" : "light"
    }
}

struct CaptionMotionParameters: Decodable {
    let word_ms: Double
    let correction_ms: Double
    let curve: [Float]
    let correction_curve: [Float]
    let blur_px: Double
    let rise_em: Double
    let live_stagger_ms: Double
    let live_cap_ms: Double
    let sentence_stagger_ms: Double
    let sentence_cap_ms: Double
}

struct ThemePalette: Decodable {
    let neutral: [String: [String: String]]
    let text: [String: [String: String]]
    let accent: [String: [String: [String]]]
    let caption_motion: CaptionMotionParameters?

    static let shared: ThemePalette = {
        let executable = URL(fileURLWithPath: CommandLine.arguments[0]).standardizedFileURL
        let sourceRoot = executable.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let override = ProcessInfo.processInfo.environment["LIVETRANS_THEME_PATH"].map { URL(fileURLWithPath: $0) }
        let paths = [override, Bundle.main.url(forResource: "theme", withExtension: "json"), sourceRoot.appendingPathComponent("theme.json")]
        for url in paths.compactMap({ $0 }) {
            if let data = try? Data(contentsOf: url), let palette = try? JSONDecoder().decode(Self.self, from: data) { return palette }
        }
        // v0.4.1: never crash over a missing resource; fall back to the default dark/light palette.
        return try! JSONDecoder().decode(Self.self, from: Data(builtIn.utf8))
    }()
    private static let builtIn = ##"{"neutral":{"dark":{"bg":"#0c0e13","muted":"#9aa3b2"},"light":{"bg":"#f7f5f0","muted":"#625e57"}},"text":{"snow":{"dark":"#eef1f6","light":"#15171c"}},"accent":{"amber":{"dark":["#f2b84b","#f2c879"],"light":["#9a5c0e","#734300"]}}}"##

    func background(_ mode: String, alpha: CGFloat = 1) -> NSColor {
        color(neutral[mode]!["bg"]!, alpha: alpha)
    }

    func foreground(_ mode: String, _ name: String) -> NSColor {
        color((text[name] ?? text["snow"]!)[mode]!)
    }

    func accentButton(_ name: String, custom: String?) -> NSColor {
        if name == "custom", let custom, custom.count == 7, Int(custom.dropFirst(), radix: 16) != nil {
            return color(custom, alpha: 1)
        }
        let hex = accent[name]?["dark"]?.first ?? "#f2b84b"
        return color(hex, alpha: 1)
    }

    /// v0.4.4: the class page's caption colours (`theme.py` CSS: --original-color/--fg and --zh), for the
    /// glass overlay. `values` holds the appearance keys (text_color, accent, translation_color, *_custom).
    func originalInk(_ mode: String, _ values: [String: Any]) -> NSColor {
        let name = values["text_color"] as? String ?? "snow"
        if name == "custom" { return Self.hex(values["text_color_custom"]) ?? color("#eeeeee") }
        return foreground(mode, name)
    }

    func translationInk(_ mode: String, _ values: [String: Any]) -> NSColor {
        switch values["translation_color"] as? String ?? "accent" {
        case "text": return originalInk(mode, values)
        case "custom": return Self.hex(values["translation_color_custom"]) ?? color("#6fa8ff")
        default:
            let name = values["accent"] as? String ?? "amber"
            if name == "custom" { return Self.hex(values["accent_custom"]) ?? color("#6fa8ff") }
            let shades = (accent[name] ?? accent["amber"])?[mode] ?? []
            return color(shades.count > 1 ? shades[1] : shades.first ?? "#f2c879")
        }
    }

    static func hex(_ value: Any?) -> NSColor? {
        guard let text = value as? String, text.count == 7, text.hasPrefix("#"),
              let number = Int(text.dropFirst(), radix: 16) else { return nil }
        return NSColor(srgbRed: CGFloat((number >> 16) & 255) / 255, green: CGFloat((number >> 8) & 255) / 255,
                       blue: CGFloat(number & 255) / 255, alpha: 1)
    }

    private func color(_ hex: String, alpha: CGFloat = 1) -> NSColor {
        let value = Int(hex.dropFirst(), radix: 16)!
        return NSColor(srgbRed: CGFloat((value >> 16) & 255) / 255,
                       green: CGFloat((value >> 8) & 255) / 255,
                       blue: CGFloat(value & 255) / 255, alpha: alpha)
    }
}

enum GlassLevel: String {
    case clear, standard, frosted

    init(_ value: Any?) {
        if let name = value as? String, let level = Self(rawValue: name) { self = level }
        else { self = .standard }
    }

    func tint(dark: Bool) -> NSColor? {
        switch self {
        case .clear, .standard: nil
        case .frosted:
            dark ? NSColor(calibratedWhite: 0.12, alpha: 0.17) : NSColor.white.withAlphaComponent(0.15)
        }
    }

    func overlayTint(dark: Bool) -> NSColor? {
        guard self == .frosted else { return nil }
        return dark ? NSColor(calibratedWhite: 0.12, alpha: 0.58) : NSColor.white.withAlphaComponent(0.72)
    }
}

func glassSurface(content: NSView, radius: CGFloat, level: GlassLevel, dark: Bool,
                  material: NSVisualEffectView.Material, blending: NSVisualEffectView.BlendingMode,
                  interactive: Bool = false, useGlass: Bool = true, tintOverride: NSColor? = nil) -> NSView {
    let tint = tintOverride ?? level.tint(dark: dark)
    #if LT_HAS_GLASS
    if #available(macOS 26, *), useGlass {
        let glass = NSGlassEffectView()
        glass.cornerRadius = radius
        glass.style = level == .clear ? .clear : .regular
        glass.tintColor = tint
        #if LT_GLASS_INTERACTIVE
        if #available(macOS 27, *) { glass.effectIsInteractive = interactive }
        #endif
        glass.contentView = content
        return glass
    }
    #endif
    let effect = NSVisualEffectView()
    effect.material = level == .clear ? .popover : material
    effect.state = .active
    effect.blendingMode = blending
    effect.wantsLayer = true
    effect.layer?.cornerRadius = radius
    effect.layer?.masksToBounds = true
    if let tint {
        content.wantsLayer = true
        content.layer?.backgroundColor = tint.cgColor
    }
    content.frame = effect.bounds
    content.autoresizingMask = [.width, .height]
    effect.addSubview(content)
    return effect
}

struct LiveTransFont: Decodable {
    let id: String
    let family: String
    let postscript: String
    let downloadable: Bool?

    var available: Bool {
        id == "sf_pro" || NSFont(name: postscript, size: 12) != nil || NSFontManager.shared.availableFontFamilies.contains(family)
    }

    func makeFont(size: CGFloat, weight: Int) -> NSFont {
        let systemWeight: NSFont.Weight = [400: .regular, 500: .medium, 600: .semibold, 700: .bold][weight] ?? .regular
        let fallback = NSFont.systemFont(ofSize: size, weight: systemWeight)
        guard id != "sf_pro", available else { return fallback }
        let managerWeight = [400: 5, 500: 6, 600: 8, 700: 9][weight] ?? 5
        let traits: NSFontTraitMask = weight >= 600 ? .boldFontMask : []
        let selected = NSFontManager.shared.font(withFamily: family, traits: traits, weight: managerWeight, size: size)
            ?? NSFont(name: postscript, size: size) ?? fallback
        guard id == "pingfang_hk", let simplified = NSFontManager.shared.font(withFamily: "PingFang SC", traits: traits, weight: managerWeight, size: size) else { return selected }
        let descriptor = selected.fontDescriptor.addingAttributes([.cascadeList: [simplified.fontDescriptor]])
        return NSFont(descriptor: descriptor, size: size) ?? selected
    }
}

struct LiveTransFonts: Decodable {
    let original: [LiveTransFont]
    let translation: [LiveTransFont]
    let translation_ko: [LiveTransFont]?
    var all: [LiveTransFont] { original + translation + (translation_ko ?? []) }

    static let shared: LiveTransFonts = {
        let url = ProcessInfo.processInfo.environment["LIVETRANS_FONTS_PATH"].map { URL(fileURLWithPath: $0) }
            ?? Bundle.main.url(forResource: "fonts", withExtension: "json")
        guard let url, let data = try? Data(contentsOf: url),
              let catalog = try? JSONDecoder().decode(Self.self, from: data) else {
            return Self(original: [], translation: [], translation_ko: nil)
        }
        return catalog
    }()
}

struct CaptionGlassMix {
    let value: Int

    init(_ raw: Any?, legacy: Any? = nil) {
        if let number = raw as? Int, (0...100).contains(number) {
            value = number
        } else if let old = legacy as? Int, (0...40).contains(old) {
            value = old < 8 ? 0 : old < 20 ? 50 : 100
        } else {
            value = [GlassLevel.clear: 0, .standard: 50, .frosted: 100][GlassLevel(legacy)] ?? 50
        }
    }

    var material: CGFloat { min(CGFloat(value) / 50, 1) }
    var tint: CGFloat { max(CGFloat(value - 50) / 50, 0) }
    // The standard material takes over as its opacity rises. At each labelled tick the old plate is exact.
    var textBacking: CGFloat { 0.28 * min(1, CGFloat(value) / 14, max(0, CGFloat(50 - value) / 16)) }
    var legacyLevel: GlassLevel { value < 25 ? .clear : value < 75 ? .standard : .frosted }
}

final class GlassSliderDrag: NSSlider {
    var tracking = false
    private var tick: Int?
    private let ticks = [0, 50, 100]
    var finished: (() -> Void)?

    override func mouseDown(with event: NSEvent) {
        tracking = true
        tick = ticks.contains(integerValue) ? integerValue : nil
        super.mouseDown(with: event)
        tracking = false
        tick = nil
        finished?()
    }

    func snap() {
        guard tracking else { return }
        let value = integerValue
        let nearest = ((value + 25) / 50) * 50
        let aligned = tick.flatMap { abs(value - $0) <= 5 ? $0 : nil }
            ?? (abs(value - nearest) <= 2 ? nearest : nil)
        if let aligned {
            if aligned != tick { NSHapticFeedbackManager.defaultPerformer.perform(.alignment, performanceTime: .now) }
            integerValue = aligned
        }
        tick = aligned
    }
}

final class GlassSliderView: NSView {
    private let slider = GlassSliderDrag(value: 50, minValue: 0, maxValue: 100, target: nil, action: nil)
    private let readout = NSTextField(labelWithString: "")
    private let ui = UIStrings.shared
    private let onChange: (Int, Bool) -> Void
    private var startValue = 50
    var isTracking: Bool { slider.tracking }

    init(width: CGFloat, value: Int, onChange: @escaping (Int, Bool) -> Void) {
        self.onChange = onChange
        super.init(frame: NSRect(x: 0, y: 0, width: width, height: 62))
        let title = NSTextField(labelWithString: ui.text("overlay_glass"))
        title.font = ui.font(size: 12, weight: .semibold)
        title.frame = NSRect(x: 0, y: 42, width: width - 44, height: 17)
        addSubview(title)
        readout.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
        readout.alignment = .right
        readout.frame = NSRect(x: width - 40, y: 42, width: 40, height: 17)
        readout.setAccessibilityElement(false)
        addSubview(readout)
        slider.frame = NSRect(x: 0, y: 18, width: width, height: 22)
        slider.target = self
        slider.action = #selector(changed)
        slider.isContinuous = true
        slider.setAccessibilityLabel(title.stringValue)
        slider.setAccessibilityHelp(ui.text("overlay_glass_hint"))
        slider.finished = { [weak self] in
            guard let self, self.startValue != self.slider.integerValue else { return }
            self.commit()
        }
        addSubview(slider)
        for (index, key) in ["glass_clear", "glass_standard", "glass_frosted"].enumerated() {
            let tick = NSTextField(labelWithString: ui.text(key))
            tick.font = ui.font(size: 10)
            tick.textColor = .secondaryLabelColor
            tick.alignment = [.left, .center, .right][index]
            let third = width / 3
            tick.frame = NSRect(x: CGFloat(index) * third + 3, y: 1, width: third - 6, height: 14)
            tick.setAccessibilityElement(false)
            addSubview(tick)
        }
        setValue(value)
    }

    required init?(coder: NSCoder) { nil }

    func setValue(_ value: Int) {
        guard !isTracking else { return }
        startValue = value
        slider.integerValue = value
        updateReadout()
    }

    private func updateReadout() {
        let value = slider.integerValue
        let key = [0: "glass_clear", 50: "glass_standard", 100: "glass_frosted"][value]
        readout.stringValue = String(value)
        slider.setAccessibilityValueDescription(key.map { "\(value) · \(ui.text($0))" } ?? String(value))
    }

    @objc private func changed() {
        slider.snap()
        updateReadout()
        if slider.tracking { onChange(slider.integerValue, true) }
        else { commit() }
    }

    private func commit() {
        startValue = slider.integerValue
        onChange(startValue, false)
    }
}

final class GlassWriteQueue {
    typealias Send = (Int, Bool, @escaping () -> Void) -> Void
    private var pending: (Int, Bool, Send)?
    private var sending = false

    // One request in flight and only the latest pending value. A mouse-up always follows the previews.
    func submit(_ value: Int, preview: Bool, send: @escaping Send) {
        pending = (value, preview, send)
        drain()
    }

    private func drain() {
        guard !sending, let (value, preview, send) = pending else { return }
        pending = nil
        sending = true
        send(value, preview) { [weak self] in
            self?.sending = false
            self?.drain()
        }
    }
}

enum ButtonMotion {
    static let pressScale: CGFloat = 0.97
    static let pressOpacity: Float = 0.93
    static let hoverLight: Float = 0.05
    static let pressTime = 0.105
    static let releaseTime = 0.235
    static let hoverTime = 0.150
    static let pressKey = "livetrans.press"
    static let hoverKey = "livetrans.hover"
}

/// Adds press and hover feedback without changing AppKit hit testing, focus, or button dispatch.
class InteractiveButton: NSButton {
    var prefersReducedMotion = { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }
    private var feedbackArea: NSTrackingArea?
    private let hoverLayer = CALayer()

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let feedbackArea { removeTrackingArea(feedbackArea) }
        let area = NSTrackingArea(rect: .zero, options: [.activeAlways, .inVisibleRect, .mouseEnteredAndExited],
                                  owner: self, userInfo: nil)
        addTrackingArea(area)
        feedbackArea = area
    }

    override func mouseEntered(with event: NSEvent) { setHoverFeedback(true) }
    override func mouseExited(with event: NSEvent) { setHoverFeedback(false) }

    override func mouseDown(with event: NSEvent) {
        pulseGeneration += 1
        setPressFeedback(true)
        defer { setPressFeedback(false) }
        super.mouseDown(with: event)
    }

    override func performClick(_ sender: Any?) {
        pulsePress()
        super.performClick(sender)
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        let handled = super.performKeyEquivalent(with: event)
        if handled { pulsePress() }
        return handled
    }

    private var pulseGeneration = 0
    private func pulsePress() {
        pulseGeneration += 1
        let generation = pulseGeneration
        setPressFeedback(true)
        DispatchQueue.main.asyncAfter(deadline: .now() + ButtonMotion.pressTime) { [weak self] in
            guard let self, self.pulseGeneration == generation else { return }
            self.setPressFeedback(false)
        }
    }

    func setPressFeedback(_ pressed: Bool) {
        guard isEnabled || !pressed else { return }
        if prefersReducedMotion() {
            layer?.removeAnimation(forKey: ButtonMotion.pressKey)
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            layer?.transform = CATransform3DIdentity
            layer?.opacity = 1
            CATransaction.commit()
            return
        }
        wantsLayer = true
        guard let layer else { return }
        let current = layer.presentation() ?? layer
        let scale = pressed ? ButtonMotion.pressScale : 1
        let opacity = pressed ? ButtonMotion.pressOpacity : 1
        let currentScale = current.transform.m11
        let currentOpacity = current.opacity
        let duration = pressed ? ButtonMotion.pressTime : ButtonMotion.releaseTime

        let scaleAnimation: CABasicAnimation
        if pressed {
            scaleAnimation = CABasicAnimation(keyPath: "transform.scale")
        } else {
            let spring = CASpringAnimation(keyPath: "transform.scale")
            spring.mass = 0.65
            spring.stiffness = 390
            spring.damping = 18
            scaleAnimation = spring
        }
        scaleAnimation.fromValue = currentScale
        scaleAnimation.toValue = scale
        scaleAnimation.duration = duration
        let dim = CABasicAnimation(keyPath: "opacity")
        dim.fromValue = currentOpacity
        dim.toValue = opacity
        dim.duration = pressed ? duration : ButtonMotion.hoverTime
        dim.fillMode = .forwards

        let group = CAAnimationGroup()
        group.animations = [scaleAnimation, dim]
        group.duration = duration
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        layer.transform = CATransform3DMakeScale(scale, scale, 1)
        layer.opacity = opacity
        layer.add(group, forKey: ButtonMotion.pressKey)
        CATransaction.commit()
    }

    private func setHoverFeedback(_ entered: Bool) {
        guard !entered || isEnabled else { return }
        wantsLayer = true
        guard let layer else { return }
        let previous = hoverLayer.presentation()?.opacity ?? hoverLayer.opacity
        let next = entered ? ButtonMotion.hoverLight : 0
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if hoverLayer.superlayer == nil {
            hoverLayer.autoresizingMask = [.layerWidthSizable, .layerHeightSizable]
            layer.addSublayer(hoverLayer)
        }
        hoverLayer.frame = layer.bounds.insetBy(dx: 1, dy: 1)
        hoverLayer.cornerRadius = max(5, layer.cornerRadius)
        let light = effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .aqua
        hoverLayer.backgroundColor = (light ? NSColor.black : .white).cgColor
        hoverLayer.opacity = next
        hoverLayer.removeAnimation(forKey: ButtonMotion.hoverKey)
        if !prefersReducedMotion() {
            let pulse = CABasicAnimation(keyPath: "opacity")
            pulse.fromValue = previous
            pulse.toValue = next
            pulse.duration = ButtonMotion.hoverTime
            hoverLayer.add(pulse, forKey: ButtonMotion.hoverKey)
        }
        CATransaction.commit()
    }
}

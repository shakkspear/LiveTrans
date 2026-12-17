import AppKit
import CoreImage
import QuartzCore

struct CaptionWord {
    let text: String
    let range: NSRange

    private static let spaced = try! NSRegularExpression(pattern: #"[\s]*\S+|\s+$"#)
    private static let eastAsian = try! NSRegularExpression(pattern: #"[\p{Han}\p{Hiragana}\p{Katakana}]"#)
    private static let units = try! NSRegularExpression(pattern: #"[\p{Latin}\p{N}'’_-]+|\X"#)
    private static let latinOrNumber = try! NSRegularExpression(pattern: #"^[\p{Latin}\p{N}]"#)

    static func split(_ text: String, groupSize: Int) -> [CaptionWord] {
        let string = text as NSString
        let entire = NSRange(location: 0, length: string.length)
        if eastAsian.firstMatch(in: text, range: entire) == nil {
            var ranges = spaced.matches(in: text, range: entire).map(\.range)
            if ranges.count > 1, let last = ranges.last,
               string.substring(with: last).allSatisfy(\.isWhitespace) {
                ranges.removeLast()
                ranges[ranges.count - 1] = NSUnionRange(ranges[ranges.count - 1], last)
            }
            return ranges.map { CaptionWord(text: string.substring(with: $0), range: $0) }
        }

        var result: [CaptionWord] = []
        var start = 0, count = 0
        for match in units.matches(in: text, range: entire) {
            let unit = string.substring(with: match.range)
            let latin = latinOrNumber.firstMatch(in: unit, range: NSRange(location: 0, length: match.range.length)) != nil
            let letter = latin || unit.contains { $0.isLetter || $0.isNumber }
            if letter && match.range.location > start && (count >= groupSize || (count > 0 && latin)) {
                let range = NSRange(location: start, length: match.range.location - start)
                result.append(CaptionWord(text: string.substring(with: range), range: range))
                start = match.range.location; count = 0
            }
            if letter { count += latin ? 2 : 1 }
        }
        if start < entire.length {
            let range = NSRange(location: start, length: entire.length - start)
            result.append(CaptionWord(text: string.substring(with: range), range: range))
        }
        return result
    }
}

enum CaptionWordChange: Equatable {
    case unchanged(Int), inserted, replaced

    static func between(_ old: [CaptionWord], _ next: [CaptionWord]) -> [Self] {
        // Spaces belong to the following token, but leading/trailing whitespace alone is not an edit.
        func contents(_ words: [CaptionWord]) -> [String] {
            words.map { $0.text.trimmingCharacters(in: .whitespacesAndNewlines) }
        }
        let difference = contents(next).difference(from: contents(old))
        let deleted = Set(difference.removals.map(\.offset))
        let inserted = Set(difference.insertions.map(\.offset))
        var previous = 0, replacements = 0
        return next.indices.map { index in
            while deleted.contains(previous) { previous += 1; replacements += 1 }
            if inserted.contains(index) {
                if replacements > 0 { replacements -= 1; return .replaced }
                return .inserted
            }
            defer { previous += 1; replacements = 0 }
            return .unchanged(previous)
        }
    }
}

private extension CollectionDifference.Change {
    var offset: Int {
        switch self {
        case .insert(let offset, _, _), .remove(let offset, _, _): return offset
        }
    }
}

enum CaptionWordFlow {
    case live, sentence, translation, translationUpdate, correction

    var groupSize: Int { self == .translation || self == .translationUpdate ? 2 : 1 }

    func delay(_ index: Int, count: Int, settings: CaptionMotionParameters) -> Double {
        switch self {
        case .live: return min(settings.live_cap_ms, Double(index) * settings.live_stagger_ms) / 1000
        case .sentence, .translation:
            let stagger = min(settings.sentence_stagger_ms, settings.sentence_cap_ms / Double(max(1, count - 1)))
            return Double(index) * stagger / 1000
        case .translationUpdate, .correction: return 0
        }
    }
}

struct CaptionWordTiming: Equatable {
    let start: CFTimeInterval
    let duration: CFTimeInterval
    let correction: Bool
}

final class CaptionTextField: NSTextField {
    private struct Style: Equatable {
        let font: NSFont
        let color: NSColor
        let lineHeight: CGFloat?
        let shadowColor: NSColor?
        let shadowOffset: NSSize?
        let shadowRadius: CGFloat?
    }

    private var style: Style?
    private var settledText = ""
    private var previousText: String?
    private var original: NSAttributedString?
    private var sprites: [NSView] = []
    private var motionSize: NSSize?
    private var cleanup: DispatchWorkItem?
    private(set) var wordTimings: [Int: CaptionWordTiming] = [:]

    func setCaption(_ text: String, font: NSFont, color: NSColor, height: CGFloat?, shadow: NSShadow?) {
        let next = Style(font: font, color: color, lineHeight: height, shadowColor: shadow?.shadowColor,
                         shadowOffset: shadow?.shadowOffset, shadowRadius: shadow?.shadowBlurRadius)
        guard style != next || settledText != text else { return }
        let old = settledText
        let styleChanged = style != nil && style != next
        unmask()
        if styleChanged { wordTimings.removeAll() }
        previousText = old == text ? nil : old
        settledText = text
        style = next
        self.font = font; textColor = color
        styledCaption(self, text: text, height: height, shadow: shadow)
    }

    func settleWordMotion() {
        unmask()
        previousText = nil
        wordTimings.removeAll()
    }

    private func unmask() {
        cleanup?.cancel(); cleanup = nil
        if let original {
            if style?.lineHeight == nil && style?.shadowColor == nil {
                stringValue = original.string
            } else {
                attributedStringValue = original
            }
        }
        original = nil
        sprites.forEach { $0.removeFromSuperview() }
        sprites.removeAll()
        motionSize = nil
    }

    func updateWordMotion(_ flow: CaptionWordFlow, enabled: Bool, allowNew: Bool, baseline: String? = nil) {
        guard enabled, !isHidden, let settings = ThemePalette.shared.caption_motion else {
            settleWordMotion(); return
        }
        guard let previousText else {
            if let motionSize, motionSize != bounds.size { settleWordMotion() }
            return
        }
        self.previousText = nil
        guard allowNew else { settleWordMotion(); return }
        let words = CaptionWord.split(settledText, groupSize: flow.groupSize)
        let oldWords = CaptionWord.split(baseline ?? previousText, groupSize: flow.groupSize)
        let edits = CaptionWordChange.between(oldWords, words)
        let active = baseline == nil ? wordTimings : [:]
        let now = CACurrentMediaTime()
        var next: [Int: CaptionWordTiming] = [:]
        var fresh = 0
        for (index, edit) in edits.enumerated() {
            if case .unchanged(let oldIndex) = edit {
                if let timing = active[oldIndex], timing.start + timing.duration > now { next[index] = timing }
                continue
            }
            if words[index].text.allSatisfy(\.isWhitespace) { continue }
            let correction = edit == .replaced || flow == .correction
            let duration = (correction ? settings.correction_ms : settings.word_ms) / 1000
            let delay = correction ? 0 : flow.delay(fresh, count: words.count, settings: settings)
            next[index] = CaptionWordTiming(start: now + delay, duration: duration, correction: correction)
            if !correction { fresh += 1 }
        }
        wordTimings.removeAll()
        guard !next.isEmpty, bounds.width > 0, bounds.height > 0 else { return }
        installSprites(words, timings: next, settings: settings)
    }

    private func installSprites(_ words: [CaptionWord], timings: [Int: CaptionWordTiming], settings: CaptionMotionParameters) {
        guard let cell = cell as? NSTextFieldCell, let style else { return }
        let full = NSMutableAttributedString(attributedString: attributedStringValue)
        full.addAttributes([.font: style.font, .foregroundColor: style.color], range: NSRange(location: 0, length: full.length))
        let textBox = cell.drawingRect(forBounds: bounds)
        let manager = NSLayoutManager()
        let container = NSTextContainer(size: NSSize(width: textBox.width, height: .greatestFiniteMagnitude))
        container.lineFragmentPadding = 0
        container.lineBreakMode = .byWordWrapping
        let storage = NSTextStorage(attributedString: full)
        storage.addLayoutManager(manager); manager.addTextContainer(container)
        manager.ensureLayout(for: container)

        // Draw just the moving ink through the same AppKit cell as the settled label.
        // The fixed glyphs retain their layout and no filter is applied to the label or row.
        let animatedInk = NSMutableAttributedString(attributedString: full)
        Self.hideInk(animatedInk, range: NSRange(location: 0, length: full.length))
        let fixedInk = NSMutableAttributedString(attributedString: full)
        let viewBounds = bounds
        var regions: [(Int, NSRect)] = []
        for index in timings.keys.sorted() {
            let word = words[index]
            let glyphs = manager.glyphRange(forCharacterRange: word.range, actualCharacterRange: nil)
            let before = regions.count
            manager.enumerateLineFragments(forGlyphRange: glyphs) { _, _, _, line, _ in
                let fragment = NSIntersectionRange(line, glyphs)
                let rect = manager.boundingRect(forGlyphRange: fragment, in: container)
                    .offsetBy(dx: textBox.minX, dy: textBox.minY)
                    .intersection(viewBounds)
                if !rect.isEmpty { regions.append((index, rect)) }
            }
            guard regions.count != before else { continue }
            Self.hideInk(fixedInk, range: word.range)
            full.enumerateAttributes(in: word.range) { attributes, range, _ in
                animatedInk.setAttributes(attributes, range: range)
            }
        }
        guard !regions.isEmpty, let copy = cell.copy() as? NSTextFieldCell else { return }
        copy.attributedStringValue = animatedInk
        let backing = window?.backingScaleFactor ?? NSScreen.main?.backingScaleFactor ?? 1
        let slices = regions.map { index, rect in
            (index, CGRect(x: rect.minX * backing, y: rect.minY * backing,
                           width: rect.width * backing, height: rect.height * backing).integral)
        }
        let imageBounds = slices.reduce(CGRect.null) { $0.union($1.1) }
        guard let surface = CGContext(data: nil, width: Int(imageBounds.width), height: Int(imageBounds.height), bitsPerComponent: 8,
                                      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return }
        surface.translateBy(x: -imageBounds.minX, y: imageBounds.maxY)
        surface.scaleBy(x: backing, y: -backing)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: surface, flipped: true)
        effectiveAppearance.performAsCurrentDrawingAppearance { copy.drawInterior(withFrame: viewBounds, in: self) }
        NSGraphicsContext.restoreGraphicsState()
        guard let raster = surface.makeImage() else { return }

        CATransaction.begin()
        CATransaction.setDisableActions(true)
        for (index, pixels) in slices {
            let crop = pixels.offsetBy(dx: -imageBounds.minX, dy: -imageBounds.minY)
            guard let ink = raster.cropping(to: crop), let timing = timings[index] else { continue }
            let frame = NSRect(x: pixels.minX / backing, y: pixels.minY / backing,
                               width: pixels.width / backing, height: pixels.height / backing)
            addSprite(ink, frame: frame, scale: backing, timing: timing, settings: settings, fontSize: style.font.pointSize)
            wordTimings[index] = timing
        }
        CATransaction.commit()
        guard let lastEnd = wordTimings.values.map({ $0.start + $0.duration }).max() else { return }
        original = attributedStringValue
        attributedStringValue = fixedInk
        motionSize = bounds.size
        let work = DispatchWorkItem { [weak self] in self?.settleWordMotion() }
        cleanup = work
        DispatchQueue.main.asyncAfter(deadline: .now() + max(0, lastEnd - CACurrentMediaTime()), execute: work)
    }

    private static func hideInk(_ string: NSMutableAttributedString, range: NSRange) {
        string.addAttribute(.foregroundColor, value: NSColor.clear, range: range)
        string.removeAttribute(.shadow, range: range)
    }

    private func addSprite(_ image: CGImage, frame: NSRect, scale: CGFloat, timing: CaptionWordTiming,
                           settings: CaptionMotionParameters, fontSize: CGFloat) {
        let pad = timing.correction ? 0 : settings.blur_px * 2
        let sprite = NSView(frame: frame.insetBy(dx: -pad, dy: -pad))
        sprite.wantsLayer = true
        sprite.layerUsesCoreImageFilters = true
        addSubview(sprite)
        sprites.append(sprite)
        guard let layer = sprite.layer else { return }
        let ink = CALayer()
        ink.frame = CGRect(x: pad, y: pad, width: frame.width, height: frame.height)
        ink.contents = image
        ink.contentsScale = scale
        layer.addSublayer(ink)

        func effect(_ path: String, from: Double, to: Double) -> CABasicAnimation {
            let animation = CABasicAnimation(keyPath: path)
            animation.fromValue = from; animation.toValue = to
            animation.duration = timing.duration
            animation.timingFunction = CAMediaTimingFunction(name: .linear)
            return animation
        }
        let group = CAAnimationGroup()
        group.beginTime = layer.convertTime(timing.start, from: nil)
        group.duration = timing.duration
        let curve = timing.correction ? settings.correction_curve : settings.curve
        group.timingFunction = CAMediaTimingFunction(controlPoints: curve[0], curve[1], curve[2], curve[3])
        group.fillMode = .backwards
        var animations = [effect("opacity", from: 0, to: 1)]
        if !timing.correction {
            animations.append(effect("transform.translation.y", from: settings.rise_em * fontSize, to: 0))
            if let blur = CIFilter(name: "CIGaussianBlur") {
                blur.name = "wordBlur"
                blur.setValue(0, forKey: kCIInputRadiusKey)
                layer.filters = [blur]
                animations.append(effect("filters.wordBlur.inputRadius", from: settings.blur_px, to: 0))
            }
        }
        group.animations = animations
        layer.add(group, forKey: "captionWord")
    }
}

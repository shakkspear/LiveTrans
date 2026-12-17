import AppKit
import QuartzCore
@testable import TestOverlay

NSApplication.shared.setActivationPolicy(.prohibited)
let owner = OverlayController(Options())
owner.captionMotion = true
owner.connected = true
owner.fontSize = 26
owner.mode = 0
let canvas = SubtitleView(frame: NSRect(x: 0, y: 0, width: 360, height: 340))
canvas.reduceMotion = { false }
canvas.owner = owner
owner.canvas = canvas
let panel = SubtitlePanel(contentRect: canvas.bounds, styleMask: [.borderless, .nonactivatingPanel],
                          backing: .buffered, defer: true)
panel.contentView = canvas
owner.panel = panel
canvas.appearance = NSAppearance(named: .darkAqua)
canvas.layout()

func update(_ type: String, _ values: [String: Any], animate: Bool = true) {
    owner.transcript.accept(values.merging(["type": type]) { first, _ in first })
    canvas.render(animated: animate)
}
func images(in field: CaptionTextField) -> [CGImage] {
    field.subviews.compactMap { sprite in
        guard let contents = sprite.layer?.sublayers?.first?.contents,
              CFGetTypeID(contents as CFTypeRef) == CGImage.typeID else { return nil }
        return (contents as! CGImage)
    }
}
func hasInk(_ image: CGImage) -> Bool {
    let rep = NSBitmapImageRep(cgImage: image)
    return (0..<rep.pixelsHigh).contains { y in
        (0..<rep.pixelsWide).contains { x in (rep.colorAt(x: x, y: y)?.alphaComponent ?? 0) > 0.1 }
    }
}
func isMasked(_ field: CaptionTextField, at offset: Int) -> Bool {
    (field.attributedStringValue.attribute(.foregroundColor, at: offset, effectiveRange: nil) as? NSColor)?.alphaComponent == 0
}

let parameters = ThemePalette.shared.caption_motion!
let from = CaptionWord.split("one bad middle wrong end", groupSize: 1)
let to = CaptionWord.split("one good middle right end", groupSize: 1)
precondition(CaptionWordChange.between(from, to) == [.unchanged(0), .replaced, .unchanged(2), .replaced, .unchanged(4)])
let multilingual = "心血管 disease 以及📘测试。"
precondition(CaptionWord.split(multilingual, groupSize: 2).map(\.text).joined() == multilingual)

update("partial", ["text": "Heart pumps"])
precondition(canvas.live.wordTimings.keys.sorted() == [0, 1])
precondition(canvas.live.wordTimings[0]!.duration == parameters.word_ms / 1000)
precondition(abs(canvas.live.wordTimings[1]!.start - canvas.live.wordTimings[0]!.start - parameters.live_stagger_ms / 1000) < 0.0001)
precondition(images(in: canvas.live).count == 2 && images(in: canvas.live).allSatisfy(hasInk), "live word sprites must have pixels")
let firstTiming = canvas.live.wordTimings[0]
let firstSprite = canvas.live.subviews[0]
let animation = firstSprite.layer?.animation(forKey: "captionWord") as? CAAnimationGroup
let effects = animation?.animations?.compactMap { $0 as? CABasicAnimation } ?? []
precondition(effects.contains { $0.keyPath == "filters.wordBlur.inputRadius" && ($0.fromValue as? Double) == parameters.blur_px })
canvas.layout()
precondition(canvas.live.subviews[0] === firstSprite && canvas.live.wordTimings[0] == firstTiming)

update("partial", ["text": "Heart pumps blood through the lungs"])
precondition(canvas.live.wordTimings[0] == firstTiming, "existing word must keep its start time")
precondition(canvas.live.wordTimings[5] != nil && images(in: canvas.live).allSatisfy(hasInk))
update("final", ["id":"one", "en": "Heart pumps blood through the lungs"])
let row = canvas.rows["one"]!
precondition(row.en.wordTimings.isEmpty, "promoted partial must not replay")
update("en", ["id":"one", "en": "Heart sends blood through the lungs"])
precondition(row.en.wordTimings.keys.sorted() == [1] && row.en.wordTimings[1]?.correction == true)
precondition(row.en.wordTimings[1]!.duration == parameters.correction_ms / 1000)
precondition(!isMasked(row.en, at: 0) && isMasked(row.en, at: 8) && !isMasked(row.en, at: 14))
precondition(images(in: row.en).allSatisfy(hasInk))
update("translation", ["id":"one", "translation": "心脏将血液输送到肺部。"])
precondition(!row.zh.wordTimings.isEmpty && images(in: row.zh).allSatisfy(hasInk))
precondition(row.zh.wordTimings.values.allSatisfy { !$0.correction })
update("translation", ["id":"one", "translation": "心脏把血液输送到肺部。"])
precondition(row.zh.wordTimings.values.contains(where: { $0.correction }))
owner.fontSize = 29
canvas.render(animated: false)
precondition(row.en.wordTimings.isEmpty && row.zh.wordTimings.isEmpty && !isMasked(row.en, at: 8))
owner.mode = 2
canvas.render(animated: false)
owner.mode = 0
canvas.render(animated: false)
precondition(row.zh.wordTimings.isEmpty)

owner.applyDisplay(["overlay_caption_motion": false])
update("partial", ["text":"Animation switch off"])
precondition(!owner.captionMotion && canvas.live.wordTimings.isEmpty)
owner.applyDisplay(["overlay_caption_motion": true])
precondition(canvas.live.wordTimings.isEmpty)
canvas.reduceMotion = { true }
update("partial", ["text":"System requests reduced motion"])
precondition(canvas.live.wordTimings.isEmpty)
canvas.reduceMotion = { false }
update("partial", ["text":"System requests reduced motion now"])
precondition(canvas.live.wordTimings.keys.sorted() == [4])
update("partial", ["text":""], animate: false)

owner.handle(["type": "overlay_snapshot", "translation_only": false, "events": [
    ["type": "en", "id": "first", "en": "First historical sentence"],
    ["type": "en", "id": "last", "en": "Last historical sentence to keep"]
] as [[String: Any]]])
precondition(canvas.rows.values.allSatisfy { $0.en.wordTimings.isEmpty })
canvas.moveHistory(by: 45)
update("final", ["id":"new", "en": "New line during history review"])
precondition(canvas.historyID != nil && canvas.rows.values.allSatisfy { $0.en.wordTimings.isEmpty })
canvas.jumpToLatest()
precondition(canvas.rows["new"]?.en.wordTimings.isEmpty == true)
update("final", ["id":"fresh", "en": "New line after returning to live"])
let fresh = canvas.rows["fresh"]!
precondition(!fresh.en.wordTimings.isEmpty && images(in: fresh.en).allSatisfy(hasInk))
DispatchQueue.main.asyncAfter(deadline: .now() + 0.75) {
    precondition(fresh.en.wordTimings.isEmpty && fresh.en.subviews.isEmpty && !panel.isVisible,
                 "cleanup: \(fresh.en.wordTimings.keys.sorted()), child views: \(fresh.en.subviews.count)")
    print("Native word tiles, retained timing, targeted correction, replay/history/resize/mode, settings and Reduce Motion verified offscreen")
    exit(0)
}
dispatchMain()

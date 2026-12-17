import AppKit
@testable import TestOverlay

NSApplication.shared.setActivationPolicy(.prohibited)
let owner = OverlayController(Options())
owner.connected = true
owner.fontSize = 26
let canvas = SubtitleView(frame: NSRect(x: 0, y: 0, width: 900, height: 340))
canvas.owner = owner
owner.canvas = canvas
let panel = SubtitlePanel(contentRect: canvas.bounds, styleMask: [.borderless, .nonactivatingPanel],
                          backing: .buffered, defer: true)
owner.panel = panel
panel.contentView = canvas
canvas.appearance = NSAppearance(named: .darkAqua)

func pair(_ id: String, text: String = "The weather changes across the valley.") {
    owner.transcript.accept(["type": "final", "id": id, "en": text])
    owner.transcript.accept(["type": "translation", "id": id, "translation": "山谷各地的天气都会变化。"])
}

func save(_ view: NSView, _ name: String) throws {
    guard let output = ProcessInfo.processInfo.environment["LT_OVERLAY_RENDER_DIR"],
          let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
    view.cacheDisplay(in: view.bounds, to: bitmap)
    try bitmap.representation(using: .png, properties: [:])!.write(
        to: URL(fileURLWithPath: output).appendingPathComponent(name + ".png"))
}

pair("0", text: "The left ventricle pushes blood.")
owner.transcript.accept(["type": "translation", "id": "0", "translation": "左心室泵出血液。"])
owner.transcript.accept(["type": "partial", "text": "From there"])
canvas.layout()
try save(canvas, "flat-default")

canvas.setAppearance("light", text: "snow")
for level in [GlassLevel.clear, .standard, .frosted] {
    owner.applyDisplay(["overlay_style": "glass", "overlay_frost": level.rawValue])
    canvas.render(animated: false)
    let label = canvas.rows["0"]!.en
    let lightShadow = label.attributedStringValue.attribute(.shadow, at: 0, effectiveRange: nil) as? NSShadow
    // v0.4.4: light standard/frosted stay shadowless; clear gets a tight light rim for dark video.
    precondition(level == .clear ? lightShadow?.shadowBlurRadius == 1.5 : lightShadow == nil)
    let plate = canvas.subviews[0]
    precondition(plate !== canvas.viewport && canvas.viewport.superview === canvas)
    if level == .clear {
        precondition(type(of: plate) == NSView.self && canvas.glassLayers[0].layer!.backgroundColor!.alpha < 0.25)
    }
    canvas.setAppearance("dark", text: "snow")
    let ink = canvas.rows["0"]!.en.attributedStringValue
    let shadow = ink.attribute(.shadow, at: 0, effectiveRange: nil) as? NSShadow
    precondition(shadow?.shadowBlurRadius == (level == .clear ? 1.5 : 2))
    canvas.setAppearance("light", text: "snow")
}

owner.applyDisplay(["overlay_style": "glass", "overlay_frost": "clear", "original_font": "georgia",
                    "translation_font": "hiragino_sans_gb", "original_weight": 400, "original_line_height": 1.8,
                    "translation_line_height": 1.9, "translation_gap": 13, "sentence_gap": 30])
let row = canvas.rows["0"]!
let title = row.en.attributedStringValue
let translation = row.zh.attributedStringValue
precondition((title.attribute(.font, at: 0, effectiveRange: nil) as? NSFont)?.familyName == "Georgia")
precondition((title.attribute(.font, at: 0, effectiveRange: nil) as? NSFont)?.fontName == "Georgia")
precondition((translation.attribute(.font, at: 0, effectiveRange: nil) as? NSFont)?.familyName == "Hiragino Sans GB")
precondition((title.attribute(.paragraphStyle, at: 0, effectiveRange: nil) as? NSParagraphStyle)?.lineHeightMultiple == 1.8)
precondition((translation.attribute(.paragraphStyle, at: 0, effectiveRange: nil) as? NSParagraphStyle)?.lineHeightMultiple == 1.9)
precondition(row.zh.frame.minY - row.en.frame.maxY == 13 && row.frame.height - row.zh.frame.maxY == 30)
precondition(canvas.live.textColor!.alphaComponent < row.en.textColor!.alphaComponent)
print("glass/text: clear plate, light/dark shadows, Georgia regular, bilingual line height/gaps, partial opacity")

for i in 1..<1250 { pair(String(i)) }
canvas.render(animated: false)
precondition(owner.transcript.lines.count == 1250 && canvas.rows.count >= 2 && canvas.rows.count < 10)
let scroll = NSEvent(cgEvent: CGEvent(scrollWheelEvent2Source: nil, units: .pixel,
                                     wheelCount: 1, wheel1: 1500, wheel2: 0, wheel3: 0)!)!
panel.ignoresMouseEvents = true
canvas.scrollWheel(with: scroll)
precondition(canvas.historyID == nil)
panel.ignoresMouseEvents = false
canvas.scrollWheel(with: scroll)
let anchor = canvas.historyID!
let anchorFrame = canvas.rows[anchor]!.frame
pair("1250")
owner.transcript.accept(["type": "en", "id": "1250", "en": "Correction off screen."])
canvas.render(animated: false)
precondition(canvas.historyID == anchor && canvas.rows[anchor]!.frame == anchorFrame && canvas.rows["1250"] == nil)
precondition(canvas.rows.count < 10)
canvas.moveHistory(by: -1000000)
precondition(canvas.historyID == nil && canvas.rows["1250"] != nil)
canvas.moveHistory(by: 1000000)
precondition(canvas.rows["0"] != nil && canvas.rows.count < 10)
precondition(abs(canvas.rows["0"]!.frame.maxY - canvas.viewport.bounds.height) < 1)
let latestPoint = NSPoint(x: 751, y: 23)
let hit = canvas.hitTest(canvas.convert(latestPoint, to: canvas.superview))
precondition(hit is NSButton)
(hit as? NSButton)?.performClick(nil)
precondition(canvas.historyID == nil && canvas.rows["1250"] != nil)
precondition(canvas.hitTest(canvas.convert(latestPoint, to: canvas.superview)) === canvas)

owner.transcript = Transcript()
for i in 0..<4 { pair(String(i), text: "Words.") }
owner.fontSize = 16
canvas.render(animated: false)
canvas.moveHistory(by: 40)
precondition(canvas.rows["0"] != nil)
precondition(!panel.isVisible)
print("history: first of 1251, bounded views, stable anchor, bottom follow, capsule hit, short history, invisible panel")

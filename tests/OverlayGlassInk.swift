import AppKit
@testable import TestOverlay

// v0.4.4: glass captions use the class page colours; flat mode is untouched.
NSApplication.shared.setActivationPolicy(.prohibited)
let owner = OverlayController(Options())
owner.connected = true
owner.fontSize = 26
let canvas = SubtitleView(frame: NSRect(x: 0, y: 0, width: 900, height: 340))
canvas.owner = owner; owner.canvas = canvas
canvas.appearance = NSAppearance(named: .darkAqua)
for i in 0..<8 {
    owner.transcript.accept(["type": "final", "id": String(i), "en": "Sentence \(i) about the heart."])
    owner.transcript.accept(["type": "translation", "id": String(i), "translation": "关于心脏的第 \(i) 句。"])
}
owner.transcript.accept(["type": "partial", "text": "From there"])
canvas.layout()

func hex(_ color: NSColor?) -> String {
    let c = color!.usingColorSpace(.sRGB)!
    return String(format: "#%02x%02x%02x", Int(round(c.redComponent * 255)), Int(round(c.greenComponent * 255)), Int(round(c.blueComponent * 255)))
}
func ink(_ field: NSTextField) -> NSColor? {
    field.attributedStringValue.length > 0
        ? field.attributedStringValue.attribute(.foregroundColor, at: 0, effectiveRange: nil) as? NSColor : field.textColor
}
func pixels() -> Data {
    canvas.render(animated: false)
    let rep = canvas.bitmapImageRepForCachingDisplay(in: canvas.bounds)!
    canvas.cacheDisplay(in: canvas.bounds, to: rep)
    return rep.representation(using: .png, properties: [:])!
}
let latest = { canvas.rows["7"]! }

// Flat: a theme change elsewhere in the appearance never alters the flat captions.
let flat = pixels()
let flatEN = hex(ink(latest().en)), flatZH = hex(ink(latest().zh))
canvas.setInk(["accent": "sakura", "translation_color": "accent", "text_color": "custom", "text_color_custom": "#ff0000"])
precondition(pixels() == flat && hex(ink(latest().en)) == flatEN && hex(ink(latest().zh)) == flatZH)
canvas.setInk([:])

// Glass, default palette (amber, snow): original = text colour, translation = amber translation shade.
owner.applyDisplay(["overlay_style": "glass", "overlay_frost": "standard"])
precondition(hex(ink(latest().en)) == "#eef1f6" && hex(ink(latest().zh)) == "#f2c879", "\(hex(ink(latest().en))) \(hex(ink(latest().zh)))")
canvas.setAppearance("light", text: "snow")
precondition(hex(ink(latest().en)) == "#15171c" && hex(ink(latest().zh)) == "#734300")
// The live partial stays a little lighter but readable.
let live = ink(canvas.live)!
precondition(hex(live) == "#15171c" && live.alphaComponent >= 0.75 && live.alphaComponent < 1)

// The class page's appearance event drives the same colours (theme.json values).
owner.handle(["type": "appearance", "appearance": ["mode": "dark", "appearance": "dark", "text_color": "ivory",
                                                   "accent": "mist", "translation_color": "accent"]])
precondition(hex(ink(latest().en)) == "#f3ecdd" && hex(ink(latest().zh)) == "#a8ceff")
// "Translation follows text", a custom translation colour, a custom accent and a custom text colour.
canvas.setInk(["text_color": "ivory", "accent": "mist", "translation_color": "text"])
precondition(hex(ink(latest().zh)) == "#f3ecdd")
canvas.setInk(["text_color": "snow", "accent": "mist", "translation_color": "custom", "translation_color_custom": "#33cc99"])
precondition(hex(ink(latest().zh)) == "#33cc99")
canvas.setInk(["text_color": "custom", "text_color_custom": "#abcdef", "accent": "custom", "accent_custom": "#ff8800"])
precondition(hex(ink(latest().en)) == "#abcdef" && hex(ink(latest().zh)) == "#ff8800")

// History rows use the same colours.
canvas.moveHistory(by: 200)
precondition(canvas.historyID != nil)
let row = canvas.rows.values.first { !$0.isHidden }!
precondition(hex(ink(row.en)) == "#abcdef" && hex(ink(row.zh)) == "#ff8800")
canvas.jumpToLatest()

// Clear tier: a tight rim in both modes; standard/frosted keep the v0.4.3 shadows.
owner.applyDisplay(["overlay_style": "glass", "overlay_frost": "clear"])
let dark = latest().en.attributedStringValue.attribute(.shadow, at: 0, effectiveRange: nil) as! NSShadow
precondition(dark.shadowBlurRadius == 1.5 && dark.shadowOffset == .zero)
canvas.setAppearance("light", text: "snow")
let light = latest().zh.attributedStringValue.attribute(.shadow, at: 0, effectiveRange: nil) as! NSShadow
precondition(hex(light.shadowColor) == "#ffffff" && light.shadowBlurRadius == 1.5)
owner.applyDisplay(["overlay_style": "glass", "overlay_frost": "frosted"])
precondition(latest().en.attributedStringValue.attribute(.shadow, at: 0, effectiveRange: nil) == nil)

// Back to flat: byte-identical to before any glass or colour change.
owner.applyDisplay(["overlay_style": "flat"])
canvas.setAppearance("dark", text: "snow")
canvas.setInk([:])
precondition(pixels() == flat)
print("glass ink: theme original/translation colours, follow-text/custom, history, partial, clear rim, flat unchanged")

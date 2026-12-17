import AppKit
@testable import TestOverlay

NSApplication.shared.setActivationPolicy(.prohibited)
let owner = OverlayController(Options())
owner.connected = true
let canvas = SubtitleView(frame: NSRect(x: 0, y: 0, width: 440, height: 240))
canvas.owner = owner
owner.canvas = canvas
owner.transcript.accept(["type": "final", "id": "ko", "en": "This is a class caption."])
owner.transcript.accept(["type": "translation", "id": "ko", "translation": "강의 자막을 확인합니다.", "target": "ko-KR"])
func apply(_ value: Int) {
    owner.applyDisplay(["overlay_style": "glass", "overlay_glass": value,
                        "translation_font": "pingfang_sc", "translation_font_ko": "apple_myungjo"])
}
apply(0)
let layers = canvas.glassLayers
precondition(layers.map(\.alphaValue) == [1, 0, 0])
apply(25)
precondition(zip(canvas.glassLayers, layers).allSatisfy { $0 === $1 })
precondition(layers.map(\.alphaValue) == [0.5, 0.5, 0])
precondition(CaptionGlassMix(25).textBacking > CaptionGlassMix(2).textBacking)
apply(50)
precondition(layers.map(\.alphaValue) == [0, 1, 0])
apply(75)
precondition(layers.map(\.alphaValue) == [0, 1, 0.5])
apply(100)
precondition(layers.map(\.alphaValue) == [0, 1, 1])
for value in [0, 50, 100] { precondition(CaptionGlassMix(value).textBacking == 0) }
let label = canvas.rows["ko"]!.zh
precondition(label.font?.fontName == "AppleMyungjo" && label.fittingSize.width <= canvas.viewport.bounds.width)
precondition(UIStrings.systemLanguage("ko_KR") == "ko")
owner.handle(["type": "overlay_glass", "value": 33, "preview": true])
precondition(canvas.glassValue == 33)
owner.handle(["type": "overlay_glass", "value": 54, "preview": false])
precondition(canvas.glassValue == 54)
print("continuous blend, endpoint opacity, layer reuse, Korean caption font and live preview")

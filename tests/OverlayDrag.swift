import AppKit
@testable import TestOverlay

// v0.4.4 drag regression: replays mouseDown/dragged/up on an invisible, never-ordered panel.
NSApplication.shared.setActivationPolicy(.prohibited)
let owner = OverlayController(Options())
owner.connected = true
owner.fontSize = 26
let canvas = SubtitleView(frame: NSRect(x: 0, y: 0, width: 900, height: 340))
canvas.owner = owner
owner.canvas = canvas
let panel = SubtitlePanel(contentRect: NSRect(x: 300, y: 300, width: 900, height: 340),
                          styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: true)
owner.panel = panel
panel.contentView = canvas
canvas.appearance = NSAppearance(named: .darkAqua)
var held = false
var pointer = NSPoint(x: 700, y: 450)  // inside the panel (screen coordinates)
panel.mouseButtonDown = { held }
panel.pointerLocation = { pointer }
var drags: [NSEvent] = []
canvas.beginWindowDrag = { window, event in precondition(window === panel); drags.append(event) }
for i in 0..<6 {
    owner.transcript.accept(["type": "final", "id": String(i), "en": "Sentence number \(i) about the heart."])
    owner.transcript.accept(["type": "translation", "id": String(i), "translation": "关于心脏的第 \(i) 句。"])
}
canvas.layout()

func event(_ type: NSEvent.EventType, _ p: NSPoint) -> NSEvent {
    NSEvent.mouseEvent(with: type, location: p, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                       windowNumber: panel.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: 1)!
}

// Root cause: a key-capable panel spent the first press on becoming key. The captions now accept the
// first mouse; the capsule's buttons work on the first click without taking the keyboard.
precondition(panel.becomesKeyOnlyIfNeeded)
precondition(canvas.acceptsFirstMouse(for: nil) && canvas.needsPanelToBecomeKey)

// Interior press hands the drag to the window server, exactly once.
let frame = panel.frame
let inside = NSPoint(x: 450, y: 170)
held = true
canvas.mouseDown(with: event(.leftMouseDown, inside))
precondition(drags.count == 1 && canvas.resizing.isEmpty && canvas.isDraggingWindow)

// Captions keep updating during the drag without touching the window frame.
owner.transcript.accept(["type": "final", "id": "6", "en": "A new sentence arrives mid-drag."])
owner.transcript.accept(["type": "partial", "text": "and keeps"])
canvas.render(animated: true)
precondition(panel.frame == frame && canvas.rows["6"] != nil)

// A wheel event during the drag never scrolls the history.
let scroll = NSEvent(cgEvent: CGEvent(scrollWheelEvent2Source: nil, units: .pixel,
                                     wheelCount: 1, wheel1: 400, wheel2: 0, wheel3: 0)!)!
canvas.scrollWheel(with: scroll)
precondition(canvas.historyID == nil)

// AppKit reporting the pointer leaving mid-drag no longer drops hover/keyboard state (the old code
// ordered the key panel out here, cancelling the drag and flashing the window).
panel.allowsKey = true
pointer = NSPoint(x: 5000, y: 5000)
canvas.mouseExited(with: event(.mouseMoved, NSPoint(x: -20, y: -20)))
precondition(panel.allowsKey)
// Released outside: the pending check now releases the keyboard.
held = false
let released = Date().addingTimeInterval(1)
while panel.allowsKey && Date() < released { RunLoop.main.run(until: Date().addingTimeInterval(0.02)) }
precondition(!panel.allowsKey && !canvas.isDraggingWindow)
// A spurious exit while the pointer is still inside and the button is up is ignored.
panel.allowsKey = true
pointer = NSPoint(x: 700, y: 450)
canvas.mouseExited(with: event(.mouseMoved, inside))
precondition(panel.allowsKey)

// Edges still resize instead of dragging.
let right = NSPoint(x: canvas.bounds.maxX - 2, y: canvas.bounds.midY)
held = true
canvas.mouseDown(with: event(.leftMouseDown, right))
precondition(drags.count == 1 && canvas.resizing == [.right])
canvas.mouseDragged(with: event(.leftMouseDragged, NSPoint(x: right.x + 50, y: right.y)))
canvas.mouseUp(with: event(.leftMouseUp, NSPoint(x: right.x + 50, y: right.y)))
held = false
precondition(abs(panel.frame.width - frame.width - 50) < 0.5 && panel.frame.minX == frame.minX)
panel.setFrame(frame, display: false)

// Capsule: its buttons take the click (first mouse, no keyboard); its glass background drags.
canvas.hoverCapsule.owner = owner
canvas.hoverCapsule.build(dark: true, items: owner.capsuleItems)
canvas.layout()
canvas.hoverCapsule.show()
let lock = canvas.hoverCapsule.button("lock")!
let lockPoint = canvas.convert(NSPoint(x: lock.frame.midX, y: lock.frame.midY), from: lock.superview)
let button = canvas.hitTest(canvas.convert(lockPoint, to: canvas.superview))
precondition(button === lock && lock.acceptsFirstMouse(for: nil) && !lock.needsPanelToBecomeKey)
let rim = NSPoint(x: canvas.hoverCapsule.frame.minX + 1, y: canvas.hoverCapsule.frame.midY)
precondition(canvas.hitTest(canvas.convert(rim, to: canvas.superview)) === canvas)

// After the drag the wheel scrolls again.
canvas.scrollWheel(with: scroll)
precondition(canvas.historyID != nil)
canvas.jumpToLatest()
precondition(!panel.isVisible)
print("drag: first mouse, window-server drag, live updates, no scroll, deferred exit, edges resize")

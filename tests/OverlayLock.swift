import AppKit
@testable import TestOverlay

// v0.4.4 lock: hover capsule, click-through, unlock badge, menu, server actions and persistence.
// Runs with --probe, so the controller is invisible and uses in-memory settings.
NSApplication.shared.setActivationPolicy(.prohibited)
let suite = OverlayController.probeSettings
func clean() { for key in ["locked", "lockHintShown"] { suite.removeObject(forKey: key) } }
clean()
let ui = UIStrings.shared
let owner = OverlayController(Options())
precondition(!owner.locked)
owner.connected = true
owner.fontSize = 26
let panel = SubtitlePanel(contentRect: NSRect(x: 200, y: 200, width: 900, height: 340),
                          styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: true)
let canvas = SubtitleView(frame: NSRect(x: 0, y: 0, width: 900, height: 340))
canvas.owner = owner; owner.canvas = canvas; owner.panel = panel
panel.contentView = canvas
canvas.appearance = NSAppearance(named: .darkAqua)
var pointer = NSPoint(x: 600, y: 350)
panel.pointerLocation = { pointer }
panel.mouseButtonDown = { false }
var now: TimeInterval = 100
owner.clock = { now }
canvas.hoverCapsule.owner = owner
canvas.hoverCapsule.build(dark: true, items: owner.capsuleItems)
owner.buildMenu()
owner.transcript.accept(["type": "final", "id": "1", "en": "The left ventricle pushes blood."])
owner.transcript.accept(["type": "translation", "id": "1", "translation": "左心室泵出血液。"])
canvas.layout()
func spin(_ seconds: Double) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }

// Study actions and lock share the top-right capsule, with no size controls.
let capsule = canvas.hoverCapsule
precondition(capsule.button("recap")?.isEnabled == false)
precondition(capsule.button("recap")?.toolTip == ui.text("recap_no_key"))
precondition(capsule.buttons.count == 3 && capsule.buttons.last?.identifier?.rawValue == "lock")
precondition(capsule.frame.width == HoverCapsule.width(for: 3) && capsule.frame.maxX == canvas.bounds.width - 12, "capsule \(capsule.frame) canvas \(canvas.bounds)")
func labels(_ view: NSView) -> [NSTextField] { view.subviews.flatMap { ($0 as? NSTextField).map { [$0] } ?? labels($0) } }
precondition(labels(capsule).isEmpty && capsule.buttons.allSatisfy { $0.title.isEmpty && $0.image != nil }, "labels \(labels(capsule).map(\.stringValue)) titles \(capsule.buttons.map(\.title)) images \(capsule.buttons.map { $0.image != nil })")
precondition(capsule.buttons.last!.toolTip == ui.text("overlay_lock"))
// Three buttons fit the old 98 pt capsule and the lock stays rightmost.
capsule.build(dark: true, items: owner.capsuleItems)
precondition(capsule.buttons.count == 3 && capsule.frame.width == HoverCapsule.reservedWidth && HoverCapsule.reservedWidth == 98)
precondition(capsule.button("lock")!.frame.maxX == capsule.buttons.map(\.frame.maxX).max())
capsule.build(dark: true, items: owner.capsuleItems)
canvas.layout()

// Locking from the capsule: one click, then every event passes through.
capsule.show()
let lockButton = capsule.button("lock")!
let lockCenter = canvas.convert(NSPoint(x: lockButton.frame.midX, y: lockButton.frame.midY), from: lockButton.superview)
precondition(canvas.hitTest(canvas.convert(lockCenter, to: canvas.superview)) === lockButton)
panel.allowsKey = true
lockButton.performClick(nil)
precondition(owner.locked && panel.ignoresMouseEvents && !panel.allowsKey && suite.bool(forKey: "locked"))
precondition(owner.passItem.title == ui.text("overlay_unlock"))
precondition(canvas.hintText == ui.text("overlay_lock_hint") && suite.bool(forKey: "lockHintShown"))
spin(0.4)
precondition(capsule.isHidden)
// Locked: no history scrolling, no font shortcuts.
let scroll = NSEvent(cgEvent: CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1,
                                     wheel1: 400, wheel2: 0, wheel3: 0)!)!
canvas.scrollWheel(with: scroll)
precondition(canvas.historyID == nil)
// A new controller restores the lock from the same settings store.
precondition(OverlayController(Options()).locked)

// Unlock path a: hovering ~0.4 s shows the 28 pt badge over the lock button; leaving fades it.
owner.tickLockHover()
now += 0.3; owner.tickLockHover()
precondition(!owner.unlockShown)
now += 0.15; owner.tickLockHover()
precondition(owner.unlockShown, "badge after 0.45 s of hover")
let badge = owner.unlockPanel!
let lockOnScreen = panel.convertToScreen(lockButton.convert(lockButton.bounds, to: nil))
precondition(badge.frame.size == NSSize(width: 28, height: 28))
precondition(abs(badge.frame.midX - lockOnScreen.midX) <= 1 && abs(badge.frame.midY - lockOnScreen.midY) <= 1)
precondition(!badge.isVisible && !badge.canBecomeKey && panel.ignoresMouseEvents)  // invisible run; captions still pass clicks
precondition(badge.button.acceptsFirstMouse(for: nil) && badge.button.toolTip == ui.text("overlay_unlock"))
pointer = NSPoint(x: 50, y: 50)
now += 0.2; owner.tickLockHover()
precondition(owner.unlockShown)  // brief linger so the badge does not flicker at the edge
now += 0.4; owner.tickLockHover()
precondition(!owner.unlockShown)
// Back over the captions, then click the badge.
pointer = NSPoint(x: badge.frame.midX, y: badge.frame.midY)
owner.tickLockHover(); now += 0.5; owner.tickLockHover()
precondition(owner.unlockShown)
badge.button.performClick(nil)
precondition(!owner.locked && !panel.ignoresMouseEvents && !owner.unlockShown && !suite.bool(forKey: "locked"))
precondition(owner.passItem.title == ui.text("overlay_lock") && panel.allowsKey)
// Unlocked hovering never shows the badge.
now += 1; owner.tickLockHover()
precondition(!owner.unlockShown)

// The hint is one-off.
spin(3.8)
precondition(canvas.hintText == nil)
owner.setLocked(true)
precondition(canvas.hintText == nil)
owner.setLocked(false)

// Unlock path b: the menus send explicit lock/unlock; the v0.4.0 "passthrough" action toggles.
owner.handle(["type": "overlay_action", "action": "lock", "serial": 1])
precondition(owner.locked)
owner.handle(["type": "overlay_action", "action": "unlock", "serial": 2])
precondition(!owner.locked)
owner.handle(["type": "overlay_action", "action": "passthrough", "serial": 3])
precondition(owner.locked)
owner.handle(["type": "overlay_action", "action": "passthrough", "serial": 4])
precondition(!owner.locked && !panel.ignoresMouseEvents)
// The context menu item toggles too and shows the hot key.
owner.menu.performActionForItem(at: owner.menu.index(of: owner.passItem))
precondition(owner.locked && owner.passItem.keyEquivalent == "k"
             && owner.passItem.keyEquivalentModifierMask == [.control, .option])
owner.toggleLock()
precondition(!owner.locked)

let area = NSRect(x: 0, y: 0, width: 1280, height: 900)
let low = NSRect(x: 100, y: 100, width: 600, height: 220)
let high = NSRect(x: 100, y: 560, width: 600, height: 220)
precondition(RecapPanelController.placement(anchor: low, screen: area)!.minY > low.maxY)
precondition(RecapPanelController.placement(anchor: high, screen: area)!.maxY < high.minY)
precondition(!panel.isVisible && owner.unlockPanel?.isVisible != true)
clean()
print("lock: lookup and lock capsule, click-through, hover badge, menu/server paths, persistence, one-off hint")

// Opt-in event-driven verification; no activity without --qa.
import AppKit
import QuartzCore

final class VerificationHitView: NSView {
    var clicks = 0
    override var isOpaque: Bool { true }
    override func draw(_ dirtyRect: NSRect) { NSColor.darkGray.setFill(); bounds.fill() }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with event: NSEvent) { clicks += 1 }
}

final class OverlayVerification {
    unowned let owner: OverlayController
    let directory: URL
    var jobs: [DispatchWorkItem] = []
    var frontPID: pid_t = 0
    var underlay: SubtitlePanel?
    let hitView = VerificationHitView()
    var initialOverlayClicks = 0
    var captured = Set<String>()
    var disconnected = false
    var controlsStarted = false
    var controlIndex = 0
    init(owner: OverlayController, directory: String) { self.owner = owner; self.directory = URL(fileURLWithPath: directory) }
    func later(_ seconds: Double, _ body: @escaping () -> Void) {
        let job = DispatchWorkItem(qos: .userInteractive, flags: .enforceQoS, block: body); jobs.append(job)
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: job)
    }
    func select(_ action: Selector, tag: Int? = nil) {
        let menus = [owner.menu] + owner.menu.items.compactMap(\.submenu)
        for menu in menus {
            if let i = menu.items.firstIndex(where: { $0.action == action && (tag == nil || $0.tag == tag!) }) {
                guard menu.items[i].isEnabled else { owner.log("QA_FAIL disabled menu item"); return }
                owner.log("QA_MENU " + menu.items[i].title)
                menu.performActionForItem(at: i); return
            }
        }
        owner.log("QA_FAIL missing menu item")
    }
    func snapshot(_ name: String) {
        let info = (CGWindowListCopyWindowInfo([.optionIncludingWindow], CGWindowID(owner.panel.windowNumber)) as? [[String: Any]]) ?? []
        let ownWindows = ((CGWindowListCopyWindowInfo(.optionOnScreenOnly, kCGNullWindowID) as? [[String: Any]]) ?? []).filter { ($0[kCGWindowOwnerPID as String] as? Int) == Int(ProcessInfo.processInfo.processIdentifier) }
        let data: [String: Any] = [
            "name": name, "windowID": owner.panel.windowNumber, "cgWindows": info, "ownWindows": ownWindows,
            "styleMask": owner.panel.styleMask.rawValue,
            "borderless": !owner.panel.styleMask.contains(.titled),
            "nonactivating": owner.panel.styleMask.contains(.nonactivatingPanel),
            "collectionBehavior": owner.panel.collectionBehavior.rawValue,
            "allSpaces": owner.panel.collectionBehavior.contains(.canJoinAllSpaces),
            "fullScreenAuxiliary": owner.panel.collectionBehavior.contains(.fullScreenAuxiliary),
            "ignoresMouseEvents": owner.panel.ignoresMouseEvents,
            "backgroundOpacity": owner.backgroundOpacity, "fontSize": owner.fontSize,
            "ui_lang": owner.ui.lang, "menuTitles": owner.menu.items.map { $0.title },
            "mode": owner.mode, "connected": owner.connected, "paused": owner.paused,
            "lines": owner.transcript.lines.map { ["id": $0.id, "en": $0.en, "translation": $0.translation] },
            "partial": owner.transcript.partial, "statusLabel": owner.canvas.stateLabel.stringValue,
            "rowObjectIDs": owner.canvas.rows.mapValues { String(describing: ObjectIdentifier($0)) },
            "frontPID": NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0, "initialFrontPID": frontPID,
            "windowFrame": NSStringFromRect(owner.panel.frame), "contentFrame": NSStringFromRect(owner.panel.contentLayoutRect),
            "postEventAccess": CGPreflightPostEventAccess(), "overlayClicks": owner.overlayClicks, "underlayClicks": hitView.clicks,
            "savedFrame": owner.defaults.string(forKey: "frame") ?? "",
            "savedFontSize": owner.defaults.double(forKey: "fontSize"), "savedOpacity": owner.defaults.double(forKey: "opacity")
        ]
        do { try JSONSerialization.data(withJSONObject: data, options: [.prettyPrinted, .sortedKeys]).write(to: directory.appendingPathComponent(name + ".json")) }
        catch { owner.log("QA_FAIL snapshot " + error.localizedDescription) }
        owner.log("QA_SNAPSHOT " + name + " windowID=" + String(owner.panel.windowNumber))
    }
    func capture(_ name: String) {
        guard !captured.contains(name) else { return }; captured.insert(name)
        owner.canvas.render(animated: false)
        owner.canvas.layoutSubtreeIfNeeded(); owner.canvas.displayIfNeeded()
        owner.panel.displayIfNeeded(); CATransaction.flush()
        snapshot(name)
        let process = Process(); process.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
        process.arguments = ["-x", "-o", "-l", String(owner.panel.windowNumber), directory.appendingPathComponent(name + ".png").path]
        do {
            try process.run(); process.waitUntilExit()
            if process.terminationStatus != 0 { owner.log("QA_FAIL screenshot exit=" + String(process.terminationStatus)) }
        } catch { owner.log("QA_FAIL screenshot " + error.localizedDescription) }
    }
    func messageReceived(_ m: [String: Any]) {
        guard owner.replay == nil else { return }
        let kind = m["type"] as? String ?? "", id = m["id"] as? String ?? ""
        if !disconnected {
            if kind == "final" && id == "apple-1" { capture("01_final") }
            if kind == "en" && id == "apple-1" { capture("02_replaced") }
            if kind == "final" && id == "discard-me" { snapshot("03_before_discard") }
            if kind == "discard" { snapshot("04_discarded") }
            if kind == "partial" && (m["text"] as? String ?? "").hasPrefix("Every patient") { capture("05_bilingual_partial") }
            if kind == "state" && owner.paused { capture("06_paused_push") }
        }
    }
    func connectionChanged(_ online: Bool) {
        if !online && !disconnected { disconnected = true; capture("07_disconnected") }
    }
    func replayCommitted() {
        // The first /poll batch is also a complete-history replay; capture the
        // first visible final only after that batch commits atomically.
        if !disconnected && owner.transcript.lines.last?.id == "apple-1" && owner.transcript.lines.last?.en == "Today we discuss patient centred care." {
            capture("01_final")
        }
        if disconnected && !controlsStarted {
            controlsStarted = true; capture("08_reconnected")
            later(0.3) { self.nextControl() }
        }
    }
    func nextControl() {
        if controlIndex < 2 { select(#selector(OverlayController.togglePause)) }
        else if controlIndex < 2 + targets.count { select(#selector(OverlayController.setTarget(_:)), tag: controlIndex - 2) }
        else if controlIndex < 2 + targets.count + owner.ui.languageCodes.count {
            owner.sendControl(["action": "set_ui_lang", "ui_lang": owner.ui.languageCodes[controlIndex - 2 - targets.count]])
        } else { localMenuTests() }
    }
    func controlCompleted(_ success: Bool) {
        guard controlsStarted else { return }
        if !success { owner.log("QA_FAIL control"); return }
        if controlIndex == 0 { capture("09_paused_menu") }
        if controlIndex >= 2 + targets.count {
            snapshot("ui_" + owner.ui.languageCodes[controlIndex - 2 - targets.count])
        }
        controlIndex += 1
        later(0.2) { self.nextControl() }
    }
    func localMenuTests() {
        select(#selector(OverlayController.changeFont(_:)), tag: 2)
        select(#selector(OverlayController.changeOpacity(_:)), tag: 40); capture("10_opacity")
        select(#selector(OverlayController.changeMode(_:)), tag: 1); capture("11_chinese_only")
        select(#selector(OverlayController.changeMode(_:)), tag: 2); capture("12_english_only")
        select(#selector(OverlayController.changeMode(_:)), tag: 0)
        select(#selector(OverlayController.changeOpacity(_:)), tag: 78)
        pointerTests()
    }
    func testClick() {
        guard CGPreflightPostEventAccess(), let underlay, underlay.isVisible else { owner.log("QA_POINTER_SKIPPED: no event posting access"); return }
        guard let list = CGWindowListCopyWindowInfo([.optionIncludingWindow], CGWindowID(owner.panel.windowNumber)) as? [[String: Any]],
              let b = list.first?[kCGWindowBounds as String] as? [String: CGFloat],
              let x = b["X"], let y = b["Y"], let w = b["Width"], let h = b["Height"] else { return }
        let point = CGPoint(x: x + w / 2, y: y + h / 2)
        // Down/up are queued together, with no cursor move and no tracking-loop timer.
        for type in [CGEventType.leftMouseDown, .leftMouseUp] {
            let event = CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: point, mouseButton: .left)
            event?.setIntegerValueField(.eventSourceUserData, value: 0x4C545141)
            event?.post(tap: .cghidEventTap)
        }
        owner.log("QA_POINTER_POST x=" + String(Double(point.x)) + " y=" + String(Double(point.y)))
    }
    func pointerTests() {
        owner.panel.ignoresMouseEvents = false; owner.refreshMenu()
        owner.panel.setFrame(NSRect(x: 90, y: 150, width: 880, height: 340), display: true)
        initialOverlayClicks = owner.overlayClicks
        let panel = SubtitlePanel(contentRect: owner.panel.frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.isOpaque = true; panel.backgroundColor = .darkGray; panel.hasShadow = false
        panel.isFloatingPanel = true; panel.level = NSWindow.Level(rawValue: owner.panel.level.rawValue - 1)
        panel.hidesOnDeactivate = false; panel.contentView = hitView
        panel.collectionBehavior = owner.panel.collectionBehavior
        panel.orderFrontRegardless(); underlay = panel
        select(#selector(OverlayController.togglePassthrough))
        later(0.6) { self.testClick() }
        later(1.5) {
            self.snapshot("13_passthrough_on")
            self.select(#selector(OverlayController.togglePassthrough))
            self.later(0.6) { self.testClick() }
            self.later(1.5) {
                self.snapshot("14_passthrough_off")
                self.owner.log("QA_POINTER_RESULT underlayClicks=" + String(self.hitView.clicks) + " overlayDelta=" + String(self.owner.overlayClicks - self.initialOverlayClicks))
                self.underlay?.orderOut(nil); self.underlay = nil; self.owner.panel.ignoresMouseEvents = true
                self.owner.panel.setFrame(NSRect(x: 110, y: 170, width: 840, height: 320), display: true)
                self.owner.saveFrame(); self.capture("15_resized")
                self.owner.log("QA_ACTIONS_COMPLETE; idle CPU can now be sampled")
                if ProcessInfo.processInfo.environment["LIVETRANS_QA_POINTER_ONLY"] == "1" { self.select(#selector(OverlayController.quit)) }
            }
        }
    }
    func start() {
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        owner.panel.ignoresMouseEvents = true; owner.refreshMenu()
        frontPID = NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0
        owner.log("QA_START pid=" + String(ProcessInfo.processInfo.processIdentifier) + " frontPID=" + String(frontPID))
        capture("00_waiting")
        if ProcessInfo.processInfo.environment["LIVETRANS_QA_POINTER_ONLY"] == "1" { later(1) { self.pointerTests() }; return }
        later(78) { self.select(#selector(OverlayController.quit)) }
    }
    func stop() { jobs.forEach { $0.cancel() } }
}

import Carbon
import Foundation

enum StudyShortcut: UInt32, CaseIterable {
    case lookup = 1, one, three, five

    var preference: String {
        switch self {
        case .lookup: "hotkey_lookup"
        case .one: "hotkey_recap_1"
        case .three: "hotkey_recap_3"
        case .five: "hotkey_recap_5"
        }
    }

    var keyCode: UInt32 {
        switch self {
        case .lookup: UInt32(kVK_ANSI_L)
        case .one: UInt32(kVK_ANSI_1)
        case .three: UInt32(kVK_ANSI_3)
        case .five: UInt32(kVK_ANSI_5)
        }
    }

    var minutes: Int? {
        switch self {
        case .lookup: nil
        case .one: 1
        case .three: 3
        case .five: 5
        }
    }
}

final class StudyShortcuts {
    typealias Register = (StudyShortcut) -> (() -> Void)?
    private let register: Register
    private let action: (StudyShortcut) -> Void
    private var handler: EventHandlerRef?
    private static let signature: OSType = 0x4C545354  // 'LTST'
    private var registered: [StudyShortcut: () -> Void] = [:]
    private var requested: Set<StudyShortcut> = []
    private(set) var occupied: Set<StudyShortcut> = []

    init(action: @escaping (StudyShortcut) -> Void, register: Register? = nil) {
        self.action = action
        self.register = register ?? Self.registerCarbon
        if register == nil {
            var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
            InstallEventHandler(GetApplicationEventTarget(), { _, event, context in
                guard let context else { return OSStatus(eventNotHandledErr) }
                var identifier = EventHotKeyID()
                let result = GetEventParameter(event, EventParamName(kEventParamDirectObject),
                    EventParamType(typeEventHotKeyID), nil, MemoryLayout<EventHotKeyID>.size, nil, &identifier)
                guard result == noErr, identifier.signature == StudyShortcuts.signature,
                      let shortcut = StudyShortcut(rawValue: identifier.id) else { return OSStatus(eventNotHandledErr) }
                let owner = Unmanaged<StudyShortcuts>.fromOpaque(context).takeUnretainedValue()
                DispatchQueue.main.async { [weak owner] in owner?.fire(shortcut) }
                return noErr
            }, 1, &spec, Unmanaged.passUnretained(self).toOpaque(), &handler)
        }
    }

    private static func registerCarbon(_ shortcut: StudyShortcut) -> (() -> Void)? {
        var reference: EventHotKeyRef?
        let result = RegisterEventHotKey(shortcut.keyCode, UInt32(controlKey | optionKey),
                                        EventHotKeyID(signature: signature, id: shortcut.rawValue),
                                        GetApplicationEventTarget(), 0, &reference)
        guard result == noErr, let reference else { return nil }
        return { UnregisterEventHotKey(reference) }
    }

    func update(_ values: [String: Any]) {
        for shortcut in StudyShortcut.allCases {
            guard let enable = values[shortcut.preference] as? Bool else { continue }
            if enable && requested.insert(shortcut).inserted {
                if let cancel = register(shortcut) { registered[shortcut] = cancel }
                else { occupied.insert(shortcut) }
            } else if !enable {
                requested.remove(shortcut)
                occupied.remove(shortcut)
                registered.removeValue(forKey: shortcut)?()
            }
        }
    }

    var failures: [String] { occupied.map(\.preference).sorted() }

    func fire(_ shortcut: StudyShortcut) {
        if registered[shortcut] != nil { action(shortcut) }
    }

    deinit {
        registered.values.forEach { $0() }
        if let handler { RemoveEventHandler(handler) }
    }
}

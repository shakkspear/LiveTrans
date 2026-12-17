import Foundation

@main struct TestStudyShortcuts {
    static func main() {
        var attempts: [StudyShortcut] = []
        var cancelled: [StudyShortcut] = []
        var fired: [StudyShortcut] = []
        var inUse = true
        let shortcuts = StudyShortcuts(action: { fired.append($0) }, register: { shortcut in
            attempts.append(shortcut)
            if shortcut == .three && inUse { return nil }
            return { cancelled.append(shortcut) }
        })
        let all = Dictionary(uniqueKeysWithValues: StudyShortcut.allCases.map { ($0.preference, true as Any) })
        shortcuts.update(all)
        shortcuts.update(all)
        precondition(attempts == [.lookup, .one, .three, .five])
        precondition(shortcuts.failures == [StudyShortcut.three.preference])
        StudyShortcut.allCases.forEach(shortcuts.fire)
        precondition(fired == [.lookup, .one, .five])
        shortcuts.update([StudyShortcut.lookup.preference: false, StudyShortcut.three.preference: false])
        precondition(cancelled == [.lookup] && shortcuts.failures.isEmpty)
        inUse = false
        shortcuts.update([StudyShortcut.three.preference: true])
        shortcuts.fire(.lookup)
        shortcuts.fire(.three)
        precondition(fired == [.lookup, .one, .five, .three])
        precondition(StudyShortcut.allCases.compactMap(\.minutes) == [1, 3, 5])
        print("Carbon registration, conflict, dispatch and unregistration tested by injection")
    }
}

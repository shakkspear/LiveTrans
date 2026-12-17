import AppKit

final class UIStrings {
    static let shared = UIStrings()
    let catalog: [String: Any]
    let languageCodes = ["zh-Hans", "zh-Hant-TW", "zh-Hant-HK", "en", "fr", "es", "ko"]
    let targetCodes = ["zh-Hans", "zh-Hant-TW", "yue-HK", "yue-CN", "fr-FR", "fr-CA", "es", "es-419", "ko-KR", "ja-JP", "en"]
    var lang: String
    init() {
        let here = URL(fileURLWithPath: CommandLine.arguments[0]).standardizedFileURL.deletingLastPathComponent()
        var paths = [Bundle.main.resourceURL?.appendingPathComponent("i18n.json"), here.appendingPathComponent("i18n.json"), here.deletingLastPathComponent().appendingPathComponent("i18n.json")].compactMap { $0 }
        if let path = ProcessInfo.processInfo.environment["LIVETRANS_I18N"] { paths.insert(URL(fileURLWithPath: path), at: 0) }
        if let data = paths.compactMap({ try? Data(contentsOf: $0) }).first,
           let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any], json["strings"] is [String: [String: String]] {
            catalog = json
        } else {
            // v0.4.1: a build without its resources (a stray helper, a damaged bundle) must still start: use English.
            catalog = ["strings": ["en": Self.builtInEnglish], "languages": ["en": "English"]]
        }
        lang = Self.systemLanguage(Locale.preferredLanguages.first ?? "en")
        if let custom = ProcessInfo.processInfo.environment["LIVETRANS_UI_LANG"], languageCodes.contains(custom) { lang = custom }
    }
    static func systemLanguage(_ value: String) -> String {
        let code = value.replacingOccurrences(of: "_", with: "-").lowercased()
        if code.hasPrefix("zh") {
            if code.hasPrefix("zh-hant-tw") || code.hasPrefix("zh-tw") { return "zh-Hant-TW" }
            if ["zh-hant-hk", "zh-hk", "zh-mo", "zh-hant-mo"].contains(where: { code.hasPrefix($0) }) { return "zh-Hant-HK" }
            return "zh-Hans"
        }
        if code.hasPrefix("fr") { return "fr" }; if code.hasPrefix("es") { return "es" }; if code.split(separator: "-").first == "ko" { return "ko" }; return "en"
    }
    static let builtInEnglish: [String: String] = [
        "app_title": "LiveTrans",
        "starting": "Starting…",
        "backend_failed": "The background service didn’t start. Quit and reopen the app; if that doesn’t help, run 安装.command again.",
        "backend_stopped": "The background service stopped. Quit and reopen the app.",
        "cancel": "Cancel",
        "quit_confirm_title": "A class is in progress",
        "quit_confirm_body": "Quitting now will end the class and save the record first.",
        "quit_confirm_button": "End Class and Quit",
        "menu_about": "About {app}",
        "menu_settings": "Settings…",
        "menu_hide": "Hide {app}",
        "menu_hide_others": "Hide Others",
        "menu_show_all": "Show All",
        "menu_quit": "Quit {app}",
        "menu_edit": "Edit",
        "menu_undo": "Undo",
        "menu_redo": "Redo",
        "menu_cut": "Cut",
        "menu_copy": "Copy",
        "menu_paste": "Paste",
        "menu_select_all": "Select All",
        "menu_go": "Go",
        "menu_window": "Window",
        "menu_minimize": "Minimize",
        "menu_zoom": "Zoom",
        "menu_close": "Close Window",
        "overlay_title": "Live captions",
    ]
    func text(_ key: String, _ values: [String: String] = [:]) -> String {
        let strings = catalog["strings"] as? [String: [String: String]] ?? ["en": Self.builtInEnglish]
        // A missing translation falls back to English, then to the key itself; the App never crashes over a string.
        guard var result = strings[lang]?[key] ?? strings["en"]?[key] else { return key }
        for (name, value) in values { result = result.replacingOccurrences(of: "{\(name)}", with: value) }
        return result
    }
    func font(size: CGFloat, weight: NSFont.Weight = .regular) -> NSFont {
        let face = weight.rawValue >= NSFont.Weight.semibold.rawValue ? "AppleSDGothicNeo-SemiBold" : "AppleSDGothicNeo-Regular"
        if lang == "ko", let font = NSFont(name: face, size: size) { return font }
        return .systemFont(ofSize: size, weight: weight)
    }
    var targets: [(String, String)] { let names = catalog["targets"] as? [String: String] ?? [:]; return targetCodes.map { ($0, names[$0] ?? $0) } }
    var languages: [(String, String)] {
        let names = catalog["languages"] as? [String: String] ?? [:]
        return languageCodes.filter { names[$0] != nil }.map { ($0, names[$0]!) }
    }
}

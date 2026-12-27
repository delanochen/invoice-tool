import Foundation
import LocalAuthentication

enum AppLanguagePreference: String, CaseIterable, Identifiable {
    case auto
    case zhHans = "zh-Hans"
    case en
    case es

    var id: String { rawValue }

    var menuLabel: String {
        switch self {
        case .auto: return L10n.t("language.auto")
        case .zhHans: return "中文"
        case .en: return "English"
        case .es: return "Español"
        }
    }
}

enum L10n {
    static let preferenceKey = "appLanguagePreference"
    static let webLanguageKey = "appWebLanguage"

    static var preference: AppLanguagePreference {
        get {
            let raw = UserDefaults.standard.string(forKey: preferenceKey) ?? AppLanguagePreference.auto.rawValue
            return AppLanguagePreference(rawValue: raw) ?? .auto
        }
        set {
            UserDefaults.standard.set(newValue.rawValue, forKey: preferenceKey)
        }
    }

    static var storedWebLanguage: String {
        get { UserDefaults.standard.string(forKey: webLanguageKey) ?? "" }
        set { UserDefaults.standard.set(newValue, forKey: webLanguageKey) }
    }

    static var resolvedCode: String {
        if let mapped = mapLanguage(storedWebLanguage) { return mapped }
        return systemCode
    }

    static var systemCode: String {
        mapLanguage(Locale.preferredLanguages.first ?? "en") ?? "en"
    }

    static var pwaCode: String {
        switch resolvedCode {
        case "zh-Hans": return "zh-CN"
        case "es": return "es"
        default: return "en"
        }
    }

    static var acceptLanguage: String {
        switch resolvedCode {
        case "zh-Hans": return "zh-CN,zh-Hans;q=0.9,en;q=0.6"
        case "es": return "es,es-ES;q=0.9,en;q=0.6"
        default: return "en,en-US;q=0.9"
        }
    }

    static var locale: Locale { Locale(identifier: resolvedCode) }

    static func t(_ key: String) -> String {
        let language = resolvedCode
        if let path = Bundle.main.path(forResource: language, ofType: "lproj"),
           let bundle = Bundle(path: path) {
            let value = bundle.localizedString(forKey: key, value: key, table: nil)
            if value != key { return value }
        }
        return String(localized: String.LocalizationValue(key), locale: locale)
    }

    static func mapLanguage(_ raw: String) -> String? {
        let value = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if value.isEmpty { return nil }
        if value.hasPrefix("zh") { return "zh-Hans" }
        if value.hasPrefix("es") { return "es" }
        if value.hasPrefix("en") { return "en" }
        return nil
    }

    static var biometricUnlockTitle: String {
        let context = LAContext()
        _ = context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil)
        switch context.biometryType {
        case .touchID: return t("unlock.touchid")
        case .faceID: return t("unlock.faceid")
        default: return t("unlock.biometrics")
        }
    }
}

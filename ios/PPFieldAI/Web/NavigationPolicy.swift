import Foundation

enum NavigationPolicy {
    static func isInternal(_ url: URL, baseURL: URL?) -> Bool {
        guard let scheme = url.scheme?.lowercased() else { return false }
        if ["tel", "mailto", "maps", "sms"].contains(scheme) { return false }
        if ["http", "https"].contains(scheme) {
            guard let host = url.host, let baseHost = baseURL?.host else { return false }
            return host.caseInsensitiveCompare(baseHost) == .orderedSame
        }
        return url.isFileURL
    }

    static func shouldOpenExternally(_ url: URL) -> Bool {
        ["tel", "mailto", "maps", "sms"].contains(url.scheme?.lowercased() ?? "")
    }

    static func isCompanyOverview(_ url: URL) -> Bool {
        let path = url.path
        return path == "/" || path == "/workspace" || path.hasPrefix("/workspace/")
    }

    static func staysInFieldApp(_ url: URL) -> Bool {
        let path = url.path
        if path == "/login" || path.hasPrefix("/login/") { return true }
        if path == "/logout" || path.hasPrefix("/logout") { return true }
        if path == "/language" || path.hasPrefix("/language/") { return true }
        if path == "/field" || path.hasPrefix("/field/") { return true }
        if path.hasPrefix("/static/") { return true }
        if path.hasPrefix("/api/field/") { return true }
        return false
    }

    static func isBlank(_ url: URL) -> Bool {
        let scheme = url.scheme?.lowercased() ?? ""
        return scheme == "about" || scheme.isEmpty
    }

    static func httpsUpgrade(_ url: URL, baseURL: URL?) -> URL? {
        guard url.scheme?.lowercased() == "http",
              baseURL?.scheme?.lowercased() == "https",
              let host = url.host,
              let baseHost = baseURL?.host,
              host.caseInsensitiveCompare(baseHost) == .orderedSame
        else { return nil }
        var parts = URLComponents(url: url, resolvingAgainstBaseURL: false)
        parts?.scheme = "https"
        return parts?.url
    }

    static func fieldURL(path: String, baseURL: URL) -> URL {
        var normalized = path
        if normalized == "/field" {
            normalized = "/field/"
        } else if normalized.hasPrefix("/field#") || normalized.hasPrefix("/field?") {
            normalized = "/field/" + String(normalized.dropFirst("/field".count))
        }
        return URL(string: normalized, relativeTo: baseURL) ?? baseURL.appendingPathComponent("field/")
    }
}

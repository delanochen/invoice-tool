import Foundation
import WebKit

struct FieldSession: Codable {
    struct User: Codable {
        let id: Int
        let name: String
    }

    let user: User
    let csrf: String
    let can_capture: Bool
    let distance_limit: Int
    let version: String
}

enum SessionClientError: LocalizedError {
    case invalidServer
    case network
    case credentials
    case inactive

    var errorDescription: String? {
        switch self {
        case .invalidServer: return L10n.t("login.error.server")
        case .network: return L10n.t("login.error.network")
        case .credentials, .inactive: return L10n.t("login.error.credentials")
        }
    }
}

final class SessionClient {
    static let shared = SessionClient()

    private(set) var baseURL: URL?
    private(set) var csrf: String = ""
    private(set) var userId: Int?
    private(set) var userName: String = ""
    private(set) var canCapture = false
    private(set) var distanceLimit = 500

    private lazy var session: URLSession = {
        let config = URLSessionConfiguration.default
        config.httpCookieStorage = HTTPCookieStorage.shared
        config.httpCookieAcceptPolicy = .always
        config.httpShouldSetCookies = true
        config.waitsForConnectivity = true
        return URLSession(configuration: config)
    }()

    func configure(server: String) throws -> URL {
        var value = server.trimmingCharacters(in: .whitespacesAndNewlines)
        if !value.contains("://") { value = "https://" + value }
        guard let url = URL(string: value), let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme), url.host != nil else {
            throw SessionClientError.invalidServer
        }
        baseURL = url
        UserDefaults.standard.set(url.absoluteString.trimmingCharacters(in: CharacterSet(charactersIn: "/")), forKey: "serverURL")
        return url
    }

    func restoreSavedServer() {
        if let saved = UserDefaults.standard.string(forKey: "serverURL") {
            baseURL = URL(string: saved)
        }
        csrf = KeychainStore.get("csrf") ?? ""
        restoreCookies()
    }

    func login(email: String, password: String, rememberSecret: Bool) async throws -> FieldSession {
        guard let baseURL else { throw SessionClientError.invalidServer }
        var request = URLRequest(url: baseURL.appendingPathComponent("login"))
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        request.setValue(L10n.acceptLanguage, forHTTPHeaderField: "Accept-Language")
        let body = "email=\(urlEncode(email))&password=\(urlEncode(password))"
        request.httpBody = Data(body.utf8)
        let (_, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw SessionClientError.network }
        if http.statusCode >= 500 { throw SessionClientError.network }
        persistCookies()
        do {
            let field = try await fetchSession()
            KeychainStore.set(email, account: "email")
            if rememberSecret { KeychainStore.set(password, account: "password") }
            return field
        } catch {
            throw SessionClientError.credentials
        }
    }

    func fetchSession() async throws -> FieldSession {
        guard let baseURL else { throw SessionClientError.invalidServer }
        var request = URLRequest(url: baseURL.appendingPathComponent("api/field/session"))
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.setValue(L10n.acceptLanguage, forHTTPHeaderField: "Accept-Language")
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw SessionClientError.network }
        if http.statusCode == 401 || http.statusCode == 403 { throw SessionClientError.credentials }
        guard http.statusCode == 200 else { throw SessionClientError.network }
        let decoded = try JSONDecoder().decode(FieldSession.self, from: data)
        csrf = decoded.csrf
        userId = decoded.user.id
        userName = decoded.user.name
        canCapture = decoded.can_capture
        distanceLimit = decoded.distance_limit
        KeychainStore.set(decoded.csrf, account: "csrf")
        persistCookies()
        return decoded
    }

    func logout() async {
        if let baseURL {
            _ = try? await session.data(from: baseURL.appendingPathComponent("logout"))
        }
        HTTPCookieStorage.shared.cookies?.forEach { HTTPCookieStorage.shared.deleteCookie($0) }
        KeychainStore.clearSession()
        csrf = ""
        userId = nil
        userName = ""
        await WKWebsiteDataStore.default().removeData(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes(), modifiedSince: .distantPast)
    }

    func authorizedRequest(path: String, method: String = "GET") throws -> URLRequest {
        guard let baseURL else { throw SessionClientError.invalidServer }
        let url = URL(string: path, relativeTo: baseURL) ?? baseURL.appendingPathComponent(path)
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue(L10n.acceptLanguage, forHTTPHeaderField: "Accept-Language")
        if method != "GET" {
            request.setValue(csrf, forHTTPHeaderField: "X-Field-Token")
        }
        return request
    }

    func switchLanguage(_ language: String) async {
        guard let baseURL else { return }
        var request = URLRequest(url: baseURL.appendingPathComponent("language"))
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        request.setValue(L10n.acceptLanguage, forHTTPHeaderField: "Accept-Language")
        let next = "/field/"
        request.httpBody = Data("language=\(urlEncode(language))&next=\(urlEncode(next))".utf8)
        _ = try? await session.data(for: request)
        persistCookies()
    }

    func syncCookiesToWebView(_ store: WKHTTPCookieStore) async {
        persistCookies()
        for cookie in HTTPCookieStorage.shared.cookies ?? [] {
            await store.setCookie(cookie)
        }
    }

    private func persistCookies() {
        guard let cookies = HTTPCookieStorage.shared.cookies, !cookies.isEmpty else { return }
        let properties = cookies.compactMap { $0.properties }
        if let data = try? NSKeyedArchiver.archivedData(withRootObject: properties, requiringSecureCoding: false),
           let encoded = String(data: data, encoding: .isoLatin1) {
            KeychainStore.set(encoded, account: "sessionCookie")
        }
    }

    private func restoreCookies() {
        guard let encoded = KeychainStore.get("sessionCookie"),
              let data = encoded.data(using: .isoLatin1),
              let properties = try? NSKeyedUnarchiver.unarchivedObject(ofClasses: [NSArray.self, NSDictionary.self, NSString.self, NSNumber.self, NSDate.self], from: data) as? [[HTTPCookiePropertyKey: Any]]
        else { return }
        for item in properties {
            if let cookie = HTTPCookie(properties: item) {
                HTTPCookieStorage.shared.setCookie(cookie)
            }
        }
    }

    private func urlEncode(_ value: String) -> String {
        value.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed.subtracting(CharacterSet(charactersIn: "&+="))) ?? value
    }
}

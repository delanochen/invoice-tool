import Foundation
import SwiftUI
import WebKit

enum AppPhase {
    case login
    case unlock
    case ready
}

@MainActor
final class AppModel: ObservableObject {
    @Published var phase: AppPhase = .login
    @Published var errorMessage: String?
    @Published var selectedTab = 0
    @Published var cameraPresented = false
    @Published var albumPresented = false
    @Published var cameraTitle = ""
    @Published var cameraTags: [CameraTag] = []
    @Published var webLanguage = Locale.preferredLanguages.first ?? "en"
    @Published var languageRevision = 0
    @Published var loadingTabs: Set<Int> = []
    @Published var webDetailOpen = false

    weak var webView: WKWebView?
    private var cameraContinuation: CheckedContinuation<[CameraCaptureResult], Never>?

    var resolvedLanguage: String { L10n.resolvedCode }

    func localized(_ key: String) -> String {
        L10n.t(key)
    }

    func applyWebLanguage(_ language: String) {
        let trimmed = language.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        let previous = L10n.resolvedCode
        L10n.storedWebLanguage = trimmed
        webLanguage = trimmed
        if L10n.resolvedCode != previous || languageRevision == 0 {
            languageRevision += 1
        }
    }

    init() {
        SessionClient.shared.restoreSavedServer()
        BackgroundUploader.shared.restore()
        if KeychainStore.get("sessionCookie") != nil, SessionClient.shared.baseURL != nil {
            phase = BiometricLock.canEvaluate ? .unlock : .ready
        }
    }

    func login(server: String, email: String, password: String) async {
        errorMessage = nil
        do {
            _ = try SessionClient.shared.configure(server: server)
            _ = try await SessionClient.shared.login(email: email, password: password, rememberSecret: true)
            phase = .ready
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func unlockWithBiometrics() async {
        let ok = await BiometricLock.unlock(reason: L10n.t("unlock.title"))
        if ok {
            do {
                _ = try await SessionClient.shared.fetchSession()
                phase = .ready
            } catch {
                if let email = KeychainStore.get("email"), let password = KeychainStore.get("password") {
                    await login(server: UserDefaults.standard.string(forKey: "serverURL") ?? "", email: email, password: password)
                } else {
                    phase = .login
                }
            }
        }
    }

    func requirePasswordLogin() {
        phase = .login
    }

    func logout() async {
        await SessionClient.shared.logout()
        phase = .login
    }

    @discardableResult
    func load(path: String, in webView: WKWebView) async -> Bool {
        guard let base = SessionClient.shared.baseURL else { return false }
        await SessionClient.shared.syncCookiesToWebView(webView.configuration.websiteDataStore.httpCookieStore)
        let url = NavigationPolicy.fieldURL(path: path, baseURL: base)
        var request = URLRequest(url: url)
        request.setValue(L10n.acceptLanguage, forHTTPHeaderField: "Accept-Language")
        webView.load(request)
        return true
    }

    func returnToProfile() {
        selectedTab = 3
        guard let webView else { return }
        Task { await load(path: "/field/#profile", in: webView) }
    }

    func openInternal(_ path: String) {
        selectedTab = path.contains("ledger") || path.contains("photos") ? 2 : (path.contains("profile") ? 3 : (path.contains("order") ? 1 : 0))
        let fieldPath = path.hasPrefix("/field") ? path : tabPath
        if let webView { Task { await load(path: fieldPath, in: webView) } }
    }

    func tabPath(for tabIndex: Int) -> String {
        switch tabIndex {
        case 1: return "/field/#orders"
        case 2: return "/field/#ledger"
        case 3: return "/field/#profile"
        default: return "/field/#camera"
        }
    }

    func beginLoading(tabIndex: Int) {
        loadingTabs.insert(tabIndex)
    }

    func endLoading(tabIndex: Int) {
        loadingTabs.remove(tabIndex)
    }

    func presentCamera(title: String, tags: [CameraTag]) async -> [CameraCaptureResult] {
        cameraTitle = title
        cameraTags = tags
        cameraPresented = true
        return await withCheckedContinuation { continuation in
            cameraContinuation = continuation
        }
    }

    func finishCamera(_ results: [CameraCaptureResult]) {
        cameraPresented = false
        cameraContinuation?.resume(returning: results)
        cameraContinuation = nil
    }

    var tabPath: String {
        switch selectedTab {
        case 1: return "/field/#orders"
        case 2: return "/field/#ledger"
        case 3: return "/field/#profile"
        default: return "/field/"
        }
    }
}

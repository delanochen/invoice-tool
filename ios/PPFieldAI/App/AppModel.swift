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
    @Published var languagePreference = L10n.preference
    @Published var languageRevision = 0

    weak var webView: WKWebView?
    private var cameraContinuation: CheckedContinuation<[CameraCaptureResult], Never>?
    private var awaitingWebLanguage: String?

    var resolvedLanguage: String { L10n.resolvedCode }

    func localized(_ key: String) -> String {
        L10n.t(key)
    }

    func applyWebLanguage(_ language: String) {
        let trimmed = language.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        L10n.storedWebLanguage = trimmed
        let mapped = L10n.mapLanguage(trimmed)
        if let awaiting = awaitingWebLanguage {
            if mapped == L10n.mapLanguage(awaiting) || trimmed == awaiting {
                awaitingWebLanguage = nil
            }
            webLanguage = trimmed
            return
        }
        guard trimmed != webLanguage else { return }
        webLanguage = trimmed
        if languagePreference == .auto {
            languageRevision += 1
            return
        }
        if let mapped, mapped != L10n.resolvedCode {
            let preference: AppLanguagePreference
            switch mapped {
            case "zh-Hans": preference = .zhHans
            case "es": preference = .es
            default: preference = .en
            }
            languagePreference = preference
            L10n.preference = preference
            languageRevision += 1
        }
    }

    func setLanguagePreference(_ preference: AppLanguagePreference) {
        languagePreference = preference
        L10n.preference = preference
        awaitingWebLanguage = L10n.pwaCode
        languageRevision += 1
        Task { await syncLanguageWithWeb() }
    }

    func syncLanguageWithWeb() async {
        guard SessionClient.shared.baseURL != nil, phase == .ready else { return }
        await SessionClient.shared.switchLanguage(L10n.pwaCode)
        if let webView {
            await load(path: tabPath, in: webView)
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
            await SessionClient.shared.switchLanguage(L10n.pwaCode)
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
                await SessionClient.shared.switchLanguage(L10n.pwaCode)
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

    func load(path: String, in webView: WKWebView) async {
        guard let base = SessionClient.shared.baseURL else { return }
        await SessionClient.shared.syncCookiesToWebView(webView.configuration.websiteDataStore.httpCookieStore)
        let url = URL(string: path, relativeTo: base) ?? base.appendingPathComponent("field/")
        var request = URLRequest(url: url)
        request.setValue(L10n.acceptLanguage, forHTTPHeaderField: "Accept-Language")
        webView.load(request)
    }

    func openInternal(_ path: String) {
        selectedTab = path.contains("ledger") || path.contains("photos") ? 2 : (path.contains("profile") ? 3 : (path.contains("order") ? 1 : 0))
        if let webView { Task { await load(path: path.hasPrefix("/") ? path : tabPath, in: webView) } }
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

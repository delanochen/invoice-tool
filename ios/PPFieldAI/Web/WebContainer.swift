import SwiftUI
import UIKit
import WebKit

struct WebContainer: View {
    @ObservedObject var model: AppModel
    let path: String
    var tabIndex: Int = 0

    var body: some View {
        VStack(spacing: 0) {
            if model.webDetailOpen && tabIndex == 3 {
                HStack {
                    Button(model.localized("nav.back")) { model.returnToProfile() }
                        .buttonStyle(PPSecondaryButtonStyle())
                    Spacer()
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(Color.white)
            }
            ZStack {
                FieldWebView(model: model, path: path, tabIndex: tabIndex)
                    .id(tabIndex)
                if model.loadingTabs.contains(tabIndex) {
                    ProgressView()
                        .controlSize(.large)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .background(Color.white.opacity(0.94))
                        .accessibilityLabel(model.localized("app.name"))
                }
            }
        }
    }
}

private struct FieldWebView: UIViewRepresentable {
    @ObservedObject var model: AppModel
    let path: String
    var tabIndex: Int = 0

    func makeCoordinator() -> WebContainer.Coordinator { WebContainer.Coordinator(model: model, tabIndex: tabIndex, path: path) }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .default()
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        configuration.allowsInlineMediaPlayback = true
        configuration.userContentController.add(context.coordinator, name: "ppNative")
        configuration.userContentController.add(context.coordinator, name: "ppLanguage")
        configuration.userContentController.addScriptMessageHandler(context.coordinator, contentWorld: .page, name: "ppNativeReply")
        configuration.userContentController.addUserScript(WKUserScript(source: WebContainer.guarded("window.PPNativeHost = true;"), injectionTime: .atDocumentStart, forMainFrameOnly: false))
        configuration.userContentController.addUserScript(WKUserScript(source: WebContainer.logoBootstrap, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        configuration.userContentController.addUserScript(WKUserScript(source: WebContainer.guarded(WebContainer.nativeShellScript), injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        if let translator = WebContainer.bundledTranslatorScript {
            configuration.userContentController.addUserScript(WKUserScript(source: WebContainer.guarded(translator), injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        }
        if let enhance = WebContainer.bundledEnhanceScript {
            configuration.userContentController.addUserScript(WKUserScript(source: WebContainer.guarded(enhance), injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        }
        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = context.coordinator
        webView.uiDelegate = context.coordinator
        webView.allowsBackForwardNavigationGestures = true
        webView.customUserAgent = "PPFieldAI-iOS/1.0"
        context.coordinator.webView = webView
        if model.selectedTab == tabIndex { model.webView = webView }
        context.coordinator.beginLoading()
        Task { await context.coordinator.loadField(path: path, in: webView) }
        context.coordinator.currentPath = path
        context.coordinator.languageRevision = model.languageRevision
        return webView
    }

    func updateUIView(_ uiView: WKWebView, context: Context) {
        context.coordinator.path = path
        context.coordinator.tabIndex = tabIndex
        context.coordinator.languageRevision = model.languageRevision
        guard model.selectedTab == tabIndex else { return }
        model.webView = uiView
        let livePath = uiView.url?.path ?? ""
        let leftField = !livePath.isEmpty && !livePath.hasPrefix("/field") && livePath != "/login" && !livePath.hasPrefix("/login/") && livePath != "/language" && !livePath.hasPrefix("/language/")
        if context.coordinator.currentPath != path || (leftField && !model.loadingTabs.contains(tabIndex)) {
            context.coordinator.beginLoading()
            Task { await context.coordinator.loadField(path: path, in: uiView) }
            context.coordinator.currentPath = path
        } else {
            context.coordinator.syncPanel(in: uiView)
            context.coordinator.clearLoadingIfPageReady(in: uiView)
        }
    }
}


extension WebContainer {
    static func guarded(_ source: String) -> String {
        """
        try {
        \(source)
        } catch (error) {
          console.error('[PPFieldAI]', error);
        }
        """
    }

    static let nativeShellScript = """
    (function () {
      if (document.getElementById('pp-native-shell-style')) return;
      var style = document.createElement('style');
      style.id = 'pp-native-shell-style';
      style.textContent = [
        'html.pp-native-app .bottom-tabs, html.pp-native-app nav.bottom-tabs { display: none !important; }',
        'html.pp-native-app body { padding-bottom: 0 !important; }',
        'html.pp-native-app .field-job-card:not(:has(> :not([hidden]))) { display: none !important; }',
        'html.pp-native-app .field-device-counts:not(:has(:is(#fieldBatchCount, #fieldRepairCount):not(:empty))) { display: none !important; }'
      ].join('');
      (document.head || document.documentElement).appendChild(style);
      document.documentElement.classList.add('pp-native-app');
    })();
    """

    static var logoDataURI: String {
        guard let url = Bundle.main.url(forResource: "field-logo-128", withExtension: "png"),
              let data = try? Data(contentsOf: url) else { return "" }
        return "data:image/png;base64," + data.base64EncodedString()
    }

    static var logoBootstrap: String {
        guarded("""
        window.PPFieldLogoDataURI = '\(logoDataURI)';
        (function () {
          function paintOfficialLogo() {
            var uri = window.PPFieldLogoDataURI || '';
            var header = document.querySelector('header.fw-header, .fw-header');
            if (!uri || !header) return;
            var img = header.querySelector('img');
            if (!img) {
              img = document.createElement('img');
              header.insertBefore(img, header.firstChild);
            }
            if (img.getAttribute('src') !== uri) img.src = uri;
            img.alt = '';
            img.width = 36;
            img.height = 36;
            img.style.width = '36px';
            img.style.height = '36px';
            img.style.borderRadius = '22%';
            img.setAttribute('data-pp-official-logo', '1');
            var svg = header.querySelector('svg');
            if (svg && svg.parentNode) svg.parentNode.removeChild(svg);
          }
          paintOfficialLogo();
          document.addEventListener('DOMContentLoaded', paintOfficialLogo);
        })();
        """)
    }

    static var bundledTranslatorScript: String? {
        guard let url = Bundle.main.url(forResource: "field-i18n", withExtension: "js") else { return nil }
        return try? String(contentsOf: url, encoding: .utf8)
    }

    static var bundledEnhanceScript: String? {
        guard let url = Bundle.main.url(forResource: "native-enhance", withExtension: "js") else { return nil }
        return try? String(contentsOf: url, encoding: .utf8)
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler, WKScriptMessageHandlerWithReply {
        let model: AppModel
        var tabIndex: Int
        var path: String
        weak var webView: WKWebView?
        var currentPath = ""
        var languageRevision = 0
        var loadGeneration = 0
        var replacementLoad = false

        init(model: AppModel, tabIndex: Int, path: String) {
            self.model = model
            self.tabIndex = tabIndex
            self.path = path
        }

        func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
            guard message.name == "ppLanguage", let language = message.body as? String else { return }
            Task { @MainActor in
                model.applyWebLanguage(language)
            }
        }

        func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage, replyHandler: @escaping (Any?, String?) -> Void) {
            Task { @MainActor in
                do {
                    let result = try await NativeBridge.shared.handle(message.body, model: model)
                    replyHandler(result, nil)
                } catch {
                    replyHandler(nil, error.localizedDescription)
                }
            }
        }

        func beginLoading() {
            loadGeneration += 1
            let generation = loadGeneration
            setLoading(true)
            DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self] in
                guard let self, generation == self.loadGeneration else { return }
                self.recoverStuckLoad()
            }
        }

        func endLoading() {
            loadGeneration += 1
            replacementLoad = false
            setLoading(false)
        }

        func setLoading(_ loading: Bool) {
            let apply = {
                if loading {
                    self.model.beginLoading(tabIndex: self.tabIndex)
                } else {
                    self.model.endLoading(tabIndex: self.tabIndex)
                }
            }
            if Thread.isMainThread {
                MainActor.assumeIsolated(apply)
            } else {
                DispatchQueue.main.async(execute: apply)
            }
        }

        func loadField(path: String, in webView: WKWebView) async {
            let started = await model.load(path: path, in: webView)
            if !started {
                await MainActor.run { self.endLoading() }
            }
        }

        func recoverStuckLoad() {
            guard let webView else {
                endLoading()
                return
            }
            let ready = webView.estimatedProgress >= 0.9
            webView.evaluateJavaScript("document.readyState") { [weak self] result, _ in
                guard let self else { return }
                let state = result as? String ?? ""
                if state == "complete" || ready {
                    self.endLoading()
                    self.syncPanel(in: webView)
                    return
                }
                if !self.replacementLoad {
                    self.replacementLoad = true
                    self.beginLoading()
                    Task { await self.loadField(path: self.model.tabPath(for: self.tabIndex), in: webView) }
                    DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self] in
                        self?.endLoading()
                    }
                    return
                }
                self.endLoading()
            }
        }

        func clearLoadingIfPageReady(in webView: WKWebView) {
            guard model.loadingTabs.contains(tabIndex) else { return }
            if webView.estimatedProgress >= 0.9, let url = webView.url, NavigationPolicy.staysInFieldApp(url) || NavigationPolicy.isBlank(url) {
                webView.evaluateJavaScript("document.readyState") { [weak self] result, _ in
                    if (result as? String) == "complete" {
                        self?.endLoading()
                    }
                }
            }
        }

        func reloadField(in webView: WKWebView) {
            replacementLoad = true
            beginLoading()
            Task { await loadField(path: model.tabPath(for: tabIndex), in: webView) }
        }

        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
            beginLoading()
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            if let url = webView.url, let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme),
               NavigationPolicy.isCompanyOverview(url) || !NavigationPolicy.staysInFieldApp(url) {
                reloadField(in: webView)
                return
            }
            webView.evaluateJavaScript(WebContainer.guarded(WebContainer.nativeShellScript), completionHandler: nil)
            if let translator = WebContainer.bundledTranslatorScript {
                webView.evaluateJavaScript(WebContainer.guarded(translator), completionHandler: nil)
            }
            webView.evaluateJavaScript(WebContainer.logoBootstrap, completionHandler: nil)
            if let enhance = WebContainer.bundledEnhanceScript {
                webView.evaluateJavaScript(WebContainer.guarded(enhance), completionHandler: nil)
            }
            webView.evaluateJavaScript("""
            (function () {
              try {
                if (window.__ppApplyNativeEnhancements) window.__ppApplyNativeEnhancements();
                var select = document.querySelector('form[action="/language"] select[name="language"]') || document.querySelector('select[name="language"]');
                return (select && select.value) || document.documentElement.lang || '';
              } catch (error) {
                console.error('[PPFieldAI]', error);
                return document.documentElement.lang || '';
              }
            })();
            """) { [weak self] result, _ in
                guard let language = result as? String, !language.isEmpty else { return }
                Task { @MainActor in
                    self?.model.applyWebLanguage(language)
                }
            }
            let currentPath = webView.url?.path ?? ""
            Task { @MainActor in
                model.webDetailOpen = tabIndex == 3 && !currentPath.hasPrefix("/field")
            }
            endLoading()
            syncPanel(in: webView)
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            let cancelled = (error as NSError).code == NSURLErrorCancelled
            if cancelled && replacementLoad { return }
            replacementLoad = false
            endLoading()
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            let cancelled = (error as NSError).code == NSURLErrorCancelled
            if cancelled && replacementLoad { return }
            replacementLoad = false
            endLoading()
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            reloadField(in: webView)
        }

        func syncPanel(in webView: WKWebView) {
            let currentPath = webView.url?.path ?? ""
            guard currentPath.hasPrefix("/field") else { return }
            let hash: String
            switch tabIndex {
            case 1: hash = "#orders"
            case 2: hash = "#ledger"
            case 3: hash = "#profile"
            default: hash = "#camera"
            }
            let script = WebContainer.guarded("""
            (function () {
              var target = '\(hash)';
              var current = location.hash || '';
              var keepProfilePage = target === '#profile' && current.indexOf('#profile/') === 0;
              if (!keepProfilePage && current !== target) { location.hash = target; }
              var tabName = target.slice(1);
              var tab = document.querySelector('.bottom-tabs [data-tab="' + tabName + '"]');
              if (tab) tab.click();
              if (window.__ppApplyNativeEnhancements) window.__ppApplyNativeEnhancements();
            })();
            """)
            webView.evaluateJavaScript(script, completionHandler: nil)
        }

        func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = navigationAction.request.url else {
                decisionHandler(.cancel)
                endLoading()
                return
            }
            if NavigationPolicy.isBlank(url) {
                decisionHandler(.allow)
                return
            }
            if let external = NavigationPolicy.externalOpenURL(url) {
                UIApplication.shared.open(external)
                decisionHandler(.cancel)
                endLoading()
                return
            }
            if let upgraded = NavigationPolicy.httpsUpgrade(url, baseURL: SessionClient.shared.baseURL) {
                decisionHandler(.cancel)
                replacementLoad = true
                beginLoading()
                webView.load(URLRequest(url: upgraded))
                return
            }
            if let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme),
               !NavigationPolicy.isInternal(url, baseURL: SessionClient.shared.baseURL) {
                decisionHandler(.cancel)
                endLoading()
                return
            }
            let isMainFrame = navigationAction.targetFrame?.isMainFrame ?? false
            if isMainFrame, let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme),
               !NavigationPolicy.staysInFieldApp(url) {
                decisionHandler(.cancel)
                reloadField(in: webView)
                return
            }
            if navigationAction.targetFrame == nil {
                decisionHandler(.cancel)
                if let external = NavigationPolicy.externalOpenURL(url) {
                    UIApplication.shared.open(external)
                    endLoading()
                } else if NavigationPolicy.staysInFieldApp(url) || NavigationPolicy.isInternal(url, baseURL: SessionClient.shared.baseURL) && NavigationPolicy.staysInFieldApp(url) {
                    webView.load(navigationAction.request)
                } else if NavigationPolicy.isCompanyOverview(url) || !NavigationPolicy.staysInFieldApp(url) {
                    reloadField(in: webView)
                } else {
                    endLoading()
                }
                return
            }
            decisionHandler(.allow)
        }

        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            guard let url = navigationAction.request.url else { return nil }
            if let external = NavigationPolicy.externalOpenURL(url) {
                UIApplication.shared.open(external)
            } else if NavigationPolicy.staysInFieldApp(url) {
                webView.load(URLRequest(url: url))
            } else {
                reloadField(in: webView)
            }
            return nil
        }
    }
}

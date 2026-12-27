import SwiftUI
import UIKit
import WebKit

struct WebContainer: UIViewRepresentable {
    @ObservedObject var model: AppModel
    let path: String
    var tabIndex: Int = 0

    func makeCoordinator() -> Coordinator { Coordinator(model: model, tabIndex: tabIndex, path: path) }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .default()
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        configuration.allowsInlineMediaPlayback = true
        configuration.userContentController.add(context.coordinator, name: "ppNative")
        configuration.userContentController.addScriptMessageHandler(context.coordinator, contentWorld: .page, name: "ppNativeReply")
        configuration.userContentController.addUserScript(WKUserScript(source: "window.PPNativeHost = true;", injectionTime: .atDocumentStart, forMainFrameOnly: false))
        configuration.userContentController.addUserScript(WKUserScript(source: Self.nativeLanguageBootstrap, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        configuration.userContentController.addUserScript(WKUserScript(source: Self.nativeShellScript, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        if let translator = Self.bundledTranslatorScript {
            configuration.userContentController.addUserScript(WKUserScript(source: translator, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        }
        configuration.userContentController.addUserScript(WKUserScript(source: Self.nativeLogoScript, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = context.coordinator
        webView.uiDelegate = context.coordinator
        webView.allowsBackForwardNavigationGestures = true
        webView.customUserAgent = "PPFieldAI-iOS/1.0"
        context.coordinator.webView = webView
        if model.selectedTab == tabIndex { model.webView = webView }
        Task { await model.load(path: path, in: webView) }
        context.coordinator.currentPath = path
        context.coordinator.languageRevision = model.languageRevision
        return webView
    }

    func updateUIView(_ uiView: WKWebView, context: Context) {
        context.coordinator.path = path
        context.coordinator.tabIndex = tabIndex
        if context.coordinator.languageRevision != model.languageRevision {
            context.coordinator.languageRevision = model.languageRevision
            Task { await model.load(path: path, in: uiView) }
            context.coordinator.currentPath = path
            return
        }
        guard model.selectedTab == tabIndex else { return }
        model.webView = uiView
        if context.coordinator.currentPath != path {
            Task { await model.load(path: path, in: uiView) }
            context.coordinator.currentPath = path
        } else {
            context.coordinator.syncPanel(in: uiView)
        }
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

    static var nativeLanguageBootstrap: String {
        "window.PPFieldLanguage = '\(L10n.pwaCode)';"
    }

    static var bundledTranslatorScript: String? {
        guard let url = Bundle.main.url(forResource: "field-i18n", withExtension: "js") else { return nil }
        return try? String(contentsOf: url, encoding: .utf8)
    }

    static var nativeLogoScript: String {
        let dataURI: String
        if let url = Bundle.main.url(forResource: "field-logo-128", withExtension: "png"),
           let data = try? Data(contentsOf: url) {
            dataURI = "data:image/png;base64," + data.base64EncodedString()
        } else {
            dataURI = ""
        }
        return """
        (function () {
          var header = document.querySelector('.fw-header');
          if (!header || !'\(dataURI)') return;
          var current = header.querySelector('img, svg');
          var img = document.createElement('img');
          img.src = '\(dataURI)';
          img.alt = '';
          img.width = 36;
          img.height = 36;
          img.style.width = '36px';
          img.style.height = '36px';
          img.style.borderRadius = '22%';
          img.setAttribute('data-pp-official-logo', '1');
          if (current) current.replaceWith(img);
          else header.insertBefore(img, header.firstChild);
        })();
        """
    }

    static var applyLanguageScript: String {
        """
        window.PPFieldLanguage = '\(L10n.pwaCode)';
        if (window.ppApplyFieldLanguage) window.ppApplyFieldLanguage('\(L10n.pwaCode)');
        """
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler, WKScriptMessageHandlerWithReply {
        let model: AppModel
        var tabIndex: Int
        var path: String
        weak var webView: WKWebView?
        var currentPath = ""
        var languageRevision = 0

        init(model: AppModel, tabIndex: Int, path: String) {
            self.model = model
            self.tabIndex = tabIndex
            self.path = path
        }

        func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {}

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

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            webView.evaluateJavaScript(WebContainer.nativeShellScript, completionHandler: nil)
            if let translator = WebContainer.bundledTranslatorScript {
                webView.evaluateJavaScript(translator, completionHandler: nil)
            }
            webView.evaluateJavaScript(WebContainer.nativeLogoScript, completionHandler: nil)
            webView.evaluateJavaScript(WebContainer.applyLanguageScript, completionHandler: nil)
            webView.evaluateJavaScript("document.documentElement.lang || ''") { [weak self] result, _ in
                guard let language = result as? String else { return }
                Task { @MainActor in
                    self?.model.applyWebLanguage(language)
                }
            }
            syncPanel(in: webView)
        }

        func syncPanel(in webView: WKWebView) {
            let hash: String
            switch tabIndex {
            case 1: hash = "#orders"
            case 2: hash = "#ledger"
            case 3: hash = "#profile"
            default: hash = "#camera"
            }
            let script = """
            (function () {
              var target = '\(hash)';
              if (location.hash !== target) { location.hash = target; }
              var tab = document.querySelector('.bottom-tabs [data-tab="' + target.slice(1) + '"]');
              if (tab) tab.click();
            })();
            """
            webView.evaluateJavaScript(script, completionHandler: nil)
        }

        func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = navigationAction.request.url else { decisionHandler(.cancel); return }
            if NavigationPolicy.shouldOpenExternally(url) {
                UIApplication.shared.open(url)
                decisionHandler(.cancel)
                return
            }
            if let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme),
               !NavigationPolicy.isInternal(url, baseURL: SessionClient.shared.baseURL) {
                decisionHandler(.cancel)
                return
            }
            if navigationAction.targetFrame == nil {
                webView.load(navigationAction.request)
                decisionHandler(.cancel)
                return
            }
            decisionHandler(.allow)
        }

        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            if let url = navigationAction.request.url { webView.load(URLRequest(url: url)) }
            return nil
        }
    }
}

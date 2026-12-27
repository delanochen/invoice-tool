import SwiftUI
import UIKit
import WebKit

struct WebContainer: UIViewRepresentable {
    @ObservedObject var model: AppModel
    let path: String

    func makeCoordinator() -> Coordinator { Coordinator(model: model) }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .default()
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        configuration.allowsInlineMediaPlayback = true
        configuration.userContentController.add(context.coordinator, name: "ppNative")
        configuration.userContentController.addScriptMessageHandler(context.coordinator, contentWorld: .page, name: "ppNativeReply")
        let boot = WKUserScript(source: "window.PPNativeHost = true;", injectionTime: .atDocumentStart, forMainFrameOnly: false)
        configuration.userContentController.addUserScript(boot)
        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = context.coordinator
        webView.uiDelegate = context.coordinator
        webView.allowsBackForwardNavigationGestures = true
        webView.customUserAgent = "PPFieldAI-iOS/1.0"
        context.coordinator.webView = webView
        model.webView = webView
        Task { await model.load(path: path, in: webView) }
        return webView
    }

    func updateUIView(_ uiView: WKWebView, context: Context) {
        if context.coordinator.currentPath != path {
            Task { await model.load(path: path, in: uiView) }
            context.coordinator.currentPath = path
        }
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler, WKScriptMessageHandlerWithReply {
        let model: AppModel
        weak var webView: WKWebView?
        var currentPath = ""

        init(model: AppModel) { self.model = model }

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

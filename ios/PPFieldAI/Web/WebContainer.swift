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
        configuration.userContentController.add(context.coordinator, name: "ppLanguage")
        configuration.userContentController.addScriptMessageHandler(context.coordinator, contentWorld: .page, name: "ppNativeReply")
        configuration.userContentController.addUserScript(WKUserScript(source: "window.PPNativeHost = true;", injectionTime: .atDocumentStart, forMainFrameOnly: false))
        configuration.userContentController.addUserScript(WKUserScript(source: Self.nativeLanguageBootstrap, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        configuration.userContentController.addUserScript(WKUserScript(source: Self.nativeShellScript, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        if let translator = Self.bundledTranslatorScript {
            configuration.userContentController.addUserScript(WKUserScript(source: translator, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        }
        configuration.userContentController.addUserScript(WKUserScript(source: Self.nativeLogoScript, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        configuration.userContentController.addUserScript(WKUserScript(source: Self.languageBridgeScript, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        configuration.userContentController.addUserScript(WKUserScript(source: Self.profileMenuScript, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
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
        context.coordinator.languageRevision = model.languageRevision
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
        "window.PPNativeHost = true;"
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

    static let languageBridgeScript = """
    (function () {
      function languageSelect() {
        return document.querySelector('form[action="/language"] select[name="language"]')
          || document.querySelector('select[name="language"]');
      }
      function ensureSpanishOption() {
        var select = languageSelect();
        if (!select) return;
        var hasSpanish = Array.prototype.some.call(select.options, function (option) { return option.value === 'es'; });
        if (!hasSpanish) {
          var option = document.createElement('option');
          option.value = 'es';
          option.textContent = '🇪🇸 Español';
          select.appendChild(option);
        }
      }
      function currentLanguage() {
        var select = languageSelect();
        if (select && select.value) return select.value;
        return document.documentElement.lang || '';
      }
      function notifyNative() {
        var language = currentLanguage();
        if (!language) return;
        try { window.webkit.messageHandlers.ppLanguage.postMessage(language); } catch (error) {}
      }
      function applyFromSelector() {
        ensureSpanishOption();
        var language = currentLanguage();
        if (language) {
          window.PPFieldLanguage = language;
          if (window.ppApplyFieldLanguage) window.ppApplyFieldLanguage(language);
        }
        notifyNative();
      }
      var select = languageSelect();
      if (select && !select.dataset.ppLanguageBound) {
        select.dataset.ppLanguageBound = '1';
        select.addEventListener('change', function () {
          window.PPFieldLanguage = select.value;
          if (window.ppApplyFieldLanguage) window.ppApplyFieldLanguage(select.value);
          notifyNative();
        }, true);
      }
      applyFromSelector();
    })();
    """

    static let profileMenuScript = """
    (function () {
      var labels = {
        expenses: { 'zh-CN': '我的报销', en: 'My Expenses', es: 'Mis gastos' },
        pay: { 'zh-CN': '我的工资', en: 'My Pay', es: 'Mi nómina' },
        info: { 'zh-CN': '我的信息', en: 'My Profile', es: 'Mi perfil' }
      };
      function currentLang() {
        var lang = String(window.PPFieldLanguage || document.documentElement.lang || 'zh-CN').toLowerCase();
        if (lang.indexOf('es') === 0) return 'es';
        if (lang.indexOf('en') === 0) return 'en';
        return 'zh-CN';
      }
      function labelFor(key) {
        return labels[key][currentLang()] || labels[key]['zh-CN'];
      }
      function menu() {
        return document.querySelector('[data-panel="profile"] .field-profile-menu');
      }
      function iconHref(kind) {
        if (kind === 'pay') return '#tab-ledger';
        if (kind === 'info') return '#tab-profile';
        return '#pt-other';
      }
      function openWorkspace(route) {
        var frame = document.getElementById('fieldManagementFrame');
        if (!frame) return;
        document.querySelectorAll('[data-panel]').forEach(function (panel) {
          panel.hidden = panel.dataset.panel !== 'profileManagement';
        });
        document.body.dataset.panel = 'profileManagement';
        var base = frame.dataset.src || '/workspace?source=field';
        var url = new URL(base, window.location.origin);
        url.hash = encodeURIComponent(route);
        frame.src = url.href;
        window.scrollTo(0, 0);
      }
      function ensureRows(userId) {
        var list = menu();
        if (!list || list.querySelector('[data-pp-profile-entry], [data-profile-page="profileExpenses"]')) {
          refreshLabels();
          return;
        }
        var settings = list.querySelector('[data-profile-page="profileSettings"]');
        var anchor = settings ? settings.closest('li') : null;
        var entries = [
          { key: 'expenses', route: '/reports/expenses' },
          { key: 'pay', route: userId ? '/reports/payroll?worker_id=' + encodeURIComponent(userId) : '/reports/payroll' },
          { key: 'info', route: '/users' }
        ];
        entries.forEach(function (entry) {
          var item = document.createElement('li');
          var button = document.createElement('button');
          button.type = 'button';
          button.dataset.ppProfileEntry = entry.key;
          button.dataset.workspaceRoute = entry.route;
          button.innerHTML = '<svg aria-hidden="true"><use href="' + iconHref(entry.key) + '"/></svg><span></span><span aria-hidden="true">›</span>';
          button.querySelector('span').textContent = labelFor(entry.key);
          button.addEventListener('click', function () { openWorkspace(button.dataset.workspaceRoute); });
          item.appendChild(button);
          if (anchor) list.insertBefore(item, anchor);
          else list.appendChild(item);
        });
      }
      function refreshLabels() {
        document.querySelectorAll('[data-pp-profile-entry]').forEach(function (button) {
          var span = button.querySelector('span');
          if (span) span.textContent = labelFor(button.dataset.ppProfileEntry);
        });
      }
      function start() {
        fetch('/api/field/session', { cache: 'no-store', credentials: 'same-origin' })
          .then(function (response) { return response.ok ? response.json() : null; })
          .then(function (session) { ensureRows(session && session.user && session.user.id); })
          .catch(function () { ensureRows(null); });
      }
      if (!window.__ppProfileMenuObserver) {
        window.__ppProfileMenuObserver = new MutationObserver(function () {
          if (menu() && !menu().querySelector('[data-pp-profile-entry]')) start();
          else refreshLabels();
        });
        window.__ppProfileMenuObserver.observe(document.documentElement, { childList: true, subtree: true });
      }
      start();
    })();
    """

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

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            webView.evaluateJavaScript(WebContainer.nativeShellScript, completionHandler: nil)
            if let translator = WebContainer.bundledTranslatorScript {
                webView.evaluateJavaScript(translator, completionHandler: nil)
            }
            webView.evaluateJavaScript(WebContainer.nativeLogoScript, completionHandler: nil)
            webView.evaluateJavaScript(WebContainer.languageBridgeScript, completionHandler: nil)
            webView.evaluateJavaScript(WebContainer.profileMenuScript, completionHandler: nil)
            webView.evaluateJavaScript("""
            (function () {
              var select = document.querySelector('form[action="/language"] select[name="language"]') || document.querySelector('select[name="language"]');
              return (select && select.value) || document.documentElement.lang || '';
            })();
            """) { [weak self] result, _ in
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

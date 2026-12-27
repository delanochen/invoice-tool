(function () {
  try {
    if (window.__ppNativeEnhanceStarted) {
      if (window.__ppApplyNativeEnhancements) window.__ppApplyNativeEnhancements();
      return;
    }
    window.__ppNativeEnhanceStarted = true;

    var applying = false;
    var sessionRequested = false;
    var userId = null;
    var lastLanguage = '';
    var labels = {
      expenses: { 'zh-CN': '我的报销', en: 'My Expenses', es: 'Mis gastos' },
      pay: { 'zh-CN': '我的工资', en: 'My Pay', es: 'Mi nómina' },
      info: { 'zh-CN': '我的信息', en: 'My Profile', es: 'Mi perfil' }
    };

    function languageCode(raw) {
      var lang = String(raw || '').toLowerCase();
      if (lang.indexOf('es') === 0) return 'es';
      if (lang.indexOf('en') === 0) return 'en';
      if (lang.indexOf('zh') === 0) return 'zh-CN';
      return '';
    }

    function detectLanguage() {
      var select = document.querySelector('form[action="/language"] select[name="language"]')
        || document.querySelector('select[name="language"]');
      var fromSelect = select && languageCode(select.value);
      if (fromSelect) return fromSelect;
      var fromHtml = languageCode(document.documentElement.lang);
      if (fromHtml) return fromHtml;
      try {
        var stored = languageCode(window.localStorage && (localStorage.getItem('language') || localStorage.getItem('ui-language')));
        if (stored) return stored;
      } catch (error) {}
      var text = (document.body && document.body.innerText) || '';
      if (text.indexOf('现场工作') >= 0 || text.indexOf('我的工单') >= 0 || text.indexOf('当前工单') >= 0 || text.indexOf('系统设置') >= 0) return 'zh-CN';
      if (text.indexOf('Trabajo de campo') >= 0 || text.indexOf('Mis trabajos') >= 0 || text.indexOf('Mi perfil') >= 0) return 'es';
      if (text.indexOf('Field Work') >= 0 || text.indexOf('My jobs') >= 0 || text.indexOf('Current job') >= 0) return 'en';
      return '';
    }

    function postLanguage() {
      var language = detectLanguage();
      if (!language || language === lastLanguage) return;
      window.PPFieldLanguage = language;
      try {
        window.webkit.messageHandlers.ppLanguage.postMessage(language);
        lastLanguage = language;
      } catch (error) {}
    }

    function headerElement() {
      var header = document.querySelector('header.fw-header, .fw-header');
      if (header) return header;
      var names = document.querySelectorAll('strong, b, span, div');
      for (var i = 0; i < names.length; i += 1) {
        if ((names[i].textContent || '').trim() === 'Prasinos Power') {
          return names[i].closest('header, .fw-header, div') || names[i].parentElement;
        }
      }
      return null;
    }

    function applyLogo() {
      var uri = window.PPFieldLogoDataURI || '';
      var header = headerElement();
      if (!uri || !header) return;
      var current = header.querySelector('img[data-pp-official-logo="1"]');
      if (current && current.getAttribute('src') === uri) return;
      var img = document.createElement('img');
      img.src = uri;
      img.alt = '';
      img.width = 36;
      img.height = 36;
      img.style.width = '36px';
      img.style.height = '36px';
      img.style.borderRadius = '22%';
      img.setAttribute('data-pp-official-logo', '1');
      var existing = header.querySelector('img, svg');
      if (existing) existing.replaceWith(img);
      else header.insertBefore(img, header.firstChild);
    }

    function findMenu() {
      var menu = document.querySelector('.field-profile-menu, [data-panel="profile"] ul');
      if (menu) return menu;
      var nodes = document.querySelectorAll('button, a, span');
      for (var i = 0; i < nodes.length; i += 1) {
        var text = (nodes[i].textContent || '').trim();
        if (text === '我的工单' || text === 'My jobs' || text === 'My Jobs' || text === 'Mis trabajos') {
          return nodes[i].closest('ul, .card, .field-profile-menu');
        }
      }
      return null;
    }

    function labelFor(key) {
      var lang = languageCode(window.PPFieldLanguage || detectLanguage()) || 'zh-CN';
      return (labels[key] && (labels[key][lang] || labels[key]['zh-CN'])) || '';
    }

    function iconHref(kind) {
      if (kind === 'pay') return '#tab-ledger';
      if (kind === 'info') return '#tab-profile';
      return '#pt-other';
    }

    function openWorkspace(route) {
      var frame = document.getElementById('fieldManagementFrame');
      if (!frame || !route) return;
      document.querySelectorAll('[data-panel]').forEach(function (panel) {
        panel.hidden = panel.getAttribute('data-panel') !== 'profileManagement';
      });
      if (document.body) document.body.dataset.panel = 'profileManagement';
      var base = frame.getAttribute('data-src') || '/workspace?source=field';
      var url = new URL(base, window.location.origin);
      url.hash = encodeURIComponent(route);
      frame.src = url.href;
      window.scrollTo(0, 0);
    }

    function refreshLabels() {
      document.querySelectorAll('[data-pp-profile-entry]').forEach(function (button) {
        var span = button.querySelector('span');
        var next = labelFor(button.getAttribute('data-pp-profile-entry'));
        if (span && next && span.textContent !== next) span.textContent = next;
      });
    }

    function ensureRows() {
      var list = findMenu();
      if (!list) return;
      if (list.querySelector('[data-profile-page="profileExpenses"]')) {
        refreshLabels();
        return;
      }
      var injectedPay = list.querySelector('[data-pp-profile-entry="pay"]');
      if (injectedPay) {
        if (userId) injectedPay.setAttribute('data-workspace-route', '/reports/payroll?worker_id=' + encodeURIComponent(userId));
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
        button.setAttribute('data-pp-profile-entry', entry.key);
        button.setAttribute('data-workspace-route', entry.route);
        button.innerHTML = '<svg aria-hidden="true"><use href="' + iconHref(entry.key) + '"/></svg><span></span><span aria-hidden="true">›</span>';
        button.querySelector('span').textContent = labelFor(entry.key);
        button.addEventListener('click', function () {
          openWorkspace(button.getAttribute('data-workspace-route'));
        });
        item.appendChild(button);
        if (anchor) list.insertBefore(item, anchor);
        else list.appendChild(item);
      });
    }

    function requestSession() {
      if (sessionRequested) return;
      sessionRequested = true;
      fetch('/api/field/session', { cache: 'no-store', credentials: 'same-origin' })
        .then(function (response) { return response.ok ? response.json() : null; })
        .then(function (session) {
          if (session && session.user && session.user.id) userId = session.user.id;
          applyAll();
        })
        .catch(function () {});
    }

    function bindLanguageSelect() {
      var select = document.querySelector('form[action="/language"] select[name="language"]')
        || document.querySelector('select[name="language"]');
      if (!select || select.dataset.ppLanguageBound) return;
      select.dataset.ppLanguageBound = '1';
      select.addEventListener('change', function () {
        window.PPFieldLanguage = select.value;
        if (window.ppApplyFieldLanguage) window.ppApplyFieldLanguage(select.value);
        postLanguage();
        refreshLabels();
      }, true);
      if (!select.querySelector('option[value="es"]')) {
        var option = document.createElement('option');
        option.value = 'es';
        option.textContent = 'Español';
        select.appendChild(option);
      }
    }

    function applyAll() {
      if (applying) return;
      applying = true;
      try {
        bindLanguageSelect();
        applyLogo();
        postLanguage();
        requestSession();
        ensureRows();
      } finally {
        applying = false;
      }
    }

    window.__ppApplyNativeEnhancements = applyAll;
    window.__ppNativeEnhanceObserver = new MutationObserver(function () {
      if (!applying) applyAll();
    });
    window.__ppNativeEnhanceObserver.observe(document.documentElement, { childList: true, subtree: true });

    var ticks = 0;
    var timer = window.setInterval(function () {
      ticks += 1;
      applyAll();
      if (ticks >= 40) window.clearInterval(timer);
    }, 250);

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', applyAll);
    window.addEventListener('load', applyAll);
    applyAll();
  } catch (err) {
    console.error('[PPFieldAI]', err);
  }
})();

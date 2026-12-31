(() => {
  'use strict';
  const tabs = [], bar = document.getElementById('workspaceTabs'), pages = document.getElementById('workspacePages');
  const notice = document.getElementById('workspaceNotice');
  const mobileTitle = document.getElementById('workspaceMobileTitle');
  const mobileBack = document.getElementById('workspaceMobileBack');
  const mobileBackLabel = document.getElementById('workspaceMobileBackLabel');
  const fromField = new URL(location.pathname + (location.search || ''), location.origin).searchParams.get('source') === 'field';
  const embeddedFromField = fromField && window.parent && window.parent !== window;
  if (embeddedFromField) document.documentElement.classList.remove('workspace-embedded');

  function openFieldWork(url = '/field/') {
    if (embeddedFromField) window.parent.postMessage({type:'workspace:return-to-field'}, location.origin);
    else location.assign(url);
  }
  const mobileMenu = document.getElementById('workspaceMobileMenu');
  const AUTO_RETRY_DELAYS = [1200, 3000, 7000];
  const LOAD_TIMEOUT = 45000;
  const visits = [];
  let active, serial = 0, historyLock = false;
  const startedAtHome = (() => {
    try { return (decodeURIComponent(location.hash.slice(1)) || '/') === '/'; }
    catch { return true; }
  })();
  const localUrl = value => {
    try {
      const url = new URL(value, location.origin);
      if (url.origin !== location.origin || url.pathname === '/workspace' || url.pathname === '/logout' || url.pathname === '/login') return null;
      return url.pathname + url.search + url.hash;
    } catch { return null; }
  };
  const key = value => { const url = new URL(value, location.origin); return url.pathname + url.search; };
  const T = (zh) => (window.uiTranslate ? window.uiTranslate(zh) : zh);
  function paint(tab) {
    tab.button.textContent = (tab.dirty ? '● ' : '') + tab.title;
    tab.button.title = tab.title + (tab.dirty ? T('（有未保存内容）') : '');
    tab.close.setAttribute('aria-label', T('关闭 ') + tab.title);
    if (active === tab) syncMobileChrome();
  }
  function activate(tab, { refresh = false } = {}) {
    const switched = active !== tab;
    active = tab;
    tabs.forEach(item => {
      item.frame.hidden = item !== tab || item.failed;
      item.failure.hidden = item !== tab || !item.failed;
      item.loading.hidden = item !== tab || !item.isLoading;
      item.node.classList.toggle('active', item === tab);
      item.button.setAttribute('aria-selected', String(item === tab));
      item.button.tabIndex = item === tab ? 0 : -1;
    });
    notice.hidden = !tab.stale || tab.isLoading;
    history.replaceState(null, '', '/workspace' + (fromField ? '?source=field' : '') + '#' + encodeURIComponent(tab.url));
    document.title = tab.title + ' - ' + T('工作区');
    tab.node.scrollIntoView?.({block: 'nearest', inline: 'nearest'});
    if (!historyLock) recordVisit(tab);
    syncMobileChrome();
    syncMobileOverlayOffset();
    document.querySelectorAll('#topnav a').forEach(link => {
      const match = key(link.href) === key(tab.url);
      link.classList.toggle('active', match);
      if (match) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    });
    if (tab.isLoading || tab.submitted) return;
    if (refresh) {
      if (allowDiscard(tab)) {
        tab.dirty = false;
        retryLoad(tab);
      }
    } else if (switched && tab.stale && !tab.dirty && !tab.failed) {
      reload(tab);
    }
  }
  const allowDiscard = tab => !tab.dirty || window.uiConfirm('"' + tab.title + T('"有未保存的修改或已选文件，是否放弃这些内容？'));
  function close(tab) {
    if (!allowDiscard(tab)) return;
    const index = tabs.indexOf(tab);
    if (tab.retryTimer) clearTimeout(tab.retryTimer);
    if (tab.loadTimer) clearTimeout(tab.loadTimer);
    tabs.splice(index, 1); tab.node.remove(); tab.frame.remove(); tab.failure.remove(); tab.loading.remove();
    if (!tabs.length) open('/'); else if (active === tab) activate(tabs[Math.min(index, tabs.length - 1)]);
    syncMobileChrome();
  }
  function changed(source) {
    tabs.forEach(tab => { if (tab !== source) tab.stale = true; });
    if (active) notice.hidden = !active.stale || active.isLoading;
  }
  function showLoadFailure(tab, final = false, message = '') {
    tab.isLoading = false;
    tab.frame.setAttribute('aria-busy', 'false');
    tab.failed = true;
    tab.failure.querySelector('[data-workspace-load-message]').textContent = message || (final
      ? T('服务器暂时未能完成页面加载，可能是服务器繁忙或连接不稳定。请稍后重新加载。')
      : T('页面连接短暂中断，系统正在自动重新加载…'));
    tab.failure.querySelector('[data-workspace-retry]').hidden = !final;
    if (active === tab) activate(tab);
  }
  function showLoading(tab, message = '正在加载页面，请稍候…') {
    tab.loadingDocument = tab.attachedDocument;
    tab.isLoading = true;
    tab.failed = false;
    tab.frame.setAttribute('aria-busy', 'true');
    tab.loading.querySelector('[data-workspace-loading-message]').textContent = T(message);
    if (active === tab) activate(tab);
  }
  function retryLoad(tab, automatic = false) {
    if (tab.retryTimer) clearTimeout(tab.retryTimer);
    if (tab.loadTimer) clearTimeout(tab.loadTimer);
    tab.retryTimer = null;
    tab.loadTimer = null;
    if (!automatic) tab.loadFailures = 0;
    tab.resolvingVisit = true;
    showLoading(tab, '正在重新连接服务器并加载页面…');
    tab.frame.src = tab.url;
    tab.loadTimer = setTimeout(() => pageLoadFailed(tab), LOAD_TIMEOUT);
  }
  function pageLoadFailed(tab) {
    // Slow images or scripts must not discard an already received document.
    try {
      const doc = tab.frame.contentWindow.document;
      if (doc !== tab.loadingDocument && doc.documentElement.dataset.workspaceReady === '1' && doc.querySelector('.main')) {
        attach(tab);
        return;
      }
    } catch { /* Network/browser error documents may be inaccessible. */ }
    if (tab.retryTimer) return;
    if (tab.loadTimer) clearTimeout(tab.loadTimer);
    tab.loadTimer = null;
    tab.loadFailures += 1;
    if (!navigator.onLine) {
      showLoadFailure(tab, true, '当前网络不可用。网络恢复后系统会自动重新加载，也可点击按钮手动重试。');
      return;
    }
    const delay = AUTO_RETRY_DELAYS[tab.loadFailures - 1];
    if (delay !== undefined) {
      showLoadFailure(tab, false, '页面连接短暂中断，系统将在 ' + Math.ceil(delay / 1000) + ' 秒后自动重试…');
      tab.retryTimer = setTimeout(() => retryLoad(tab, true), delay);
      return;
    }
    showLoadFailure(tab, true);
  }
  function attach(tab) {
    let win, doc;
    try { win = tab.frame.contentWindow; doc = win.document; } catch { pageLoadFailed(tab); return; }
    if (!doc || win.location.href === 'about:blank') return;
    if (tab.attachedDocument === doc) return;
    if (win.location.pathname === '/login') {
      // Preserve the requested internal module through session expiry.
      const next = location.pathname + location.search + location.hash;
      location.assign('/login?next=' + encodeURIComponent(next));
      return;
    }
    // Workspace URLs are application documents and must contain .main. Browser/network
    // error documents and proxy error pages do not, so replace them with our retry UI.
    if (!doc.querySelector('.main')) { pageLoadFailed(tab); return; }
    if (tab.retryTimer) clearTimeout(tab.retryTimer);
    if (tab.loadTimer) clearTimeout(tab.loadTimer);
    tab.retryTimer = null; tab.loadTimer = null; tab.loadFailures = 0; tab.failed = false;
    tab.isLoading = false;
    tab.frame.setAttribute('aria-busy', 'false');
    tab.attachedDocument = doc;
    // 让页面内的脚本也能请求「在工作区里新开一个标签页」（而不是自己 location.href 跳走，
    // 那会把当前标签的页面整个换掉）。工作区内所有站内跳转都应走这里，见
    // selectable-table-actions.js 的 detailUrl 按钮。
    try { win.workspaceOpen = (url, title, options) => open(url, title, options); } catch { /* 跨源等异常忽略 */ }
    if (tab.submitted) changed(tab);
    tab.submitted = false; tab.dirty = false; tab.stale = false;
    tab.url = localUrl(win.location.href) || tab.url;
    tab.seenDocument = true;
    tab.title = doc.title.replace(/\s*-\s*发票工具$/, '').trim() || doc.querySelector('h1')?.textContent.trim() || '页面';
    const record = doc.querySelector('.page-header')?.textContent.match(/\b(?:SO|EX|SR)\d{5,}\b/)?.[0];
    if (record && !tab.title.includes(record)) tab.title += ' · ' + record;
    frameTitle(tab);
    paint(tab);
    if (active === tab) activate(tab);
    else syncMobileChrome();
    tab.resolvingVisit = false;
    const dirty = event => {
      if (event.target.closest?.('form')?.method.toLowerCase() === 'post') { tab.dirty = true; paint(tab); }
    };
    doc.addEventListener('input', dirty); doc.addEventListener('change', dirty);
    doc.addEventListener('submit', event => {
      if (event.target.method.toLowerCase() !== 'post') return;
      if (tab.stale && !window.uiConfirm('其他页面可能已更新数据。建议取消并刷新核对；仍要提交当前内容吗？')) {
        event.preventDefault(); event.stopImmediatePropagation(); return;
      }
      tab.submitted = true;
      queueMicrotask(() => { if (event.defaultPrevented) tab.submitted = false; });
      // Keep the dirty marker until a successful navigation, including AJAX errors.
    }, true);
    doc.addEventListener('workspace:saved', () => changed(tab));
    doc.addEventListener('workspace:navigate', () => { tab.submitted = true; });
    doc.addEventListener('workspace:save-failed', () => { tab.submitted = false; });
    win.addEventListener('beforeunload', event => {
      if (tab.dirty && !tab.submitted) { event.preventDefault(); event.returnValue = ''; }
    });
    doc.addEventListener('click', event => {
      const link = event.target.closest?.('a[href]');
      if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.hasAttribute('download') || link.hasAttribute('onclick') || link.dataset.imagePreview !== undefined) return;
      const url = localUrl(link.href);
      // 现场工作（/field/）是独立的手机端页面，不放进工作区 iframe，也不另开浏览器标签：
      // iframe 内的原生导航只会替换当前 iframe，因此必须由外壳主动执行顶层导航。
      // 返回走页面内的「进入管理系统」。工作区外壳的未保存改动由 beforeunload 兜底提示。
      if (url && /^\/field\/?(?:[?#]|$)/.test(url)) { event.preventDefault(); openFieldWork(url); return; }
      if (link.target) return;
      if (!url || link.getAttribute('href').startsWith('#') || /\.(?:pdf|zip|xlsx?|csv|jpe?g|png|webp)(?:[?#]|$)|\/(?:download|preview|print|export)(?:[/?-]|$)|^\/field\/?(?:[?#]|$)|^\/attachments?\/|^\/thumbnails?\//i.test(url)) return;
      // 同一页面的翻页/筛选（路径相同，只有 page、q 之类查询参数变化）留在当前标签内导航，
      // 否则每点一次「下一页」就新开一个标签，版本说明这类页面会堆出一排同名标签。
      if (link.dataset.workspaceSameTab !== undefined) return;
      try {
        if (new URL(link.href, location.origin).pathname === win.location.pathname) return;
      } catch { /* 解析失败按跨页处理 */ }
      // List/detail/edit links open independently. GET filter forms stay in their tab.
      event.preventDefault(); open(url, link.textContent.trim());
    });
  }
  function open(value, title = '加载中…', { refresh = false } = {}) {
    const url = localUrl(value);
    if (!url) return;
    const existing = tabs.find(tab => key(tab.url) === key(url));
    if (existing) {
      activate(existing, { refresh });
      return;
    }
    const node = document.createElement('div'), button = document.createElement('button'), closeButton = document.createElement('button'), frame = document.createElement('iframe'), failure = document.createElement('section'), loading = document.createElement('section');
    node.className = 'workspace-tab'; button.type = closeButton.type = 'button'; button.setAttribute('role', 'tab');
    frame.id = 'workspace-page-' + (++serial); frame.title = title; frame.setAttribute('role', 'tabpanel');
    frame.setAttribute('allow', 'web-share; clipboard-write');
    frame.setAttribute('aria-busy', 'true');
    loading.className = 'workspace-loading'; loading.hidden = true;
    loading.setAttribute('role', 'status'); loading.setAttribute('aria-live', 'polite');
    loading.innerHTML = '<span class="workspace-loading-spinner" aria-hidden="true"></span><span data-workspace-loading-message>' + T('正在加载页面，请稍候…') + '</span>';
    failure.className = 'workspace-load-failure'; failure.hidden = true;
    failure.innerHTML = '<div class="workspace-load-failure-card"><div class="workspace-load-failure-icon" aria-hidden="true">!</div><h2>' + T('页面加载失败') + '</h2><p data-workspace-load-message></p><button type="button" data-workspace-retry hidden>' + T('重新加载') + '</button><small>' + T('如果仍然失败，请检查网络后稍候再试；已经选择的本地附件可能需要重新选择。') + '</small></div>';
    button.id = 'workspace-tab-' + serial; button.setAttribute('aria-controls', frame.id); frame.setAttribute('aria-labelledby', button.id);
    closeButton.className = 'workspace-close'; closeButton.textContent = '×';
    const tab = {url, title, node, button, close: closeButton, frame, failure, loading, isLoading: true, dirty: false, stale: false, failed: false, loadFailures: 0, retryTimer: null, loadTimer: null, resolvingVisit: true};
    button.addEventListener('click', () => activate(tab)); closeButton.addEventListener('click', () => close(tab));
    failure.querySelector('[data-workspace-retry]').addEventListener('click', () => retryLoad(tab));
    button.addEventListener('keydown', event => {
      let index = tabs.indexOf(tab);
      if (event.key === 'ArrowRight') index = (index + 1) % tabs.length;
      else if (event.key === 'ArrowLeft') index = (index + tabs.length - 1) % tabs.length;
      else if (event.key === 'Delete') { close(tab); return; } else return;
      event.preventDefault(); activate(tabs[index]); tabs[index].button.focus();
    });
    frame.addEventListener('load', () => attach(tab));
    frame.addEventListener('error', () => pageLoadFailed(tab));
    node.append(button, closeButton); bar.append(node); tabs.push(tab); paint(tab);
    pages.append(frame, loading, failure); activate(tab);
    tab.loadTimer = setTimeout(() => pageLoadFailed(tab), LOAD_TIMEOUT);
    frame.src = url;
  }
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.data?.type !== 'workspace:ready') return;
    const tab = tabs.find(item => item.frame.contentWindow === event.source);
    if (tab) attach(tab);
  });
  document.querySelectorAll('#topnav a').forEach(link => link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || link.target) return;
    // 现场工作（/field/）：交还浏览器原生导航整页进入，不另开浏览器标签页，也不塞进工作区 iframe。
    if (/^\/field\/?$/.test(new URL(link.href).pathname)) return;
    event.preventDefault(); open(link.href, link.textContent.trim());
  }));
  function reload(tab) {
    tab.resolvingVisit = true;
    showLoading(tab);
    if (tab.loadTimer) clearTimeout(tab.loadTimer);
    tab.loadTimer = setTimeout(() => pageLoadFailed(tab), LOAD_TIMEOUT);
    tab.frame.contentWindow.location.reload();
  }
  const refresh = () => {
    if (active && !active.isLoading && !active.submitted && allowDiscard(active)) {
      active.dirty = false;
      if (active.failed) retryLoad(active);
      else reload(active);
    }
  };
  document.getElementById('workspaceRefresh').addEventListener('click', refresh);
  document.getElementById('workspaceNoticeRefresh').addEventListener('click', refresh);
  const closeOthers = () => {
    const others = tabs.filter(tab => tab !== active);
    if (others.some(tab => tab.dirty) && !window.uiConfirm('其他标签中有未保存内容，确认全部放弃并关闭？')) return;
    others.forEach(tab => { tab.dirty = false; close(tab); });
  };
  document.getElementById('workspaceCloseOthers').addEventListener('click', closeOthers);
  document.getElementById('workspaceMobileRefresh')?.addEventListener('click', () => { closeMobileMenu(); refresh(); });
  document.getElementById('workspaceMobileCloseOthers')?.addEventListener('click', () => { closeMobileMenu(); closeOthers(); });
  mobileBack?.addEventListener('click', goBack);
  function recordVisit(tab) {
    const entry = {key: key(tab.url), url: tab.url, tab};
    const last = visits[visits.length - 1];
    if (last && last.tab === tab && (tab.resolvingVisit || (last.key === entry.key && last.url === entry.url))) {
      last.key = entry.key;
      last.url = entry.url;
      return;
    }
    if (last && last.key === entry.key && last.url === entry.url) {
      last.tab = tab;
      return;
    }
    visits.push(entry);
    if (visits.length > 40) visits.shift();
  }
  function restoreVisit(entry) {
    const live = (entry.tab && tabs.includes(entry.tab) ? entry.tab : null)
      || tabs.find(tab => key(tab.url) === entry.key);
    if (live) {
      if (live.url !== entry.url) {
        live.resolvingVisit = true;
        showLoading(live);
        if (live.loadTimer) clearTimeout(live.loadTimer);
        live.loadTimer = setTimeout(() => pageLoadFailed(live), LOAD_TIMEOUT);
        live.frame.src = entry.url;
      }
      activate(live);
      return;
    }
    open(entry.url);
  }
  function closeMobileMenu() {
    const nav = document.getElementById('topnav');
    if (!nav?.classList?.contains?.('open')) return;
    nav.classList.remove('open');
    document.body?.classList.remove('workspace-menu-open');
    document.querySelectorAll('.mobile-menu-toggle').forEach(toggle => toggle.setAttribute('aria-expanded', 'false'));
  }
  function hasPreviousVisit() {
    return Boolean(active && visits.slice(0, -1).some(entry => entry.url !== active.url));
  }
  function canGoBack() {
    if (fromField) return true;
    if (!active) return false;
    return visits.length > 1 || (!startedAtHome && key(active.url) !== '/');
  }
  function goBack() {
    closeMobileMenu();
    if (fromField && !hasPreviousVisit()) {
      openFieldWork();
      return;
    }
    if (!active) return;
    const currentKey = key(active.url), currentUrl = active.url;
    while (visits.length > 1) {
      visits.pop();
      const previous = visits[visits.length - 1];
      if (!previous) break;
      if (previous.key === currentKey && previous.url === currentUrl) continue;
      historyLock = true;
      restoreVisit(previous);
      historyLock = false;
      syncMobileChrome();
      return;
    }
    if (!startedAtHome && currentKey !== '/') {
      historyLock = true;
      open('/');
      historyLock = false;
    }
    syncMobileChrome();
  }
  function syncMobileChrome() {
    if (mobileTitle) mobileTitle.textContent = active?.title || T('工作区');
    if (mobileBack) {
      const enabled = canGoBack();
      const label = fromField && !hasPreviousVisit() ? T('现场工作') : T('返回');
      if (mobileBackLabel) mobileBackLabel.textContent = label;
      mobileBack.disabled = !enabled;
      mobileBack.setAttribute('aria-label', label);
      mobileBack.setAttribute('aria-disabled', String(!enabled));
    }
    if (active) document.title = active.title + ' - ' + T('工作区');
  }
  function syncMobileOverlayOffset() {
    const nav = document.getElementById('workspaceMobileNav');
    const root = document.documentElement;
    if (!nav || !root?.style || typeof nav.getBoundingClientRect !== 'function') return;
    if (nav.offsetParent === null && nav !== root) return;
    root.style.setProperty('--workspace-nav-bottom', nav.getBoundingClientRect().bottom + 'px');
  }
  window.addEventListener('resize', syncMobileOverlayOffset);
  mobileMenu?.addEventListener('click', () => queueMicrotask(syncMobileOverlayOffset));
  if (mobileMenu) mobileMenu.setAttribute('aria-controls', 'topnav topbar-account');
  window.addEventListener('beforeunload', event => {
    if (tabs.some(tab => tab.dirty)) { event.preventDefault(); event.returnValue = ''; }
  });
  const retryFailedTabs = () => {
    if (!navigator.onLine) return;
    tabs.filter(tab => tab.failed).forEach(tab => retryLoad(tab));
  };
  window.addEventListener('online', retryFailedTabs);
  window.addEventListener('pageshow', retryFailedTabs);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) retryFailedTabs(); });
  function frameTitle(tab) { tab.frame.title = tab.title; }
  window.addEventListener('hashchange', () => {
    if (historyLock) return;
    try {
      const url = decodeURIComponent(location.hash.slice(1)) || '/';
      if (active && active.url === url) return;
      open(url);
    } catch { open('/'); }
  });
  try { open(decodeURIComponent(location.hash.slice(1)) || '/'); } catch { open('/'); }
  if (!tabs.length) open('/');
})();

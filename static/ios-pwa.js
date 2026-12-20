/* iOS Safari / standalone PWA helpers.
   - Dismissible Add to Home Screen tip (iOS has no beforeinstallprompt)
   - Keep same-origin target=_blank / PDF previews inside the standalone window
   - Register service workers with updateViaCache:none so deploys are not stuck
*/
(() => {
  const DISMISS_KEY = 'prasinos-ios-a2hs-dismissed';

  function isIosDevice() {
    const ua = navigator.userAgent || '';
    if (/iPad|iPhone|iPod/.test(ua)) return true;
    return navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1;
  }

  function isIosSafari() {
    if (!isIosDevice()) return false;
    const ua = navigator.userAgent || '';
    return !/CriOS|FxiOS|EdgiOS|OPiOS|mercury/i.test(ua);
  }

  function isStandaloneDisplay() {
    try {
      if (window.navigator.standalone === true) return true;
      if (window.matchMedia('(display-mode: standalone)').matches) return true;
      if (window.top && window.top !== window) {
        if (window.top.navigator.standalone === true) return true;
        if (window.top.matchMedia('(display-mode: standalone)').matches) return true;
      }
    } catch (_) { /* cross-origin parent */ }
    return false;
  }

  function markStandalone() {
    if (!isStandaloneDisplay()) return;
    document.documentElement.classList.add('ios-standalone');
    document.body?.classList.add('ios-standalone');
  }

  function dismissed() {
    try { return localStorage.getItem(DISMISS_KEY) === '1'; } catch (_) { return false; }
  }

  function rememberDismissed() {
    try { localStorage.setItem(DISMISS_KEY, '1'); } catch (_) { /* private mode */ }
  }

  function installTipHost() {
    return document.querySelector('[data-ios-install-tip]') || document.body;
  }

  function showInstallTip() {
    if (window.parent !== window) return;
    if (!isIosSafari() || isStandaloneDisplay() || dismissed()) return;
    if (document.querySelector('.ios-install-tip')) return;
    const tip = document.createElement('aside');
    tip.className = 'ios-install-tip no-print';
    tip.setAttribute('role', 'status');
    const copy = document.createElement('p');
    copy.textContent = '用 Safari 打开本页后，点底部分享按钮，再选「添加到主屏幕」，即可像 App 一样全屏使用。';
    tip.append(copy);
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'ios-install-dismiss';
    close.setAttribute('aria-label', '关闭安装提示');
    close.textContent = '关闭';
    close.addEventListener('click', () => {
      rememberDismissed();
      tip.remove();
    });
    tip.append(close);
    const host = installTipHost();
    host.insertBefore(tip, host.firstChild);
  }

  function sameOriginUrl(href) {
    try {
      const url = new URL(href, location.href);
      return url.origin === location.origin ? url : null;
    } catch (_) {
      return null;
    }
  }

  function looksLikePreview(url) {
    const path = url.pathname.toLowerCase();
    return path.endsWith('.pdf')
      || path.includes('/pdf')
      || path.includes('/preview')
      || path.includes('/export');
  }

  function openStandalonePreview(link, url) {
    const dialog = document.getElementById('documentAttachmentPreviewDialog');
    const frame = document.getElementById('documentAttachmentPreviewFrame');
    const title = document.getElementById('documentAttachmentPreviewTitle');
    const download = document.getElementById('documentAttachmentPreviewDownload');
    if (!dialog || !frame || typeof dialog.showModal !== 'function') return false;
    if (title) title.textContent = link.dataset.previewName || link.textContent.trim() || '预览';
    frame.src = url.href;
    if (download) download.href = link.dataset.downloadUrl || url.href;
    if (!dialog.open) dialog.showModal();
    return true;
  }

  function onStandaloneLinkClick(event) {
    if (!isStandaloneDisplay() || event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.('a[href]');
    if (!link || link.hasAttribute('download')) return;
    const url = sameOriginUrl(link.href);
    if (!url) return;
    const blank = (link.getAttribute('target') || '').toLowerCase() === '_blank';
    if (!blank && !looksLikePreview(url)) return;
    if (looksLikePreview(url) && openStandalonePreview(link, url)) {
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    if (blank) {
      event.preventDefault();
      location.assign(url.href);
    }
  }

  function registerWorker(scriptUrl, scope) {
    if (!('serviceWorker' in navigator) || !scriptUrl) return;
    const options = { updateViaCache: 'none' };
    if (scope) options.scope = scope;
    navigator.serviceWorker.register(scriptUrl, options).then((registration) => {
      registration.update().catch(() => {});
    }).catch(() => {});
  }

  function boot() {
    markStandalone();
    showInstallTip();
    document.addEventListener('click', onStandaloneLinkClick, true);
    const mainWorker = document.documentElement.dataset.appServiceWorker;
    if (mainWorker) registerWorker(mainWorker, '/');
    if (document.body?.classList.contains('field-pwa')) registerWorker('/field/sw.js');
  }

  window.PrasinosIosPwa = { isIosSafari, isStandaloneDisplay, showInstallTip };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();
})();

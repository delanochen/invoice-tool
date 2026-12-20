const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');

const root = path.resolve(__dirname, '..');
const read = name => fs.readFileSync(path.join(root, name), 'utf8');

function fixture() {
  return `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>
${read('static/styles.css')}
${read('static/erp-topnav.css')}
${read('static/workspace.css')}
${read('static/erp-buttons.css')}
</style></head>
<body class="workspace-shell">
<header class="topbar no-print"><div class="topbar-inner">
  <div class="topbar-brand"><button type="button" class="mobile-menu-toggle" aria-expanded="false" aria-controls="topnav topbar-account"><span>☰</span> <span>菜单</span></button></div>
    <nav id="topnav"><a href="/service-orders">工单</a><a href="/expenses">报销单</a><a href="/reports">报表</a></nav>
  <div class="topbar-right" id="topbar-account">
    <select class="sidebar-language" aria-label="语言"><option>中文</option></select>
    <span class="topbar-user">陈</span>
    <a class="topbar-logout" href="/logout">退出</a>
  </div>
</div></header>
<main class="main">
<section id="workspace" aria-label="工作区">
  <nav class="workspace-mobile-nav no-print" id="workspaceMobileNav" aria-label="工作区导航">
    <button type="button" id="workspaceMobileBack" class="workspace-mobile-back" aria-label="返回"><span>‹</span><span>返回</span></button>
    <h1 id="workspaceMobileTitle" class="workspace-mobile-title">工作区</h1>
    <button type="button" id="workspaceMobileMenu" class="workspace-mobile-menu mobile-menu-toggle" aria-expanded="false" aria-controls="topnav topbar-account" aria-label="菜单"><span>☰</span><span>菜单</span></button>
  </nav>
  <div class="workspace-mobile-drawer-tools no-print" id="workspaceMobileDrawerTools">
    <button type="button" id="workspaceMobileRefresh">刷新当前页面</button>
    <button type="button" id="workspaceMobileCloseOthers">关闭其他页面</button>
  </div>
  <div class="workspace-toolbar no-print">
    <div id="workspaceTabs" role="tablist" aria-label="已打开页面"></div>
    <button type="button" id="workspaceRefresh">刷新</button>
    <button type="button" id="workspaceCloseOthers">关闭其他</button>
  </div>
  <div id="workspaceNotice" hidden><button type="button" id="workspaceNoticeRefresh">刷新本页</button></div>
  <div id="workspacePages"></div>
</section>
</main>
<script src="/static/erp-topnav.js"></script>
<script src="/static/workspace.js"></script>
</body></html>`;
}

function startServer() {
  const server = http.createServer((req, res) => {
    if (req.url === '/workspace' || req.url.startsWith('/workspace#')) {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(fixture());
      return;
    }
    if (req.url.startsWith('/static/')) {
      const file = path.join(root, req.url.slice(1));
      if (fs.existsSync(file)) {
        res.writeHead(200, { 'Content-Type': 'application/javascript; charset=utf-8' });
        res.end(fs.readFileSync(file));
        return;
      }
    }
    if (req.url === '/reports') {
      res.writeHead(302, { Location: '/reports/service-orders' });
      res.end();
      return;
    }
    const pages = {
      '/': { title: '首页', body: '<a href="/service-orders">工单</a><a href="/expenses">报销单</a><a href="/reports">报表</a>' },
      '/expenses': { title: '报销单', body: '<a href="/">首页</a>' },
      '/service-orders': { title: '工单', body: '<a href="/service-orders/1">SO-TEST1</a>' },
      '/service-orders/1': { title: 'SO-TEST1', body: '<button type="button" onclick="location.href=\'/service-orders/1/edit\'">编辑工单</button>' },
      '/service-orders/1/edit': { title: '编辑工单', body: '<p>编辑工单</p>' },
      '/reports/service-orders': { title: '工单查询', body: '<p>工单查询</p>' },
    };
    const page = pages[req.url.split('?')[0]] || { title: '首页', body: '' };
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(`<!doctype html><html><head><title>${page.title} - 发票工具</title></head>
<body><main class="main"><h1>${page.title}</h1>
${page.body}
<script>
  document.documentElement.dataset.workspaceReady = '1';
  parent.postMessage({type:'workspace:ready'}, location.origin);
</script>
</main></body></html>`);
  });
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(server)));
}

test('desktop workspace keeps tabs and hides the mobile header', { timeout: 60000 }, async () => {
  const { chromium } = require('playwright');
  const server = await startServer();
  const browser = await chromium.launch({ headless: true, ...(process.env.ERP_BUTTON_BROWSER ? { channel: process.env.ERP_BUTTON_BROWSER } : {}) });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    const { port } = server.address();
    await page.goto(`http://127.0.0.1:${port}/workspace`);
    await page.waitForSelector('#workspaceTabs .workspace-tab');
    assert.equal(await page.locator('.workspace-toolbar').isVisible(), true);
    assert.equal(await page.locator('#workspaceMobileNav').isVisible(), false);
    assert.equal(await page.locator('.workspace-tab .workspace-close').count() > 0, true);
    assert.equal(await page.locator('#topnav').isVisible(), true);
  } finally {
    await browser.close();
    server.close();
  }
});

test('mobile workspace uses Back, title and Menu instead of tabs', { timeout: 60000 }, async () => {
  const { chromium } = require('playwright');
  const server = await startServer();
  const browser = await chromium.launch({ headless: true, ...(process.env.ERP_BUTTON_BROWSER ? { channel: process.env.ERP_BUTTON_BROWSER } : {}) });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const { port } = server.address();
    await page.goto(`http://127.0.0.1:${port}/workspace#/expenses`);
    await page.waitForSelector('#workspaceMobileTitle');
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('报销'));
    assert.equal(await page.locator('#workspaceMobileNav').isVisible(), true);
    assert.equal(await page.locator('.workspace-toolbar').isVisible(), false);
    const backBox = await page.locator('#workspaceMobileBack').boundingBox();
    const menuBox = await page.locator('#workspaceMobileMenu').boundingBox();
    assert.ok(backBox.height >= 44 && menuBox.height >= 44);
    await page.locator('#workspaceMobileMenu').click();
    assert.equal(await page.locator('#topnav').isVisible(), true);
    assert.equal(await page.locator('#topbar-account').isVisible(), true);
    assert.equal(await page.locator('.topbar-logout').isVisible(), true);
    assert.equal(await page.locator('.sidebar-language').isVisible(), true);
    await page.locator('#workspaceMobileBack').click();
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('首页') || location.hash === '#%2F' || location.hash === '#/');
    assert.equal(await page.locator('.workspace-toolbar').isVisible(), false);
    assert.equal(await page.locator('.workspace-close').count() > 0, true);
    assert.equal(await page.locator('.workspace-close').first().isVisible(), false);
  } finally {
    await browser.close();
    server.close();
  }
});

test('mobile Back from 编辑工单 returns to the starting page without looping', { timeout: 60000 }, async () => {
  const { chromium } = require('playwright');
  const server = await startServer();
  const browser = await chromium.launch({ headless: true, ...(process.env.ERP_BUTTON_BROWSER ? { channel: process.env.ERP_BUTTON_BROWSER } : {}) });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const { port } = server.address();
    await page.goto(`http://127.0.0.1:${port}/workspace`);
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('首页'));
    await page.locator('#workspaceMobileMenu').click();
    await page.locator('#topnav a[href="/service-orders"]').click();
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('工单'));
    const orders = page.frames().find(frame => frame.url().includes('/service-orders') && !frame.url().includes('/service-orders/'));
    await orders.locator('a[href="/service-orders/1"]').click();
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('SO-TEST1'));
    const detail = page.frames().find(frame => frame.url().includes('/service-orders/1') && !frame.url().includes('/edit'));
    await detail.locator('button', { hasText: '编辑工单' }).click();
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('编辑工单'));
    const titles = [];
    for (let i = 0; i < 6; i++) {
      if (await page.locator('#workspaceMobileBack').isDisabled()) break;
      await page.locator('#workspaceMobileBack').click();
      await page.waitForTimeout(250);
      titles.push(await page.locator('#workspaceMobileTitle').textContent());
    }
    assert.deepEqual(titles, ['SO-TEST1', '工单', '首页']);
    assert.equal(await page.locator('#workspaceTabs .workspace-tab').count(), 3);
  } finally {
    await browser.close();
    server.close();
  }
});

test('mobile Back from a redirected report returns home without reopening it', { timeout: 60000 }, async () => {
  const { chromium } = require('playwright');
  const server = await startServer();
  const browser = await chromium.launch({ headless: true, ...(process.env.ERP_BUTTON_BROWSER ? { channel: process.env.ERP_BUTTON_BROWSER } : {}) });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const { port } = server.address();
    await page.goto(`http://127.0.0.1:${port}/workspace`);
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('首页'));
    await page.locator('#workspaceMobileMenu').click();
    await page.locator('#topnav a[href="/reports"]').click();
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('工单查询'));
    await page.locator('#workspaceMobileBack').click();
    await page.waitForFunction(() => document.getElementById('workspaceMobileTitle').textContent.includes('首页'));
    assert.equal(await page.locator('#workspaceMobileBack').isDisabled(), true);
  } finally {
    await browser.close();
    server.close();
  }
});

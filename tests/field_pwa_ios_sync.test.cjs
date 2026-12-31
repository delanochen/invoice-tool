const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const read = file => fs.readFileSync(path.join(root, file), 'utf8');
const html = read('templates/field_work.html');
const js = read('static/field-work.js');
const selfService = read('static/field-self-service.js');
const i18n = read('static/field-i18n.js');
const sw = read('static/field-sw.js');
const supplement = require('../static/ui-i18n-supplement.js');

function translate(lang, value) {
  const window = {};
  const document = {
    documentElement: { lang }, readyState: 'complete', title: '现场工作 · Prasinos Power',
    addEventListener() {}, body: {},
    createTreeWalker() { return { nextNode() { return false; } }; },
    querySelectorAll() { return []; },
  };
  vm.runInNewContext(i18n, { document, window, globalThis: { uiI18nSupplement: supplement }, NodeFilter: { SHOW_TEXT: 4 } });
  return window.fieldTranslate(value);
}

test('field PWA uses the official four-leaf PNG logo and keeps Logs inside /field/', () => {
  assert.match(html, /\/static\/field-logo-128\.png/);
  assert.doesNotMatch(html, /fw-header"><img src="\/static\/logo\.svg"/);
  assert.match(html, /rel="icon" href="\/static\/field-icon-192\.png"/);
  assert.match(html, /apple-touch-icon[^>]+field-icon-180\.png/);
  assert.match(html, /<span>日志<\/span>/);
  assert.doesNotMatch(html, /bottom-tabs[\s\S]*<span>台账<\/span>/);
  assert.match(html, /id="repairReport"[^>]*href="\/reports\/field-repairs"/);
  assert.match(html, /<iframe id="ledgerRepairFrame"/);
  assert.match(js, /event\.preventDefault\(\);\s*updateProfileAddress\('#ledger\/repairs', true\)/);
  assert.match(js, /repairFrame\.setAttribute\('src', target\)/);
  assert.match(js, /repairFrame\.removeAttribute\('src'\)/);
  assert.match(read('templates/field_repair_report.html'), /data-erp-filter/);
  assert.doesNotMatch(selfService, /function renderRepairRows/);
  assert.match(html, /data-panel="ledgerRepairs"/);
  assert.match(js, /#ledger\/repairs/);
  assert.match(js, /href\.startsWith\('\/reports\/field-repairs'\)/);
  assert.match(selfService, /\/reports\/expenses\?person_id=/);
  assert.match(selfService, /\/reports\/payroll\?worker_id=/);
  assert.match(selfService, /\/reports\/payroll-details\?worker_id=/);
  assert.match(selfService, /\/employee-payments\?employee_id=/);
  assert.match(selfService, /\/users\/' \+ encodeURIComponent\(id\) \+ '\/edit'/);
  assert.match(html, /data-self-service="expenses"/);
  assert.match(html, /data-self-service="pay"/);
  assert.match(html, /data-self-service="info"/);
  assert.match(sw, /field-self-service\.js/);
  assert.match(sw, /field-logo-128\.png/);
});

test('bottom tabs translate to the required zh/en/es labels', () => {
  assert.equal(translate('zh-CN', '拍照'), '拍照');
  assert.equal(translate('zh-CN', '工单'), '工单');
  assert.equal(translate('zh-CN', '日志'), '日志');
  assert.equal(translate('zh-CN', '我的'), '我的');
  assert.equal(translate('en', '拍照'), 'Camera');
  assert.equal(translate('en', '工单'), 'Jobs');
  assert.equal(translate('en', '日志'), 'Logs');
  assert.equal(translate('en', '我的'), 'Me');
  assert.equal(translate('es', '拍照'), 'Cámara');
  assert.equal(translate('es', '工单'), 'Trabajos');
  assert.equal(translate('es', '日志'), 'Registros');
  assert.equal(translate('es', '我的'), 'Perfil');
  assert.equal(translate('en', '我的报销'), 'My Expenses');
  assert.equal(translate('en', '我的工资'), 'My Pay');
  assert.equal(translate('en', '我的信息'), 'My Profile');
  assert.equal(translate('es', '我的报销'), 'Mis gastos');
  assert.equal(translate('es', '我的工资'), 'Mi nómina');
  assert.equal(translate('es', '我的信息'), 'Mi perfil');
});

const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const read = file => fs.readFileSync(path.join(root,file),'utf8');
const html = read('templates/field_work.html');
const css = read('static/field-work.css');
const js = read('static/field-work.js');
const i18n = read('static/field-i18n.js');
const share = read('static/field-ledger-download.js');
const supplement = require('../static/ui-i18n-supplement.js');
const han = /[\u3400-\u9fff]/;

function language(lang, nodes = [], attrs = []) {
  let cursor = -1, handler;
  const window = {};
  const document = {
    documentElement:{lang}, readyState:'loading', title:'现场工作 · Prasinos Power',
    addEventListener(_, cb){handler=cb;},
    createTreeWalker(){return {nextNode(){return ++cursor<nodes.length;}, get currentNode(){return nodes[cursor];}};},
    body:{}, querySelectorAll(){return attrs;},
  };
  vm.runInNewContext(i18n, {document,window,globalThis:{uiI18nSupplement:supplement},NodeFilter:{SHOW_TEXT:4}});
  return {translate:window.fieldTranslate,apply:()=>handler?.()};
}

test('standalone PWA excludes ERP geometry and all dialog actions use touch controls',()=>{
  assert(!html.includes('/static/erp-buttons.css'));
  assert(!/\berp-btn\b/.test(html));
  assert(!/\berp-btn\b/.test(share));
  for(const id of ['cancelDeleteAllDrafts','confirmDeleteAllDrafts','discardDeviceChanges','saveDeviceAndLeave','cancelDeletePendingRepair','confirmDeletePendingRepair']){
    assert.match(html,new RegExp('<button[^>]*(?:class="[^"]*field-touch-action[^"]*"[^>]*id="'+id+'"|id="'+id+'"[^>]*class="[^"]*field-touch-action[^"]*")'));
  }
  assert.match(css,/dialog:not\(\.field-full-page\) :is\(\.field-touch-action, \.dialog-actions button\)\s*\{[^}]*min-height:var\(--ui-target-large\)[^}]*border-radius:var\(--ui-radius-pill\)/);
});
test('camera tag overlay shares the video grid row and uses transparent surface',()=>{
  assert.match(css,/#cameraTagBar\s*\{\s*grid-row:5; grid-column:1;[^}]*z-index:2/);
  assert.match(css,/#cameraStage\s*\{\s*grid-row:5; grid-column:1;/);
  assert.match(css,/\.camera-active \.camera-tag-bar\{[^}]*background:transparent/);
  assert.match(css,/\.camera-active \.camera-tag-chips \.tag-chip\{[^}]*background:rgba\(8,20,17,\.48\)/);
  assert.match(js,/btn\.setAttribute\('aria-pressed', String\(selected\)\)/);
});
test('tag management uses identifiable icons, localized accessible labels and raw custom names',()=>{
  assert.match(html,/id="field-edit-icon"/);assert.match(html,/id="field-delete-icon"/);
  assert.match(js,/tagAction\('tag-edit', '编辑', 'field-edit-icon'\)/);
  assert.match(js,/tagAction\('tag-delete', '删除标签', 'field-delete-icon'\)/);
  assert.match(js,/button\.setAttribute\('aria-label', fieldText\(name\)\)/);
  assert.match(js,/label\.textContent = tag\.label/);
  assert.match(css,/#manageActiveTags \.tag-manage-row button svg\s*\{[^}]*width:var\(--ui-text-title\)/);
});
test('all fixed field template strings actually translate in English initialization',()=>{
  const plain = html.replace(/<script\b[\s\S]*?<\/script>/gi,'').replace(/\{%[\s\S]*?%\}|\{\{[\s\S]*?\}\}/g,' ');
  const texts = [...plain.matchAll(/>([^<>]+)</g)].map(x=>x[1].trim()).filter(x=>han.test(x));
  const attrs = [...plain.matchAll(/\b(?:placeholder|title|aria-label|alt)="([^"]+)"/g)].map(x=>x[1].trim()).filter(x=>han.test(x));
  const nodes = texts.map(nodeValue=>({nodeValue,parentElement:{closest(){return null;}}}));
  const attrsNodes = attrs.map(value=>({value,hasAttribute(k){return k==='aria-label';},getAttribute(){return this.value;},setAttribute(k,v){this.value=v;}}));
  let en=language('en',nodes,attrsNodes);en.apply();
  for(const node of nodes) assert(!han.test(node.nodeValue),node.nodeValue);
  for(const attr of attrsNodes) assert(!han.test(attr.value),attr.value);
  for(const value of [...plain.matchAll(/>([^<>]+)</g)].map(x=>x[1].trim())){
    if (/[a-z]{2,}/i.test(value)&&!han.test(value))assert(['Prasinos Power','15Kw','25Kw'].includes(value),value);
  }
  assert.equal(language('zh-CN').translate('质保信息'),'质保信息');
  assert.equal(en.translate('质保信息'),'Warranty information');
  assert.equal(en.translate('液冷机产品型号'),'Chiller product model');
});
test('runtime sharing templates and confirmed error labels have English translations',()=>{
  const en=language('en');
  for (const m of share.matchAll(/(?:tr|fmt)\('([^']+)'/g)) if(han.test(m[1])) assert(!han.test(en.translate(m[1])),m[1]);
  for(const text of ['网络连接失败，照片已保留，请重试上传。','工单不存在或无权访问。','相册模式','展开文件','删除此步骤？照片会保留在本台设备。','质保初判','＋ 新标签'])assert(!han.test(en.translate(text)),text);
  assert.match(js,/fieldText\('删除标签「'\) \+ tag\.label \+ fieldText/);
  assert.match(js,/detailParts\.join\(' · '\)/);
});

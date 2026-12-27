const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../static/field-work.js'), 'utf8');
const begin = source.indexOf("  $('confirmDeletePendingRepair').addEventListener(");
const end = source.indexOf("  $('cancelDeleteRepairRecord').addEventListener(", begin);
assert(begin >= 0 && end > begin);

function fixture(ok) {
  const calls = [], nodes = new Map();
  let callback;
  const $ = id => {
    if (!nodes.has(id)) nodes.set(id, {
      disabled: false,
      close() { calls.push('close:' + id); },
      addEventListener(_, fn) { callback = fn; },
    });
    return nodes.get(id);
  };
  const context = {
    $, pendingDeleteOpenRepair: { id: 'r1' }, chosenOrder: () => ({ id: 'o1' }),
    profile: { csrf: 'test' }, activeRepair: null,
    requestAPI: async (_, options) => {
      assert.deepEqual(JSON.parse(options.body), { id: 'r1', action: 'delete_pending' });
      return { ok, json: async () => ({ ok, error: '删除失败，请重试。' }) };
    },
    queued: async () => [],
    localStorage: { removeItem() { calls.push('clearDraft'); } },
    repairDraftKey: () => 'test-draft',
    notice: (message, error = false) => calls.push(['notice', message, error]),
    refreshPendingRepairs: async () => calls.push('refresh'),
    renderQueue: async () => calls.push('render'),
  };
  vm.runInNewContext(source.slice(begin, end), context);
  return { calls, click: callback, $ };
}

test('successful repair deletion closes confirmation and refreshes silently', async () => {
  const f = fixture(true);
  await f.click();
  assert.deepEqual(f.calls, [
    'clearDraft', 'close:deletePendingRepairDialog',
    ['notice', '', false], 'refresh', 'render',
  ]);
  assert.equal(f.$('confirmDeletePendingRepair').disabled, false);
});

test('failed deletion keeps confirmation and displays error without refreshing', async () => {
  const f = fixture(false);
  await f.click();
  assert.deepEqual(f.calls, [['notice', '删除失败，请重试。', true]]);
  assert.equal(f.$('confirmDeletePendingRepair').disabled, false);
});

test('routine success messages are no longer promoted to the page banner', () => {
  for (const message of [
    '维修记录及关联照片已删除。', '维修报告已删除。', '本台设备已结案。',
    '已保存初始状态。', '已按确认的信息重做这组水印。', '照片类型已更新为「',
  ]) {
    assert(!source.includes(message), message);
  }
  assert(source.includes("notice('正在识别水印和 EXIF 拍摄日期…')"));
  assert(source.includes("notice('部分照片尚未上传，请检查网络后重试。',true)"));
});

test('tag management expands naturally without changing capture-tag picker', () => {
  const css = fs.readFileSync(path.join(__dirname, '../static/field-work.css'), 'utf8');
  const manager = css.match(/#manageActiveTags\{([^}]+)\}/)?.[1];
  const picker = css.match(/\.tag-chip-list\{([^}]+)\}/)?.[1];
  assert.match(manager, /max-height:none/);
  assert.match(manager, /overflow:visible/);
  assert.match(manager, /grid-template-columns:minmax\(0,1fr\)/);
  assert.match(picker, /max-height:40dvh;overflow:auto/);
  assert.match(css, /#manageActiveTags \.tag-manage-row button\{[^}]*min-width:var\(--ui-target-large\);min-height:var\(--ui-target-large\)/);
});

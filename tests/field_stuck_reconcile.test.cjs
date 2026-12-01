const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8');
const script = fs.readFileSync(path.join(root, 'static/field-work.js'), 'utf8');

test('stuck drafts have a dedicated reconcile entry on the draft card', () => {
  assert.match(html, /id="reconcileDrafts"/);
  assert.match(script, /function isStuckDraft/);
  assert.match(script, /async function reconcileStuckDrafts/);
  assert.match(script, /\$\('reconcileDrafts'\)\.addEventListener\('click', \(\) => \{ reconcileStuckDrafts\(\); \}\)/);
});

test('reconcile only touches the current order and drops the old repair session', () => {
  assert.match(script, /draftMatchesOrder/);
  assert.match(script, /String\(photo\.order_number\) === String\(order\.order_number\)/);
  assert.match(script, /repair_phase: ''/);
  assert.match(script, /equipment_session: ''/);
  assert.match(script, /photo_role: 'other'/);
  assert.match(script, /pending_device: false/);
});

test('reconciled drafts are merged into the current batch, restamped and uploaded', () => {
  const body = script.split('async function reconcileStuckDrafts')[1].split('async function completeBatch')[0];
  assert.match(body, /groupFieldsFrom\(photos, false\)/);
  assert.match(body, /showGroupConfirm\(photos, \{inheritTyped: false\}\)/);
  assert.match(body, /applyGroupWatermark\(photos, fields\)/);
  assert.match(body, /syncQueue\(batch\.id\)/);
  assert.match(body, /order_id: order\.id/);
  assert.match(body, /order_number: order\.order_number/);
});

test('locked drafts show a clear next-step status instead of a generic local draft label', () => {
  assert.match(script, /function draftStatusLabel/);
  assert.match(script, /photo\.pending_device\) return '待保存设备记录'/);
  assert.match(script, /isDeviceInfoPhoto\(photo\)\) return '设备素材照，待归入设备组'/);
  assert.match(script, /inActiveRepair \? '维修后照片，待结案上传' : '维修后照片，待上传'/);
  assert.match(script, /inActiveRepair \? '维修前照片，待结案上传' : '维修前照片，待上传'/);
});

test('before/after and device-info drafts upload on plain retry without closing the repair', () => {
  const body = script.split('async function syncQueue')[1].split('async function reconcileStuckDrafts')[0];
  assert.doesNotMatch(body, /!photo\.repair_phase/);
  // Plain retry no longer excludes photos tied to the open repair or device-info shots;
  // only unsaved device records (pending_device) stay out of the upload queue.
  assert.doesNotMatch(body, /activeRepair && photo\.equipment_session/);
  assert.match(body, /photo\.pending_device/);
});

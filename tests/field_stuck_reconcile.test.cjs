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
  assert.match(script, /chosenOrder\(\)\?\.id/);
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
});

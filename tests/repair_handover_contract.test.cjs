const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const backend = fs.readFileSync(path.join(root, 'field_work.py'), 'utf8');
const script = fs.readFileSync(path.join(root, 'static/field-work.js'), 'utf8');

test('open repair records are scoped by work order, not by the logged-in account', () => {
  assert.match(
    backend,
    /where field_repairs\.order_id = \? and field_repairs\.completed_date is null/,
    'the open-repair list must filter by order and completion only',
  );
  assert.doesNotMatch(
    backend,
    /from field_repairs where order_id = \? and user_id = \? and completed_date is null/,
    'the open-repair list must not hide repairs created by another repairer',
  );
  assert.match(backend, /users\.name as owner_name/);
});

test('a new repairer can continue and finish another repairer\'s record', () => {
  assert.doesNotMatch(backend, /where id = \? and order_id = \? and user_id = \?/);
  assert.doesNotMatch(backend, /where id = \? and order_id = \? and user_id = \? and completed_date is null/);
  assert.doesNotMatch(
    backend,
    /where order_id = \? and equipment_session = \? and photo_type = 'equipment' and user_id = \?/,
  );
});

test('the pending-repair picker marks repairs owned by another repairer', () => {
  assert.match(script, /row\.is_mine === false && row\.owner_name/);
  assert.match(script, /fieldText\('维修人员'\)/);
});

test('pending repair deletion removes its record and linked photo rows only while still open', () => {
  assert.match(backend, /if data\.get\('action'\) == 'delete_pending':/);
  assert.match(backend, /row\['completed_date'\] is not None/);
  assert.match(backend, /delete from field_photos where order_id = \? and equipment_session = \?/);
  assert.match(backend, /delete from field_repairs where id = \? and order_id = \?/);
  assert.match(fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8'), /id="deletePendingRepair"/);
  assert.match(script, /action:'delete_pending'/);
  assert.match(script, /deletePendingRepairDialog/);
  assert.doesNotMatch(script, /if \(!repair \|\| activeRepair\?\.id === repair\.id/);
  assert.doesNotMatch(script, /disabled = !selectedRepair \|\| activeRepair\?\.id === selectedRepair\.id/);
  assert.match(script, /selectedRepair\.can_delete === false/);
});

test('repair report supplier is no longer entered by hand', () => {
  assert.doesNotMatch(script, /supplier:\s*'fieldReportSupplier'/);
  assert.doesNotMatch(fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8'), /fieldReportSupplier/);
});

test('AI alarm recognition uses an emphasized T button beside the fault label', () => {
  const template = fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8');
  assert.match(template, /<div class="field-report-fault-row"><label for="fieldReportFault">故障现象<\/label><button id="fieldReportAlarm"[^>]*>T<\/button><\/div>/);
  assert.match(fs.readFileSync(path.join(root, 'static/field-work.css'), 'utf8'), /\.field-report-alarm-scan/);
  assert.doesNotMatch(template, /拍告警 · AI 识别/);
});

test('missing closeout fields highlight their own titles without a generic checklist line', () => {
  assert.match(script, /function markMissingRepairFields\(missing\)/);
  assert.match(script, /field-required-missing/);
  assert.doesNotMatch(script, /结案前还需填写：/);
  assert.doesNotMatch(script, /必填项已齐，可以结案/);
});

test('repair closeout button stays short on mobile', () => {
  assert.match(script, /mode === 'batch' \? '保存并下一台' : '结案'/);
  assert.doesNotMatch(script, /结案并生成报告/);
});

test('device counts remain visible without job-mode controls or the photo-type prompt', () => {
  const template = fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8');
  assert.match(template, /class="field-device-counts muted"/);
  assert.match(template, /id="fieldBatchCount"/);
  assert.match(template, /id="fieldRepairCount"/);
  assert.match(template, /id="photoTypeSeg"/);
  assert.doesNotMatch(template + script, /fieldJobMode|data-job-mode|kindStatus|请选择照片类型/);
});

test('date and file controls share an aligned height and type buttons have visible gaps', () => {
  const css = fs.readFileSync(path.join(root, 'static/field-work.css'), 'utf8');
  const template = fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8');
  for (const id of ['fieldReportDateButton', 'fieldReportList', 'loadPendingRepairs', 'saveWorkLog', 'completeRepair', 'shutterButton', 'cameraAlbumButton', 'arrivalKind', 'safetyKind', 'equipmentKind', 'departureKind']) {
    const button = template.match(new RegExp('<button[^>]*id="' + id + '"[^>]*>'))?.[0] || '';
    assert.match(button, /class="[^"]*\berp-btn\b/);
  }
  assert.match(css, /\.upload-type-seg\{[^\n]*gap:8px/);
  assert.match(css, /#photoTypeSeg button\[aria-pressed=true\]\{[^\n]*background:#11634d/);
});

test('chiller report product model is a 15Kw or 25Kw selection with a 15Kw default', () => {
  const template = fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8');
  assert.match(template, /id="fieldReportProductModel"><option value="15Kw">15Kw<\/option><option value="25Kw">25Kw<\/option>/);
  assert.match(script, /name === 'product_model' \? '15Kw' : ''/);
  assert.match(backend, /report\['product_model'\] not in \{'15Kw', '25Kw'\}/);
});

test('after-repair capture defaults to the selected technician and drops the old owner', () => {
  assert.match(script, /repair\.is_mine === false/);
  assert.match(script, /\$\('technicianSelect'\)\.value === String\(repair\.user_id\)/);
  assert.match(script, /\$\('technicianSelect'\)\.value = String\(profile\.user\.id\)/);
  assert.match(script, /const technician = profile\.technicians\.find\(person => String\(person\.id\) === \$\('technicianSelect'\)\.value\)/);
});

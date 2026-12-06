const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8');
const script = fs.readFileSync(path.join(root, 'static/field-work.js'), 'utf8');

test('notes and work content stay on the capture screen and uploads can request a watermark', () => {
  const device = html.match(/<fieldset id="deviceSession"[^>]*>/)[0];
  assert.doesNotMatch(device, /\shidden(?:\s|>)/);
  assert.match(html, /id="photoNote"/);
  assert.match(html, /id="repairWork"/);
  assert.match(html, /id="repairFault"/);
  // 照片备注折叠区已移除，备注输入框改为内嵌隐藏保留水印备注来源。
  assert.doesNotMatch(html, /id="captureExtras"/);
  assert.doesNotMatch(script, /\$\('captureExtras'\)\.addEventListener/);
  assert.match(script, /\$\('photoNote'\)\.value\.trim\(\)/);
  assert.match(script, /\$\('repairWork'\)\.value\.trim\(\)/);
  assert.match(script, /awaiting_watermark/);
  assert.match(script, /applyGroupWatermark/);
  assert.match(script, /client_watermarked/);
  // 重试上传直接进入上传队列，不再先弹本组确认窗口。
  assert.match(script, /\$\('retryUpload'\)\.addEventListener\('click', \(\) => \{ syncQueue\(\); \}\)/);
  // 待水印草稿不再阻塞上传：上传时只上报 client_watermarked 标记，队列不再按 awaiting_watermark 拦截。
  assert.match(script, /data\.append\('client_watermarked', String\(!optOut && photo\.awaiting_watermark !== true\)\)/);
  assert.match(script, /unionGroupFields/);
});

test('the type selector is available before shooting', () => {
  const fieldset = html.match(/<fieldset id="captureKind"[^>]*>/)[0];
  // 类型改到拍照前的顶部分段按钮选定，不再等到拍完才出现。
  assert.doesNotMatch(fieldset, /\shidden(?:\s|>)/);
  assert.match(html, /id="shutterButton"/);
  assert.match(html, /id="cameraBar"/);
  assert.doesNotMatch(html, /id="shutterFile"/);
  assert.match(script, /\$\('shutterButton'\)\.addEventListener\('click', \(\) => openCamera\(false\)\)/);
  assert.match(script, /groupWatermarkTime/);
  assert.match(script, /requestTimePassword/);
  assert.match(html, /id="albumWatermarkChoice"/);
  assert.match(html, /添加水印/);
  // 相册照片勾选「保留原图」后走 watermark_opt_out 标记，不再写旧的 field-album-watermark 键。
  assert.match(script, /watermark_opt_out/);
  const timeSettings = html.match(/<div id="timeSettings"[^>]*>/)[0];
  assert.doesNotMatch(timeSettings, /\shidden(?:\s|>)/);
  assert.match(html, /class="capture-top"/);
});

test('capture type comes from the pre-shoot selector, with no post-capture sheet', () => {
  // 拍完不再弹「这张照片是什么」，弹窗与其配套函数整体下线。
  assert.doesNotMatch(html, /id="photoRoleDialog"/);
  assert.doesNotMatch(script, /askPhotoRole|finishPhotoRole|reclassifyPhoto|field-last-photo-role/);
  // 类型在拍照前选定：四个分段按钮 + 类型映射仍是现行入口。
  for (const kind of ['arrival', 'safety', 'equipment', 'departure']) {
    assert.match(html, new RegExp(`data-kind="${kind}"`));
  }
  assert.match(script, /batch\?\.type === 'arrival' \? 'arrival'/);
  assert.match(script, /nameplate:'equipment'/);
  assert.match(script, /other:'equipment'/);
  assert.match(script, /role-badge/);
  assert.match(script, /session\.session_id \+ ':' \+ photo\.photo_type/);
});

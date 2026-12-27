const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'templates/field_work.html'), 'utf8');
const script = fs.readFileSync(path.join(root, 'static/field-work.js'), 'utf8');
const css = fs.readFileSync(path.join(root, 'static/field-work.css'), 'utf8');
const worker = fs.readFileSync(path.join(root, 'static/field-sw.js'), 'utf8');

const pickers = ['albumFileWithWatermark', 'albumFileWithoutWatermark', 'retryRecognitionFile', 'retryAlbumFile'];

test('album inputs are tappable on iOS and accept HEIC', () => {
  assert.match(css, /\[hidden\]\{display:none!important\}/);
  for (const id of pickers) {
    const tag = html.match(new RegExp(`<input\\b[^>]*\\bid="${id}"[^>]*>`));
    assert.ok(tag, id);
    assert.doesNotMatch(tag[0], /\shidden(?:\s|=|>)/, id);
    assert.match(tag[0], /class="ios-file-input"/, id);
    assert.match(tag[0], /accept="image\/\*,\.heic,\.heif,\.avif"/, id);
  }
  assert.match(html, /id="cameraAlbumButton"/);
  assert.match(html, /id="albumWatermarkChoice"/);
  assert.match(script, /cameraAlbumButton/);
  assert.match(script, /chooseAlbumWatermark/);
  assert.match(script, /input\.value = ''/);
  assert.match(script, /imageOrientation:\s*'from-image'/);
  assert.match(worker, /prasinos-field-187/);
  assert.match(worker, /field-native-bridge\.js/);
  const retry = html.match(/<input\b[^>]*\bid="retryRecognitionFile"[^>]*>/);
  assert.ok(retry);
  assert.match(retry[0], /capture="environment"/);
  const albumRetry = html.match(/<input\b[^>]*\bid="retryAlbumFile"[^>]*>/);
  assert.ok(albumRetry);
  assert.doesNotMatch(albumRetry[0], /capture=/);
});

test('recognition shows a cancelable wait state for the nameplate and the fault screen', () => {
  assert.match(html, /正在识别铭牌，请稍候…/);
  assert.match(html, /id="recognizeOverlayElapsed"/);
  assert.match(html, /id="cancelRecognize"/);
  assert.match(html, /id="overlayRetry"/);
  assert.match(html, /id="overlayManual"/);
  assert.match(script, /正在识别铭牌，请稍候…/);
  assert.match(script, /正在识别手操器屏幕，请稍候…/);
  assert.match(script, /已等待 /);
  assert.match(script, /识别超时/);
  assert.match(css, /recognize-spin/);
});

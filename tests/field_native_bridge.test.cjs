const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.join(__dirname, '..');
const bridgeSource = fs.readFileSync(path.join(root, 'static/field-native-bridge.js'), 'utf8');
const workSource = fs.readFileSync(path.join(root, 'static/field-work.js'), 'utf8');

test('bridge stays inactive without the native host flag', async () => {
  const context = {window: {}, document: {documentElement: {classList: {add() {}}}}, console};
  context.window = context;
  vm.runInNewContext(bridgeSource, context);
  assert.equal(context.window.PPFieldNative.available(), false);
});

test('bridge activates only when the iOS reply handler exists', async () => {
  const calls = [];
  const context = {
    window: {
      PPNativeHost: true,
      webkit: {messageHandlers: {ppNativeReply: {postMessage: async payload => { calls.push(payload); return {ok: true}; }}}},
    },
    document: {documentElement: {classList: {added: [], add(name) { this.added.push(name); }}}},
    console,
  };
  context.window.document = context.document;
  vm.runInNewContext(bridgeSource, context);
  assert.equal(context.window.PPFieldNative.available(), true);
  await context.window.PPFieldNative.call('ready');
  assert.equal(calls[0].method, 'ready');
});

test('field work keeps the browser camera and IndexedDB path', () => {
  assert.match(workSource, /navigator\.mediaDevices\.getUserMedia/);
  assert.match(workSource, /indexedDB\.open\('prasinos-field-photos'/);
  assert.match(workSource, /nativeApp\(\)/);
  assert.match(workSource, /PPFieldNative\.capturePhoto/);
});

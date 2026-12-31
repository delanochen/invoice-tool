const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, '../static/field-work.js'), 'utf8');
const begin = source.indexOf('  function equipmentCaptureReady(');
const end = source.indexOf('  async function openCamera(', begin);
assert(begin >= 0 && end > begin);
function setup() {
  const elements = new Map();
  const $ = id => {
    if (!elements.has(id)) elements.set(id, {disabled:false});
    return elements.get(id);
  };
  const context = vm.createContext({$, batch:{type:'equipment'}, activeRepair:null,
    deviceSession:null, profile:{can_capture:true}, captureLockSnapshot:null, chosenOrder:()=>({id:12})});
  vm.runInContext(source.slice(begin, end), context);
  const verify = expected => {
    context.refreshCaptureAvailability();
    for (const id of ['openCamera','shutterButton','cameraAlbumButton']) assert.equal($(id).disabled, expected, id);
    assert.equal($('nextDevice').disabled, false);
  };
  return {context, $, verify};
}
test('equipment capture and album require a selected device and re-disable after removal', () => {
  const {context:c,verify} = setup();
  verify(true);
  c.activeRepair={id:'repair',order_id:12};
  verify(false);
  c.activeRepair=null;
  verify(true);
  c.activeRepair={id:'different',order_id:13};
  verify(true);
});
test('non-device photo types remain available without any device', () => {
  const {context:c,verify} = setup();
  for(const type of ['arrival','safety','departure']) {
    c.batch={type};
    verify(false);
  }
  c.batch=null;
  verify(true);
});
test('active OCR lock and capture permissions are not overridden', () => {
  const {context:c,$,verify} = setup();
  c.activeRepair={id:'repair',order_id:12};
  c.profile.can_capture=false;
  verify(true);
  c.profile.can_capture=true;
  c.captureLockSnapshot=[];
  verify(true);
  c.captureLockSnapshot=null;
  verify(false);
});
test('missing device no longer raises the top warning and dedicated recognition remains independent', () => {
  assert.equal(source.includes("notice('请先选择或添加设备。'"), false);
  assert.ok(source.includes('if (!recognitionOnly && !equipmentCaptureReady() && !addingDevice())'));
  assert.ok(source.includes("destination === 'general' && !equipmentCaptureReady()"));
});

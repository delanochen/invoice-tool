const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../static/field-work.js'), 'utf8');
const slice = (start, end) => {
  const a = source.indexOf(start), b = source.indexOf(end, a);
  assert(a >= 0 && b > a); return source.slice(a, b);
};

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
}

function reportFixture(result, refreshError) {
  const calls = [], nodes = new Map();
  const $ = id => {
    if (!nodes.has(id)) nodes.set(id, {
      disabled:false, open:false, value:'2026-12-27', textContent:'',
      events:{}, showModal() { this.open = true; },
      close() { this.open = false; calls.push('close'); },
      addEventListener(event, fn) { this.events[event] = fn; },
    });
    return nodes.get(id);
  };
  const list = $('fieldReportDownloads'); list.textContent = 'old row and export controls';
  const context = {
    $, chosenOrder: () => ({id:1}), profile:{csrf:'test'}, fieldText:s=>s,
    requestAPI: async (url, options) => {
      calls.push('POST'); assert.equal(url,'/api/field/repairs/record/delete');
      assert.deepEqual(JSON.parse(options.body), {token:'token'});
      return typeof result === 'function' ? result() : {ok:result.ok, json:async()=>result};
    },
    notice:(s, err=false) => calls.push(['notice',s,err]),
    loadChillerReports:async showLinks => {
      assert.equal(showLinks,true);
      assert.equal($('deleteRepairRecordDialog').open,false);
      assert.notEqual(list.textContent,'old row and export controls');
      calls.push('reload');
      if (refreshError) throw new Error('network error');
      list.textContent = 'fresh rows';
    },
  };
  vm.createContext(context);
  vm.runInContext(slice('  let pendingDeleteRepair = null;', '  let pendingDeleteOpenRepair = null;') +
    slice('  function closeDeleteRepairRecord()', '  function autoLoadChillerReports('), context);
  vm.runInContext("confirmDeleteRepairRecord('token','device','2026-12-27')",context);
  return {calls, $, list, click:()=>$('confirmDeleteRepairRecord').events.click()};
}
for (const deleted of [1,0]) test('report deletion closes and redraws silently, deleted='+deleted,async()=>{
  const f=reportFixture({ok:true,deleted});
  await f.click();
  assert.deepEqual(f.calls,['POST','close',['notice','',false],'reload']);
  assert.equal(f.list.textContent,'fresh rows');
  assert.equal(f.$('deleteRepairRecordDialog').open,false);
  assert.equal(f.$('confirmDeleteRepairRecord').disabled,false);
});
test('failed deletion retains confirmation and does not remove a real report',async()=>{
  const f=reportFixture({ok:false,error:'permission error'});
  await f.click();
  assert.deepEqual(f.calls,['POST',['notice','permission error',true]]);
  assert.equal(f.$('deleteRepairRecordDialog').open,true);
  assert.equal(f.list.textContent,'old row and export controls');
});
test('successful deletion followed by a failed GET does not resurrect old row',async()=>{
  const f=reportFixture({ok:true,deleted:1},true);
  await f.click();
  assert.equal(f.list.textContent,'network error');
  assert.equal(f.$('deleteRepairRecordDialog').open,false);
});
test('duplicate confirm clicks send only one POST; cancellation blocked during request',async()=>{
  const wait=deferred();
  const f=reportFixture(()=>wait.promise);
  const first=f.click(); await f.click();
  assert.equal(f.$('cancelDeleteRepairRecord').disabled,true);
  let prevented=false;
  f.$('deleteRepairRecordDialog').events.cancel({preventDefault(){prevented=true;}});
  assert(prevented);
  wait.resolve({ok:true,json:async()=>({ok:true,deleted:1})}); await first;
  assert.equal(f.calls.filter(x=>x==='POST').length,1);
  assert.equal(f.$('cancelDeleteRepairRecord').disabled,false);
});
test('copying an address does not show a routine success notice',()=>{
  const copy = slice('  function orderAddressActions(', '  function renderOrders()');
  assert.match(copy,/navigator\.clipboard\.writeText\(address\)/);
  assert(!copy.includes('地址已复制。'));
  assert.match(copy,/notice\('无法复制地址，请长按地址手动复制。', true\)/);
});

function repairFixture(){
  const nodes=new Map(), calls=[];
  const $=id=>{
    if(!nodes.has(id)) nodes.set(id,{disabled:false,hidden:false,value:'',options:[],rebuilds:0,
      replaceChildren(...options){this.options=options;this.value=options[0]?.value||'';this.rebuilds++;}});
    return nodes.get(id);
  };
  function Option(text,value){this.text=text;this.value=value;}
  const storage={};
  Object.defineProperties(storage,{
    getItem:{value:key=>storage[key]??null},
    setItem:{value:(key,value)=>{storage[key]=value;}},
  });
  const doc={hidden:false,body:{dataset:{panel:'camera'}},activeElement:null,querySelector:()=>null};
  const context={
    $, Option, profile:{user:{id:10}}, chosenOrder:()=>context.order, order:{id:1},
    activeRepair:null, pendingRepairRows:[], fieldText:s=>s, document:doc, localStorage:storage,
    navigator:{onLine:true}, identityReady:true, cameraSelection:null, taking:false,
    processingFiles:false,captureContext:null,syncing:false,ocrBusy:false,manualUploadInProgress:false,
    repairClosing:false,faultPhotos:[], notice:(...args)=>calls.push(args),
    switchRepair:async repair=>{calls.push('switch');context.activeRepair=repair;return true;},
    repairRequest:async()=>({rows:context.rows}), rows:[],
  };
  vm.createContext(context);
  vm.runInContext(slice('  let pendingRepairRequestNumber = ', "  $('loadPendingRepairs').addEventListener("),context);
  return {context,$,calls,storage,doc,refresh:(background=false)=>vm.runInContext('refreshPendingRepairs({background:'+background+'})',context),
    canRefresh:()=>vm.runInContext('canRefreshPendingRepairs()',context),
    auto:()=>vm.runInContext('autoRefreshPendingRepairs()',context)};
}
const row=(id, order_id=1)=>({id,order_id,position_number:id,can_delete:true});
test('foreground polling removes a record closed on another phone and preserves an unchanged selection',async()=>{
  const f=repairFixture(), a=row('a'), b=row('b');
  f.context.rows=[a,b]; await f.refresh();
  f.$('pendingRepairs').value='b';
  const rebuilds=f.$('pendingRepairs').rebuilds;
  await f.refresh(true);
  assert.equal(f.$('pendingRepairs').rebuilds,rebuilds);
  f.context.rows=[b]; await f.refresh(true);
  assert.deepEqual(Array.from(f.$('pendingRepairs').options,x=>x.value),['','b']);
  assert.equal(f.$('pendingRepairs').value,'b');
  f.context.rows=[]; await f.refresh(true);
  assert.equal(f.$('emptyRepairList').hidden,false);
  assert.equal(f.$('deletePendingRepair').disabled,true);
  assert.deepEqual(f.calls,[]);
});
test('remote closure preserves local draft and does not reintroduce it offline',async()=>{
  const f=repairFixture(), a=row('a');
  f.context.rows=[a]; f.context.activeRepair=a;
  f.storage.setItem('field-repair:10:1:a',JSON.stringify({repair:a,report:'unsent'}));
  await f.refresh();
  f.context.rows=[]; await f.refresh(true);
  assert.equal(f.context.activeRepair,null);
  assert.equal(JSON.parse(f.storage.getItem('field-repair:10:1:a')).report,'unsent');
  assert.equal(JSON.parse(f.storage.getItem('field-repair:10:1:a')).no_longer_pending,true);
  f.context.navigator.onLine=false; await f.refresh();
  assert.deepEqual(Array.from(f.$('pendingRepairs').options,x=>x.value),['']);
});
test('remote closure does not reset a currently edited report form',async()=>{
  const f=repairFixture(), a=row('a');
  f.context.rows=[a]; f.context.activeRepair=a; await f.refresh();
  f.doc.activeElement={matches:()=>true};
  f.context.rows=[]; await f.refresh(true);
  assert.equal(f.context.activeRepair,a);
  assert.deepEqual(Array.from(f.$('pendingRepairs').options,x=>x.value),['']);
  f.doc.activeElement=null; await f.refresh(true);
  assert.equal(f.context.activeRepair,null);
});
test('background refresh leaves current rows intact on network failure',async()=>{
  const f=repairFixture(); f.context.rows=[row('a')]; await f.refresh();
  f.context.repairRequest=async()=>{throw new Error('offline');};
  await assert.rejects(f.refresh(true),/offline/);
  assert.deepEqual(Array.from(f.$('pendingRepairs').options,x=>x.value),['','a']);
});
test('out-of-order response from old work order cannot replace current order list',async()=>{
  const f=repairFixture(), wait=deferred();
  f.context.repairRequest=()=>wait.promise;
  const old=f.refresh(); f.context.order={id:2}; f.context.repairRequest=async()=>({rows:[row('new',2)]});
  await f.refresh(); wait.resolve({rows:[row('old')]}); await old;
  assert.deepEqual(Array.from(f.$('pendingRepairs').options,x=>x.value),['','new']);
});
test('polling is paused in background, offline, camera, upload, and native picker states',()=>{
  const f=repairFixture(); assert.equal(f.canRefresh(),true);
  for(const flag of ['taking','processingFiles','syncing','ocrBusy','manualUploadInProgress','repairClosing']){
    f.context[flag]=true; assert.equal(f.canRefresh(),false,flag); f.context[flag]=false;
  }
  f.doc.hidden=true; assert.equal(f.canRefresh(),false); f.doc.hidden=false;
  f.context.navigator.onLine=false; assert.equal(f.canRefresh(),false); f.context.navigator.onLine=true;
  f.doc.activeElement=f.$('pendingRepairs'); assert.equal(f.canRefresh(),false); f.doc.activeElement=null;
  f.doc.body.dataset.panel='ledger'; assert.equal(f.canRefresh(),false);
  assert.match(source,/pendingRepairRefreshMs = 15000/);
  assert.match(source,/setInterval\(autoRefreshPendingRepairs, pendingRepairRefreshMs\)/);
});

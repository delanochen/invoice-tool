const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/workspace.js', 'utf8');

function setup() {
  const timers = new Map(), windowEvents = {}, elements = {}, frames = [];
  let sequence = 0;
  function node(tag) {
    return {tag, hidden:false, handlers:{}, children:[], dataset:{}, attributes:{},
      classList:{toggle(){}, add(){}, remove(){}},
      setAttribute(name,value){this.attributes[name]=value;}, removeAttribute(){}, scrollIntoView(){}, focus(){}, remove(){},
      append(...children){this.children.push(...children);},
      addEventListener(name, fn){(this.handlers[name] ||= []).push(fn);},
      querySelector(selector){return (this.queries ||= {})[selector] ||= node('control');},
    };
  }
  const location = {origin:'https://example.test', pathname:'/workspace', search:'?source=field', hash:'#%2Fservice-orders', assign(url){this.href=url;}};
  const document = {hidden:false, title:'Workspace',
    getElementById:id=>elements[id] ||= node(id),
    querySelectorAll:()=>[], addEventListener(){},
    createElement(tag) {
      const element = node(tag);
      if(tag === 'iframe') {
        const doc = node('document');
        doc.documentElement = {dataset:{}};
        doc.title = '工单 - 发票工具';
        doc.hasMain = false;
        doc.querySelector = selector => selector === '.main' && doc.hasMain ? node('main') : null;
        const win = node('window');
        win.document = doc;
        win.location = {href:'https://example.test/service-orders',pathname:'/service-orders',reload(){element.reloads=(element.reloads || 0)+1;}};
        element.contentWindow = win;
        element.navigations = [];
        Object.defineProperty(element, 'src', {set(value){this.navigations.push(value);}});
        frames.push(element);
      }
      return element;
    }
  };
  const window = {uiConfirm:()=>true, addEventListener(name, fn){windowEvents[name] = fn;}};
  const context = {window, document, location, navigator:{onLine:true}, URL,
    history:{replaceState(){}}, queueMicrotask:fn=>fn(),
    setTimeout(fn, delay){const id=++sequence;timers.set(id,{fn,delay});return id;},
    clearTimeout:id=>timers.delete(id)};
  vm.runInNewContext(source, context);
  const frame = frames[0], doc = frame.contentWindow.document;
  return {frame,frames,doc,timers,windowEvents,location,elements,
    ready() {doc.hasMain=true;doc.documentElement.dataset.workspaceReady='1';},
    message(origin=location.origin, source=frame.contentWindow){windowEvents.message({origin,source,data:{type:'workspace:ready'}});},
    fire(delay){const entry=[...timers.entries()].find(([, timer])=>timer.delay===delay);assert.ok(entry);timers.delete(entry[0]);entry[1].fn();},
    load(){frame.handlers.load[0]();},
    failure(){return elements.workspacePages.children.find(child=>child.className==='workspace-load-failure');},
    loading(){return elements.workspacePages.children.find(child=>child.className==='workspace-loading');}
  };
}

{
  const s=setup();s.ready();s.message();
  assert.equal(s.timers.size,0,'body-ready cancels watchdog before iframe load');
  assert.equal(s.failure().hidden,true);
  assert.equal(s.frame.hidden,false);
  assert.equal(s.frame.navigations.length,1);
  assert.equal(s.loading().hidden,true,'ready page hides loading animation');
  assert.equal(s.frame.attributes['aria-busy'],'false');
}
{
  const s=setup();s.ready();s.fire(45000);
  assert.equal(s.timers.size,0,'watchdog preserves a ready page even if ready message was missed');
  assert.equal(s.failure().hidden,true);
  assert.equal(s.frame.navigations.length,1);
}
{
  const s=setup();s.ready();s.message('https://untrusted.test');
  assert.equal(s.timers.size,1,'foreign origin cannot mark page ready');
  s.message(s.location.origin,{});
  assert.equal(s.timers.size,1,'unrelated window cannot mark page ready');
}
{
  const s=setup();s.ready();s.message();s.load();s.message();
  assert.equal(s.doc.handlers.submit.length,1,'early ready and later load must not duplicate save listeners');
  assert.equal(s.doc.handlers.click.length,1);
}
{
  const s=setup();s.fire(45000);
  assert.equal(s.failure().hidden,false,'actual missing page retains retry behavior');
  s.fire(1200);
  assert.equal(s.frame.navigations.length,2);
  assert.equal(s.loading().hidden,false,'retry displays loading animation');
  assert.equal(s.failure().hidden,true,'retry is not presented as a terminal failure');
}
{
  const s=setup();s.frame.contentWindow.location.pathname='/login';s.load();
  assert.equal(s.location.href,'/login?next='+encodeURIComponent('/workspace?source=field#%2Fservice-orders'),'expired session returns to the same module after login');
}
{
  const s=setup();s.doc.documentElement.dataset.workspaceReady='1';s.fire(45000);
  assert.equal(s.failure().hidden,false,'marker without application content is not ready');
}
{
  const s=setup();
  assert.equal(s.loading().hidden,false,'initial loading is visible');
  assert.equal(s.loading().attributes.role,'status');
  assert.equal(s.frame.attributes['aria-busy'],'true');
  assert.equal(s.failure().hidden,true);
}
{
  const s=setup();s.ready();s.message();
  s.elements.workspaceRefresh.handlers.click[0]();
  assert.equal(s.loading().hidden,false,'refresh shows loading animation');
  assert.equal(s.frame.reloads,1);
  assert.equal(s.frame.attributes['aria-busy'],'true');
  s.fire(45000);
  assert.equal(s.failure().hidden,false,'old document must not conceal a timed-out refresh');
}
{
  const s=setup();s.location.hash='#%2Fservice-orders%2F34';s.windowEvents.hashchange();
  const overlays=s.elements.workspacePages.children.filter(child=>child.className==='workspace-loading');
  assert.equal(overlays.length,2);
  assert.equal(overlays[0].hidden,true,'inactive tab loading indicator stays hidden');
  assert.equal(overlays[1].hidden,false);
}
{
  const s = setup();
  s.ready();
  s.message();
  const template = fs.readFileSync('templates/service_orders.html', 'utf8');
  assert.match(template, /<a class="erp-btn" href="\{\{ url_for\('invoice_merge'\) \}\}">[^<]+<\/a>/);
  const mergeLink = {
    href: '/invoices/merge', dataset: {}, textContent: 'Merge invoices',
    hasAttribute: () => false, getAttribute: () => '/invoices/merge',
  };
  let intercepted = false;
  const click = {target: {closest: () => mergeLink}, button: 0, preventDefault() {intercepted = true;}};
  s.doc.handlers.click[0](click);
  assert.ok(intercepted);
  assert.equal(s.frames.length, 2);
  assert.deepEqual(s.frame.navigations, ['/service-orders']);
  assert.deepEqual(s.frames[1].navigations, ['/invoices/merge']);
  s.doc.handlers.click[0](click);
  assert.equal(s.frames.length, 2, 'reopening reuses the merge tab');
}
console.log('Workspace loading: 11 regressions passed; no network or database');

function openSecondTab(s) {
  const url = new URL('/invoices', s.location.origin);
  s.frame.contentWindow.workspaceOpen(url.href, '发票');
  const second = s.frames[1];
  second.contentWindow.location.href = url.href;
  second.contentWindow.location.pathname = url.pathname;
  second.contentWindow.document.hasMain = true;
  second.handlers.load[0]();
  return second;
}

{
  const s = setup();
  s.ready(); s.message();
  const second = openSecondTab(s);
  const firstButton = s.elements.workspaceTabs.children[0].children[0];
  firstButton.handlers.click[0]();
  assert.equal(s.frame.reloads, undefined, 'fresh tabs do not reload');
  second.contentWindow.document.handlers['workspace:saved'][0]();
  assert.equal(s.frame.reloads, undefined, 'a save does not interrupt the active page');
  s.elements.workspaceTabs.children[1].children[0].handlers.click[0]();
  firstButton.handlers.click[0]();
  assert.equal(s.frame.reloads, 1, 'a stale tab reloads on reactivation');
  assert.equal(s.elements.workspaceNotice.hidden, true);
  s.load();
  assert.equal(s.loading().hidden, false, 'a delayed event from the old document cannot finish the reload');
  firstButton.handlers.click[0]();
  assert.equal(s.frame.reloads, 1, 'a pending refresh is not restarted');
  const nextDocument = Object.assign({}, s.doc, {handlers: {}});
  s.frame.contentWindow.document = nextDocument;
  s.load();
  assert.equal(s.loading().hidden, true, 'the refreshed document finishes loading');
}

{
  const s = setup();
  s.ready(); s.message();
  s.doc.handlers.change[0]({target: {closest: () => ({method: 'post'})}});
  const second = openSecondTab(s);
  second.contentWindow.document.handlers['workspace:saved'][0]();
  s.elements.workspaceTabs.children[0].children[0].handlers.click[0]();
  assert.equal(s.frame.reloads, undefined, 'unsaved input or files block automatic refresh');
  assert.equal(s.elements.workspaceNotice.hidden, false, 'dirty tabs keep their refresh notice');
}

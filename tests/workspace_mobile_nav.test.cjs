const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/workspace.js', 'utf8');

function setup(hash = '#%2F', search = '') {
  const timers = new Map(), windowEvents = {}, elements = {}, frames = [];
  let sequence = 0;
  function node(tag) {
    return {
      tag, hidden: false, disabled: false, handlers: {}, children: [], dataset: {}, attributes: {},
      classList: {
        values: new Set(),
        toggle(name, force) {
          if (force === true) this.values.add(name);
          else if (force === false) this.values.delete(name);
          else if (this.values.has(name)) this.values.delete(name);
          else this.values.add(name);
        },
        add(name) { this.values.add(name); },
        remove(name) { this.values.delete(name); },
        contains(name) { return this.values.has(name); },
      },
      setAttribute(name, value) { this.attributes[name] = value; },
      removeAttribute(name) { delete this.attributes[name]; },
      scrollIntoView() {}, focus() {}, remove() {},
      append(...children) { this.children.push(...children); },
      addEventListener(name, fn) { (this.handlers[name] ||= []).push(fn); },
      querySelector(selector) { return (this.queries ||= {})[selector] ||= node('control'); },
    };
  }
  const location = { origin: 'https://example.test', pathname: '/workspace', hash, search, assign(url) { this.assigned = url; } };
  const document = {
    hidden: false, title: 'Workspace', body: node('body'),
    getElementById: id => elements[id] ||= node(id),
    querySelectorAll: () => [], addEventListener() {},
    createElement(tag) {
      const element = node(tag);
      if (tag === 'iframe') {
        const doc = node('document');
        doc.documentElement = { dataset: {} };
        doc.title = '首页 - 发票工具';
        doc.hasMain = false;
        doc.querySelector = selector => selector === '.main' && doc.hasMain ? node('main') : null;
        const win = node('window');
        win.document = doc;
        win.history = { backs: 0, back() { this.backs += 1; } };
        win.location = {
          href: 'https://example.test/', pathname: '/',
          reload() { element.reloads = (element.reloads || 0) + 1; },
        };
        element.contentWindow = win;
        element.navigations = [];
        Object.defineProperty(element, 'src', { set(value) {
          this.navigations.push(value);
          const path = String(value || '/');
          win.location.pathname = path.split('?')[0];
          win.location.href = 'https://example.test' + path;
        } });
        frames.push(element);
      }
      return element;
    },
  };
  const window = { uiConfirm: () => true, addEventListener(name, fn) { windowEvents[name] = fn; } };
  const context = {
    window, document, location, navigator: { onLine: true }, URL,
    history: { replaceState(_state, _title, url) { location.replaced = url; } }, queueMicrotask: fn => fn(),
    setTimeout(fn, delay) { const id = ++sequence; timers.set(id, { fn, delay }); return id; },
    clearTimeout: id => timers.delete(id),
  };
  vm.runInNewContext(source, context);
  return {
    frames, elements, location, document, windowEvents,
    ready(frame = frames[0], title = '首页 - 发票工具', pathname = '/') {
      const doc = node('document');
      doc.documentElement = { dataset: { workspaceReady: '1' } };
      doc.title = title;
      doc.hasMain = true;
      doc.querySelector = selector => selector === '.main' ? node('main') : (selector === '.page-header' ? null : node('control'));
      doc.addEventListener = (name, fn) => { (doc.handlers[name] ||= []).push(fn); };
      frame.contentWindow.document = doc;
      frame.contentWindow.location.pathname = pathname.split('?')[0];
      frame.contentWindow.location.href = 'https://example.test' + pathname;
      frame.handlers.load[0]();
    },
    openPath(path, title) {
      frames[0].contentWindow.workspaceOpen(path, title);
      const frame = frames[frames.length - 1];
      this.ready(frame, title + ' - 发票工具', path);
      return frame;
    },
  };
}

{
  const s = setup('#%2F');
  s.ready();
  assert.equal(s.elements.workspaceMobileTitle.textContent, '首页');
  assert.equal(s.elements.workspaceMobileBack.disabled, true, 'home with no history disables Back');
}

{
  const s = setup('#%2Fexpenses');
  s.ready(s.frames[0], '报销单 - 发票工具', '/expenses');
  assert.equal(s.elements.workspaceMobileTitle.textContent, '报销单');
  assert.equal(s.elements.workspaceMobileBack.disabled, false, 'deep link can go back to workspace home');
  s.elements.workspaceMobileBack.handlers.click[0]();
  assert.equal(s.frames.length, 2);
  assert.deepEqual(s.frames[1].navigations, ['/']);
}

{
  const s = setup('#%2F');
  s.ready();
  s.openPath('/expenses', '报销单');
  assert.equal(s.elements.workspaceMobileTitle.textContent, '报销单');
  s.openPath('/expenses/12', '报销详情');
  assert.equal(s.elements.workspaceMobileTitle.textContent, '报销详情');
  s.elements.workspaceMobileBack.handlers.click[0]();
  assert.equal(s.elements.workspaceMobileTitle.textContent, '报销单');
  s.elements.workspaceMobileBack.handlers.click[0]();
  assert.equal(s.elements.workspaceMobileTitle.textContent, '首页');
}

{
  const s = setup('#%2Fexpenses');
  s.ready(s.frames[0], '报销单 - 发票工具', '/expenses');
  const tab = { frame: s.frames[0] };
  s.frames[0].contentWindow.location.href = 'https://example.test/expenses?page=2';
  s.frames[0].contentWindow.location.pathname = '/expenses';
  s.frames[0].contentWindow.document = Object.assign({}, s.frames[0].contentWindow.document, {
    title: '报销单 - 发票工具',
    hasMain: true,
    documentElement: { dataset: { workspaceReady: '1' } },
    querySelector: selector => selector === '.main' ? {} : null,
    addEventListener() {},
  });
  s.frames[0].handlers.load[0]();
  s.elements.workspaceMobileBack.handlers.click[0]();
  assert.equal(s.frames[0].contentWindow.history.backs, 0, 'in-page Back restores the visit URL instead of iframe history');
  assert.equal(s.frames[0].navigations.at(-1), '/expenses');
  s.ready(s.frames[0], '报销单 - 发票工具', '/expenses');
  assert.equal(s.elements.workspaceMobileTitle.textContent, '报销单');
}

{
  const s = setup('#%2F');
  s.ready();
  s.openPath('/service-orders', '工单');
  const detail = s.openPath('/service-orders/1', 'SO-TEST1');
  detail.contentWindow.location.href = 'https://example.test/service-orders/1/edit';
  detail.contentWindow.location.pathname = '/service-orders/1/edit';
  detail.contentWindow.document = Object.assign({}, detail.contentWindow.document, {
    title: '编辑工单 - 发票工具',
    hasMain: true,
    documentElement: { dataset: { workspaceReady: '1' } },
    querySelector: selector => selector === '.main' ? {} : null,
    addEventListener() {},
  });
  detail.handlers.load[0]();
  assert.equal(s.elements.workspaceMobileTitle.textContent, '编辑工单');
  const backs = [];
  s.elements.workspaceMobileBack.handlers.click[0]();
  assert.equal(detail.navigations.at(-1), '/service-orders/1');
  s.ready(detail, 'SO-TEST1 - 发票工具', '/service-orders/1');
  backs.push(s.elements.workspaceMobileTitle.textContent);
  s.elements.workspaceMobileBack.handlers.click[0]();
  backs.push(s.elements.workspaceMobileTitle.textContent);
  s.elements.workspaceMobileBack.handlers.click[0]();
  backs.push(s.elements.workspaceMobileTitle.textContent);
  assert.deepEqual(backs, ['SO-TEST1', '工单', '首页']);
  assert.equal(s.frames.length, 3, 'Back from 编辑工单 must not spawn extra tabs');
  assert.equal(detail.contentWindow.history.backs, 0);
}

{
  const s = setup('#%2F');
  s.ready();
  s.frames[0].contentWindow.workspaceOpen('/reports', '报表');
  const frame = s.frames[s.frames.length - 1];
  s.ready(frame, '工单查询 - 发票工具', '/reports/service-orders');
  assert.equal(s.elements.workspaceMobileTitle.textContent, '工单查询');
  s.elements.workspaceMobileBack.handlers.click[0]();
  assert.equal(s.elements.workspaceMobileTitle.textContent, '首页');
  assert.equal(s.frames.length, 2, 'redirected report Back returns home without reopening the alias');
}

console.log('Workspace mobile nav: 6 regressions passed');

const fieldLaunch = setup('#%2Fservice-orders', '?source=field');
fieldLaunch.ready(fieldLaunch.frames[0], 'Work orders', '/service-orders');
assert.equal(fieldLaunch.location.replaced, '/workspace?source=field#%2Fservice-orders');
assert.equal(fieldLaunch.elements.workspaceMobileBackLabel.textContent, '现场工作');
fieldLaunch.openPath('/service-orders/1', 'Order detail');
assert.equal(fieldLaunch.elements.workspaceMobileBackLabel.textContent, '返回');
fieldLaunch.elements.workspaceMobileBack.handlers.click[0]();
assert.equal(fieldLaunch.location.assigned, undefined);
assert.equal(fieldLaunch.elements.workspaceMobileBackLabel.textContent, '现场工作');
fieldLaunch.elements.workspaceMobileBack.handlers.click[0]();
assert.equal(fieldLaunch.location.assigned, '/field/');

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/workspace.js', 'utf8');

function setup(hash = '#%2F') {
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
  const location = { origin: 'https://example.test', pathname: '/workspace', hash };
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
        Object.defineProperty(element, 'src', { set(value) { this.navigations.push(value); } });
        frames.push(element);
      }
      return element;
    },
  };
  const window = { uiConfirm: () => true, addEventListener(name, fn) { windowEvents[name] = fn; } };
  const context = {
    window, document, location, navigator: { onLine: true }, URL,
    history: { replaceState() {} }, queueMicrotask: fn => fn(),
    setTimeout(fn, delay) { const id = ++sequence; timers.set(id, { fn, delay }); return id; },
    clearTimeout: id => timers.delete(id),
  };
  vm.runInNewContext(source, context);
  return {
    frames, elements, location, document, windowEvents,
    ready(frame = frames[0], title = '首页 - 发票工具', pathname = '/') {
      frame.contentWindow.document.hasMain = true;
      frame.contentWindow.document.documentElement.dataset.workspaceReady = '1';
      frame.contentWindow.document.title = title;
      frame.contentWindow.location.pathname = pathname;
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
  assert.equal(s.frames[0].contentWindow.history.backs, 1, 'in-page navigation uses iframe history');
}

console.log('Workspace mobile nav: 4 regressions passed');

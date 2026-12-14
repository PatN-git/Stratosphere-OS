// VM execution harnesses for verify_plan_html.mjs.

import vm from 'vm';
import { MockElement } from './plan_html_dom.mjs';

export function populateWrapChildren(wrap) {
  wrap.children = [
    new MockElement('h1'),
    new MockElement('div', { class: 'period' }),
    new MockElement('div', { class: 'meta' }),
    new MockElement('div', { class: 'toolbar' }),
    new MockElement('div', { class: 'board-layout' }),
    new MockElement('table', { id: 'matrix' }),
    new MockElement('div', { id: 'context' }),
    new MockElement('div', { id: 'options' }),
    new MockElement('div', { id: 'decision' }),
    new MockElement('ul', { id: 'consequences' }),
    new MockElement('div', { id: 'timeline' }),
    new MockElement('div', { id: 'kpis' }),
    new MockElement('div', { id: 'sections' }),
    new MockElement('div', { id: 'compare-grid' }),
    new MockElement('main', { id: 'content', class: 'content' }),
    new MockElement('ul', { id: 'toc-list' }),
    new MockElement('div', { id: 'phases' }),
  ];
}

export function createRenderVmContext({ bodyRoot, wrap, planJson, onDomContentLoaded }) {
  const context = {
    document: {
      documentElement: bodyRoot,
      querySelector: (sel) => {
        if (sel === '.wrap') return wrap;
        return wrap.querySelector(sel) || bodyRoot.querySelector(sel);
      },
      querySelectorAll: (sel) => {
        const results = wrap.querySelectorAll(sel);
        return results.length > 0 ? results : bodyRoot.querySelectorAll(sel);
      },
      getElementById: (id) => {
        if (id === 'plan-data') return { textContent: planJson };
        return bodyRoot.querySelector(`#${id}`);
      },
      addEventListener: (event, listener) => {
        if (event === 'DOMContentLoaded') {
          onDomContentLoaded(listener);
        }
      }
    },
    navigator: {
      clipboard: {
        writeText: () => Promise.resolve()
      }
    },
    window: {
      addEventListener: (event, listener) => {
        if (event === 'DOMContentLoaded') {
          onDomContentLoaded(listener);
        }
      },
      getComputedStyle: (el) => ({
        display: el.style.display || 'block'
      })
    },
    addEventListener: (event, listener) => {
      if (event === 'DOMContentLoaded') {
        onDomContentLoaded(listener);
      }
    },
    localStorage: {
      getItem: () => null,
      setItem: () => {}
    },
    originalColumns: {},
    console: {
      log: () => {},
      error: (...args) => console.error('VM error:', ...args)
    },
    IntersectionObserver: class {
      constructor() {}
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  };
  bodyRoot.classList.remove = () => {};
  bodyRoot.classList.add = () => {};
  vm.createContext(context);
  return context;
}

// Permissive DOM: any id or selector resolves to an element created on demand.
export function bootPage(script, planJson, { storageThrows, readyState }) {
  const created = new Map();
  const get = (key) => {
    if (!created.has(key)) {
      const attrs = key.startsWith('#') ? { id: key.slice(1) } : key.startsWith('.') ? { class: key.slice(1) } : {};
      created.set(key, new MockElement('div', attrs));
    }
    return created.get(key);
  };
  // A browser fires DOMContentLoaded only if the page registered while still loading.
  const dcl = [];
  const on = (event, fn) => { if (event === 'DOMContentLoaded') dcl.push(fn); };
  const planDataEl = { textContent: planJson };
  const context = {
    document: {
      readyState,
      documentElement: get('html'),
      body: get('body'),
      getElementById: (id) => (id === 'plan-data' ? planDataEl : get(`#${id}`)),
      querySelector: (sel) => get(sel),
      querySelectorAll: (sel) => [...created.values()].flatMap((el) => el.querySelectorAll(sel)),
      addEventListener: on,
    },
    window: { addEventListener: on, getComputedStyle: () => ({ display: 'none' }), scrollTo: () => {} },
    addEventListener: on,
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
    setTimeout: () => 0,
    IntersectionObserver: class { observe() {} unobserve() {} disconnect() {} },
    console: { log: () => {}, error: () => {} },
  };
  // Blocked storage: omit the global so any access throws (ReferenceError here,
  // SecurityError in a browser; same control flow). vm ignores sandbox accessors.
  if (!storageThrows) context.localStorage = { getItem: () => null, setItem: () => {} };
  vm.createContext(context);
  let error = null;
  try {
    vm.runInContext(script, context);
    if (readyState === 'loading') dcl.forEach((fn) => fn());
  } catch (e) { error = e; }
  const rendered = [...created.values()].reduce((n, el) => n + String(el.innerHTML).length + String(el.textContent).length, 0);
  const spySections = context.document.querySelectorAll('.spy-section').length;
  const html = [...created.values()].map((el) => String(el.innerHTML)).join('');
  return { error, rendered, spySections, html, context };
}

// DOM, HTML parsing, and template-state helpers for verify_plan_html.mjs.

export const PLAN_DATA_REGEX = /<script\s+id="plan-data"\s+type="application\/json">([\s\S]*?)<\/script>/;

function findScriptBlock(html, predicate) {
  const scriptRegex = /<script>([\s\S]*?)<\/script>/g;
  let m;
  while ((m = scriptRegex.exec(html)) !== null) {
    if (predicate(m[1])) return m[1];
  }
  return '';
}

export function extractRenderScript(html) {
  return findScriptBlock(html, (s) => s.includes('toMarkdown') || s.includes('renderBody'));
}

export function pageScript(html) {
  return findScriptBlock(html, (s) => s.includes('renderBody'));
}

// Helper to walk object leaves
export function getLeafValues(obj, pathList = []) {
  let values = [];
  if (obj === null || obj === undefined) return values;

  if (typeof obj === 'string' || typeof obj === 'number') {
    const lastKey = pathList[pathList.length - 1];
    const excludedKeys = ['id', 'status', 'trend', 'good', 'severity', 'kind', 'done', 'type', 'column', 'dir', 'view_mode'];
    if (!excludedKeys.includes(lastKey)) {
      values.push(String(obj));
    }
    return values;
  }

  if (Array.isArray(obj)) {
    obj.forEach((item, index) => {
      values = values.concat(getLeafValues(item, [...pathList, index]));
    });
    return values;
  }

  if (typeof obj === 'object') {
    Object.keys(obj).forEach(key => {
      values = values.concat(getLeafValues(obj[key], [...pathList, key]));
    });
    return values;
  }

  return values;
}

// Stack-based basic HTML parser for mock DOM
export function parseHTML(html) {
  const root = new MockElement('root');
  const stack = [root];
  const tagRegex = /<(\/?)([a-z0-9-]+)([^>]*?)(\/?)>/gi;
  let lastIndex = 0;
  let match;
  while ((match = tagRegex.exec(html)) !== null) {
    const [, isClose, tagName, attrStr, isSelfClose] = match;
    const textBefore = html.slice(lastIndex, match.index).trim();
    if (textBefore && stack.length > 0) {
      stack[stack.length - 1].textContent += (stack[stack.length - 1].textContent ? ' ' : '') + textBefore;
    }
    lastIndex = tagRegex.lastIndex;

    if (isClose) {
      if (stack.length > 1) {
        stack.pop();
      }
    } else {
      const attrs = {};
      const classMatch = attrStr.match(/class=["']([^"']+)["']/);
      if (classMatch) attrs.class = classMatch[1];
      const idMatch = attrStr.match(/id=["']([^"']+)["']/);
      if (idMatch) attrs.id = idMatch[1];
      const hrefMatch = attrStr.match(/href=["']([^"']+)["']/);
      if (hrefMatch) attrs.href = hrefMatch[1];
      const titleMatch = attrStr.match(/title=["']([^"']+)["']/);
      if (titleMatch) attrs.title = titleMatch[1];
      const styleMatch = attrStr.match(/style=["']([^"']+)["']/);
      if (styleMatch) attrs.style = styleMatch[1];

      const el = new MockElement(tagName.toLowerCase(), attrs);
      if (stack.length > 0) {
        stack[stack.length - 1].children.push(el);
      }
      if (!isSelfClose && !['img', 'input', 'br', 'hr', 'meta', 'link'].includes(tagName.toLowerCase())) {
        stack.push(el);
      }
    }
  }
  const textAfter = html.slice(lastIndex).trim();
  if (textAfter && stack.length > 0) {
    stack[stack.length - 1].textContent += (stack[stack.length - 1].textContent ? ' ' : '') + textAfter;
  }
  return root.children;
}

// Custom lightweight DOM mockup for VM
export class MockElement {
  constructor(tagName = 'div', attrs = {}) {
    this.tagName = tagName;
    this.attrs = attrs;
    this.children = [];
    this.textContent = '';
    this._innerHTML = '';
    this.className = attrs.class || '';
    this.style = {};
    this.classList = {
      add: (c) => {
        const classes = this.className.split(/\s+/).filter(Boolean);
        if (!classes.includes(c)) {
          classes.push(c);
          this.className = classes.join(' ');
        }
      },
      remove: (c) => {
        const classes = this.className.split(/\s+/).filter(Boolean);
        this.className = classes.filter(x => x !== c).join(' ');
      },
      contains: (c) => {
        return this.className.split(/\s+/).includes(c);
      }
    };
  }

  setAttribute(name, val) {
    this.attrs[name] = val;
    if (name === 'class') this.className = val;
  }

  getAttribute(name) {
    if (name === 'class') return this.className;
    return this.attrs[name] || null;
  }

  addEventListener(event, callback) {}

  set innerHTML(val) {
    this._innerHTML = '';
    this.children = parseHTML(val);
  }

  get innerHTML() {
    if (this._innerHTML) return this._innerHTML;
    return this.children.map(c => {
      const attrsStr = Object.entries(c.attrs).map(([k, v]) => ` ${k}="${v}"`).join('');
      const tag = c.tagName;
      if (['img', 'input', 'br', 'hr', 'meta', 'link'].includes(tag)) {
        return `<${tag}${attrsStr}/>`;
      }
      return `<${tag}${attrsStr}>${c.innerHTML || c.textContent}</${tag}>`;
    }).join('');
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  querySelectorAll(selector) {
    const results = [];
    const matches = (el) => {
      if (selector.startsWith('#')) {
        return el.getAttribute('id') === selector.slice(1);
      }
      if (selector.startsWith('.')) {
        const classes = selector.slice(1).split('.');
        return classes.every(c => el.classList.contains(c));
      }
      if (selector.includes('[href=')) {
        const hrefVal = selector.match(/href=["']?([^"']+)["']?/)[1];
        return el.getAttribute('href') === hrefVal;
      }
      return el.tagName.toLowerCase() === selector.toLowerCase();
    };

    const dfs = (el) => {
      if (matches(el)) results.push(el);
      (el.children || []).forEach(child => dfs(child));
    };

    (this.children || []).forEach(child => dfs(child));
    return results;
  }
}

// Helper to determine the template type from data
export function detectTemplateType(data) {
  if (data.columns && data.cards) return 'board';
  if (data.criteria && data.options && data.ratings) return 'trade-off-matrix';
  if (data.events) return 'incident-timeline';
  if (data.context && data.options && data.decision) return 'decision-record';
  if (data.lenses && data.options) return 'wireframe-compare';
  if (data.kpis && data.sections) return 'status-report';
  if (data.sections && data.toc) return 'plan-document';
  if (data.tabs) return 'custom-composition';
  return 'unknown';
}

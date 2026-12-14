// Suite [1]: Lossless Export & Render Validation for plan-html outputs.

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import {
  PLAN_DATA_REGEX,
  MockElement,
  detectTemplateType,
  extractRenderScript,
  getLeafValues,
  parseHTML,
} from './plan_html_dom.mjs';
import { createRenderVmContext, populateWrapChildren } from './plan_html_vm.mjs';

function assertTemplateInvariants(file, data, bodyRoot, assert) {
  const templateType = detectTemplateType(data);
  if (templateType === 'plan-document') {
    const linksCount = bodyRoot.querySelectorAll('.toc-link').length;
    const sectionsCount = bodyRoot.querySelectorAll('.spy-section').length;
    assert(`Invariant: plan-document ${file} matches TOC links (${linksCount}) to sections (${sectionsCount})`, linksCount > 0 && linksCount === sectionsCount);
  } else if (templateType === 'board') {
    const cards = bodyRoot.querySelectorAll('.board-card');
    let allCardsInColumns = true;
    cards.forEach(card => {
      let inCol = false;
      const columns = bodyRoot.querySelectorAll('.board-column');
      columns.forEach(col => {
        if (col.innerHTML.includes(card.getAttribute('id'))) {
          inCol = true;
        }
      });
      if (!inCol) allCardsInColumns = false;
    });
    assert(`Invariant: board ${file} renders all cards (${cards.length}) inside columns`, cards.length > 0 && allCardsInColumns);
  } else if (templateType === 'trade-off-matrix') {
    const cells = bodyRoot.querySelectorAll('.cell-score');
    const expected = data.options.length * data.criteria.length;
    assert(`Invariant: trade-off-matrix ${file} has ratings cell count (${cells.length}) matching options*criteria (${expected})`, cells.length > 0 && cells.length === expected);
  } else if (templateType === 'decision-record') {
    const chosen = bodyRoot.querySelectorAll('.option-card.chosen');
    assert(`Invariant: decision-record ${file} has at least one chosen option card`, chosen.length > 0);
  } else if (templateType === 'incident-timeline') {
    const cards = bodyRoot.querySelectorAll('.event-card');
    assert(`Invariant: incident-timeline ${file} has matching event cards (${cards.length} vs expected ${data.events.length})`, cards.length > 0 && cards.length === data.events.length);
  } else if (templateType === 'status-report') {
    const kpis = bodyRoot.querySelectorAll('.kpi-card');
    const sections = bodyRoot.querySelectorAll('.section');
    assert(`Invariant: status-report ${file} has correct KPI (${kpis.length}) and Section (${sections.length}) counts`, kpis.length === data.kpis.length && sections.length === data.sections.length);
  } else if (templateType === 'wireframe-compare') {
    const badges = bodyRoot.querySelectorAll('.lens-badge');
    const expected = data.options.length * data.lenses.length;
    assert(`Invariant: wireframe-compare ${file} has badge count (${badges.length}) matching options*lenses (${expected})`, badges.length > 0 && badges.length === expected);
  } else if (templateType === 'custom-composition') {
    const tabBtns = bodyRoot.querySelectorAll('.tab-btn');
    assert(`Invariant: custom-composition ${file} has correct initial tab button count`, tabBtns.length > 0);
  }
}

export function runLosslessRenderSuite({ outputDir, mockFiles, assert }) {
  console.log('[1] Lossless Export & Render Validation');

  mockFiles.forEach(file => {
    const filePath = path.join(outputDir, file);
    if (!fs.existsSync(filePath)) {
      assert(`Mock file exists: ${file}`, false);
      return;
    }

    const content = fs.readFileSync(filePath, 'utf-8');

    const match = content.match(PLAN_DATA_REGEX);
    if (!match) {
      assert(`State script present in ${file}`, false);
      return;
    }

    let data;
    try {
      data = JSON.parse(match[1].trim());
      assert(`Parse JSON state in ${file}`, true);
    } catch (err) {
      assert(`Parse JSON state in ${file} (${err.message})`, false);
      return;
    }

    const scriptContent = extractRenderScript(content);
    if (!scriptContent) {
      assert(`Script block found in ${file}`, false);
      return;
    }

    const bodyRoot = new MockElement('body');
    let wrap;
    if (file === 'custom-composition.html') {
      bodyRoot.children = parseHTML(content);
      wrap = bodyRoot.querySelector('.wrap') || bodyRoot;
    } else {
      wrap = new MockElement('div', { class: 'wrap' });
      populateWrapChildren(wrap);
      bodyRoot.children.push(wrap);
    }

    const toast = new MockElement('div', { id: 'toast' });
    const progressLabel = new MockElement('div', { id: 'progress-label' });
    const progressBar = new MockElement('div', { id: 'progress-bar' });
    const readingProgress = new MockElement('div', { id: 'reading-progress' });
    bodyRoot.children.push(toast, progressLabel, progressBar, readingProgress);
    let domContentLoadedListener = null;

    const context = createRenderVmContext({
      bodyRoot,
      wrap,
      planJson: match[1],
      onDomContentLoaded: (listener) => { domContentLoadedListener = listener; },
    });

    try {
      vm.runInContext(scriptContent, context);
      if (typeof context.toMarkdown !== 'function') {
        assert(`toMarkdown defined in ${file}`, false);
        return;
      }

      const md = context.toMarkdown(data);
      assert(`toMarkdown executed without errors in ${file}`, typeof md === 'string');

      const leaves = getLeafValues(data);
      let allPresent = true;
      leaves.forEach(val => {
        const cleanVal = val.trim();
        if (cleanVal && !md.includes(cleanVal)) {
          console.log(`    Missing leaf: "${cleanVal}"`);
          allPresent = false;
        }
      });

      assert(`Lossless check: every content leaf of ${file} present in markdown`, allPresent);

      if (typeof context.renderBody !== 'function') {
        assert(`renderBody defined in ${file}`, false);
        return;
      }

      if (domContentLoadedListener) {
        domContentLoadedListener();
      } else {
        context.renderBody(data);
        if (typeof context.afterRender === 'function') {
          context.afterRender(data);
        }
      }

      const hasRenderedContent = wrap.innerHTML || bodyRoot.innerHTML;
      assert(`Render check: ${file} content root is non-empty`, !!hasRenderedContent);

      // (b) Idempotent - blank the root, re-render, serialized DOM equals first render
      const firstRenderHTML = bodyRoot.innerHTML;
      if (file !== 'custom-composition.html') {
        populateWrapChildren(wrap);
      }
      toast.innerHTML = '';

      context.renderBody(data);
      if (typeof context.afterRender === 'function') {
        context.afterRender(data);
      }
      const secondRenderHTML = bodyRoot.innerHTML;
      assert(`Render check: ${file} rendering is idempotent`, firstRenderHTML === secondRenderHTML);

      // (c) Invariants per type
      assertTemplateInvariants(file, data, bodyRoot, assert);
    } catch (err) {
      assert(`Execution of script/renderBody in ${file} failed: ${err.stack}`, false);
    }
  });
}

import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';
import { PLAN_DATA_REGEX, pageScript } from './plan_html_dom.mjs';
import { bootPage } from './plan_html_vm.mjs';
import { runLosslessRenderSuite } from './plan_html_render_suite.mjs';
import { runWireframeCompareSuite } from './plan_html_wireframe_suite.mjs';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, '../..');

console.log('=== plan-html Behavioral Verification Harness ===\n');

let failed = false;

function assert(label, condition) {
  if (condition) {
    console.log(`  PASS  ${label}`);
  } else {
    console.log(`  FAIL  ${label}`);
    failed = true;
  }
}

const outputDir = path.join(rootDir, 'src/skills/plan-html/test/output');
const mockFiles = fs.readdirSync(outputDir).filter(file => file.endsWith('.html'));

// ─── 1. Lossless Export & Render Validation ────────────────────────────────
runLosslessRenderSuite({ outputDir, mockFiles, assert });

// ─── 2. Gate Model Validation ───────────────────────────────────────────────
console.log('\n[2] Gate Model Validation');

function Gate(consumer, spatial, lineCount, diagramOnly) {
  if (consumer !== 'human') return 'markdown';
  if (diagramOnly) return 'markdown';
  if (lineCount >= 100 || spatial) return 'html';
  return 'markdown';
}

assert('human / non-spatial / 120 lines -> html', Gate('human', false, 120, false) === 'html');
assert('human / non-spatial / 40 lines -> markdown', Gate('human', false, 40, false) === 'markdown');
assert('human / diagramOnly / 120 lines -> markdown', Gate('human', true, 120, true) === 'markdown');
assert('agent / spatial / 120 lines -> markdown', Gate('agent', true, 120, false) === 'markdown');
assert('human / spatial / 20 lines -> html', Gate('human', true, 20, false) === 'html');
assert('human / non-spatial / 99 lines -> markdown', Gate('human', false, 99, false) === 'markdown');
assert('human / non-spatial / 100 lines -> html', Gate('human', false, 100, false) === 'html');

// ─── 3. Round-Trip Parser Verification ──────────────────────────────────────
console.log('\n[3] Round-Trip Parser Verification');

function applyChanges(data, payloadStr) {
  const lines = payloadStr.split('\n');
  lines.forEach(line => {
    const trimmed = line.trim();
    if (!trimmed) return;
    const parts = trimmed.split('->');
    if (parts.length !== 2) {
      throw new Error(`Malformed line: ${trimmed}`);
    }
    const cardId = parts[0].trim();
    const newColId = parts[1].trim();

    const card = data.cards.find(c => c.id === cardId);
    if (!card) throw new Error(`Card not found: ${cardId}`);

    const col = data.columns.find(col => col.id === newColId);
    if (!col) throw new Error(`Column not found: ${newColId}`);

    card.column = newColId;
  });
  return data;
}

const boardFixturePath = path.join(outputDir, 'triage-board.html');
const boardContent = fs.readFileSync(boardFixturePath, 'utf-8');
const boardMatch = boardContent.match(PLAN_DATA_REGEX);
const originalBoardData = JSON.parse(boardMatch[1].trim());

const payload = 'issue-1 -> triage\nissue-2 -> archive';

try {
  const updatedData = applyChanges(JSON.parse(JSON.stringify(originalBoardData)), payload);

  assert('Parser: issue-1 updated to triage', updatedData.cards.find(c => c.id === 'issue-1').column === 'triage');
  assert('Parser: issue-2 updated to archive', updatedData.cards.find(c => c.id === 'issue-2').column === 'archive');

  const emitterChanges = [];
  updatedData.cards.forEach(c => {
    const originalCol = originalBoardData.cards.find(oc => oc.id === c.id).column;
    if (c.column !== originalCol) {
      emitterChanges.push(`${c.id} -> ${c.column}`);
    }
  });

  assert('Round-trip: reconstructed change payload matches original', emitterChanges.join('\n') === payload);
} catch (err) {
  assert(`Parser execution failed: ${err.message}`, false);
}

try {
  applyChanges(JSON.parse(JSON.stringify(originalBoardData)), 'issue-1 - triage');
  assert('Parser: rejects malformed line (no ->) (Should have thrown)', false);
} catch (err) {
  assert('Parser: successfully rejects malformed line (no ->)', true);
}

try {
  applyChanges(JSON.parse(JSON.stringify(originalBoardData)), 'issue-xyz -> triage');
  assert('Parser: rejects non-existent card (Should have thrown)', false);
} catch (err) {
  assert('Parser: successfully rejects non-existent card', true);
}

// ─── 4. Boot-Path Resilience ────────────────────────────────────────────────
// Runs each page's real bootstrap (not renderBody directly) where storage throws
// (data: URL, private window, blocked site data) and where DOMContentLoaded has
// already fired. Either condition must still render content.
console.log('\n[4] Boot-Path Resilience');

const templatesDir = path.join(rootDir, 'src/skills/plan-html/assets/templates');
// Templates ship with empty plan-data; boot them with a matching fixture's state.
const TEMPLATE_FIXTURE = {
  'board.html': 'triage-board.html',
  'trade-off-matrix.html': 'db-options-matrix.html',
  'plan-document.html': 'complex-plan-document.html',
};

const bootTargets = [
  ...fs.readdirSync(templatesDir).filter((f) => f.endsWith('.html')).map((f) => ({
    label: `template ${f}`,
    html: fs.readFileSync(path.join(templatesDir, f), 'utf-8'),
    stateFrom: path.join(outputDir, TEMPLATE_FIXTURE[f] || f),
    isPlanDocument: f === 'plan-document.html',
  })),
  ...mockFiles.map((f) => ({
    label: `fixture ${f}`,
    html: fs.readFileSync(path.join(outputDir, f), 'utf-8'),
    stateFrom: path.join(outputDir, f),
    isPlanDocument: f === 'complex-plan-document.html',
  })),
];

const scenarios = [
  { name: 'storage throws, DOM still loading', storageThrows: true, readyState: 'loading' },
  { name: 'DOMContentLoaded already fired', storageThrows: false, readyState: 'complete' },
  { name: 'storage throws + already loaded', storageThrows: true, readyState: 'interactive' },
];

bootTargets.forEach(({ label, html, stateFrom, isPlanDocument }) => {
  const stateMatch = fs.existsSync(stateFrom) && fs.readFileSync(stateFrom, 'utf-8').match(PLAN_DATA_REGEX);
  if (!stateMatch) {
    assert(`Boot: fixture state available for ${label}`, false);
    return;
  }
  const script = pageScript(html);
  scenarios.forEach((sc) => {
    const result = bootPage(script, stateMatch[1], sc);
    const ok = !result.error && result.rendered > 0 && (!isPlanDocument || result.spySections > 0);
    assert(`Boot [${sc.name}]: ${label} renders content${result.error ? ` (threw: ${result.error.message})` : ''}`, ok);
  });
});

// ─── 5. Board blocked-by badge and card ID (display only) ──────────────────
console.log('\n[5] Board blocked-by badge and card ID');
{
  const boardTpl = bootTargets.find((b) => b.label === 'template board.html');
  const state = JSON.parse(PLAN_DATA_REGEX.exec(fs.readFileSync(boardTpl.stateFrom, 'utf-8'))[1]);
  state.cards[0].meta = { ...state.cards[0].meta, blocked_by: 'issue-2,<b>x&' };
  const res = bootPage(pageScript(boardTpl.html), JSON.stringify(state), { storageThrows: false, readyState: 'complete' });
  assert('Badge: a card with meta.blocked_by shows `blocked by <ids>`', !res.error && res.html.includes('blocked by issue-2,'));
  assert('Badge: the ids are escaped (no raw markup from data)', res.html.includes('&lt;b&gt;x&amp;') && !res.html.includes('<b>x'));
  assert('Card ID: renders <div class="card-id"> with card id', !res.error && res.html.includes('<div class="card-id">issue-1</div>'));
  const xssState = JSON.parse(PLAN_DATA_REGEX.exec(fs.readFileSync(boardTpl.stateFrom, 'utf-8'))[1]);
  xssState.cards[0].id = 'BT-L-001-<b>x&';
  const resXss = bootPage(pageScript(boardTpl.html), JSON.stringify(xssState), { storageThrows: false, readyState: 'complete' });
  assert('Card ID: card id is escaped (no raw markup from data)', !resXss.error && resXss.html.includes('<div class="card-id">BT-L-001-&lt;b&gt;x&amp;</div>'));
  const plain = JSON.parse(PLAN_DATA_REGEX.exec(fs.readFileSync(boardTpl.stateFrom, 'utf-8'))[1]);
  const res2 = bootPage(pageScript(boardTpl.html), JSON.stringify(plain), { storageThrows: false, readyState: 'complete' });
  assert('Badge: a card without blockers shows none', !res2.error && !res2.html.includes('blocked by'));

  // Meta chips, details, and toMarkdown export
  const rich = JSON.parse(PLAN_DATA_REGEX.exec(fs.readFileSync(boardTpl.stateFrom, 'utf-8'))[1]);
  rich.cards[0].meta = { ...rich.cards[0].meta, milestone: 'v5.4.2', ice: '0.8', claimed_by: 'feat/views' };
  rich.cards[0].details = 'Card body & <b>notes</b>';
  const richRes = bootPage(pageScript(boardTpl.html), JSON.stringify(rich), { storageThrows: false, readyState: 'complete' });
  assert('Card meta chips: renders milestone, ice, and claimed_by',
    !richRes.error && richRes.html.includes('Milestone: v5.4.2') && richRes.html.includes('ICE: 0.8') && richRes.html.includes('Claimed: feat/views'));
  assert('Details button: rendered when card.details is present',
    richRes.html.includes('class="card-details-btn"') && richRes.html.includes('Details'));
  const mdCtx = { document: { readyState: 'complete', addEventListener: () => {} } };
  vm.createContext(mdCtx);
  vm.runInContext(pageScript(boardTpl.html).replace('else{bootPlan();}', 'else{}'), mdCtx);
  const richMd = mdCtx.toMarkdown(rich);
  assert('toMarkdown: exports milestone, ice, claimed_by, and details',
    richMd.includes('Milestone: v5.4.2') && richMd.includes('ICE: 0.8') && richMd.includes('Claimed: feat/views') && richMd.includes('Card body & <b>notes</b>'));
}

// ─── 6. Wireframe-compare 2D spatial layout, view modes, and fallback ─────────
runWireframeCompareSuite({ bootTargets, assert });

if (failed) {
  console.log('\n=== Behavioral Verification FAILED ===');
  process.exit(1);
} else {
  console.log('\n=== Behavioral Verification PASSED ===');
  process.exit(0);
}

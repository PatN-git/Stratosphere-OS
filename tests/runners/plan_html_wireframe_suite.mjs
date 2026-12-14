// Suite [6]: Wireframe-compare 2D spatial layout, view modes, and fallback.

import { getLeafValues, pageScript } from './plan_html_dom.mjs';
import { bootPage } from './plan_html_vm.mjs';

export function runWireframeCompareSuite({ bootTargets, assert }) {
  console.log('\n[6] Wireframe-compare 2D spatial layout, view modes, and fallback');

  const wfTpl = bootTargets.find((b) => b.label === 'template wireframe-compare.html');
  const wfScript = pageScript(wfTpl.html);
  const state2d = {
    title: 'Workspace Layout Comparison',
    options: [
      {
        name: 'Option A: Rail + Split Workspace',
        desc: 'Desktop shell with icon rail, filter sidebar, tabbed main, and inspector drawer.',
        rationale: 'Balances navigation density with a wide primary canvas.',
        wireframe: {
          dir: 'col',
          children: [
            { primitive: 'header', label: 'Top Bar', desc: 'Project switcher & global search' },
            {
              dir: 'row',
              children: [
                { primitive: 'rail', width: '52px', label: 'Nav Rail', items: ['Home', 'Search', 'Prefs'] },
                { primitive: 'sidebar', weight: 1, label: 'Filters', items: ['Active', 'Archived'] },
                {
                  dir: 'col',
                  weight: 3,
                  children: [
                    { primitive: 'tabs', label: 'Views', items: ['Board', 'Timeline'] },
                    { primitive: 'toolbar', label: 'Actions', items: ['Filter', 'New Item'] },
                    { primitive: 'main', label: 'Canvas', desc: 'Primary workspace grid' }
                  ]
                },
                { primitive: 'drawer', width: '220px', label: 'Inspector', desc: 'Contextual detail pane' }
              ]
            },
            { primitive: 'footer', label: 'Status Bar', desc: 'Sync & keyboard hints' }
          ]
        }
      },
      {
        name: 'Option B: Card Grid',
        desc: 'Card-focused workspace layout.',
        rationale: 'Scannable visual cards.',
        wireframe: {
          dir: 'col',
          children: [
            { primitive: 'card', label: 'Main <script>x&', desc: 'Pane "desc" > 1' },
            { primitive: 'list', label: 'Recent Items', items: ['Alpha', 'Beta'] }
          ]
        }
      }
    ],
    lenses: [
      { name: 'Desirable', desc: 'User appeal' },
      { name: 'Usable', desc: 'Task clarity' },
      { name: 'Feasible', desc: 'Build effort' },
      { name: 'Viable', desc: 'Operational fit' },
      { name: 'Ethical', desc: 'Accessibility' }
    ],
    ratings: {
      'Option A: Rail + Split Workspace': {
        Desirable: { score: 5, note: 'Clear hierarchy' },
        Usable: { score: 4, note: 'Familiar split' },
        Feasible: { score: 4, note: 'Standard flex' },
        Viable: { score: 5, note: 'Scales well' },
        Ethical: { score: 4, note: 'Keyboard friendly' }
      },
      'Option B: Card Grid': {
        Desirable: { score: 4, note: 'Visual' },
        Usable: { score: 4, note: 'Simple' },
        Feasible: { score: 5, note: 'Fast' },
        Viable: { score: 3, note: 'Dense lists suffer' },
        Ethical: { score: 4, note: 'Readable' }
      }
    },
    notes: 'Prefer Option A rail + sidebar ratio'
  };

  const res = bootPage(wfScript, JSON.stringify(state2d), { storageThrows: false, readyState: 'complete' });
  const doc = res.context.document;
  const grid = doc.getElementById('compare-grid');
  assert('2D Boot: renders without error', !res.error && res.rendered > 0);
  assert('2D View Mode: defaults to full-width stack (.mode-stack)', grid.classList.contains('mode-stack'));
  assert('2D Nodes: renders nested .wf-dir-row and .wf-dir-col containers',
    doc.querySelectorAll('.wf-dir-row').length > 0 && doc.querySelectorAll('.wf-dir-col').length > 0);
  assert('2D Primitives: renders header, rail, sidebar, tabs, toolbar, main, drawer, footer, card, list',
    doc.querySelectorAll('.wf-prim-header').length > 0 &&
    doc.querySelectorAll('.wf-prim-rail').length > 0 &&
    doc.querySelectorAll('.wf-prim-sidebar').length > 0 &&
    doc.querySelectorAll('.wf-prim-tabs').length > 0 &&
    doc.querySelectorAll('.wf-prim-toolbar').length > 0 &&
    doc.querySelectorAll('.wf-prim-main').length > 0 &&
    doc.querySelectorAll('.wf-prim-drawer').length > 0 &&
    doc.querySelectorAll('.wf-prim-footer').length > 0 &&
    doc.querySelectorAll('.wf-prim-card').length > 0 &&
    doc.querySelectorAll('.wf-prim-list').length > 0);
  const railStyle = (doc.querySelectorAll('.wf-prim-rail')[0]?.getAttribute('style') || '');
  const sidebarStyle = (doc.querySelectorAll('.wf-prim-sidebar')[0]?.getAttribute('style') || '');
  assert('2D Proportions: applies width and weight flex styles',
    railStyle.includes('52px') && sidebarStyle.includes('flex:1'));
  assert('2D XSS: escapes labels and descriptions in rendered DOM',
    res.html.includes('&lt;script&gt;x&amp;') && res.html.includes('&quot;desc&quot; &gt; 1') && !res.html.includes('<script>x'));

  // View mode switching
  res.context.setViewMode('focus');
  assert('View Mode: setViewMode("focus") switches grid to .mode-focus and renders #focus-nav',
    grid.classList.contains('mode-focus') && !!doc.getElementById('focus-nav'));
  const focusCols1 = doc.querySelectorAll('.column');
  assert('View Mode: focus hides non-active column while preserving all lens badges',
    focusCols1.length === 2 && !focusCols1[0].classList.contains('wf-hidden') && focusCols1[1].classList.contains('wf-hidden') &&
    doc.querySelectorAll('.lens-badge').length === 10);
  res.context.setFocusIndex(1);
  const focusCols2 = doc.querySelectorAll('.column');
  assert('View Mode: setFocusIndex(1) activates second option',
    focusCols2[0].classList.contains('wf-hidden') && !focusCols2[1].classList.contains('wf-hidden'));
  res.context.setViewMode('side-by-side');
  assert('View Mode: setViewMode("side-by-side") switches grid to .mode-side-by-side',
    grid.classList.contains('mode-side-by-side') && doc.querySelectorAll('.wf-hidden').length === 0);

  // Initial view_mode from data
  const focusInit = { ...state2d, view_mode: 'focus' };
  const focusRes = bootPage(wfScript, JSON.stringify(focusInit), { storageThrows: false, readyState: 'complete' });
  assert('View Mode: honors initial data.view_mode="focus"',
    focusRes.context.document.getElementById('compare-grid').classList.contains('mode-focus') &&
    !!focusRes.context.document.getElementById('focus-nav'));

  // Lossless 2D toMarkdown & syncNotes
  const md2d = res.context.toMarkdown(state2d);
  const leaves2d = getLeafValues(state2d);
  const missing2d = leaves2d.filter(v => v.trim() && !md2d.includes(v.trim()));
  assert(`2D Export: toMarkdown preserves all content leaves (${missing2d.length} missing)`, missing2d.length === 0);
  res.context.syncNotes('Updated feedback');
  const updatedPlanData = JSON.parse(doc.getElementById('plan-data').textContent);
  assert('State Sync: syncNotes updates notes without dropping 2D wireframe',
    updatedPlanData.notes === 'Updated feedback' && !!updatedPlanData.options[0].wireframe);

  // Legacy wireframe_regions[] fallback
  const legacyState = {
    title: 'Legacy Fallback Check',
    options: [
      {
        name: 'Legacy Option',
        desc: 'Flat list layout',
        rationale: 'Backward compatible.',
        wireframe_regions: [
          { name: 'Header', desc: 'Top bar' },
          { name: 'Body', desc: 'Content list' }
        ]
      }
    ],
    lenses: [{ name: 'UX', desc: 'Ease' }],
    ratings: { 'Legacy Option': { UX: { score: 4, note: 'Clean' } } }
  };
  const legacyRes = bootPage(wfScript, JSON.stringify(legacyState), { storageThrows: false, readyState: 'complete' });
  const legacyMd = legacyRes.context.toMarkdown(legacyState);
  assert('Legacy Fallback: renders .wf-region boxes and exports Wireframe Regions in Markdown',
    !legacyRes.error && legacyRes.context.document.querySelectorAll('.wf-region').length === 2 &&
    legacyMd.includes('Wireframe Regions:') && legacyMd.includes('Top bar'));
}

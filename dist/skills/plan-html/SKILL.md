---
name: plan-html
description: Use when presenting a complex or spatial plan to a human — roadmap, trade-off matrix, status dashboard, multi-section plan document, decision record, side-by-side comparison. Generates one self-contained interactive HTML file; fires on ≥~100-line or spatial human-facing output. Defaults to markdown for agent-loop content, repo docs, model input, and short/simple output.
metadata:
  stratos.layer: execution
version: "1.2.5"
timestamp: 2026-12-08
---

# Decision Gate (Four-Scenario)
Generate HTML ONLY if ALL conditions pass:
1. Consumer is Human (not agent loop, not repo doc, not model input).
2. Layout requires spatiality or scale:
   - Side-by-side comparison, diagram/flowchart component as a section inside a multi-section plan (branching flow, path routing, state transition map), interactive widget, or multi-section navigation.
   - Total content length is ≥ ~100 lines (markdown equivalent).
3. Output is self-contained: zero CDN, zero external fonts/scripts, single-file.
4. Estimated HTML size < 5× markdown equivalent.

| Consumer | Content | → Format |
|:--|:--|:--|
| Agent loop / repo doc / human→model input | any | **Markdown** |
| Human | < ~100 lines **and** not spatial | **Markdown** |
| Human | ≥ ~100 lines **or** spatial (comparison/dashboard/multi-section) | **HTML** |
| Human | needs to *edit* structured content | **HTML micro-app** |

A lone diagram/flowchart does NOT trigger HTML. A request for just a flow resolves to markdown (optionally with an inline SVG/mermaid), or a `plan-document` diagram section only if it's part of a larger plan. `<5×` size is a sanity ceiling, not the trigger.

If any check fails → generate Markdown, prepend: `<!-- plan-html: bypassed (reason: <reason>) -->`

# Template Selection & Composition Rules
1. Read `<skill-dir>/assets/templates/index.md` (lean — ~20 lines; `<skill-dir>` is the directory containing this `SKILL.md` — resolve `assets/` and `references/` relative to `<skill-dir>`, never the workspace root).
2. Load ONLY the single matching `.html` template file from `<skill-dir>/assets/templates/`.
3. Adapt slots: fill `{{placeholders}}` with actual content; never load unused templates.

## Hard Composition Guardrails
- **Keep nesting flat**: Use one primary component per section. Never nest a widget inside another widget (e.g., no diagram/widget inside a collapsible details/accordion).
- **Inline Read-Only vs Spoke Interactive**: Read-only components (trade-offs, timeline, status, decision, steps, diagrams) MUST render inline as sections. Genuinely interactive components (e.g., a draggable board, config sliders/forms) MUST render a read-only summary inline and link out to a separate interactive spoke file.

If no template fits → **custom-composition mode**: compose using primitives from `<skill-dir>/references/html-patterns.md` (accordion, tabs, progress bar). Gate still applies.

## Wireframe-Compare 2D Schema & Viewing Modes
- Use `wireframe-compare` with a recursive 2D `wireframe` node tree (`{ dir?: "row" | "col", weight?, width?, primitive?: "header" | "sidebar" | "rail" | "toolbar" | "tabs" | "drawer" | "card" | "list" | "main" | "footer" | "pane", label?, desc?, items?, children? }`) instead of flat vertical stacks; legacy `wireframe_regions[]` stays supported.
- Express proportions with fixed `width` (`"56px"`, `"240px"`, `"30%"`) on rails/sidebars/drawers and numeric `weight` (`1`, `2`, `3`) on flexible panes inside `row`/`col` containers.
- Viewing modes (`view_mode`): `stack` (Full-Width Stacked, default for multi-pane desktop layouts), `focus` (Single Focus with Prev/Next and option pills), and `side-by-side` (compact 3-column grid).
- Keep lo-fi sketches strictly structural (no brand tokens/typography) and minify inline CSS/JS when instantiating so HTML stays `< 5×` markdown equivalent and templates stay `< 400` lines.

# Output Rules
- Write to a standalone `.html` file at the path the caller specifies.
- Convention by lifespan:
  - **ephemeral** artifacts (decision aids, editors, throwaway comparisons) → `.tmp/` (gitignored) or OS temp;
  - **companions** (an HTML view of a committed `.md`: PRD, discovery brief, roadmap) → `.tmp/render/<source path with .md replaced by .html>` (e.g. `docs/prds/BT-012-x.md` → `.tmp/render/docs/prds/BT-012-x.html`). Never commit a companion and never present an existing render: regenerate it from the current `.md` each time, so it cannot drift from its source.
  - **durable** standalone artifacts (no `.md` source, tied to a feature/decision) → beside the artifact they document (e.g. `docs/design/…`).
  - Invoking workflows set the concrete path (e.g. `2b` → `.tmp/render/docs/design/BT-<n>-directions.html`). The skill stays path-agnostic.
- First line must be the token header:
  `<!-- plan-html | md-equivalent: ~<N> lines | html: ~<N> lines | ratio: <N>x | justified: <reason> -->`
- Minify CSS/JS inline (remove blank lines/excess whitespace) to stay within token budget.

# State Persistence
- Embed current state in `<script id="plan-data" type="application/json">` as the single source of truth.
- On load: `renderBody(planData())` constructs the DOM dynamically. Do not duplicate state in DOM and script.
- Boot resilience: storage and theme code must never gate rendering. Wrap every `localStorage` access in try/catch (it throws in `data:` URLs, private windows, blocked site data); call `renderBody` before `initTheme`; dispatch via `document.readyState` (not `DOMContentLoaded` alone) as the last line of the script, after every function it calls.
- On update:
  1. Read existing `<script id="plan-data">` to restore context.
  2. Merge changes, rewrite file.

# Styling Rules
- System-font stack only (`-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`).
- CSS custom properties; `prefers-color-scheme` dark/light support required.
- Always include "Copy JSON State" and "Export Markdown" buttons calling `copyState()` and `exportMd()`.

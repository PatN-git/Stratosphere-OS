---
name: index
description: index of plan-html templates
version: "1.3.6"
timestamp: 2026-12-08
---

# Template Index

Load ONLY the single template file matching the scenario. Never load all files.

| Template | File | Use when |
|---|---|---|
| `trade-off-matrix` | `trade-off-matrix.html` | ≥3 options × ≥3 criteria, color-coded comparison |
| `status-report` | `status-report.html` | KPI dashboard, health indicators, metric cards |
| `incident-timeline` | `incident-timeline.html` | Chronological events with severity/impact coloring |
| `decision-record` | `decision-record.html` | ADR-style: context, options considered, final decision, consequences |
| `wireframe-compare` | `wireframe-compare.html` | 3 lo-fi 2D spatial UI direction sketches (`wireframe` tree + `stack`/`focus`/`side-by-side` viewing modes) for a pick |
| `plan-document` | `plan-document.html` | Complex plan with sticky TOC, scroll-spy, search filter, and diagrams |
| `board` | `board.html` | Generic draggable board editor with search filter, tag pills, keyboard navigation (j/k/h/l/1-9), and change payload emitter |

## Composition Rules & No Match
- **Keep nesting flat**: Use one primary component per section. Never nest a widget inside another widget (e.g., no diagram/widget inside a collapsible details/accordion).
- **Inline Read-Only vs Spoke Interactive**: Read-only components (trade-offs, timeline, status, decision, steps, diagrams) MUST render inline as sections. Genuinely interactive components (e.g., a draggable board, config sliders/forms) MUST render a read-only summary inline and link out to a separate interactive spoke file.

If content doesn't fit any template, use `custom-composition` mode:
- Select ≥1 components from `<skill-dir>/references/html-patterns.md` (accordion, tabs, progress bar; resolve relative to `<skill-dir>`, never the workspace root)
- Compose inline; do NOT force-fit a wrong template
- Still requires all Four-Scenario Gate conditions to pass

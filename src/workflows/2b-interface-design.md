---
name: 2b-interface-design
description: "Design the interface (UI layout or non-UI contract) of a feature, post-PRD and pre-slicing. Invoke only on explicit user request — never autonomously."
disable-model-invocation: true
triggers: ["user"]
metadata:
  stratos.layer: lifecycle
  stratos.mode: HITL
version: "1.8.1"
timestamp: 2026-12-08
---

# Interface Design

**Hand-off contract:** Writes `docs/design/BT-<padded>-interface.md` from `references/design-doc-template.md`, the design link on the parent issue, and the parent epic's `needs_spec → planned` (Phase 1 or 5). Read by: `/2c-reconcile-specs`, `/3b-create-issue`, `/3d-implement-issue`, `/4a-verify-and-ship`.

---

## Phase 0: Load Memory
Run the `load-memory` skill to restore session context (read-only).

## Phase 1: Surface & Scope Gate
*Resume check: if docs/design/BT-<padded>-interface.md exists with status: draft, recover path/branch (from surface/body) and resume: Path B/C at Phase 4 (or 2.5); Path A at Phase 4 if "## Design Brief" exists, else Phase 3 (or 2.5).*

1. Load PRD from `docs/prds/BT-<padded>-<feature>.md`.
2. If no external surface/code change → skip (no design doc produced); **promote parent epic `needs_spec → planned`** (`set_status(<n>, planned)`, `.agents/scripts/tracker.py`) since the spec is complete with no design step; then handoff to `/3b-create-issue`.
3. If feature has no UI surface → Path C.
4. If UI surface, read "Design Source" from `.memory/DESIGN_RULES.md` §2 and branch:
   - `stitch` or `claude-design` → Path A (generator-assisted). A1 = Whole-page; A2 = Feature-on-existing. (If generator tools absent: A1 stays Path A; A2 prompts user, or defaults to Path B if AFK).
   - `native`  → Path B (Reference-driven native).
   - Unset → ask user, write choice back to §2, branch.

## Phase 2: Design Doc Initialization
1. Create `docs/design/BT-<padded>-interface.md` from the template: write its **Artifact frontmatter** block verbatim (already carries `type: interface-design`), then the **Artifact body**.
2. Populate metadata (slug, bt, prd, surface, `status: draft`, `generated: {by: 2b-interface-design, at: <ISO 8601>}`). Map: Path A -> ui-generator-page|ui-generator-feature; Path B -> ui-manual; Path C -> non-ui.
3. **Define Aha Moment & Time-to-Value:** identify aha moment (value in <30s). Design flow backward from it: no intro sliders, drop user straight into core flow. (Path C: aha = "time to first successful API call").
4. Fill narrative sections from PRD. Keep one body block (a full-stack Path A/B slice adds a second `## Interface Contract` block at Phase 4 — see the full-stack rule).
5. Classify: bootstrap (empty/placeholder `.memory/DESIGN.md`) vs steady-state. If bootstrap, apply Phase 4 Greenfield Bootstrap Deltas.

## Phase 2.5: Diverge & Select Direction
*Runs before Stitch brief (Path A) or native freeze (Path B/C).*

1. **Gate Evaluation:**
   - **Whole-page** (Path A A1; Path B new-page) → Propose 3 distinct lo-fi layouts.
   - **Feature-on-existing** (Path A A2; Path B feature) → Skip unless ≥2 distinct layouts found.
   - **Path C (non-UI)** → Generate 3 architecture/API alternatives. Use PRD §12 cost warning.
2. Generate 3 Directions (wireframes, layout/structure only; for Path A/B, no tokens/visual style exploration):
   - Invoke plan-html: use the `wireframe-compare` template with recursive 2D `wireframe` node trees (`dir`: `row`/`col`, proportional `weight`/`width`, lo-fi UI primitives like `header`, `rail`, `sidebar`, `toolbar`, `tabs`, `main`, `drawer`, `card`, `list`, `footer`) and viewing modes (`stack` full-width default for desktop layouts, `focus`, `side-by-side`)—keeping `<5×` size budget and omitting brand styling—to render the ephemeral `.tmp/render/docs/design/BT-<padded>-directions.html` (never committed).
3. **5-Lens Check:** Evaluate against desirable, usable, feasible, viable, ethical.
4. **Red-flag screen (Path C and any new `seam`):** screen each direction against `references/design-red-flags.md`; name the flags that apply, skip the rest. Record hits per direction under "## Direction Alternatives (Considered)". Layout-only Path A/B directions skip it.
5. **HITL Pick:** Show comparison. Record winner and rejected in docs under "## Direction Alternatives (Considered)".

## Phase 3: Design Brief & Pause (PATH A ONLY)
*(Path B and Path C skip directly to Phase 4: Harmonize & Freeze)*
1. Assemble brief for winning direction only. Specify: scope, regions/states/breakpoints, and §3 Immortal Components as hard constraints. Do not inline tokens. Follow `references/design-brief-guide.md` §A.
2. Feed design context:
   - Stitch: set .memory/DESIGN.md as Stitch Design System [[DR-011]]; Stitch MCP only pulls layout [[DR-015]].
   - Claude Design: run /design-sync first; never let Claude cold-implement (violates DR-004).
   - Bootstrap: if DESIGN.md empty, let generator propose initial visual language.
3. Write brief into design doc under `## Design Brief (issued)` and halt.

## Phase 4: Harmonize & Freeze
*Steady-state flow. If bootstrap, apply Greenfield Bootstrap Deltas.*

**Full-stack rule (Path A/B):** if the feature also introduces a new non-UI `seam` (API/schema/adapter contract) not already covered elsewhere, additionally produce a `## Interface Contract` block per Path C step 1 — a full-stack slice freezes **both** its UI blueprint and its backend contract here, so `3d` never improvises the seam. Downstream readers (3b, 3d Phase 0, 4a) read whichever blocks are present.

### Path A (Generator-assisted):
1. Ingest layout:
   - **Stitch:** Ingest layout via Stitch MCP (`get_screen`). If `mcp:stitch/*` tools are not registered in active tool declarations, read `mcp_config.json` or `.env.local` for the Stitch Api Key and query the JSON-RPC endpoint directly via PowerShell.
   - **Claude Design:** Pull layout and code changes (never persist `/design-sync` live sync).
2. Token Snap — map generator hex/px to existing `DESIGN.md` tokens (DR-009). OKLCH is preserved on Claude Design; snap is only a fallback for untokened values.
3. Immortal Components: A1 → propose new shell as §3 Immortal Component; on confirmation, register in `.memory/DESIGN_RULES.md` §3 immediately. A2 → discard any generator changes to global shell components (DR-008/DR-010).
4. Run design-theme: python .agents/scripts/design/design_theme.py --design .memory/DESIGN.md --out <app-css-dir>/theme.tokens.css. Import theme.tokens.css below @import "tailwindcss" (or bottom of stylesheet).
5. Run UX / System Stress Test.
6. Freeze layout into Path A body block incl. `Patterns to Reject` (per feature, cite [[DR-001]]); the template's `## States / Edge Classes` line marks each state handled or n/a with a reason. design doc `status → stable` (editorial).
7. Generator output is read once/frozen. Downstream workflows (3b, 3d, 4a) read only frozen doc/DESIGN.md; 4b audits .memory/. Never access live generator.

### Path B (Reference-driven native):
1. Conform to frozen `DESIGN.md` + §3 Immortal Components.
2. Immortal Components: new page → propose registering new shell as §3 Immortal Component; on confirmation, register in `.memory/DESIGN_RULES.md` §3 immediately. feature → conform to / shield existing components.
3. Run UX / System Stress Test.
4. Write blueprint into Path B body block with `Patterns to Reject` and the States line, as Path A step 6. design doc `status → stable` (editorial).

### Path C (Non-UI interface contract):
1. Write the caller's usage first (the calls a consumer makes), then define the interface and seam boundaries, API signatures, schemas, adapter layers (if mapping domains), I/O params, behavioral invariants, compatibility and error shape, and the input edge-case matrix. Screen the contract against `references/design-red-flags.md` and write it into the Path C body block with scrap signals for 3d.
2. Run UX / System Stress Test.
3. Set design doc `status → stable` (editorial).

### UX / System Stress Test & State Machine Modeling
1. Subagent - "Stress Tester": Invoke a subagent. Input: actors/flows/states, resolved blueprint. Reads: design doc fresh from the filesystem. Guardrail: "Report the matrix only; do not edit any file." Output: adverse condition -> failure mode -> handling (UI: bad signal/low battery/distracted; Path C: network partition/malformed payload/DB lock/retry storm).
2. **Extend design doc:** Write stress matrix and explicit Finite State Machine schemas into `## States / Edge Classes` (`idle -> loading -> success | error`, retry boundaries, timeouts).
3. **Design Tokens:** Enforce strict binding to `.memory/DESIGN.md` design tokens [[DR-002]]/[[DR-003]]. Disallow ad-hoc hex codes, un-tokenized spacing, or rogue inline styling.

### Greenfield Bootstrap Deltas
*Apply only when Phase 2 classified run as bootstrap:*
- Path B input: prompt user for design references (URLs, screenshots, brand cues) and pause (resume to continue).
- Token direction inverts (DR-009): extract tokens (Path A) or derive (Path B: OKLCH/fluid scales/fonts/layout) and propose seeding DESIGN.md. If brownfield, derive from codebase first.
- Immortal Components: propose registering shell; on confirmation, register in .memory/DESIGN_RULES.md §3 immediately.

### Contract Check
Before Phase 5, run `python .agents/scripts/contract_check.py --docs <prd> <design-doc> --schema .memory/DATABASE_SCHEMA.md [--ts <path>]` (add `--sql <schema.sql>` when the project declares one). Fix each `[CONTRACT-MISSING]` in the design doc (editable at `stable` too), or write it into the PRD's `> open:` markers when the PRD is the side that is wrong. `[CONTRACT-SKIP]` means no schema is declared; continue. Skip entirely on the no-surface skip path (no design doc).

## Phase 5: Publish & Sync
1. **Epic status transition (single writer for this edge):** the design freeze promotes the parent epic `needs_spec → planned`: `set_status(<n>, planned)` (`.agents/scripts/tracker.py`). (2b never touches the PRD's editorial status — 2a owns that.)
2. **Commit & Push Doc:** `git add docs/design/BT-<padded>-interface.md && git commit -m "docs(BT-<padded>): interface design"`, then push to the **default** branch if `gh`/remote is connected (else local commit only). Never sweep unrelated drift into this commit.
3. `set_body`: append the design doc link to the parent issue body.
4. `set_refs(BT-<padded>, <memory IDs>)` (the body's `Refs:` line), never the design doc path.
5. Handoff — route to `/3a-version-planning` only when 3a would act on this feature:
   - (its `MAJOR.MINOR` is undecided — parent has no milestone (`get(<n>)` shows `null`) — **and** ≥ 1 other `tier:epic` is also unassigned), or ≥ 2 features contend for the current release's scope → "Interface design complete. Run `/3a-version-planning` to place this on the roadmap first."
   - Otherwise → "Interface design complete. Run `/3b-create-issue` to slice."
   - A lone unassigned feature goes to slicing without a roadmap pass: it has no milestone until 3a assigns one (3a is the only writer of an epic's milestone). A sprint-digit change is `/3c-sprint-planning`'s, after slicing — never a reason to route to `/3a-version-planning`.

---

## Archive Lifecycle
- Archive docs/design/BT-<padded>-interface.md to docs/design/archive/ when parent feature closes.

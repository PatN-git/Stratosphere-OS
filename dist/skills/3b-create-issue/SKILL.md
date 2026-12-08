---
name: 3b-create-issue
description: "Standardize feature ideas into vertical slices with ICE prioritization. Invoke only on explicit user request — never autonomously."
disable-model-invocation: true
triggers: ["user"]
metadata:
  stratos.layer: lifecycle
  stratos.mode: HITL
version: "2.12.0"
timestamp: 2026-12-08
---

# Create issue

**Purpose:** Convert ideas into implementation-ready vertical slices synced with memory.

**Hand-off contract:** PRD-sourced → reads §1, §6, §7, §8, §10 and the parent's existing sibling slices; drafts full Build slices (only for items no sibling covers) to `.tmp/BT-<padded>-issue-drafts.md`, audits coverage + fidelity against §6 + §8, mints the approved drafts verbatim. Audit-sourced → the trigger names `.tmp/refactor-proposal-<stem>.md`; the proposal is the drafts file; audits coverage against the `Source:` report per `references/audit-to-slices.md`. Else checks against captured intent. Spikes skip drafting/audit.

## Phase 0: Load Memory
Run the `load-memory` skill to restore session context (read-only).

## Phase 1: Intake & Scope
1. **Intake:** Receive raw idea or MVI.
2. **Parent epic + defensive promotion (idempotent guard):** Find the parent epic with `get` of the one named, else the open epics only (GitHub `gh issue list --label tier:epic --state open --json number,title,milestone`, no body; local `issues.py list --label tier:epic`), never a whole-backlog read. If it is still `status:needs_spec` (a 2b promotion was missed or 2b was skipped), promote it `needs_spec → planned` now: `set_status(<parent>, planned)` (`.agents/scripts/tracker.py`). No-op if already `planned` or further; skip for standalone slices with no parent. Audit-sourced: skip.
3. **Scope:**
   - PRD-sourced → load `docs/prds/BT-<padded>-<name>.md`, frozen design doc `docs/design/BT-<padded>-interface.md` and the discovery brief. Scope is PRD §1 (intent), §6, §7 (constraints), §8 + §10 and design blueprint; the brief supplies file-level facts, which the PRD keeps path-free.
     - Brief = the PRD frontmatter `discovery:` path (`—` = none); field absent → fallback: the `docs/discovery/*.md` (excluding `*.work.md` and `*.map.md`) whose frontmatter has `linked-prd: BT-<padded>`; if none, 2a's slug fuzzy-match (2a Phase 1 step 5).
   - Audit-sourced → load the proposal and the report named on its line 1; scope is every F-xx in the report.
   - Else raw idea/MVI is scope (no-PRD path). **Brief lookup:** a brief path the user names wins; else 2a Phase 1 step 5's slug match (several → user selects; none → no brief). Route by its frontmatter: `linked-prd: BT-<n>` → restart Phase 1 PRD-sourced for that BT; else `ready-for-prd` → name `/2a-write-prd` and HALT; `dropped` → HALT, proceed only on user confirmation; `exit-spike` → a Spike. An idea listed in its Decoupled Follow-ups seeds from Established Facts only.
4. **Siblings (PRD-sourced only; no PRD / audit-sourced / standalone: skip):** `children(<parent>)` (`gh issue view <parent> --json subIssues`, `.nodes`, per `.agents/scripts/tracker.py`; local: `issues.py children <parent>`). Existing Build-slice siblings already cover their scope (a Spike does not): Phase 2 drafts only §6/§8/design items no sibling covers.

## Phase 2: Slice, Draft & Audit
**Audit-sourced:** skip steps 1 and 3 (the proposal is the draft). In step 2, take Impact and Confidence from `references/audit-to-slices.md` §6; infer Size from touchpoints (small 1–2 files, med 3–5, large >5), then write Size and the ICE Score (Phase 3 step 1 formula) into each slice's ICE Priorities in the proposal.
1. **Slices List:** propose breakdown per slice:
   - **Title:** short name.
   - **Logic/user story:** end-to-end path.
   - **Blocked by:** prerequisite slices (a real `BT-<n>` for an existing sibling).
   - **§10:** an open blocking Question (not a `migration:` item; incl. an `untested | running | failed` RAT; no PRD: the brief's Open Questions and Riskiest Assumption stand in, non-blocking ones → slice Notes) → a Spike in this list, before any drafting. Each `migration:`-tagged item → a Build slice listed first (Slices 1..k), a blocker of every slice that touches the contract it changes. One that removes or renames an existing contract follows expand/contract: the additive slice leads, the destructive step is its own later slice, Blocked by every slice that moves callers; every migration slice's AC includes a tested down path.
   - **Inheritance:** inherit scope-class + ODI score from PRD §6. No slices for `[DEFERRED]` stories.
   - **Minimum-slice floor & consolidation bias (value, not LOC):** do not emit a slice with no independent verification/demo value beyond its sibling — fold it into the sibling or keep the feature whole (a one-line change is rarely its own slice). Judge by vertical value, never line count. For no-PRD and multi-item inputs, actively **consolidate** small related edits sharing a single runtime or verification harness into one `size:small`/`medium` (or single cohesive `size:large`) slice rather than 1-item-per-slice fragmentation, targeting the fewest vertical slices without sacrificing testability. **Do not over-fold across surfaces** (e.g. merging a backend slice with its UI slice to save cost) — that yields a multi-surface slice that erodes isolation.
   - **Execution-boundary splitting:** do **not** split mechanically on title conjunctions, AC count, subsystem count, or file count; split **only** when work crosses an execution boundary: (1) **execution mode** (`mode:HITL` vs `mode:AFK`), (2) **deployment/rollback boundary** (e.g. irreversible schema migration vs. app logic) or **distinct architectural surface** (e.g. backend API vs. UI surface), (3) **blocking dependency cadence** (a spike/prerequisite vs. its dependents), or (4) **`>1` independent feature milestone**.
   - **Escalation rule (no-PRD path, Build slices only):** HALT when Build slices depend on each other or split one outcome (Blocked-by edges between them, or one Success State item across them), add a new UI surface, need an ADR or add external cost: say so, name `/2a-write-prd` (then `/2b-interface-design` for a UI surface or design decisions); resume when the user narrows the scope or overrides. Independent bundle slices pass.
2. **Prioritization Metrics (Spikes: skip; size fixed at `size:medium`):**
   - **Impact from ODI:** Map story ODI score to Impact:
     - `ODI < 5` → `0.25`
     - `5 <= ODI <= 8` → `0.5`
     - `9 <= ODI <= 12` → `1.0`
     - `13 <= ODI <= 16` → `2.0`
     - `17 <= ODI <= 20` → `3.0`
     - (Note: scope-class governs ordering; baseline sequenced before differentiator).
   - **Confidence from ODI:** Map story ODI confidence to Confidence:
     - `[HIGH]` → `100%`
     - `[MED]` → `80%` (`[MEDIUM]` accepted as legacy)
     - `[LOW]` → `50%`
   - **Calibrated Metric Inference (zero intermediate question halts when ODI is absent):**
     - **Impact:** Default to `1.0 (med)` (`type:bug` critical crash/data-loss/security → `2.0 (high)`; `type:maintenance|refactor` → `0.5 (low)`).
     - **Confidence:** Default to `80% (high)` (unbacked default; `100%` only for frozen PRD/design contracts; Spikes → `50%`).
     - **Size:** Infer from file touchpoints: 1–2 files → `size:small` (1); 3–5 → `size:medium` (2); >5 → `size:large` (3).
3. **Draft full specs to scratch (Spikes: skip):** expand each new slice (not an existing sibling) into a complete, self-contained Build slice in `.tmp/BT-<padded>-issue-drafts.md`, the issue body minted verbatim in Phase 3, every field inline:
   - Contracts/invariants (e.g. Zod/Pydantic/TS types), selectors/patterns, and edge cases from PRD §6/§8 + the frozen design blueprint.
   - **Brief seed:** Established Facts → Current state / Problem (file paths allowed in issue bodies). PRD-sourced: Constraints & Settled Decisions → Current state / Problem. No-PRD path: Problem → Overview; Success State → Acceptance Criteria; Constraints & Settled Decisions → constraints in The Path; Non-Goals → Notes.
   - **Minimum spec bar (no-PRD path):** every Build slice body carries a problem statement (Overview or Current state / Problem), at least one verifiable AC, and constraints or non-goals.
   - Governing `[[A-xxx]]`/`[[DR-xxx]]` citations (only IDs that exist in `.memory/`; a not-yet-written ADR is cited as plain text `ADR pending: <title>`, never a placeholder ID).
   - PRD §7 Boundaries: copy the Ask first and Never lines that touch the slice into its body; end each Ask first line with `(HITL: halt and ask; AFK: return `stuck`)`.
   - Verifiable AC incl. time-to-value + stress cases from the design doc.
   - Parent/Blocked-by (a not-yet-minted sibling is written `BT-<slice:N>`, N = its position in the slice list; the only placeholder a draft may carry).
   - The Dependencies `- **Design:**` line = the real design-doc path from Phase 1 step 3 (`—` if none or standalone; never a `BT-<…>` placeholder).
4. **Slice Draft Audit (Spikes: skip):** invoke an independent Slice Draft Auditor subagent (using the host's subagent mechanism).
   - **Reads** (fresh from disk, all if present): `.tmp/BT-<padded>-issue-drafts.md`; the **full** PRD `docs/prds/BT-<padded>-<name>.md`, interface design `docs/design/BT-<padded>-interface.md`, the discovery brief (as located in Phase 1 step 3), each existing sibling's issue body (PRD-sourced; `gh issue view <n>`), and research (the PRD frontmatter `research:` path; fallback `docs/research/*<slug>*.md` for PRDs without it).
   - **Precedence:** PRD > interface design > brief > research; on conflict, the higher source wins.
   - Guardrail: *"Report findings + one proposed fix each; do not create issues or edit any file."*
   - Score 0–100 per `references/confidence-scale.md` (audit scope: slice-draft coverage + fidelity to specs); report ≥ 80 across two dimensions:
   - **Breadth:** map **every `[BASELINE]` and `[DIFFERENTIATOR]` §6 story, §8 DoD item, and design blueprint element** to its covering slice (a draft, or an existing sibling cited by `BT-<n>`) or `[UNCOVERED]`, walking the **journey-grouped** §6 stories. `[DEFERRED]` stories / §9 Out-of-Scope are covered/excluded (**not** `[UNCOVERED]`).
   - **Depth:** each draft is a complete Build slice, faithfully captures the named contracts/invariants + edge cases, cites the governing `[[A-xxx]]`/`[[DR-xxx]]`, and carries verifiable AC (incl. time-to-value + stress cases). An over-broad draft or unsplit execution boundary → advisory split suggestion (never auto-applied; held for step 5).
   - **Loop optimization:** re-spawn *only* on material change (slices added / removed / re-scoped, or bodies materially edited) — not cosmetic edits (renames, ICE tweaks).
   - **Resolution:**
     - `[UNCOVERED]` → add slice / defer to §9 / confirm out-of-scope / "covered by construction".
     - Scope creep (hits §4 Non-Goal / §9 Out-of-Scope) → `[SCOPE-CREEP]` cut.
     - Blocker (open §10 Question — not a `migration:` item — not already a Spike) → Spike.
     - Apply ≥ 80 draft-fixes to `.tmp` **only** for `[UNCOVERED]` gaps, spec contradictions, contract/invariant errors, and AC quality — **never auto-apply split suggestions into `.tmp/`** prior to user review (hold optional splits for step 5).
     - **Spec defect** (the PRD/design itself is ambiguous or self-contradictory, not the draft) → do not patch the draft; surface it and route to `/2c-reconcile-specs` or convert the slice to a Spike.
     - **Research-only finding** (a requirement/constraint present in research but absent from PRD + interface) → flag `[RESEARCH-GAP]` for HITL before implementing; never fold it into the draft unilaterally.
     - **Brief-only finding** (a constraint or settled decision present in the brief but absent from PRD + interface; Established Facts used as Current-state evidence are expected, not a gap) → flag `[BRIEF-GAP]` the same way.
   - **No PRD:** restate intent as a requirement list; map slices; the brief (if located) is the top source, so `[BRIEF-GAP]` and the precedence clause do not apply, and every Success State item and settled decision maps to a draft AC or constraint; check each draft body against the spec bar, a missing element is a finding; gaps → `[UNCOVERED?]` (soft) for user confirmation; no §-refs.
   - **Audit-sourced:** reads (fresh from disk) the proposal `.tmp/refactor-proposal-<stem>.md` and the report on its line 1, per `<skill-dir>/references/audit-to-slices.md` (parent resolves `<skill-dir>` to an absolute path for the subagent); the PRD/research precedence clause does not apply. **Breadth:** every F-xx in the report maps to a slice or a §5 token, else `[UNCOVERED]`. **Depth:** each slice is a complete Build slice per §4 — `Resolves:` line with full report paths, evidence inline, one no-longer-reproduces AC per resolved F-xx; an over-broad slice or unsplit execution boundary → advisory split suggestion (held for step 5, never auto-split in `.tmp/`).
5. **Single Final Verification Gate:** present a high-density compact summary table before the full draft bodies (keeping the consolidated slice list as the default; if the Auditor raised any optional split suggestions, list them concisely below the table):

   ```markdown
   ### Slices Proposed for Minting
   | Slice | Type | Inferred Impact | Conf | Size | Calculated ICE | Assigned Priority |
   |:---|:---|:---:|:---:|:---:|:---:|:---:|
   | BT-<padded> | feature | 1.0 (med) | 80% | med (2) | 0.40 | priority:medium |
   ```

   - **Gate (`.agents/rules/output-mode.md` §5):** finish analysis, scripts, and `.tmp/` generation first, then emit the visible `### Slices Proposed for Minting` table (plus any optional Auditor split notes) + same-turn prompt: `["(Recommended) Approve & Mint Slices", "Adjust Metrics / Slices", "Abort"]`. To accept an optional split, adjust metrics, or edit fields: choose `"Adjust Metrics / Slices"` or reply with `set <field>=<value>` (e.g. `set impact=2.0` or `set size=small`). Fallback: output `[Approve & Mint via gh issue create]` and halt.
   - **Verification Checks:** confirm requirements & end-state covered (no `[UNCOVERED]`); granularity; dependencies; modes (`mode:HITL`/`mode:AFK`); ICE scores. Audit-sourced: also confirm epic (title, area, milestone per `references/audit-to-slices.md` §8) or its absence (§7). Single approval authorizes minting.

## Phase 3: Implementation & Memory Sync
1. **Calculate ICE Score (Spikes: skip):** `ICE = (Impact * Confidence) / Effort weight` (Confidence as decimal; Effort: small=1, medium=2, large=3).
2. **Determine Priority Label (Spikes: skip):**
   - `ICE >= 0.5` → `priority:high`
   - `0.15 <= ICE < 0.5` → `priority:medium`
   - `ICE < 0.15` → `priority:low`
3. **Pre-mint guard (Build slice):**
   - (a) **Whole file, once:** `grep -noE 'BT-<[^>]+>|\[\[[A-Z]+-[xX]+\]\]' .tmp/BT-<padded>-issue-drafts.md | grep -vE ':BT-<slice:[0-9]+>$'` — any output → HALT and list it (only sibling `BT-<slice:N>` refs may remain).
   - (b) **Mint order:** if drafts cite siblings, extract edges (`BT-<slice:2> <- BT-<slice:1>`, one edge per line) and validate topological order via `python .agents/scripts/reconcile.py --topo-sort --edges-file <file>` (blockers first; any cycle `[CYCLE-DETECTED ...]` → HALT immediately — Blocked-by must be acyclic) and mint in that order; after each mint, replace that slice's `BT-<slice:N>` with the returned `BT-<padded>` in every remaining draft.
   - (c) **Per slice, before each mint:** run the step (a) pattern on that slice's body without the exclusion — any hit (an unminted blocker included) → HALT. Substitution is the only permitted edit to an approved draft.
   - **Audit-sourced:** run (a)–(c) against the proposal path instead of `.tmp/BT-<padded>-issue-drafts.md`; in (a) also exclude `BT-<epic>` (`grep -vE ':BT-<(slice:[0-9]+|epic)>$'`), and HALT if `BT-<epic>` appears without a `## Epic` section. Only after (a) and the (b) order/cycle check pass, (b0): mint the epic (step 4) and replace every `BT-<epic>` in the proposal with the returned ID, then mint slices in the (b) order.
4. **Generate (Atomic Minting):** `create` each issue (slice or epic) with its body written to the one scratch file `.tmp/3b-issue-body.md`, overwritten per mint (`.agents/scripts/tracker.py`).
   - **Body source:** Build slice → the approved `.tmp/BT-<padded>-issue-drafts.md` draft **verbatim** (never regenerate), with raw ICE metrics in the issue body; Spike → compose the Spike body. The body's `Refs:` line carries the memory IDs the draft cites (`set_refs`). Local backend: `create` assigns `BT-L-<nnn>-<slug>` (e.g. `BT-L-001-<slug>`) and stores the body; GitHub is not touched.
   - **CRITICAL:** Capture exact returned issue number and zero-pad to 3 digits (e.g. `BT-059`). Never guess issue number; GitHub shares IDs across Issues and PRs.
   - **Labels:** scope label (`scope:baseline` or `scope:differentiator`) + canonical labels: Primary Type (e.g. `type:feature`) + Execution Mode (`mode:HITL` or `mode:AFK`) + Tier (`tier:slice`) + Size (`size:small/medium/large`; Spikes: always `size:medium`) + Priority (`priority:high/medium/low` from the step-2 bucket; Spikes: skip) + **Status: `status:planned` for a Build slice; `status:needs_spec` for a Spike.**
   - **Milestone:** `create` every slice with milestone `<vX.Y.0>` = the parent's (`get(<parent>)` milestone title; 3a created it, so it exists; parent has none → `—`), standalone → `v1.0.0` (audit-sourced: the §8 default). Only for those defaults, `ensure_milestone` lists the open milestones to confirm it is open (local: the field value is the milestone; nothing to list); absent, closed or `—` → create without a milestone, record `—` and surface it (never mint onto a closed release). Audit epic: see its bullet below.
   - **Sub-issue Linkage:** If derived from a parent epic, `set_parent(<slice>, <epic>)` (per `.agents/scripts/tracker.py`; no `gh-sub-issue` extension).
   - **Audit epic (audit-sourced, when the proposal has `## Epic`):** `create` it before any slice, with labels `tier:epic,type:maintenance,area:<x>,status:planned`, milestone `<vX.Y.0>` and body `.tmp/3b-issue-body.md`.
     Epic body per `references/audit-to-slices.md` §10. Audit slices then mint with the rules above, body = the proposal's `## Slice <N>` section verbatim: epic children link as sub-issues; `(standalone)` slices take no parent and no sub-issue link, and take the §8 milestone. Slice `type:bug` for Security/Correctness findings, else `type:maintenance`; scope label `scope:baseline`.
   - **Dependencies:** `add_blocker(<slice>, <blocker>)` per blocker (same reference); mirror "Blocked by: [IDs]" in the issue body.
5. **Terminal sync gate:** run `python .agents/scripts/reconcile.py --ids <comma-list of created BT-<padded>, audit epic included> --expect "<expectation>"` per `references/terminal-sync-invariant.md` (local: `python .agents/scripts/issues.py check` verifies whole-store integrity), the expectation being each created issue's `<BT-n>:status=<planned|needs_spec>;<BT-n>:parent=<epic>;<BT-n>:blocked_by=<ids>;<BT-n>:milestone=<vX.Y.0 or —>`. Non-zero → re-apply the missing write and re-run, **at most 3 attempts**; still non-zero, or `[GH-UNAVAILABLE]` (exit 3) → halt and surface the drift. Never loop unbounded before hand-off.
   - **Scratch cleanup (on gate or `check` pass only):** delete `.tmp/BT-<padded>-issue-drafts.md` and `.tmp/3b-issue-body.md` (ignore absent) — the drafts and issue body are ephemeral and already minted; keep them if the gate halted so healing can re-read them.
6. **Hand-off:** Slices created. Run `/3c-sprint-planning` to sequence, or `/3d-implement-issue` for a single ready Build slice.

---

## LABEL REGISTRY
Use `references/label-taxonomy.md`: the registry is the live `gh label list` (local backend: the canonical list plus the store's `area:*` slugs). Do not invent labels. If a label is missing: propose it, await confirmation, `ensure_label`, then apply.

## Issue Templates
Follow canonical templates in `references/issue-templates.md`.
---
name: 4a-verify-and-ship
description: "Validate test suites against business requirements, acceptance criteria, and security boundaries. Open/update PR once verified. Invoke only on explicit user request — never autonomously."
disable-model-invocation: true
triggers: ["user"]
metadata:
  stratos.layer: lifecycle
  stratos.mode: HITL
version: "1.16.0"
timestamp: 2026-12-21
---

# Verify and Ship

**Hand-off contract:** Final gate before pushing and opening or updating the PR. The unit PR stays draft until every slice of every epic in it is `status:in review|done` (Spikes closed as `done` count). A standalone issue opens non-draft. On ship, a child slice goes `status:done` and is closed (GitHub's progress bar counts closed issues); a standalone issue goes `status:in review` and its merge closes it. Each epic goes `in review` once its own slices are all shipped; merge closes every epic the PR completed.

---

## Phase 0: Load Memory
Run the `load-memory` skill to restore session context (read-only).

## Phase 1: Value-Add Gate
*Input:* slice issue + parent PRD §8 (`<parentId>` resolved as in Phase 2).
0. **Clean-tree guard (every gate, incl. `ship-only`):** run `git status --porcelain`. Any path outside `.memory/`, `docs/`, `.tmp/` (untracked files and generated output such as `dist/` or `theme.tokens.css` included) → HALT: `[UNCOMMITTED] <paths> — commit via /3d-implement-issue first (or stash/remove unrelated files); 4a audits committed work only.` Then run `python .agents/scripts/floor_guard.py`: exit 1 → HALT `[FLOOR] <findings> — fix via /3d-implement-issue (a loosening needs a human-merged Floor exceptions row)`; exit 2 (could not run) halts the same, never a pass. Both run before the bypasses below.
1. If task is pure UI/cosmetic (layout/CSS/view/copy/visual polish with no data/logic invariants) → Output: `[SKIP] Cosmetic task. Audit bypassed.` In HITL, proceed directly to Phase 4: Unified Ship Verification Gate, emitting the concise bypass reason + gate card + `.agents/rules/output-mode.md` §5 same-turn prompt or markdown fallback (under `audit-only`, return `[SKIP]` without entering Phase 4).
2. If task touches security/RLS, auth, billing/entitlements, core math/algorithms, covers a PRD §8 Definition of Done item, or is `[size:large]` / `[mode:AFK]` → proceed to Phase 2: Execution (Context Isolation).
3. Else, bypass audit (Output: `[SKIP] Audit bypassed.`): in HITL, proceed directly to Phase 4: Unified Ship Verification Gate, emitting the concise bypass reason + gate card + `.agents/rules/output-mode.md` §5 same-turn prompt or markdown fallback (under `audit-only`, return `[SKIP]` without entering Phase 4).

## Phase 2: Execution (Context Isolation)

> **Named gate — `audit-only`:** Phases 1–3 (no Phase 4 halt; that halt is HITL). Produces the coverage map and verdict; touches no branch, commit, or PR. Returns the 3z Step 2B JSON: verdict `[UNCOVERED]` = any Spec gap ≥ 80, `[PASS]` otherwise (Standards findings and Watch are recorded, never fail it), `[SKIP]` = Phase 1 bypass. This is the contract `3z-afk-loop` dispatches against; keep the name stable even if the phase numbers move.
- **Resolve targets first:** in the parent, compute the changed-file set and pass explicit paths; **the subagent must never run repo-wide discovery** (`grep -r`, dir sweeps) to locate inputs.
  - Base ref = first that resolves: existing open PR's `baseRefName` (`gh pr view --json baseRefName -q .baseRefName`, resolved to `origin/<baseRefName>` / `<baseRefName>`) or an explicit stacked parent branch → upstream merge-base (`git diff --name-only "$(git merge-base HEAD origin/<default>)"...HEAD`) → local default branch → files changed on this branch. Never abort if unresolvable — use the best available list. Host-adapt `<default>` (`main`/`master`).
  - Also resolve spec inputs: `<parentId>` = the slice's Parent as `get` returns it (`BT-012` or `BT-L-<nnn>-<slug>`, so the globs match both id forms); pass `docs/prds/<parentId>*.md`, `docs/design/<parentId>-interface.md` and the `## Deviations` of `.tmp/3d-plan-BT-<padded>.md` when they exist (no PRD/design doc at that path (standalone slice) → the issue only).
- **Context Isolation Rule:**
  - **Local:** Run Phase 2/3 natively only if this session was read-only on production code (no edits under slice path, no `/3d-implement-issue`; `/0a` memory/branch writes do not taint). If native, run both Spec and Standards audits.
  - **`audit-only` subagent (dispatched by `3z` Step 2B):** A fresh read-only `audit-only` subagent carries zero `3d` edit taint. Run Phase 1 and the **Strict Business-Logic (Spec) Audit** directly in this isolated context, and spawn **only** the separate **Standards Auditor** subagent (item 2 below) with `auditor_model: small` (`references/auditor-model-tiers.md`) — at most 2 subagents total per verify pass (1 on Phase 1 `[SKIP]`), never a 3rd nested Spec subagent.
  - **Isolate:** Otherwise (HITL session that ran `/3d-implement-issue` or edited slice code) run the two audits as **two separate, independent subagents in two isolated contexts** — never one agent doing both (each guardrail is that agent's entire contract; inputs and scopes differ). Per `references/auditor-model-tiers.md`, `default` (`inherit`) clones the calling turn's single model while `auditor_model: small` stays cheap from any turn:
    1. **Strict Business-Logic Auditor** (independent subagent). Input: the lean packet per `<skill-dir>/references/audit-inputs.md` (the slice issue's `### Acceptance Criteria` (primary, from the `get` read's body); the resolved PRD §6/§7/§8, design doc and 3d `## Deviations`; the scoped diff and named tests inline; full files only on demand); `<skill-dir>/references/confidence-scale.md` (parent resolves `<skill-dir>` to absolute paths before dispatch). Guardrail: "Audit + format the AC↔test table only; no edits, commits or pushes; return to main for Phase 4. Judge recorded deviations on merit. Map each Acceptance Criterion semantically to its test function name/identifier — never cite fragile source line numbers or hallucinate line references." Output: AC↔test gaps ≥ 80 confidence (withhold implementation-only divergences < 70; a PRD §8 item a later open slice owns is `PARTIAL`, not a gap), plus a `Watch` list: findings scored 60-79, one line each (what, where, why unsure). Watch items never block.
    2. **Standards Auditor** (a second, separate subagent — do not fold into the first; dispatch it with `auditor_model: small` per `references/auditor-model-tiers.md`): Input: changed-file list + the scoped diff command `git diff <base>...HEAD -- <changed paths>` (pass the command, not pasted diff), coding standards, `<skill-dir>/references/code-smell-baseline.md` (parent resolves `<skill-dir>` to an absolute path before dispatch), and the `info:` lines `floor_guard.py` printed in step 0 (it skips and drops per that reference). Guardrail: "Report findings only; no edits, commits, or pushes; return to main; scan slice diff only." Output: findings list (File · Smell/Rule · Hard breach | Judgment · One-line fix), plus `Dismissed` (cap 3): findings it considered and rejected, each `File · Rule · reason ≤ 8 words`.

### Clean Exit Rule
If no spec issues (confidence ≥ 80), no standards violations (`Hard breach` = 0 and `Judgment call` = 0), **and** no Watch items (`60–79`) → skip Phase 3 and in HITL proceed directly to Phase 4: Unified Ship Verification Gate (`audit-only` stops after Phase 2/3 and returns `[PASS]`). Output: `[PASS] Slice verified.` plus any `Dismissed` lines. Whenever Watch (`60–79`) or Standards (`Hard breach` | `Judgment call`) is non-empty, route into Phase 3 **Lead Disposition** before Phase 4 (`audit-only` executes Phase 3 and stops before Phase 4).

## Phase 3: Output & Lead Disposition
Runs in both HITL and `audit-only`; **strictly read-only on production code** (`3d` owns edits and commits; zero extra subagents). When Spec gaps ≥ 80, Standards findings, or Watch items exist, output the applicable sections below:

### 1. Spec / Business-Logic (Ship-Blocking)
Map the slice's Acceptance Criteria (AC), plus the PRD/design requirements the auditor checked, directly to tests using semantic identifiers (test function name/identifier) rather than fragile source code line numbers:

| Slice AC / Requirement | Test Target | Status | Confidence | Gap / Security Risk / Bar |
|---|---|---:|---:|---|
| [AC description] | [test_function_name] or [NONE] | FAIL | [80-100] | [Missing coverage or gap; **bar** = the fix that would close it] |

- **Status vocabulary:** `PASS` (test verified), `PARTIAL` (a PRD §8 item owned by a later open slice; non-blocking for this slice), `FAIL` (unmet requirement or missing coverage; ship-blocking when confidence ≥ 80).

*Anti-Hallucination Invariant:* Test targets must reference semantic function or method identifiers (e.g. `test_verify_clean_match`), never arbitrary line numbers (`app.py:142`) which churn across edits and trigger hallucination. Reject line number hallucination.

*(Optional Footnote)* If sub-threshold findings (40-59) were withheld, append: "Note: <N> sub-threshold findings were withheld."

### 2. Standards / Code Smells (Advisory)
Advisory findings (does not block shipping):

| File | Smell / Rule | Hard breach \| Judgment call | One-line fix |
|---|---|---|---|
| [filename] | [Rule ID] | [Hard breach or Judgment] | [Proposed fix] |

`Dismissed` (omit when empty): one line each; HITL shows them at the ship halt; 3z's `audit-only` return carries them (listed, plus counts).

### 3. Watch (Non-blocking)
The Spec auditor's 60-79 findings (omit when empty), numbered, one line each; an ambiguity the spec does not settle is one, marked as a user decision. Watch never causes a blocking halt or failure retry (in `3z`, corroborated `Fix now` Watch bugs may trigger at most one bounded pre-ship polish pass). HITL surfaces triaged Watch items via §4 inside Phase 4, keeping `Unsure about one? /0f-walk-me-through watch <n>` only for genuine user product ambiguities; `3z`'s `audit-only` return carries the triaged Watch items.

### 4. Lead Disposition (Read-Only Triage)
Whenever open Watch (`60–79`) or Standards (`Hard breach` | `Judgment call`) items exist, synthesize them before Phase 4 (in both HITL and `audit-only`):
- **Scope & read budget:** Inspect **only** open Watch (`60–79`) and Standards (`Hard breach` | `Judgment call`) items — **never** inspect withheld `40–59` weak signals (`references/confidence-scale.md`). Spend `≤ 1` targeted read or grep per open item; zero extra subagents; zero edits to production code (`3d` owns code edits and commits).
- **Strict Deferral Bar (bias to `Fix now`):**
  - **`Fix now`:** Corroborated edge-case bug or race, in-diff Standards `Hard breach`, or self-contained small/medium local cleanup or missing test inside the slice boundary. Default for in-scope small/medium issues — never defer just to avoid a test rerun.
  - **`Defer`:** Strictly reserved for work large/complex enough for its own standalone `/3b` slice (`Defer -> standalone`), legitimately owned by an already-planned sibling slice (`Defer -> sibling:BT-<n>`), or pre-existing outside the slice surface (`Defer -> post_merge`).
  - **`Dismiss`:** Intentional per AC/ADR or verified false positive.
  - **User product ambiguities:** Genuine user decisions (from Watch) are **not** dismissed — keep them open as user-decision Watch items and surface `Unsure about one? /0f-walk-me-through watch <n>` in HITL (or halt on them in `3z` Phase 4).
- **Output:** Emit a compact **Disposition Plan** table (surfaced inside Phase 4 in HITL; attached to `watch` / `standards` entries in `audit-only` JSON):

| Item | Severity | Disposition | Target / Rationale |
|---|---|---|---|
| [item summary] | [Watch 60-79 / Hard breach / Judgment call] | [Fix now \| Defer \| Dismiss] | [target or concise evidence-backed reason] |

## Phase 4: Unified Ship Verification Gate
Consolidate audit findings report, test proof summary, PR metadata, and shipping authorization into a single closing confirmation prompt:

```markdown
### Unified Ship Verification Gate
- **Audit Verdict:** [<PASS|SKIP|UNCOVERED>] (<N> Spec gaps, <M> Standards findings, <W> Watch items)
- **Test Proof:** Reused passing suite receipt via `pr_body.py suite` (SHA: <sha>; 0 duplicate full test runs)
- **Branch & PR Target:** <branch> -> PR #<n> (<title>)
- **Post-Ship Status:** BT-<slice> -> status:done (closed), Epic -> in review
```

- **Gate (`.agents/rules/output-mode.md` §5):** finish all audits, Phase 3 Lead Disposition, and test verifications first, then emit the visible `Unified Ship Verification Gate` card (including the **Disposition Plan** table whenever non-empty, or the concise Phase 1 bypass reason on `[SKIP]`) + same-turn prompt branched deterministically by audit verdict and disposition:
  - **Clean `[PASS]` or `[SKIP]` (0 Spec gaps, 0 Standards findings, 0 Watch items; `[SKIP]` must emit its bypass reason + card + §5 prompt):** `["(Recommended) Confirm & Ship", "Defer (Stay Local)"]`.
  - **Advisory `[PASS]` — `0 Fix now` items (only `Dismiss` / `Defer`):** `["(Recommended) Confirm & Ship", "Address Findings in 3d"]`.
  - **Advisory `[PASS]` — `≥ 1 Fix now` item:** `["(Recommended) Address Findings in 3d", "Dismiss All & Ship", "Defer (Stay Local)"]`.
  - **Blocking `[UNCOVERED]` (Spec gaps ≥ 80):** `["(Recommended) Revise in 3d", "Waive Gaps & Ship", "Abort"]` (`Waive Gaps & Ship` passes `--verdict WAIVED` to `pr_body.py build` in Phase 5).
  - **Fallback (non-interactive hosts):** output card (with Disposition Plan or `[SKIP]` bypass reason) and the matching state-branched options in markdown and halt for user response.
- **Decision Routing:** `Confirm & Ship` → proceed to Phase 5: Isolated Ship Gate (`--verdict PASS`, or `SKIP` on `[SKIP]`) and persist accepted `Defer` items (single confirmation: no second halt in Phase 5). `Dismiss All & Ship` → proceed to Phase 5 with `--verdict PASS`, overriding both `Fix now` and `Defer` rows to dismissed (skips deferral persistence). `Waive Gaps & Ship` (`--verdict WAIVED`) → proceed to Phase 5. `Address Findings in 3d` or `Revise in 3d` → return to TDD loop in `3d` (no PR). `Defer (Stay Local)` or `Abort` → exit cleanly before Phase 5 (keep commits local, no push/PR).

## Phase 5: Isolated Ship Gate

> **Named gate — `ship-only`:** this phase alone. Branch-safety + design-drift gate, push, open/update PR, status flip. Never reached by an `audit-only` run. `ship-only` skips Phases 1–2, so it runs the Phase 1 step 0 clean-tree guard, floor guard, and cryptographic test gate verification first.
> On dual-model (planner/executor) hosts, run Phase 5's mechanical ship plumbing (`test_gate.py`, `pr_body.py`, `gh`, `reconcile.py`, `ci_gate.py`) in the **execution turn** (after exiting plan mode), not the frontier planning turn; keep Feature Acceptance Audit on `default` (`inherit`).
0. **Cryptographic test gate verification & suite reuse:** run `python .agents/scripts/test_gate.py verify --base <base>` (with `<base>` resolved per Phase 2 — open PR's `baseRefName` or stacked parent branch before `origin/<default>` merge-base). Exit non-zero → HALT: `[TEST-GATE] Committed code differs from recorded passing test run; run tests and re-record before shipping`. Mandated before push and PR opening.
   - Verify suite receipt via `python .agents/scripts/pr_body.py suite`. If valid for current clean `HEAD`, bypass and skip duplicate full repository test sweeps in 4a entirely (0 duplicate full test runs). If missing or HEAD has moved, execute the suite once through `test_gate.py record --suite`.
1. **Branch isolation:** Verify branch is NOT `main`/`master` AND `branch_ok` from `python .agents/scripts/pr_body.py unit --slice BT-<padded> --milestone <Milestone> --parent <Parent> --parent-milestone <parent's Milestone> --branch "$(git branch --show-current)"` (inputs as 3d step 1) is true. Else halt `[BRANCH-UNIT]`; HITL may confirm shipping on that branch (adoption: `features:` then lists the parent).
2. **CSS check (UI surfaces only):** Skip when the feature has no UI surface — no `theme.tokens.css` in the app and no UI block in the interface design doc (`2b` Path C). State the skip. A backend-only project has no tokens to synchronize and must not be blocked on them. Otherwise run the design validator:
   ```bash
   python .agents/scripts/design/design_theme.py --design .memory/DESIGN.md --check <app-css-dir>/theme.tokens.css
   ```
   If command exits non-zero, **halt and fail ship**. Synchronize CSS tokens first.
3. Pre-authorized via Phase 4 Unified Ship Gate (skip duplicate confirmation prompt).
4. **Release bump + push:** if `scripts/release.py` exists and the branch changes shipped content (`src/` artifacts), run `python scripts/release.py -y` at every ship and commit the result as `release: prepare v<x>` only if its output changed — CI's bump-guard fails the PR otherwise. The clean-tree guard guarantees no uncommitted slice code; commit nothing here except the release bump — never sweep unrelated `.memory/`/`docs/` drift in. (4a never creates the first commit; 3d owns commits.) Push the branch only when `gh` is connected (otherwise stay local with no PR) (AGENTS.md §4; say so in the step-11 line); local backend: also `python .agents/scripts/issues.py sync` (the tracker-branch push waits for step 9).
5. **PR (one per ship unit):** none exists for the branch → `gh pr create` (when `gh` is connected (otherwise stay local with no PR)) as **draft** (`--draft`): the unit PR accumulates slices (of several epics for a release), un-mergeable until every epic in it completes (step 8 flips it ready). **Exception:** standalone issue → non-draft. PR exists → update its body; no duplicate PR per slice, no draft-state change here. Title: `<type>(vX.Y): release vX.Y` for a release unit, else `<type>(BT-<parentPadded>): <epic or issue name>`; never retitled. Body format, build flags, suite record, risk label and read-back: `references/pr-body-and-ship.md`. **Ordering invariant:** Step 5 (`gh pr create` / `gh pr edit`) MUST precede Step 7 (`set-status` + `close`) so PR-link events never overwrite terminal slice or epic status on Project V2 boards.
   - **Suite:** `python .agents/scripts/pr_body.py suite` (or `--allow-scoped` for intermediate draft accumulation); verified valid for current HEAD: 0 duplicate test runs. When `-m integration` tests are touched or in the ship gate for harness/shim slices, run/record `-m integration` alongside the suite check.
   - **Build:** save PR's current body to `.tmp/4a-prior-body.md` (`gh pr view <n> --json body -q .body`; none yet → omit the flag), then run `python .agents/scripts/pr_body.py build --slice BT-<padded> --summary "<one line>" --verdict <PASS|WAIVED|SKIP> --audit-rounds <n> --prior-body-file .tmp/4a-prior-body.md [--base <base>] --parent BT-<parent> [--allow-scoped] [--deviation "<deviation line>"]... [--post-merge "noticed: <line>"]... [--manual-qa] --out .tmp/4a-pr-body-BT-<padded>.md` (pass `--base <base>` when stacked, i.e. `<base>` differs from `<default>`; pass each accepted `Defer -> post_merge` item via `--post-merge "noticed: <line>"`, and each accepted `Defer -> standalone` item via `--post-merge "noticed: follow-up /3b slice — <line>"`, skipping on `Dismiss All & Ship`). Flags per `references/pr-body-and-ship.md`.
   - **Body file:** pass `--body-file .tmp/4a-pr-body-BT-<padded>.md` on `gh pr create` / `gh pr edit`; once the call succeeds, delete `.tmp/4a-pr-body-BT-<padded>.md` and `.tmp/4a-prior-body.md` (ignore absent) on every outcome, including when staying local with no PR. Never commit them.
   - **Risk label, then closing-link read-back** (skipped with no PR): per the reference, after the call.
6. **PR-link comment (bi-directional trace) & deferral persistence:** `gh issue comment <n> --body "Shipped in PR #<pr> — <pr-url>"`, where `<pr-url>` is the full `https://github.com/<owner>/<repo>/pull/<pr>` link. The terminal gate (step 9) accepts only a comment containing that `/pull/` URL (or, with no PR, `Shipped on <branch> @ <sha>`) — a bare `#<pr>` fails it — so posting exactly this is what makes the check pass. Its own step on purpose: folded into the status write below, it is the clause that drops. Skip the post when the issue already carries a comment with that URL (a `ship-only` re-run after a CI fix). Local backend: with a PR, the same text through `comment`; with no PR, `python .agents/scripts/issues.py comment <id> --body <shipped-comment>` (where `<shipped-comment>` is `"Shipped on <branch> @ $(git rev-parse HEAD)"`, appending any accepted `Defer -> post_merge` `noticed: <line>` notes to that comment and to the step-11 ship output).
   - **Tracker-neutral deferral persistence** (skip on `Dismiss All & Ship` or when no accepted `Defer` items exist):
     - `Defer -> sibling:BT-<m>`: post a 1-line handoff comment onto sibling `BT-<m>` via the `.agents/scripts/tracker.py` `comment` verb (`gh issue comment` on GitHub; `issues.py comment <id> --body <handoff>` on `tracker: local` — never raw `gh` on local; skip if already posted).
     - `Defer -> post_merge`: on PR ships, recorded via `--post-merge "noticed: <line>"` in step 5 above; on no-PR ships, appended to the `Shipped on <branch>` local comment and step-11 ship output.
     - `Defer -> standalone`: on PR ships, record via `--post-merge "noticed: follow-up /3b slice — <line>"` in step 5 above; on no-PR ships (and in the step-11 ship output), echo a `/3b-create-issue` follow-up reminder so standalone deferrals are never dropped silently.
7. **Ship-status:** move the slice to its shipped status (code complete + verified + pushed) with `.agents/scripts/tracker.py` (**Ordering invariant:** Step 7 MUST follow Step 5 so PR-link events never overwrite terminal status):
   - **Child slice:** `set_status` `done`, then `close` (`gh issue close <n> --reason completed`; skip if already closed). Never `not planned`: the board Action maps only completed closes to done.
   - **Standalone issue:** `set_status` `in review`; the merge closes it and sets `done`.
   - **Clear blockers (single writer for this edge):** this slice is now shipped (`done`; standalone `in review`). github: step 9's combined call decides and clears them. Local backend: run `python .agents/scripts/reconcile.py --edges dependents --ids BT-<slice>` and `clear_blocker` each `[CLEAR D <- B]` edge. Leave every `[KEEP]` edge (it clears at merge via 0b).
   - **Standalone issue (no parent):** same CI gate here (rules: `references/ci-gate.md` §1-§4; no PR: skipped): `python .agents/scripts/ci_gate.py status --pr <n> --sha "$(git rev-parse HEAD)" --attempt 1 [--expect-checks]`; tool timeout `600000` or `--wait` below host limit. `[CI-RED]` leaves PR open, non-draft; halt text says so.
8. **Epic Check** (skip for a standalone issue): E = `features:` of the body built in step 5. Epic P in E is **complete** when every sibling sub-issue under it is `status:in review` or `status:done` (Spikes close as `done` without a PR; `gh issue view <P> --json subIssues`). N = complete epics still at `status:in progress`; R = every epic in E complete. Run when N ≠ ∅ or R (a `ship-only` re-run after a CI fix has N ≠ ∅, R true; it skips the audits). In order:
   - **Feature Acceptance Audit** for each P in N (once per epic, never per slice; skip on a `ship-only` re-run after a CI fix; an `audit-only` run never reaches this step). Spec: `references/feature-acceptance-audit.md`. Gaps ≥ 80 halt the ship: PR stays draft, that epic stays `in progress`.
   - With no PR (step 4): skip the CI gate, the body rebuild, `gh pr ready` and the draft statement below and say so (`ci-gate.md` §1). The `set_status` bullet still runs.
   - If R, **CI gate** (once per PR, after the audits, before the body rebuild, never per intermediate slice; spec `references/ci-gate.md`): `python .agents/scripts/ci_gate.py status --pr <n> --sha "$(git rev-parse HEAD)" --attempt 1 [--expect-checks]` (`--attempt 2` on a `ship-only` re-run after a CI fix; dispatch passes it); tool timeout `600000` or `--wait` below host limit (`ci-gate.md` §2). By result:
     - `green` | `pending` | `none` → continue (`pending`: `ci:pending` in ship line). `conflict` → report only.
     - `red`+`small` → fix per `ci-gate.md` §3, re-run once `--attempt 2`. Under 3z (dispatch carries `verdict`/`audit_rounds`): return `[CI-FIX]` + `log_tail`, 4a does not commit.
     - `red`+`big`, or exit 2 from `status`/`cap` → HALT `[CI-RED] <check>` (`could not check` on exit 2): slice keeps its shipped status, PR stays draft, each epic in N stays `in progress`, step 9 for the slice and its dependents (epics not flipped), `/3b-create-issue` with `log_tail` as brief (`ci-gate.md` §4).
   - If R, rebuild the body: re-save the PR's current body to `.tmp/4a-prior-body.md` (step 5 deleted it; `gh pr view <n> --json body -q .body`), then run `pr_body.py build … --prior-body-file .tmp/4a-prior-body.md --close BT-<P>` for every P in E (adds `Closes #<P>.`; local backend adds no `Closes` lines; without the prior body earlier slices become `PENDING` and lose their `Closes` lines). `gh pr edit --body-file` it, delete both scratch files as in step 5, re-run the `closingIssuesReferences` read-back for **each** P in E, then `gh pr ready <n>` (when `gh` is connected (otherwise stay local with no PR); no-op if opened non-draft) and state `"All slices for <unit> shipped! PR #<n> ready to merge."`.
   - If not R: state `"BT-<P> complete; PR #<n> stays draft (waiting on BT-<Q>)"` per P in N; no CI gate, no `Closes` rebuild.
   - `set_status` each P in N `in review`. Its dependents' edges clear in step 9. Local backend: run `python .agents/scripts/reconcile.py --edges dependents --ids <each P in N>` and clear its `[CLEAR]` edges as in step 7; leave `[KEEP]`.
   - Each epic moves to `status:done` on PR **merge** (`Closes #<P>`), not here; its slices are already `done`.
9. **Terminal sync gate** (`references/terminal-sync-invariant.md`; PR-link checked on the slice only):
   - One combined call over the slice and each epic flipped in step 8; the intended end state is inline and the dependents' edges come from the same fetch (standalone issue: `status=in review`): `python .agents/scripts/reconcile.py --ids BT-<slice>[,BT-<epic flipped>] --pr-id BT-<slice> --expect "BT-<slice>:status=done[;BT-<epic>:status=in review]" --with-edges dependents`. For each `[CLEAR]` line run its `cmd:` (`clear_blocker`), then re-run `python .agents/scripts/reconcile.py --edges dependents --ids <the same ids>` once and require no `[CLEAR]` left; `[KEEP]` edges clear at merge via 0b.
   - Non-zero → re-apply the missing write and re-run, **at most 3 attempts**; still non-zero, or `[GH-UNAVAILABLE]` (exit 3) → halt and surface the drift. Never loop unbounded; do not emit the ship line until it passes.
   - **Draft rule** (skip for a standalone issue or no PR): if any sibling slice of an epic in E (the `features:` list; `children(<P>)`) is not `in review`/`done`, the PR must be draft (`gh pr view <n> --json isDraft`). Not draft → heal once with `gh pr ready <n> --undo` and re-check; still not draft → halt `[DRAFT-RULE]`.
   - **Local backend, gate passed:** when `gh` is connected (otherwise stay local with no PR; `merged --close` needs no remote), `git push origin "$(python .agents/scripts/issues.py branch)"` (a rejected push: `issues.py sync` again, then push), so the pushed tracker carries steps 6-7.
10. **Cleanup:** delete `.tmp/3d-plan-BT-<padded>.md`, `.tmp/4a-pr-body-*.md`, and `.tmp/4a-prior-body.md` (ignore absent; last step). Keep `.tmp/3d-suite-BT-<padded>.json`.
11. Output: `[SHIPPED] PR #<n> open for BT-<padded>.` (append `risk:one-way` when the label was applied, `ci:pending` when the CI check was still running). No PR: `[SHIPPED] BT-<padded> on <branch> @ <sha>; no PR (<why>).` Never merge.
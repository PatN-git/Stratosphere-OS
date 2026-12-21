---
name: 3z-afk-loop
description: "Autonomous end-to-end runner for mode:AFK slices — chains 0a→3d→4a→0b across one slice or a sprint queue via isolated subagent sessions, self-healing on audit gaps, opening PRs for fully-passed ship units (never merges). Sole AFK orchestrator permitted to invoke other workflows. Invoke only on explicit user request — never autonomously."
disable-model-invocation: true
triggers: ["user"]
metadata:
  stratos.layer: lifecycle
  stratos.mode: AFK
version: "1.13.0"
timestamp: 2026-12-21
---

# AFK END-TO-END LOOP

## Authority & Guardrails
- **Orchestrator rule:** AGENTS.md §1 Orchestrators. `3z` is the sole `AFK` orchestrator.
- **Exit code control:** Deterministic execution branching relies strictly on process exit codes (`$? == 0` for success, non-zero for failure/halt). Banish LLM conversational transcript inspection or CRITIC-style semantic parsing of raw git/test stdout.
- **Subagent isolation:** never run `/3d-implement-issue` and `/4a-verify-and-ship` in same context. Each is a fresh subagent that self-hydrates via `load-memory` (no `/0a`, see Step 2A).
- **Workspace:** dispatch 3d/4a subagents with workspace `shared/inherit`, never a worktree — 3d's commits and the `.tmp/` plan and suite files must be visible to the next step, and a worktree lacks untracked deps (e.g. `node_modules`) and branches from the default branch.
- **Depth:** 3z → 3d/4a subagent → at most one further level (AGENTS.md §8 Subagent nesting). Where the host has no subagents, run each step inline.
- **Turn-phase discipline (dual-model hosts):** `inherit` clones the calling turn's single model (`references/auditor-model-tiers.md`) — subagents never inherit dual-model planner/executor mode. Complete Phase 1 (intake, preflight, HITL confirmation) in the planning turn, then **transition to the execution turn before dispatching Phase 2 subagents** so `3d` implementers run on the execution model rather than cloning the frontier planner.
- **AFK-only:** never autonomously execute non-`mode:AFK` slices.
- **Ship:** push + open/update PR for fully-passed unit branches when `gh` is connected; never merge (AGENTS.md §4; one capped CI-fix round may follow the push).

## Phase 1: Bootstrap & Scope Intake

### Step 1A: Bootstrap
Run `/0a-start-session` to restore branch and load memory.
_Done when:_ orchestrator context synced.

### Step 1B: Detect & Confirm Scope [HITL gate]
1. Build the queue by backend (`.agents/scripts/tracker.py`): github → a named issue with `gh issue view <n> --json number,state,labels,milestone,parent`, a sprint with `gh issue list --state open --milestone <vX.Y.Z> --json number,title,labels,milestone,parent` (one call carries every slice's status, mode, size, milestone and parent; never a whole-backlog read); local → `python .agents/scripts/issues.py ready` (a sprint: its lines at `<vX.Y.Z>`, plus each `[BLOCKED <id> <- <b>]` line whose `<b>` is queued, for Step 2A's frontier check; retries: `list --status blocked --milestone <vX.Y.Z>`; a named issue: `get`):
   - **Single:** the issue this run targets (named at invocation, or the sole `status:in progress` slice). **Batch:** the sprint's sequenced slices.
   - **Retry:** Slices marked `status:blocked` are re-queued; each one's gap report is its last `[UNCOVERED]`/`[STUCK]`/`[FLOOR]`/`[NO-RED]` comment (`get` read, `.agents/scripts/tracker.py`; github: add `comments` to its `--json`), attached to attempt 1 (preflight excludes `status:in review` and `status:done` — both are terminal for the loop: shipped; `in review` is a standalone issue awaiting merge).
2. **Preflight checks:**
   - **Unknown/closed check:** For each slice ID, verify the issue exists and its status is neither `status:in review` nor `status:done`. Else halt/skip: `[ERROR] BT-<padded> not found, already in review, or closed`.
   - **Mode-based pre-flight:** AFK/HITL mode governs execution; primary type is orthogonal:
     - `status:needs_spec` (Spike), any mode → `[SKIP] BT-<padded> Spike (needs_spec) — excluded` and drop (if named single issue → HALT with guidance: "Spike is not buildable: close it on its Exit Criteria, or mint a Build slice with /3b-create-issue").
     - `mode:AFK` → Keep (if `size:large`, add complexity advisory).
     - `mode:HITL` → `[SKIP] BT-<padded> mode:HITL — excluded` and drop (if named single issue → HALT with guidance: "run /3d-implement-issue + /4a-verify-and-ship manually").
     - Neither `mode:AFK` nor `mode:HITL` (missing mode) → `[SKIP] BT-<padded> no execution mode — excluded` and drop (if named single issue → HALT with guidance: "requires execution mode mode:AFK or mode:HITL to be run").
3. **Group** slices by ship unit (`pr_body.py unit` per slice: Milestone, Parent and the parent's Milestone (`--parent-milestone`) from the queue read (the parent's: one `gh issue view <parent> --json milestone` per distinct parent; local: `get` each slice and parent), as 3d step 1; unit = its `unit` key; a `needs_milestone` slice stays queued, 3d halts it `[NO-RELEASE]` as `stuck` unless a branch is active); order by `(unit in queue order, dependency_order, slice_id)`. Blocker satisfaction comes from `python .agents/scripts/reconcile.py --edges blockers --ids <slices>`, never from status words.
4. Detect `gh auth status` → set ship mode: `auto-PR` (connected) | `local-only`.
5. **Decision log:** `.tmp/3z-loop.work.md`, append-only *within* a run (never delete or edit current-run rows): one line per decision `ts | phase | decision | why | evidence pointer | result`. At run start, prune entries older than 14 days (or keep only the newest 500 lines), then append a `start` row.
6. Present ordered queue + count + ship mode + expected subagent fan-out (`~2–3 subagents/slice + retries`, each cloning the calling turn's model — subagents do not inherit dual-model planner/executor mode). Include routing advisory: on Orchestrator-capable hosts, prefer interactive `/3d-implement-issue` → `/4a-verify-and-ship` directly for a single slice or `size:large` slice, and run multi-slice `/3z` batches from an Orchestrator or mid-tier execution session rather than a direct frontier-only model. **Halt for confirmation** before execution; after confirmation on dual-model hosts, transition to the execution turn before Phase 2.
_Done when:_ user authorized slice list and ship mode.

## Phase 2: Sequential Slice Loop
For each confirmed slice `BT-<padded>`; `attempt = 1`, max 3:

### Step 2A: Implement
0. **Frontier check (Orchestrator):** run `python .agents/scripts/reconcile.py --edges blockers --ids BT-<padded>`. Every `[BLOCKER-OK]` passes, and so does a `[BLOCKER-UNMET] same-unit` blocker that is `VERIFIED`/`VERIFIED-LOCAL` in this run. Any cross-unit unmet/unknown, or a same-unit blocker not verified, → emit `[SKIP-DEP] BT-<padded> waits on BT-<blocker>`, leave the slice's status unchanged (do **not** mark it blocked), log to `.tmp/3z-loop.work.md`, and continue to the next slice.
1. **Activate Slice (Orchestrator):** `set_status` the target slice `BT-<padded>` `in progress` (`.agents/scripts/tracker.py`; it clears `planned`, `blocked`, `in review`).
   `set_status` the parent epic `planned → in progress` **only if the epic is not already at `in progress`, `in review`, or `done`**. Refresh `generated.at` (and `generated.by`) on any mutated `.memory/` document.
2. **Dispatch Implementer (Subagent):**
   (the subagent's active task is the `BT-<padded>` passed here — not `.memory/STATUS.md`, so concurrent runs never collide on it):
   > "Run `/3d-implement-issue` for `BT-<padded>` (its Phase 0 self-hydrates via `load-memory` and creates/restores the ship-unit branch — no `/0a` prefix needed). If a prior gap report is attached (a re-queued `status:blocked` slice's last `[UNCOVERED]`/`[STUCK]`/`[FLOOR]`/`[NO-RED]` comment, attempt 1; the Step 2C report, attempt > 1), target it. Commit locally. The blocker guard is already satisfied by the frontier check; skip it.
   > Return JSON: `{\"files_changed\": [], \"tests_added\": [], \"commit_shas\": [], \"ac_self_coverage\": {}, \"red_confirmed\": [], \"docs_read\": [], \"needs_manual_qa\": false, \"plan_path\": \"\", \"branch\": \"\", \"stuck\": null}` (`docs_read` = the reference docs actually opened — PRD, design doc, LEARNINGS, ARCHITECTURE, etc.; `red_confirmed` = the observed RED per micro-tdd; `plan_path` = the 3d plan file `.tmp/3d-plan-BT-<padded>.md`, empty if 3d skipped Phase 0.5; `branch` = `git branch --show-current` after 3d's last commit; `stuck` = micro-tdd's `{reason, options}` when it froze, else null).
   > Do NOT push; do NOT open PR."

_Done when:_ subagent returns valid JSON and git status is clean. Then the Orchestrator (never the implementer) upserts the slice's session line in `.memory/STATUS.md` (`BT-<padded> · <branch> · <date>`, `branch` from the JSON; own line only), then runs `python .agents/scripts/floor_guard.py`; exit 1 or 2 (could not run) is not passing → skip Step 2B; go to Step 2C. `stuck` set → skip Step 2B; go to Step 2C.

### Step 2B: Verify (Subagent)
1. **Dispatch** (`<parentId>` = the slice's Parent as `get` returns it, from the queue read else `get` the slice; `BT-012` or `BT-L-<nnn>-<slug>`):
   > "Run `/4a-verify-and-ship` gate **`audit-only`** (its Phase 0 self-hydrates via `load-memory` — no `/0a` prefix) with input issue ID `BT-<padded>` and design-doc path `docs/design/<parentId>-interface.md` (no PRD/design doc at that path (standalone slice) → omit the path).
   > Keep the auditor independent (fresh context) and give it the lean packet per `<skill-dir>/references/audit-inputs.md` (parent resolves `<skill-dir>` to an absolute path for the auditor; inline diff, ACs, named tests; no broad re-reads). Because this `audit-only` subagent is already fresh and read-only (zero `3d` edit taint), run Phase 1 and the Spec auditor directly in its own isolated context and spawn **only** the separate Standards auditor subagent (`auditor_model: small`, `references/auditor-model-tiers.md`) — at most 2 subagents total per verify pass (1 on Phase 1 `[SKIP]`), never a 3rd nested Spec subagent. When this slice already has an earlier Step 2B return, also pass its `coverage_map`, its `gaps` (each with its stated `bar`) and the diff since the head that audit saw: the auditor applies that reference's frozen-gap delta rule. When re-auditing after a Step 2C polish pass (prior `verdict` `[PASS]`, `gaps` `[]`), also pass the targeted `Fix now` items so Step 2B verifies those fixes and checks for regressions on the new diff. An attempt that skipped 2B left no audit; the first audit is a full one.
   > Run Phase 3 **Lead Disposition** inside `audit-only` (applying the Strict Deferral Bar: self-contained small/medium in-slice bugs and cleanups default to `Fix now`; `Defer` strictly for standalone-slice complexity, planned sibling ownership, or pre-existing out-of-scope code), tagging each `watch`, `standards.hard`, and `standards.judgment` entry with `{item, severity, disposition, target, rationale}` (`disposition` in `Fix now` | `Defer` | `Dismiss`; `target` in `sibling:BT-<n>` | `post_merge` | `standalone` | `null`).
   > Produce coverage map only; do NOT edit code/tests, do NOT commit/push, do NOT run the `ship-only` gate.
   > Return JSON: `{\"verdict\": \"[PASS]\" | \"[UNCOVERED]\" | \"[SKIP]\", \"coverage_map\": {}, \"docs_read\": [], \"needs_manual_qa\": false, \"gaps\": [], \"watch\": [], \"standards\": {\"hard\": [], \"judgment\": [], \"dismissed\": []}}` (`docs_read` = the reference docs opened to audit — issue/PRD, design doc, tests, impl; confidence ≥ 80; `gaps` = Spec gaps ≥ 80 this round, `{ac, confidence, bar}` each, `bar` = the suggested fix that would close it; `watch`, `standards.hard`, and `standards.judgment` carry the Phase 3 Lead Disposition objects above)."

_Done when:_ auditor returns valid JSON verdict.

### Step 2C: Decision Gate (Orchestrator)
Evaluate subagent response:
- Implementer returned `stuck` (Step 2A) → no retry (needs a human design call): `set_status` the slice `blocked`, `comment` the reason and both options (`[STUCK] <reason> — options: 1) <a> 2) <b>`), log to `.tmp/3z-loop.work.md`, continue.
- Floor guard failed (`[FLOOR]`, Step 2A) → not passing: same retry and `status:blocked` path as `[UNCOVERED]` below, the guard's findings as the gap report (comment the `[FLOOR]` rows when blocking). The retry fixes the code; a new `## Floor exceptions` row never counts.
- `tests_added` non-empty and `red_confirmed` empty (Step 2A) → `[NO-RED]`: not passing, same retry and `status:blocked` path as `[UNCOVERED]` below; gap report: record the observed RED per micro-tdd (a characterization test names the wrong value it fails on).
- Findings (every Step 2B return): keep per slice `coverage_map`, `gaps`, `watch`, `standards`, `docs_read`, `needs_manual_qa`, the audited head (Step 2B's delta input), and accepted `Defer` items (`sibling:BT-<n>`, `post_merge`, `standalone`) plus any leftover `Fix now` / user-decision items. Cosmetic `Judgment call` findings alone never block or trigger polish.
- Bounded pre-ship polish (`polish_used = 0` per slice, max `1`): when `verdict` is `[PASS]`, `polish_used == 0`, `attempt < 3`, and `watch` carries a corroborated `Fix now` bug/race **or** `standards.hard` carries an in-diff `Fix now` Hard breach → set `polish_used = 1`, `attempt += 1`, route **only** those explicit `Fix now` items to Step 2A (`3d`), and re-run Step 2B before Step 3A opens PRs. (If the polish edit itself introduces a regression yielding `[FLOOR]`, `[NO-RED]`, or `[UNCOVERED]`, the normal `attempt <= 3` retry/block rules apply.)
- Verdict `[PASS]` or `[SKIP]` (cosmetic bypass) — including any `[PASS]` slice with `polish_used == 1` or at `attempt == 3` (**never** mark a `[PASS]` slice `status:blocked` on remaining advisory/Watch items; leftovers flow to Step 3A / Phase 4) → mark slice `VERIFIED` (`VERIFIED-LOCAL` in `local-only`), log to `.tmp/3z-loop.work.md`, then advance:
  - **Deviations:** read `## Deviations` now from `plan_path` (before `4a` ship deletes it; empty/`none` → none).
- Verdict `[UNCOVERED]` with confidence ≥ 80 → `attempt += 1`: if `≤ 3` → Step 2A with coverage map; if `> 3` → `set_status` the slice `blocked`, `comment` the `[UNCOVERED]` rows, log to `.tmp/3z-loop.work.md`, continue.
_Loop done when (exhaustive):_ every queued slice reached a terminal state (`VERIFIED`, `VERIFIED-LOCAL`, `SKIP-DEP`, or `status:blocked`).

## Phase 3: Ship & Conflict Scan

### Step 3A: Ship Pass (Orchestrator; auto-PR mode only)
For each ship unit whose queued slices are all `VERIFIED`:
1. **Branch checkout:** Run `git checkout <branch>` (the `branch` from the unit's slices' Step 2A JSON).
2. **Execute Ship (once per slice):** For **each** `VERIFIED` slice in the unit, run `/4a-verify-and-ship` gate **`ship-only`** passing that slice's `BT-<padded>`: branch-safety + design-drift gate, push, open/update unit PR, ship-status the slice (child `done` + closed; standalone `in review`), comment PR link on its issue (or, under `tracker: local` with no PR, `4a` Phase 5 step 6 posts the local `comment`).
   - The `ship-only` gate is single-slice — its Epic Check flips each epic `status:in review` when that epic's last slice is shipped and the PR ready when every epic in it is complete, so every VERIFIED slice must get its own Phase-5 pass.
   - Pass each dispatch the slice's audit result; `ship-only` never audited, so it cannot derive it: `verdict` → `--verdict` (`[PASS]`→PASS, `[SKIP]`→SKIP), the number of Step 2B audits the slice got (not the attempt count: an attempt that skipped 2B adds none, nor does a `[SKIP]` return) → `--audit-rounds`, `needs_manual_qa` → `--manual-qa` (a `post_merge` item in the PR body), accepted `Defer -> post_merge` items (`--post-merge "noticed: <line>"`), and accepted `Defer -> sibling:BT-<m>` handoff comments (`4a` Phase 5 step 6 posts them via `.agents/scripts/tracker.py` `comment` so PR bodies and sibling issues are updated before Phase 4).
   - Any `ship-only` halt (`[UNCOMMITTED]`, `[FLOOR]`, `[DRAFT-RULE]`, `[GH-UNAVAILABLE]`, `[CI-RED]`, terminal-gate failure, Feature Acceptance Audit gaps, branch-safety, design drift) → flag `[BLOCKED-ship] <the halt message>`, continue the frontier; slice stays local, except `[CI-RED]`: slice pushed, unit PR held draft.
   - **CI gate** (last `ship-only` of a unit, never per intermediate slice; `ship-only` runs it at 4a Phase 5 step 8 after the Feature Acceptance Audit, so the dispatch never orders it; `references/ci-gate.md`):
     - `ship-only` returns `[CI-FIX]` + `log_tail`, commits nothing.
     - Orchestrator dispatches a fresh 3d implementer: "Run `/3d-implement-issue` for `BT-<padded>` as a CI fix: gap report = the `log_tail`; skip the Phase 0 status flip (keeps its shipped status); record the full suite (`test_gate.py record --suite`) before the commit; commit `fix(BT-<padded>): ci - <step>`; do NOT push."
     - Orchestrator runs `ci_gate.py cap --commit HEAD` and `floor_guard.py`, then re-runs `ship-only` with `--attempt 2`.
     - At most 2 fix commits per unit PR, one round. `[CI-RED]`: implementer `stuck` or red suite, failed cap or floor guard, second red, exit 2 from `ci_gate.py` (`[CI-RED] could not check`), or big: brief → `.tmp/`, comment `[CI-RED]` on PR and slice issue; 3z never mints issues (3b is HITL).
   - Step 1B's confirmation is the ship pre-authorization for 4a Phase 5 step 3.
   - Log each outcome to `.tmp/3z-loop.work.md`.
_Done when:_ every all-passed ship unit has all its slices shipped on an open/updated PR (or flagged), and no merge.
- Ship units with `status:blocked` or `SKIP-DEP` slices stay local.

### Step 3B: Conflict Scan (Orchestrator; flag only)
- **PR scan (auto-PR mode only):** Per PR: `gh pr view <n> --json mergeStateStatus`; if conflicting → `[CONFLICT] PR #n vs base — needs rebase`.
- **Cross-unit:** Intersect changed file paths across branches; overlaps → `[CONFLICT] branch A & B both touch <path> — merge order matters`. Never auto-resolve. Log flags to `.tmp/3z-loop.work.md`.
_Done when:_ mergeability and path overlaps scanned.

## Phase 4: Final Report [output]
Read `.tmp/3z-loop.work.md` and output summary per ship unit:
- PR # (or `local`).
- Status (`VERIFIED`/`VERIFIED-LOCAL`/`BLOCKED`/`SKIP-DEP` — list each `[SKIP-DEP]` slice with the blocker it waits on and "re-run /3z after BT-<blocker> ships (same-unit) or merges (cross-unit)").
- Commit shas, test/cosmetic `[SKIP]`, coverage maps, conflict flags.
- Per slice audit findings: final `coverage_map`, open `gaps`, advisory `standards`, and each slice's triaged Watch items (`watch`: the Phase 3 Lead Disposition entries from the last `audit-only` return — non-blocking; capped at 1 pre-ship polish pass) so the user can read them.
- **The reference docs each slice read (`docs_read` — PRD/design/etc.) so the user can confirm the right artifacts were used (and spot a skipped frozen design doc).**
- **Each slice's plan deviations (recorded at Step 2C; `none` when none, `n/a` for `status:blocked`/stuck slices, which never reach it) next to `docs_read`.**
- Manual-test checklist for slices with `needs_manual_qa` set to true.
- **Unit Disposition Proposal & Pre-`0b` Gate:** For units shipped by Step 3A, list already-persisted `Defer -> post_merge` and `Defer -> sibling` items as handled; for `local-only` (`VERIFIED-LOCAL`) or unshipped/partially-blocked units (which skipped Step 3A), list those `Defer -> post_merge` / `Defer -> sibling` items as pending ship in the Unit Disposition Proposal (`Dismiss`ed items never trigger this halt). If **any** unaddressed actionable items remain (leftover post-polish `Fix now`, `Defer -> standalone` needing `/3b` slices, or unresolved user-decision Watch items), emit a consolidated **Unit Disposition Proposal** table (`Slice | Item | Disposition | Target / Rationale`) + `.agents/rules/output-mode.md` §5 same-turn prompt (or markdown fallback) **before** Phase 5 (`/0b-stop-session`):
  - **`0` post-polish `Fix now` items:** `["(Recommended) Accept & Close Session (0b)", "Mint /3b Follow-ups", "Keep Open for 3d Polish"]`.
  - **`≥ 1` post-polish `Fix now` item:** `["(Recommended) Keep Open for 3d Polish", "Mint /3b Follow-ups", "Accept & Close Session (0b)"]`.
  - When zero unaddressed actionable items remain, skip the halt silently and proceed directly to Phase 5 (`/0b-stop-session`).

**Manual QA Gating:** `needs_manual_qa` is advisory; verified by human before merge, does not block push/PR ship.
_Done when:_ final report displayed.
Next step: state which PRs are ready for review/merge and which ship units stayed local.

## Phase 5: Session Close
Run `/0b-stop-session` to crystallize learnings/glossary, update STATUS and run memory lint. The decision log is retained (gitignored).
_Done when:_ `/0b-stop-session` completes and repository memory persisted.

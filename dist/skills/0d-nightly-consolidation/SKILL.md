---
name: 0d-nightly-consolidation
description: "Reconcile sessions, crystallize memory, and rebuild indices. Invoke only on explicit user request — never autonomously."
disable-model-invocation: true
triggers: ["user"]
metadata:
  stratos.layer: lifecycle
  stratos.mode: HITL
version: "1.11.0"
timestamp: 2026-12-23
---

# Nightly Consolidation

## Constraint
Do not modify files without user approval, except the report, `.last-run.json` (only through `nightly_state.py`), deleting `>90d` `docs/nightly/nightly-*.md` reports (Phase 2 retention), rebuilt indices, and the `## Decisions` line of an earlier report (that line only). Off default branch (`main`/`master`), do not modify any tracked file (report goes to `.tmp/nightly-<YYYY-MM-DD>.md` only).

## Branch Preflight
Run `git rev-parse --abbrev-ref HEAD`. Off default branch (`main`/`master`) → halt before Phase 1; prompt user to switch or confirm a strictly read-only feature-branch run (report written only to `.tmp/nightly-<YYYY-MM-DD>.md`; zero tracked-file edits).

## Phase 1: Review Sessions
1. Run `python .agents/scripts/nightly_scan.py`; its header `since` is the delta start. Run `python .agents/scripts/nightly_state.py slugs` (names of earlier findings only; read no prior report text in Phase 1).
2. Run `git log --all --since="<since>" --stat --no-merges`. Review the scan, not transcripts; open one only to inspect a failing call. More than ~15 sessions → inspect the failing calls of the 5 with the most errors; state the sample in the report.
3. Name inefficiencies, redundant tool calls (`repeats` in the scan) and recurring main/sub-agent mistakes with a stable kebab-case slug (`shell-quoting`, `stale-path`), reusing a listed slug for the same failure. On default branch (`main`/`master`), run `python .agents/scripts/nightly_state.py findings --slugs <a,b,…>` (skip when there are none, and skip on a read-only feature-branch run); it prints `<slug> nights=N`. Format findings into a rigid table:
   | Slug | Nights | Ladder Rung | Finding Summary | Recommended Action |
   |:---|:---:|:---:|:---|:---|
4. Route each finding per `<skill-dir>/references/environment-fix-ladder.md` (escalation and hypothesis rules apply): `nights ≥ 2` also counts as a recurrence (ladder Escalation): rung 1 or 4.
5. Report findings only: no session roster and no positive observations.

## Phase 2: Distill Plan
- Before proposing, read the `## Decisions` section (max 30 lines) of each of the last 7 `docs/nightly/nightly-*.md` reports by filename date; none yet → skip. An item the user **declined** is not re-proposed without new evidence; an `accepted · deferred` item may be. A `pending` line is carried forward (Phase 4 step 2); flag any carried `pending` item older than 2 nights as `[STALE-PENDING]`. Do not read their proposal text (Phase 1 anti-anchoring).
- Output the high-density proposal to `docs/nightly/nightly-<YYYY-MM-DD>.md` (tracked) on default branch, or `.tmp/nightly-<YYYY-MM-DD>.md` (untracked) on a read-only feature-branch run, covering session/skill optimizations. **Prepend OKF frontmatter** — `type: proposal`, `title`, `description` (Phase 3.5 reads both), `status: stable`, `generated: {by: 0d-nightly-consolidation, at: <ISO 8601>}`.
- Stamp the run on default branch only: `python .agents/scripts/nightly_state.py stamp` (never hand-write `.last-run.json`; skip on a read-only feature-branch run).
- **Retention:** on default branch, delete `docs/nightly/nightly-*.md` reports older than ~90 days by filename date (whitelisted under `## Constraint`). Keep `.last-run.json` and `index.md`. Skip on a read-only feature-branch run.

## Phase 3: Crystallize Memory
- **Diff-Based Consolidation Verification:** Before proposing memory promotions or merges, run `git log --since="<since>" --stat` to verify that candidate learnings correspond to shipped and verified commit diffs rather than ephemeral transcript noise.
- Scan `.memory/*` (except `DESIGN.md`) for:

    | Trigger | Proposal |
    |:---|:---|
    | Duplicate or overlapping entries | Merge? |
    | `[PATTERN]` cited ≥3 times | Promote to `[LAW]` in `ARCHITECTURE.md` or `DESIGN_RULES.md`? (Not for `GLOSSARY.md`) |
    | `[ASSUMED]` cited in `Ref` by ≥2 distinct tasks | Promote to `[PATTERN]`? |
    | `[ASSUMED]` older than 7 days by its inline `[YYYY-MM-DD]` **with** verified `Source: BT-nnn`/commit evidence | Promote to `[PATTERN]`, merge into sibling, or retire (`[REMOVED]`)? |
    | `[ASSUMED]` older than 7 days by its inline `[YYYY-MM-DD]` **without** a verified `Source:` | Supersede with a `[REMOVED]` tombstone? |
- Citations are the `Refs:` lines of tracker issues (`github`: `gh issue list --state all --limit 500 --json number,body`, scanning `Refs:` in one call; `local`: `python .agents/scripts/issues.py list --all`, then `get`) plus `[[ID]]` mentions in `.memory/`.
- **Cross-file promotion (`[PATTERN]` → `[LAW]`):** Promoting a `[PATTERN]` in `LEARNINGS.md` (`[[L-xxx]]`) to `[LAW]` in `ARCHITECTURE.md` (`[[A-yyy]]`) or `DESIGN_RULES.md` (`[[DR-yyy]]`) is a cross-file supersession: write the new `[LAW]` entry in the target file and move `[[L-xxx]]` to `## Superseded` in `LEARNINGS.md` with `[SUPERSEDED BY [[A-yyy]]]` (or `[[DR-yyy]]`).
- A removal is a tombstone under `## Superseded`, never a deletion (memory-protocol §3, §5): deleting leaves an ID gap.
- **Avoid-list reconciliation:** Migrate or retire `Avoid:` synonyms for superseded terms.
- Adjust plan if proposals surface. No-op audits (promotion, avoid-list, retention with nothing qualifying) collapse into one status line in the report (same line as Phase 4 step 1), never a section.
- Do not scan codebase for `Avoid:` terms.

## Phase 3.5: Rebuild Directory Indices
On default branch (`main`/`master`), run `python .agents/scripts/okf_view.py --rebuild-indices` and report its `N indices rebuilt` line. Do not rebuild by hand. On a read-only feature-branch run, skip and report `indices: skipped (feature branch)`.

## Phase 4: Recommend & Await Direction
The report is the record; chat is a decision brief. Never restate report sections, evidence, or no-op audits in chat.
1. Link report. One status line for mechanical phases (e.g. `indices: 7 rebuilt · retention: ok · memory: nothing qualifies`).
2. ≤5 recommendations, ranked by payoff (recurrence × cost of failure), under two headings by route. Group routine Tier 1 cleanups under batch recommendation `R-ALL-CLEAN` for single-click approval: **include** dead links, formatting, index syncing, avoid-list retirement, and `[ASSUMED] → [PATTERN]` promotions; **exclude** `[PATTERN] → [LAW]` promotions, new rules, and `[REMOVED]` tombstones (`.memory/` writes require explicit approval; never mutate silently per `.agents/rules/memory-protocol.md` §5). Each `pending` line carried from Phase 2 takes a slot first and is shown as a binary (`do it` / `decline`); items flagged `[STALE-PENDING]` (`>2` nights old) require explicit binary triage (`apply/defer` vs `decline`). If forced items exceed 5, keep carried `pending` first; list overflow as one-line count (`+N more in the report`):
   - **Quick fix** — memory, docs or config; no code. Applied in this session on approval.
   - **New issue** — this project's code, tests or tooling. Recommend `/3b-create-issue`; 0d never creates it.

   Each: `R-n` · action (one line) · why (one clause + report anchor) · size.
   - A rung-4 finding is not an `R-n`: record it under `## Framework feedback` per the ladder, plus a one-line notice in chat.
   - A finding routed to an existing law is not an `R-n` unless it recurs; then recommend a fix for the law not reaching agents.
3. Write the `R-n` list as `## Recommendations` at the top of the report, and one `## Decisions` stub line per `R-n` before halting: `R-n · <action> · pending`. On default branch only, rewrite each carried `pending` line in its original report to `carried → nightly-<date> R-m` (skip on a read-only feature-branch run). Evidence and verbatim output go below. When 0 `R-n` items exist across Phases 1–3 and carried `pending`, omit `## Recommendations` / `## Decisions` stubs (or record `No recommendations`) and skip the Phase 4 decision halt.
4. **Decision Halt:**
   - **Gate (`.agents/rules/output-mode.md` §5):** finish all scans, indices, report writes, and scripts first, then emit visible mechanical phase status, report link, and `R-n` recommendations summary + same-turn prompt branched on Tier 1 cleanup count:
     - **≥ 1 Tier 1 cleanup qualifies (`R-ALL-CLEAN` non-empty):** `["(Recommended) Apply Cleanups (R-ALL-CLEAN)", "Review Cleanups Individually", "Decline All"]`.
     - **0 Tier 1 cleanups qualify:** `["(Recommended) Review Recommendations Individually", "Decline All"]`.
   - **Fallback (non-interactive hosts):** when ≥ 1 Tier 1 cleanup qualifies, prompt `[Apply Recommended Cleanups (R-ALL-CLEAN)] / [Review Cleanups Individually] / [Decline]` (or ask for R-numbers, `all`, or `none`); when 0 Tier 1 cleanups qualify, prompt `[Review Recommendations Individually] / [Decline]` (or ask for R-numbers or `none`) with the visible summary and halt for user response.
   - **Safety Invariant:** `.memory/` writes require explicit approval; never mutate silently per `.agents/rules/memory-protocol.md` §5.

After the user answers, rewrite each stub line in place (never append a second one): `accepted · applied` (append ` <sha>` only when a commit was made), `accepted · deferred`, or `declined`. `none` → every line `declined`; an accepted New issue → `accepted · deferred`. Phase 2 of later nights reads it.
- **Commit rule (D1):** On the default branch (`main`/`master`), once the user answers (including `Decline All` or `accepted · deferred`) or when skipping the halt on empty findings, after rewriting any `## Decisions` stub lines, commit ONLY explicit touched paths (`docs/nightly/`, rebuilt `index.md` files, and approved `.memory/` Quick fixes) locally on default branch as `chore(nightly): consolidate <YYYY-MM-DD>` (never push automatically) and append `<sha>` to `accepted · applied <sha>` when a commit was made. On a feature branch, leave all tracked files untouched and Quick fixes unapplied until on `main`/`master`; record decisions only in `.tmp/nightly-<YYYY-MM-DD>.md` without `<sha>`.

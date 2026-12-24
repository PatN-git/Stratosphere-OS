---
type: proposal
title: "Proposal: CleanTech Nightly Hardening (v5.5 Follow-ups)"
description: Hardening proposal from CleanTechHub Dec 21 & Dec 23 nightly runs covering pr_body.py worker flags and UTF-16 prior-body parsing, nightly_scan.py AGY attribution and FIFO GENERIC correlation, 0d workflow contradictions, environment-fix-ladder separation, and plugin-mode rule warnings.
version: "1.0.0"
generated:
  by: 3b-create-issue
  at: 2026-12-23
epic: BT-313
slices:
  - BT-314
  - BT-315
---

# Proposal: CleanTech Nightly Hardening (`v5.5` Follow-ups)

**Base verified:** `main` @ `36aaa2e` (`v5.5.0`)
**Already fixed (skipped):** Dec 21 framework feedback about `0d` Phase 3 invoking `issues.py list --all` on `tracker: github` is already resolved in `0d-nightly-consolidation.md` `v1.10.0` (backend-branched `gh issue list` vs `issues.py list --all`).

---

## 1. Item-by-Item Changes & `v5.5.0` Refinements

### Item 1 — `pr_body.py`: Allow Vitest/Jest worker & runtime flags in `is_scoped`
- **Problem:** `RUNNER_FLAG_RE` and `RUNNER_VALUE_FLAGS` omit `--maxWorkers` / `--maxWorkers=<n>` and related worker/runtime flags, so capping Vitest workers to prevent JSDOM/PGlite OOM (`npx vitest run --maxWorkers=2`) is falsely rejected by `test_gate.py record --suite` as a scoped run.
- **Changes (`src/scripts/pr_body.py`):**
  - `RUNNER_FLAG_RE`: add `--maxWorkers=\S+`, `--max-workers=\S+`, `--minWorkers=\S+`, `--min-workers=\S+`, `--pool=\S+`, `--bail(?:=\S+)?`, `--no-color`, `--silent`, `--no-file-parallelism`.
  - `RUNNER_VALUE_FLAGS`: add `--maxWorkers`, `--max-workers`, `--minWorkers`, `--min-workers`, `--pool`, `--reporter`.
  - `_segment_full`: add bounds check `i + 1 < len(rest)` when skipping a value flag's argument.
  - Tests (`tests/scripts/test_pr_body.py`): add positive tests (`--maxWorkers=2`, `--maxWorkers 2`) and a negative test proving `--maxWorkers 2 tests/foo.test.js` still evaluates as scoped.

### Item 2 — `pr_body.py` (+ `4a` Step 5): Harden `--prior-body-file` parsing on Windows
- **Problem:** PowerShell 5.1 redirection (`>`) can emit UTF-16LE BOM or CRLF quirks; `utf-8-sig` fails on UTF-16, and an unmatched/corrupt non-empty file silently returns `prior = {}` in `parse_prior`, resetting shipped slice rows to `PENDING` (silent verdict loss, CleanTech `L-025`).
- **Changes:**
  - `src/scripts/pr_body.py`: add `_read_text_auto(path)` (detect UTF-16LE `b"\xff\xfe"` / UTF-16BE `b"\xfe\xff"` BOM, else `utf-8-sig`, normalize `\r\n`/`\r` → `\n`).
  - Normalize `\r\n`/`\r` → `\n` at the start of `parse_prior(text)` (so direct callers also match `re.M` `$` anchors cleanly) and update the fence regex to `r"```stratos-pr[ \t]*\r?\n(.*?)\r?\n```"`.
  - In `cmd_build`: fail closed (`exit 2 [PR-BODY-ERROR]` with hint to omit `--prior-body-file` when adopting a non-StratOS PR body) whenever `--prior-body-file` is non-empty yet contains no parseable `stratos-pr` block.
  - `src/workflows/4a-verify-and-ship.md` (`1.16.0` → `1.16.1`): tighten Step 5 `--prior-body-file` instruction to note UTF-8 write / BOM-safe Windows handling without shell bloat.

### Item 3 — `nightly_scan.py`: Fix AGY cross-repo session attribution
- **Problem:** `scan_agy` uses single-hit `mine = mine or any(under(a.get(k), root) ...)`, allowing one incidental path touch in a 600-step session to claim another repo's entire session for the project and displace real project sessions from the top-5 sample.
- **Changes (`src/scripts/nightly_scan.py`):**
  - Replace single-hit `mine` with modal/majority workspace attribution (`in_root > 0` and `in_root >= other_workspace_paths`).
  - Exclude global host/infra paths (`~/.gemini/`, `~/.claude/`, OS temp dirs resolved via a patchable helper/constant) from the denominator so short sessions reading plugin `SKILL.md` files are never falsely dropped; tests override `TEMP`/`TMPDIR` or monkeypatch the helper when placing foreign repos under `tmp_path`.
  - Treat AGY worktrees for the same repo (`~/.gemini/antigravity/worktrees/<project.name>/*`) as in-project (matching Claude Code's `--claude-worktrees-` handling).

### Item 4 — `nightly_scan.py`: Fix AGY `GENERIC` correlation + error snippet
- **Problem:** `before, pending = pending, argv` overwrites `pending` with `[]` on intermediate non-tool records, so failing `GENERIC` steps log `tool: GENERIC` with empty target.
- **Changes (`src/scripts/nightly_scan.py`):**
  - AGY transcripts carry no `tool_call_id` and emit `GENERIC` results in **FIFO order** for parallel tool calls within a `PLANNER_RESPONSE`. Maintain a FIFO `call_queue`: populate `call_queue = list(argv)` on non-failing `PLANNER_RESPONSE` records with non-empty `tool_calls`, pop `call_queue.pop(0)` on **every** `GENERIC` step regardless of `status` or `live` watermark, and fall back to `last_calls[-1:]` only if `call_queue` was never drained by prior `GENERIC` steps (otherwise fall back to `GENERIC`).
  - Attach a masked, single-line `error` snippet (`<= 100` chars via `trim(..., limit=100)` using `MASKS`) from AGY `rec.get('error')` on failing calls (omitting `"error"` when empty so non-error `failing` dicts preserve shape), and update the module docstring and text/JSON output format.

### Item 5a–c — `0d-nightly-consolidation.md` (`1.10.0` → `1.11.0`): Resolve 3 workflow contradictions
- **5a (`## Constraint` vs Phase 2 retention vs `R-ALL-CLEAN`):**
  - Whitelist deleting `>90d` `docs/nightly/nightly-*.md` reports under `## Constraint` (matching `nightly_state.py` automatic 90-day pruning and Phase 4's mechanical `retention: ok` status line).
  - Explicitly define `R-ALL-CLEAN` membership in Phase 4: Tier 1 cleanups = dead links, formatting, index syncing, avoid-list retirement, and `[ASSUMED] → [PATTERN]` promotions; **exclude** `[PATTERN] → [LAW]`, new rules, and `[REMOVED]` tombstones (preserving `test_gate_option_contracts.py` option strings).
- **5b (Feature-branch dirty-tree pollution & pending snowballing):**
  - Make off-default-branch runs genuinely read-only for tracked files: write report only to `.tmp/nightly-<YYYY-MM-DD>.md`, skip `nightly_state.py findings/stamp`, skip Phase 3.5 `okf_view.py --rebuild-indices`, skip rewriting prior `## Decisions`, and leave Quick fixes unapplied until on `main`/`master` (resolving the `Branch Preflight` vs `Commit rule (D1)` contradiction).
  - Flag carried `pending` items older than 2 nights as `[STALE-PENDING]` requiring explicit binary triage (`apply/defer` vs `decline`) rather than silently carrying indefinitely.
- **5c (Phase 3 `[ASSUMED] >7d` trigger for negative-result learnings):**
  - Split trigger: entries with a verified `Source: BT-xxx`/commit experiment prompt *"promote to `[PATTERN]`, merge into sibling, or retire (`[REMOVED]`)?"*; entries without a verified `Source:` prompt *"Supersede with `[REMOVED]` tombstone?"*.

### Item 6 — `environment-fix-ladder.md` (`1.2.3` → `1.3.0`): Separate deterministic checks from always-loaded `.agents/rules/`
- **Problem:** Rung 1 bundles *"local hook, setup check, or project rule"*, prompting repeated proposals for catch-all `.agents/rules/*.md` files that add permanent prompt tax for rules already enforced in tool schemas or `AGENTS.md`.
- **Changes (`src/references/environment-fix-ladder.md`):**
  - Keep Rungs 1–6 numbered identically (preserving `rung 1 or 4` and `rung 4` references across `0d` and tests).
  - Strip `"or project rule"` from Rung 1 so Rung 1 covers strictly zero-prompt-tax deterministic enforcement.
  - Add an explicit `.agents/rules/*.md` guard under `## Rules`: treat always-loaded rule files as a last resort before `LEARNINGS.md`, and never propose a new rule file for invariants already stated in tool schemas, `AGENTS.md`, or existing `[LAW]` entries.

### Item 7 — `validate_memory.py` + `delivery.py`: Warn on stale local `.agents/skills/` rules in plugin mode
- **Problem:** Consumer local rule files can silently break after switching to `"skill_delivery": "plugin"`.
- **Changes (`src/scripts/validate_memory.py`, `src/scripts/delivery.py`):**
  - When `.agents/.stratosphere-lock.json` sets `"skill_delivery": "plugin"`, emit a non-blocking `[WARN]` in `validate_memory.py` (and `delivery.py --status`) if any consumer `.agents/rules/*.md` references concrete `.agents/skills/<name>` paths without mentioning `<skill-dir>` or plugin bundle fallback.
  - Skip both any `.agents/rules/*` key listed in `.stratosphere-lock.json` `artifacts` **and** the static set of StratOS-bundled rule filenames (`{"memory-protocol.md", "okf-protocol.md", "output-mode.md"}`), matching concrete `.agents/skills/<name>` (`[a-z0-9-]+`) paths rather than wildcard `*`. In `validate_memory.py`, warnings land in `warnings[]` preserving its documented exit contract (`2` by default, `1` with `--warnings-as-errors`).

---

## 2. Slice Breakdown (Umbrella Maintenance Epic)
1. **Slice 1 (`size:small`, `type:bug`, `mode:AFK`):** Items 1 + 2 — Ship & PR Gate hardening (`pr_body.py`, `4a-verify-and-ship.md`, tests).
2. **Slice 2 (`size:medium`, `type:bug`, `mode:AFK`):** Items 3 + 4 + 5a–c + 6 + 7 — Nightly consolidation, AGY scanner & plugin-mode rule hygiene (`nightly_scan.py`, `0d-nightly-consolidation.md`, `environment-fix-ladder.md`, `validate_memory.py`, `delivery.py`, tests).

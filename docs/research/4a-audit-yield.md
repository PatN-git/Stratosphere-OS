---
type: research
title: "Research: 4a audit yield (Spec and Standards auditors) in StratOS and CleanTechHub"
description: "How often the two 4a auditors found issues, in which slice scenarios, and what that implies for audit frequency and cost; corrected after an independent challenge."
status: stable
slug: 4a-audit-yield
generated:
  by: claude-code session (PatN-git)
  at: 2026-12-08
version: "2.0.0"
---

# Research: 4a audit yield

**Question:** can the two 4a auditors (Spec = Strict Business-Logic Auditor, Standards) run less often (risk-gated, or per epic/PR instead of per slice) without losing quality?
**Answer:** **No — keep per-slice Spec audits as the single framework-wide default, with no per-repo override, and close BT-207 as not planned without adopting ESLint.** As of the 2026-12-08 BT-208 checkpoint (`34` audited StratOS slices, `40` audited CleanTechHub slices [`38` in Standards Regime 1], and `16` Tier-B/C Trading slices): CleanTechHub Regime 1 mean `std_hard` dropped ~95% to `0.079` (`3/38`, `0.143` round-1-only, both `< 0.20` stop threshold without ESLint); Watch (`0.73–1.21`/slice) and Standards Judgment items drive real pre-ship fixes (`42.5%` multi-round in CleanTechHub, `11.8%` in StratOS); and skipping audits (`BT-266`) produced immediate multi-slice escapes. Overall confidence: medium-high on Standards/BT-207/Watch; medium on keeping per-slice Spec audits (Trading lacks Tier-A telemetry and production token totals remain unlogged).

## Method
One extraction script per repo (gh issues/PRs, `git log`, agent session logs) following [[4a-audit-scan-prompt|4a-audit-scan-prompt.md]]. Three evidence tiers: A = PR-body `stratos-pr` row (`verdict`, `audit_rounds`); B = git (rework and post-ship commits, epic-audit gaps); C = session-log markers (counts regex-parsed, not hand-graded). Baseline data: [StratOS](4a-audit-yield-data/4a-audit-scan-Stratosphere-OS.json) (53 slices) and [CleanTechHub](4a-audit-yield-data/4a-audit-scan-CleanTechHub.json) (106 slices; Antigravity logs). Schema: one record per slice, 28 fields, `null` = unknown. Scans were run by a Sonnet 5.5 subagent (StratOS) and an Antigravity session (CleanTechHub), reviewed by the lead and challenged by an Opus 5.5 subagent.

## Findings (as corrected by the challenge)
1. **Spec yield is not comparable across repos.** StratOS: 7 of 16 per-slice audit pairs raised a gap of confidence >= 80 on round 1, plus 6 of 7 slices in the BT-162..168 batch/plan audits (PR #161): 13 slices, base 24 truly audited (the JSON's 27 includes BT-188/191/192, graded outside 4a). CleanTechHub reports 3 of 78 (3.8%), probably an undercount: only 13 of 408 transcripts hold a parseable verdict, BT-094's 3z `[UNCOVERED]` return is recorded as 0 findings, and its scan scripts were not kept. "Gap raised" is not "defect fixed" (BT-119 and BT-143 had gaps but passed round 1).
2. **Standards findings have no consumer in AFK.** 3z `audit-only` returns verdict, coverage map, `docs_read`, `needs_manual_qa` and retries only on spec gaps, so Standards output is dropped (60 of 78 audited CleanTech slices were AFK). CleanTech's 335 hard breaches (86% of audited slices) plausibly come from one mechanical rule (A-008: each source directory's `index.md` lists its files), which a lint can check. The CleanTech report's claim that Standards drove 48 of 52 multi-round slices is a parse artifact (PR bodies show a second round on 1 of 17 machine-readable slices, not 7). StratOS HITL runs do use findings: 14 of 15 slices show a follow-up fix (proxy).
3. **Diff-shape gating saves little.** `type:feature OR files>=6` misses no recorded spec blocker in either repo (verified) but skips only about 9-11% of audits (CT 71/78 kept, SO 24/27), since nearly all slices touch 6+ files. Phase 1's keyword triggers are worse: StratOS missed 7 of 13 blockers; CleanTechHub tags 86 of 106 slices. Rules were fitted post hoc on 3 and 13 positives: hypotheses, not findings.
4. **Epic-only audits are unsupported.** Feature Acceptance Audit: N=2-3, run after slice fixes (StratOS 3 runs, 0 gaps; CleanTechHub 2 gaps, dead code and a contract widening). PR #161 is weak evidence for batching: some gaps trace to plan items, not a cumulative code diff.
5. **Cost sits in re-reading and re-auditing.** StratOS median about 493k tokens (+1.78M cache-read) per audit pair; BT-187 spent 1.94M over 3 full rounds; BT-185 on the 3z lean inline path (diff + ACs + named tests) cost 65k, 7.6x below median. CleanTechHub tokens unmeasured (Antigravity logs omit them).
6. **Post-ship defects are runtime/live-data issues** (enum FK, live markup) an AC-to-test auditor cannot see (CleanTechHub: 29/78 audited vs 4/28 bypassed, confounded). The control is integration tests, not more audits.
7. **Root gap:** 4a never persists findings (PR body keeps `verdict` and `audit_rounds`, since PR #145). Every number above is reconstructed from chat logs.

## Known blockers for the replay (spec gap >= 80)
StratOS: BT-118, 119, 120, 122, 139, 143, 162, 163, 165, 166, 167, 168, 187 (BT-162..168 were batch audits). CleanTechHub: BT-061, BT-170, BT-186 (+ BT-094 `[UNCOVERED]` in transcript). Clean controls: pick 4 audited slices with no gap and no rework.

## Decisions
- Standards (revised 2026-10-22): consume the findings in HITL and AFK; Hard breaches are fixed automatically in one bounded round when the fix is behavior-preserving (micro-tdd Direct or Visual route); Judgment findings are never auto-fixed. Replaces "hard and medium issues are fixed automatically within the retry cap" (AFK only).
- One framework-wide audit policy now; a per-repo override only if instrumented data shows a material difference at the decision checkpoint.
- A cheaper model tier for the Standards auditor, mapped per host.
- A one-off blind replay on cheap subagents instead of a shadow PR-level audit (which would add ship-path time and see only residual misses).

Plan: [[4a-audit-yield-plan|4a-audit-yield-plan.md]].

## BT-205: CleanTechHub Standards hard breaches (2026-10-22)
**Method.** Read the Standards Auditor subagent reports from two stores: Antigravity (`~/.gemini/antigravity/conversations/*.db`, the `send_message` payloads; 38 reports, 36 slices) and Claude Code subagent logs (`~/.claude/projects/*CleanTech*`, BT-168 to BT-176; 11 reports, 8 slices). Together 44 slices, 40 of them among the scan's 78 audited slices (51%): v1.x 0 of 2, v2.x 2 of 7, v3.x 19 of 26, v4.0-4.5 13 of 23, v4.6+ 6 of 20 (BT-003, 101, 168 and 240 are outside the scan's audited set). Each `Hard breach` row was classed by one test: **mechanical** = a script or standard linter decides it without reading intent; **semi** = lintable with an added rule set (jsx-a11y) but the choice needs a read; **judgment** = needs intent, is a defect, or is a baseline smell.

**Round check.** The Standards auditor normally runs once per slice (one report in 40 of 44 slices; two only for BT-168, 169, 173, 187). The scan's `audit_rounds` counts Spec re-audits. So each table is the audit a fix round would have seen, not a residue after fixes. Fix commits that match the rows exist for only 9 of the 22 Antigravity slices with hard rows; the rest shipped with them unfixed, as 3z discards the list.

**Finding 1: the scan's 335 is overstated.** On the 33 slices present in both sources the scan reports 192 hard breaches, the transcripts 48. Spot checks: BT-154 scan 10, transcript "0 hard breaches"; BT-191 scan 12, transcript 0; BT-185 scan 18, transcript 1 (A-003, fixed, re-audit PASS); BT-159 scan 14, transcript 1. Read the real rate as about 1.6 per audited slice, with 14 of those 33 slices at 0.

**Finding 2: share of 70 hard rows** (a row is one file and rule; empty rows dropped).

| Class | Rows | Share | Rule IDs |
|---|---:|---:|---|
| Mechanical | 27 | 39% | A-003 file over 400 lines (6), A-008 `index.md` manifest (6), unused import or dead code (6), DR-002/023/005 raw colour, border opacity, arbitrary Tailwind value (4), missing import (2), React array-index key (1), `.env.example` parity (1), commit-message convention (1) |
| Semi-mechanical | 3 | 4% | `span`/`div` with `onClick`, focusable card (a11y rules) |
| Judgment | 40 | 57% | 21 baseline smells labelled Hard (Duplicated Code, Mysterious Name, Middle Man, Data Clumps, Speculative Generality, Repeated Switches, Divergent Change, style); 19 real defects or judgment on a documented rule (unawaited or unhandled promises 4, schema or routing mismatch and false-positive tests 6, prototype-key collision 2, input validation 1, A-009 snapshot pins 2, A-011 1, other 3) |

All shares are for this sample (70 rows, 28 slices with at least one hard row); any extension to the 78 audited slices is an extrapolation. Of the 38 unobserved audited slices, 14 are v4.6+ (the newest) and 7 are v2.x or older, so the newest audits are the least covered.

**Finding 3: where the rules live.** A-003, A-008, A-009, A-011, DR-002/005/023 are CleanTechHub's own `[LAW]` rows in its `.memory/`; none is in `src/references/code-smell-baseline.md`. A-008 is 6 of 70 rows (9%), not "most". A-008 also fails at commit level (BT-170: the index must change in the same commit as the file), which a final-state test cannot see.

**Finding 4: the severity label is unreliable.** 21 of 70 hard rows (30%) are baseline heuristic smells, which the baseline defines as judgment calls. About 19 rows (27%) are real defects or documented-rule judgment, including runtime bugs the Spec audit did not catch.

**Follow-ups.**
An independent Opus 5.5 review (2026-10-22) split the follow-ups differently: the checks stay project-local, the governance becomes a framework feature. Design in the plan, "Rule bindings (R)".
1. **R, rule bindings (StratOS, epic BT-212):** a `[LAW]` entry may name its check (`Check: <path>`), exceptions reuse `## Floor exceptions` with rule IDs, and the Standards auditor skips bound rules, honours exception rows and uses the corrected label (`Hard breach` only for a cited rule ID or an objective defect; baseline smells always `Judgment`). Checked on 8 replayed slices before the auditor wording ships.
2. **L, CleanTechHub-local checks** (vitest tests run by `npm test`, a minimal ESLint because unused or undefined imports are 8 of the 27 mechanical rows, markers, human-merged exception rows), minted in CleanTechHub's own backlog after R is released and vendored.
3. **BT-207, the auto-fix round, becomes conditional:** after R and L, replay this sample and count Hard rows a Direct or Visual fix can still reach; under 0.2 per audited slice, drop it.

## BT-214 E2: Standards auditor wording (2026-10-22)
**Test.** The drafted "4a Standards auditor: severity and skips" block (Hard only for a cited rule ID or an objective defect; every baseline smell is Judgment; skip rules on `info: bound` lines; drop findings on `info: exception` lines) was run on 8 replayed CleanTechHub slices, one isolated subagent each on the `small` tier (`model: haiku`), with the diff, changed-file line counts, CleanTechHub's `[LAW]` rule lines and the seeded `info:` lines inline. Expected labels and the pass rule were written before any run (`.tmp/e2-labels.json`: no baseline smell labelled Hard; both defect slices keep a Hard row on the named defect; no finding on a seeded rule; fail on any of these in 2 of 8 runs or a lost real defect). BT-185 was swapped for BT-114 before running (BT-185's head file is 397 lines, so A-003 was not visible). Diffs are rebuilt from the slice's build commits, not the original audit's exact range.

| Slice | Class | Result |
|---|---|---|
| BT-173, 172, 189, 193 | baseline smells | Pass: every Mysterious Name, Duplicated Code, Middle Man, Data Clumps, Divergent Change row came back `Judgment`; Hard rows were A-003 or objective defects |
| BT-114 | bound A-003 | Pass: no A-003 finding on `adapters.js` (617 lines); the auditor listed it under Dismissed as bound |
| BT-159 | excepted A-008 | Pass but weak: no A-008 finding, yet the manifest breach may not have been visible in the rebuilt range |
| BT-187 | real defect | **Fail**: the missing `fetchAndExtractHtml` import and the unawaited async calls were not reported |
| BT-222 | real defect | **Fail**: the prototype-key collision (`'toString'`) TypeError was not reported |

**Control.** The old wording, same packets, same tier, on the two defect slices: BT-187 and BT-222 lost the same defects. So the loss is not caused by the new wording: a small-tier audit of a 70k-character diff does not find these cross-file or runtime-key defects either way. The old wording also labelled most smells `Judgment` on BT-187, so this test does not show that the new label wording improves on it (the old-wording baseline was not run on the four smell slices).

**Outcome by the rule fixed in advance: not passed** (a real defect lost in 2 of 2 defect slices). Read against the control: no regression attributable to the wording, no measured gain either.

**Second control (label wording).** The old wording on the four smell slices (BT-173, 172, 189, 193), same packets and tier: 0 baseline smells labelled Hard in 4 of 4 runs, the same as the new wording (0 of 4). On this tier and these inputs the strengthened label sentences show no measured gain; the old intro already makes the small-tier auditor label smells `Judgment`. The BT-205 mislabels came from audits run before BT-204's `small` tier and on other hosts and models, so they cannot be reproduced here.

**Decision (2026-10-22).** BT-214 ships the skip and drop mechanism only (rules on `info: bound` lines are skipped, findings matching `info: exception` lines are dropped; supported by BT-114 and, weakly, BT-159). The severity-label sentences are not shipped: no measured gain, and the handoff rule says no auditor prompt change without an experiment that passes. The label question moves to production data (the `audit:` line records `std_hard` counts per slice); revisit it at BT-208. The "defect stays Hard" criterion is recorded as not passed and unattributable to the wording (the old wording lost the same two defects).

## BT-208: Cross-repo audit-policy checkpoint (2026-12-08)

### 1. Data gate & repository scope
Deduplicated over merged PRs carrying `stratos-pr` blocks (latest merged PR wins per slice ID) and local tracker/git receipts:

- **Stratosphere-OS (`PatN-git/Stratosphere-OS`, PR #193–#294):** `45` unique instrumented slices (`34` audited, `11` bypassed). Two audited slices (`BT-195`, `BT-217`) lacked an `audit:` entry and `BT-219` omitted `spec_r1`, leaving `N_spec = 33` and `N_std = 34`. **15-slice gate MET (`34 >= 15`).** StratOS `.memory/ARCHITECTURE.md` has no `Check:` markers; an `A-003` floor exception (`src/scripts/*.py`) was added on `2026-11-19` (`d9f6d1a`).
- **CleanTechHub (`PatN-git/cleantech_jobs`, PR #244–#320, StratOS `v5.3.0`):** `41` unique instrumented slices (`40` audited, `1` bypassed `BT-271`). **15-slice gate MET (`40 >= 15`).**
  - **Standards Regime 1:** Started `2026-10-22T23:50:31Z` (PR #244 merge commit `de854fe`, `BT-251`, adding `tests/standards/*.test.js` and `Check:` markers for `A-003`, `A-008`, `A-015`, `DR-002`, `DR-005`, `DR-023` plus human-merged `## Floor exceptions`). Post-merge Regime 1 has **`38` audited slices — Standards gate MET (`38 >= 15`).**
  - **Standards Regime 2 (ESLint):** **Not started / not adopted** (no `eslint` dependency or config in `CleanTechHub/package.json`).
- **Trading (`C:\Users\patri\dev\Trading`, `tracker: local` on `Trading/issues`, StratOS `v5.4.2`):** **`0` Tier-A structured `audit:` entries** (local-only repo without GitHub PR bodies) — **Tier-A gate NOT MET**. Tier B/C receipts exist across `16` shipped build slices (`BT-L-010..013`, `015..020`, `022..026`, `028`): `4` slices with exact counts in `docs/tests/v1.0.1-afk-loop-verification.md` (`spec=0`, `std_hard=1` [mean `0.25`], `std_judg=5` [mean `1.25`], `watch=4` [mean `1.00`] — **anecdotal, `N < 5`**), `7` marked `AUDITED [PASS]` in `docs/plans/BT-L-027-v1-0-0-execution-plan.md`, and `5` verified via git/issue receipts.

### 2. Cross-repo headline metrics

| Metric | StratOS (Tier A) | CleanTechHub (Tier A) | Trading (Tier B/C) |
|---|---:|---:|---:|
| Unique instrumented slices (audited / bypass) | 45 (34 / 11) | 41 (40 / 1) | 0 Tier A (16 build receipts) |
| `spec_r1 > 0` | `0 / 33` (`0.0%`) | `4 / 40` (`10.0%`, 6 gaps) | `0 / 4` *(anecdotal, N < 5)* |
| `audit_rounds > 1` | `4 / 34` (`11.8%`) *(+ BT-217 r=4 unlogged)* | `17 / 40` (`42.5%`) | `>= 3` follow-up commits |
| Multi-round slices with `spec_r1 == 0` | `4 / 4` (`BT-198, 199, 221, 252`) | `13 / 17` | — |
| `watch` mean (`% slices >= 1`) | `1.21` (`40/33`, `48.5%`) | `0.73` (`29/40`, `55.0%`) | `1.00` (`4/4`, *anecdotal*) |
| `std_hard` mean (all audited) | `0.324` (`11/34`; `0.152` excl. `BT-222`; `0.000` last 14) | `0.075` (`3/40`) | `0.25` (`1/4`, *anecdotal*) |
| `std_hard` mean (Regime 1 / r=1 only) | — | **`0.079`** (`3/38`) / **`0.143`** (`3/21`) | — |
| `std_judg` mean (last round) | `1.41` (`48/34`) | `0.68` (`27/40`) | `1.25` (`5/4`, *anecdotal*) |

### 3. Splits by `input` (`lean` vs `full`) and `std_tier`

| Repo | Dimension | Bucket | N | `spec_r1 > 0` | `audit_rounds > 1` | `watch` mean | Notes |
|---|---|---|---:|---:|---:|---:|---|
| StratOS | `input` | `lean` | 31 | 0 (`0.0%`) | 3 (`9.7%`) | 1.23 | Default path |
| StratOS | `input` | `full` | 3 | 0 (`0.0%`) | 1 (`33.3%`) | 1.00 | **Anecdotal (`N < 5`)** |
| CleanTechHub | `input` | `lean` | 29 | 1 (`3.4%`) | 7 (`24.1%`) | 0.69 | Normal mix |
| CleanTechHub | `input` | `full` | 11 | 3 (`27.3%`) | 10 (`90.9%`) | 0.82 | **Confounded:** all 11 from PR #306 (incl. 5 heavy `/admin` slices) |
| StratOS | `std_tier` | `small` | 20 | — | — | — | `std_hard` mean `0.45`; `std_judg` mean `1.15` |
| StratOS | `std_tier` | `default` | 4 | — | — | — | **Anecdotal (`N < 5`)**, `std_hard` `0.00`, `std_judg` `5.25` |
| StratOS | `std_tier` | `flash`/`sonnet`/`skip`/unset | 3/2/3/2 | — | — | — | **Anecdotal (`N < 5`)**; PR #259 leaked vendor names into `std_tier` & `phase1` |
| CleanTechHub | `std_tier` | `small` | 40 | — | — | — | `100%` `small`; `std_hard` mean `0.08`, `std_judg` mean `0.68` |

### 4. Multi-round rework (`spec_r1 == 0`) & Watch effectiveness
Although blocking Spec gaps at round 1 were `0%` in StratOS and `10%` in CleanTechHub, pre-ship multi-round rework (`audit_rounds > 1`) occurred on **`42.5%` (17/40)** of CleanTechHub slices and **`11.8%` (4/34)** of StratOS slices — with **`13/17` CleanTechHub** and **`4/4` StratOS** multi-round slices having `spec_r1 == 0`. Git commit history confirms these round-2+ runs performed genuine pre-ship hardening driven by Watch (60–79) and Standards Judgment items:
- **CleanTechHub:** `BT-289` (`a1e9fb0` scope-gate guard), `BT-275` (`6fbc7b2` DOWN migration rollback test), `BT-290` (`41a97db` atomic checkpoints & offline test), `BT-308` (`6467ac3` key normalization), `BT-309` (`a65c773` `"cover watch test gaps"`), `BT-247` (`f440567` REVOKE+GRANT replay test).
- **StratOS:** `BT-198` (`b8aa7d6`), `BT-199` (`be63064`), `BT-221` (`40464b5` CAS retry & local-glob audit fixes).
- **Trading:** `27ead9d` (`"resolve audit watch and standards judgment items"`, which caught a real silent pandas 3.0 `DatetimeIndex` lookup bug `L-006` and attribution weight scaling), `02b88a2` (`TOCTOU bind-race and UI shutdown Watch tests`), and `f8ce763` (Standards polish).

This answers the open handoff question (*"Not tested: whether a human acts on them"*): humans and agents consistently act on Watch (`0.73–1.21`/slice) and Standards findings before shipping.

### 5. Post-ship escapes
- **StratOS:** Bypassing audit (`BT-266`, `phase1: bypass`) produced **5 follow-up bug slices** (`BT-271` question contract + epic `BT-274` / `BT-275..278` broken plugin-mode path resolution). Among audited slices, post-ship escapes ran ~`12–18%` (`4–6/34`: `BT-280`, `BT-282`, `BT-293` following `BT-221`/`BT-195`, plus `v5.4.1` patch PR #291 following PR #290).
- **CleanTechHub:** Audited logic escape rate was ~`2.5%` (`1/40`: `BT-315` shipped `PASS` with `watch: 1` for a trailing period on `gemini-3.8-flash.`, followed 2 days later by `BT-319` for a Windows CRLF `\r` parsing bug in `parseMarkdocRows` — Watch did not name CRLF). Other post-ship bugs (`BT-308`, `BT-318`, `BT-312..314`) were live-data/runtime issues outside an AC-to-test auditor's visibility.
- **Trading:** `3/16` (~`19%`) functional escapes (`f2af1df` missing `scipy` runtime dep & popup CSS; `BT-L-019` restart persistence; `BT-L-020` unwired `onResolveSymbology` mock fallback & `CACHE_RESCALED`), plus `726a7c0` post-wave polish — predominantly runtime dependency and cross-slice FE↔BE wiring gaps.

### 6. Standards & BT-207 verdict
- **CleanTechHub Regime 1 mean `std_hard` = `0.079` (`3/38`):** only `BT-263`, `BT-032`, and `BT-282` logged 1 hard breach each (`0` across the other 35 slices). Sensitivity check excluding round-2+ slices (since `audit:` logs last-round `std_hard` only): **`3/21 = 0.143`** — still safely below BT-207's **`< 0.20`** stop threshold, achieved **without ESLint**.
- **StratOS:** `0.324` (`11/34`) overall reflects pre-exception `BT-222` (`6`); excluding `BT-222` gives `0.152` (`5/33`), and the most recent 14 audited slices (PR #272–#294) recorded **`0.000` (`0/14`)**.
- **Decision:** Close **BT-207** as not planned (`< 0.20` stop criterion met without ESLint); do not adopt ESLint in CleanTechHub.

### 7. Final policy decisions & minted follow-ups
1. **Audit frequency & repo override:** **Keep per-slice Spec audits with `lean` input as the single framework-wide default; no per-repo override.** Watch/Standards-driven pre-ship catches justify per-slice checks, `BT-266` shows bypasses are costly, and cross-repo differences reflect `input` confounding (`full` on heavy `/admin` slices in PR #306) rather than a repo divergence.
2. **Watch list & `std_tier`:** **Keep `BT-211` Watch list and `small` `std_tier` default.**
3. **Parked / dropped ideas:** **Drop** `arm P` evidence-rule prompt change, high-effort split, and epic-level replay (`BT-206`, remaining closed/parked); **keep parked** pattern log (real escapes are runtime/OS/live-data/FE↔BE wiring, better addressed by integration tests).
4. **Telemetry follow-up slices minted via `/3b-create-issue`:**
   - **BT-297:** `improvement(4a): harden audit telemetry schema with R1 counts, enum validation, and shared validator` (adds `watch_r1`, `std_hard_r1`, `std_judg_r1`, validates `std_tier` & `phase1` enums, extracts shared validator to `src/scripts/_tracker_common.py`).
   - **BT-298** *(blocked by BT-297)*: `improvement(4a): persist structured 4a audit telemetry on local-tracker issues when shipping without a PR` (persists validated audit JSON on `<repo>/issues` in both `4a` no-PR and `3z` `local-only` paths).

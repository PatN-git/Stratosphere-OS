---
type: research
title: "Research: Cross-Repo /4a Watch & Judgment Review Friction"
description: "Empirical audit of 59 top-level /4a sessions across Stratosphere-OS and CleanTechHub showing 75% user intervention on Watch and Judgment items in recent runs and root causes in 4a/3z."
status: stable
slug: 4a-watch-judgment-friction-audit
generated:
  by: 3b-create-issue
  at: "2026-12-14T21:30:00Z"
sources:
  - resource: "repo:Stratosphere-OS"
    title: "Stratosphere-OS /4a transcripts (20 genuine sessions / 34 unit gates)"
  - resource: "repo:CleanTechHub"
    title: "CleanTechHub /4a transcripts (39 genuine sessions / 50 runs)"
version: "1.0.0"
slice: BT-308
---

# Research: Cross-Repo `/4a` Watch & Judgment Review Friction

## 1. Scope & Sample
Subagent-assisted review of all top-level `/4a-verify-and-ship` and `/3z-afk-loop`-via-`/4a` sessions across `Stratosphere-OS` and `CleanTechHub` transcripts (`C:\Users\patri\.gemini\antigravity\brain\*`):

| Cohort | Genuine `/4a` Sessions | Total Runs / Wave Gates | Runs w/ Watch or Judgment Surfaced | Initial Gate Had Triage Proposal | Sessions w/ User Follow-Up Intervention |
|---|---:|---:|---:|---:|---:|
| **Stratosphere-OS** (Oct 31–Dec 14) | 20 | 34 (13 HITL + 21 `/3z`/wave) | 8 | **0 / 8 (0%)** | 6 direct audit/gate (`c374c257`, `d9edb99a`, `7fe08022`, `1cadb35a`, `c2ce4dbf`, `eb7b68e5`) + 2 PR/CI |
| **CleanTechHub Part 1** (Oct 15–Nov 12, pre-gate / early v5) | 19 | 20 | 5 unfixed (+5 inline auto-refactored) | **0 / 5 (0%)** | 3 scope/gate/PR-body interventions (`b9b82e82`, `aae69aa0`, `2ee458a2`) |
| **CleanTechHub Part 2** (Nov 16–Dec 14, current Phase 3/4 gate) | 20 | 30 (14 HITL = 24 gates, 6 `/3z`) | 16 | **0 / 16 at first encounter** | **15 / 20 (75%)** (`14` post-/mid-run review prompts + `840f8212` preemptive prompt) |

*Combined:* **59 genuine `/4a` sessions**. *(Note: 1 requested StratOS session `97b22363` ended inside `/3d` with no `/4a` output and is excluded from the 20 executing StratOS sessions.)*

---

## 2. Empirical Evidence (Why Users Repeatedly Prompted for Proposals)

1. **Real pre-ship bugs frequently hide inside `Watch (60–79)` & `Judgment call`:**
   In **13 of the 15** CleanTechHub Part-2 sessions where the user interrupted to ask *"review issues, judgment and watch items and make a proposal"* (or equivalent), reviewing the raw items turned up real bugs or concrete improvements applied before/right after ship:
   - `73e2fe3d` (Dec 14, `BT-312`): Watch `[70]` hid a real `401`-mid-hydration FSM re-unlock hang.
   - `2260afeb` (Dec 14, `BT-313`): Watch `[70]` masked a real `200 ms` `Reset Filters` debounce race alongside `Data Clumps` and unused export cleanup (~30 LOC net reduction).
   - `f9c331be` (Nov 18, `BT-257`): Watch `F1`–`F4` & `S1`–`S2` were fixed alongside the Feature Audit blocker (`8a823ac`).
   - `10d2b1a7` (Dec 02, `BT-315`): Watch flagged a real trailing-`.` regex capture bug (`5572aa9`).
   - `b23eaf0d` (Dec 01, `BT-308`/`BT-309`): Review caught `Object.hasOwn` + a withheld `?? ''` bug and 3 Judgment + 4 Watch gaps.
   - `332bd96a` (Nov 16, `BT-286`): Watch #1 identified an $O(N^2)$ `stack.some` scan fixed in `a9df957`.

2. **Empirical A/B proof inside session `6cbf8b74` (Nov 30, `v1.3.3`):**
   - **Waves 1–2:** `/4a` printed raw Watch + Judgment counts (`15` in Wave 1; `18` distinct in Wave 2) with no proposal -> user halted both waves to demand a disposition proposal (*"review all judgemtn and watch items and make a proposal..."*), resulting in `12` + `13` polish fixes before push.
   - **Waves 3a, 3b, and 4.2:** After adapting in-session, the agent proactively emitted a `"Complete Disposition of All Open Watch & Judgment Items"` inside the ship gate -> user approved all three in 1 click (`"proceed with option 1 as recommended"` / `"option 1"`).

3. **`Stratosphere-OS` parity (`0 / 8` triaged at initial gate):**
   - `c374c257` (`BT-286`): Single Speculative Generality judgment call (`--base` on `test_gate.py`) lacked a recommendation -> user prompted `"review the judgment item and provide recommendation"`, then dismissed it once evaluated.
   - `d9edb99a` (`/3z` `BT-295..298`): Final Report dumped raw counts (`1` Hard breach `verify_plan_html.mjs` 896 lines + noticed `F2`/`F3`) without triage -> user prompted `"Review all issues, judgement and watch items and make a proposal..."`.
   - `bdd2459e`, `b7251030`, `71f06c4d`, `2698bd7e`, `3c8ba205`, `6ea1d87e`: All surfaced Watch or Judgment items with zero Fix/Defer/Dismiss recommendation at the gate.

---

## 3. Root Causes in Current Workflows

1. **Watch triage restriction & Clean Exit bypass (`src/workflows/4a-verify-and-ship.md`):**
   - `Clean Exit Rule` jumps straight to Phase 4 when Spec = 0 and Standards = 0 even when Watch items exist.
   - Phase 3 §3 allows the lead to settle a Watch item *only* if an existing test or spec text refutes it (`"a test or text that covers it -> drop it"`), forcing unverified edge-case bugs to remain raw alongside `/0f-walk-me-through watch <n>`.
2. **No disposition model for Standards findings & no cross-slice deferral persistence:**
   - Phase 3 §2 prints `Hard breach` / `Judgment call` rows with no `Fix now | Defer | Dismiss` triage.
   - `574ad7c2` (`BT-282`) deferred 2 structural items toward sibling `BT-283` with no comment posted to `#283` until the user intervened (*"were the judgement calls noted in the respective slices? or how wil they know?"*).
3. **Un-triaged `Advisory [PASS]` Phase 4 options & `[SKIP]` stalls:**
   - Phase 4 `Advisory [PASS]` unconditionally puts `(Recommended)` on `"Confirm & Ship"`, even when Watch items contain real race/state defects.
   - `[SKIP]` / bypassed gates occasionally omitted the gate card or §5 prompt (`c2ce4dbf`, `9cd2e19c`, `332bd96a`).
4. **Post-PR rework in `/3z-afk-loop` (`src/workflows/3z-afk-loop.md`):**
   - Step 2C treats Watch and Standards findings as never retryable, Step 3A pushes PRs first, and Phase 4 dumps raw strings *after* ship—forcing a second commit + full-suite rerun + PR update whenever Watch/Judgment bugs are fixed (`f9c331be`, `f02e3126`, `10d2b1a7`, `d9edb99a`).

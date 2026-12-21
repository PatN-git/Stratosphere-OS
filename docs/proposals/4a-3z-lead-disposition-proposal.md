---
type: proposal
title: "Proposal: Read-Only Lead Disposition in 4a & Pre-PR Polish in 3z"
description: Eliminate manual post-4a Watch/Judgment review turns via upfront read-only Lead Disposition with a strict deferral bar in 4a and a bounded pre-PR polish pass in 3z.
version: "1.0.0"
generated:
  by: 3b-create-issue
  at: 2026-12-14
slice: BT-308
---

# Proposal: Read-Only Lead Disposition in `/4a` & Pre-PR Polish in `/3z`

**Evidence:** [[4a-watch-judgment-friction-audit]] (59 sessions: `Stratosphere-OS` & `CleanTechHub`)

## 1. Design Principles (Owner Constraints)
1. **No autofix inside HITL `/4a`:** `/4a` stays strictly read-only on production code (`3d` owns code edits and commits). Instead of forcing the human to ask *"review issues, judgment and watch items and make a proposal"*, the `/4a` lead performs that analytical triage upfront before Phase 4 and presents a single plan forward.
2. **Strict `Defer` Bar (bias to `Fix now`):** Self-contained small/medium bugs and cleanups inside the slice surface default to **`Fix now`**—never deferred just to dodge a test rerun. **`Defer`** is used *only* when an issue is large/complex/orthogonal enough to warrant its own standalone slice, is legitimately owned by an already-planned sibling slice, or lives in unrelated pre-existing code outside the slice boundary.
3. **Pre-PR convergence in `/3z` (`AFK`):** In autonomous loops, corroborated `Fix now` Watch bugs and in-diff Standards Hard breaches should be fixed *before* opening/pushing PRs in Step 3A, eliminating post-PR re-work.

---

## 2. Changes to `src/workflows/4a-verify-and-ship.md` (`1.14.1` → `1.15.0`)

### 2.1 Phase 2 `Clean Exit Rule` & Phase 3 `Lead Disposition`
- Update Phase 2 `Clean Exit Rule` so `4a` skips Phase 3 and jumps straight to Phase 4 *only* when `Spec == 0`, `Standards == 0`, **and** `Watch == 0`. Whenever `Watch` or `Standards` is non-empty, route through Phase 3 **Lead Disposition** → Phase 4 (keeping `Phase 4` referenced in `Clean Exit Rule`).
- Placing **Lead Disposition** inside Phase 3 guarantees both HITL and `3z` `audit-only` execute it:
  - Operate strictly on open `Watch` (`60–79`) and `Standards` (`Hard breach` | `Judgment call`) items—never inspecting withheld `40–59` signals (`confidence-scale.md`).
  - Spend `<= 1` targeted read or grep per item (zero extra subagents) and emit a compact **Disposition Plan** (`Item | Severity | Disposition (Fix now | Defer | Dismiss) | Target / Rationale`).
  - Apply the strict `Defer` bar:
    - **`Fix now`:** corroborated edge-case bug/race, in-diff Hard breach, or small/medium local cleanup/missing test inside slice scope.
    - **`Defer`:** large/complex enough for its own standalone `/3b` slice, owned by a planned sibling slice (`Defer -> sibling`), or strictly pre-existing outside slice scope (`Defer -> post_merge`).
    - **`Dismiss`:** intentional per AC/ADR or verified false positive (retain `/0f-walk-me-through watch <n>` only for genuine user product ambiguities).

### 2.2 Phase 4 `Unified Ship Verification Gate` & `Decision Routing`
- Surface the Disposition Plan inside the Phase 4 card and split `Advisory [PASS]` deterministically:
  - **`0 Fix now` items** (all `Dismiss` / `Defer`): `["(Recommended) Confirm & Ship", "Address Findings in 3d"]`.
  - **`>= 1 Fix now` item**: `["(Recommended) Address Findings in 3d", "Dismiss All & Ship", "Defer (Stay Local)"]`.
- Preserve `Clean [PASS]` / `[SKIP]` (`["(Recommended) Confirm & Ship", "Defer (Stay Local)"]`) and `Blocking [UNCOVERED]` (`["(Recommended) Revise in 3d", "Waive Gaps & Ship", "Abort"]`).
- Update `Decision Routing`:
  - `"Confirm & Ship"` → Phase 5 (`--verdict PASS`) and persists accepted `Defer` items.
  - `"Dismiss All & Ship"` → Phase 5 (`--verdict PASS`), overriding both `Fix now` and `Defer` items to dismissed so Phase 5 skips deferral persistence.
- Require `[SKIP]` runs to emit the concise Phase 1 bypass reason + Phase 4 card + `.agents/rules/output-mode.md` §5 same-turn prompt (or markdown fallback).

### 2.3 Phase 5 Tracker-Neutral Deferral Persistence
- When shipping with accepted `Defer` items:
  - `Defer -> sibling`: post a 1-line handoff comment via `.agents/scripts/tracker.py` `comment` verb (`gh issue comment` on GitHub; `issues.py comment` on `tracker: local`).
  - `Defer -> post_merge`: pass `--post-merge "noticed: ..."` to `pr_body.py build` on PR ships, or append `noticed: ...` to the `Shipped on <branch>` local comment and ship output on no-PR ships.

---

## 3. Changes to `src/workflows/3z-afk-loop.md` (`1.11.3` → `1.12.0`)

1. **Step 2B Return JSON:** Carry the Phase 3 disposition tags (`Fix now | Defer | Dismiss`, `target`, `rationale`) on `watch` and `standards` entries while keeping `counts`, `phase1`, `std_tier`, `input`, and `.tmp/4a-audit-*` telemetry keys unchanged for `pr_body.py` / `_tracker_common.validate_audit_payload`.
2. **Step 2C Bounded Pre-Ship Polish Pass (`polish_used` max `1`):**
   - When `attempt < 3` and a `[PASS]` slice carries corroborated `Fix now` Watch bugs or in-diff Standards Hard breaches (`polish_used == 0`), route *only* those `Fix now` items to Step 2A (`3d`), set `polish_used = 1`, and re-run Step 2B before Step 3A opens PRs.
   - Cosmetic `Judgment call` findings never block or trigger retries.
   - A `[PASS]` slice with `polish_used == 1` or at `attempt == 3` **always** resolves to `VERIFIED` (never `status:blocked`); any leftover items flow to Phase 4.
3. **Phase 4 Final Report & Pre-`0b` Gate:**
   - When unaddressed Watch, Judgment, or deferred items remain, render a consolidated **Unit Disposition Proposal** table and prompt via `.agents/rules/output-mode.md` §5 (or fallback) *before* Phase 5 (`/0b-stop-session`):
     - `0` post-polish `Fix now` items → `["(Recommended) Accept & Close Session (0b)", "Mint /3b Follow-ups", "Keep Open for 3d Polish"]`.
     - `>= 1` post-polish `Fix now` item → `["(Recommended) Keep Open for 3d Polish", "Mint /3b Follow-ups", "Accept & Close Session (0b)"]`.
   - When zero items remain, skip the prompt silently and continue to `/0b`.

---

## 4. Build, Tests & Parity
- Rebuild bundled skills (`python build/build.py && python build/validate.py .`) so `dist/skills/4a-verify-and-ship/SKILL.md` and `dist/skills/3z-afk-loop/SKILL.md` match `src/`.
- Update version pins (`4a` `1.15.0`, `3z` `1.12.0`) and gate-option / `Return JSON:` contract assertions in `tests/workflows/` and `tests/scripts/test_test_gate_committed.py`.

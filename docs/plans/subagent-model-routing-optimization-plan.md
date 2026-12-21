---
type: plan
title: "Plan: Subagent Model Routing & Dual-Model Orchestrator Optimization (1c, 3d, 4a, 4c, 3z)"
description: "Surgical, host-neutral plan updating auditor-model-tiers.md, 1c-concept-map.md, 3d-implement-issue.md, 4a-verify-and-ship.md, 4c-codebase-health-audit.md, and 3z-afk-loop.md based on empirical dual-model inherit probes."
status: stable
version: "5.4.3"
generated:
  by: 3b-create-issue
  at: "2026-12-21"
---

# Plan: Subagent Model Routing & Dual-Model Orchestrator Optimization (1c, 3d, 4a, 4c, 3z)

**Issue:** BT-309 (https://github.com/PatN-git/Stratosphere-OS/issues/309)
**Evidence:** [[subagent-model-routing-and-orchestrator-inheritance]].
**Branch:** `optimize_subagent_model_routing` (local commit only; no push, no PR).

## 1. Principles

1. **`inherit` clones the calling turn's single model** — subagents never inherit dual-model planner/executor mode (`exit_plan_mode: no`).
2. **Host aliases shift underneath** — workflows stay strictly on `small` vs. `default` (`inherit`) with zero vendor model IDs (`test_no_vendor_model_ids.py`).
3. **Host owns compute routing; StratOS owns turn boundaries, subagent count, and context isolation.**

## 2. Planned File Changes

| File | Version Bump | Surgical Change |
|---|---|---|
| `src/references/auditor-model-tiers.md` | `1.1.0` → `1.2.0` | Keep 2-tier table and all 3 host rows (`Claude Code`, `Antigravity`, `Codex`); cover both `4a`/`3z` Standards auditor and `4c` Maintainability auditor under `small`; add **Dual-model hosts & `inherit`** section documenting calling-turn cloning and shifting portable aliases (`flash`, `pro`); refresh provenance to `2026-12-21`. |
| `src/workflows/1c-concept-map.md` | `1.5.0` → `1.6.0` | In Phase 2A (`AFK Drain`), transition to the execution turn after Step 3 authorization (or `--drain` / `AFK drain: authorized`) before dispatching `mode:AFK` research subagents; keep Phase 3's single `RAT Audit` subagent on `default` (`inherit`). |
| `src/workflows/3d-implement-issue.md` | `2.10.1` → `2.11.0` | In Phase 0.5 (`Plan`), define HITL planner→executor boundary (exit plan mode before Phase 1), clarify AFK single-model behavior (no plan mode, proceed directly to Phase 1), and reinforce that Phases 1–3 stay inline (no subagent spawns inside `3d`). |
| `src/workflows/4a-verify-and-ship.md` | `1.14.1` → `1.15.0` | In Phase 2 (`Context Isolation Rule`), add `audit-only` subagent rule (fresh read-only subagent runs Phase 1 + Spec Audit directly and spawns only the separate Standards Auditor on `auditor_model: small` — max 2 subagents, never 3). Link `references/auditor-model-tiers.md` for `inherit` semantics. In Phase 5, route mechanical ship plumbing to the execution turn (keep Feature Acceptance Audit on `default`). |
| `src/workflows/4c-codebase-health-audit.md` | `1.6.1` → `1.7.0` | In Phase 2 (`Scan Execution`), transition to the execution turn before spawning the 4 parallel scanners so `inherit` clones the execution model; dispatch checklist-heavy **Maintainability Auditor** (C1/C2) with `auditor_model: small`, keeping Security, Reliability, and Architecture on `default` (`inherit`). |
| `src/workflows/3z-afk-loop.md` | `1.11.3` → `1.12.0` | In `Authority & Guardrails`, add turn-phase discipline (complete Phase 1 in planning turn, transition to execution turn before Phase 2 dispatch). In Step 1B step 6, show expected subagent fan-out (`~2–3 subagents/slice + retries`, cloning calling turn's model) and Orchestrator single-slice advisory. In Step 2B, align with the `4a` `audit-only` anti-double-wrap cap (max 2 subagents). Keep Step 3A `[CI-FIX]` on `inherit`. |

## 3. Explicit Non-Goals

- No 3-tier `fast`/`balanced`/`frontier` matrix and no `Model: "pro"` upward override.
- No `size`-based `3d` auto-downgrade to `small`/`flash`.
- No reverting `auditor_model: small` or relaxing `4a` context isolation.
- No changes to `pr_body.py`, `issues.py`, or audit telemetry schemas (`std_tier` stays `small|default`).

## 4. Build, Version Pins & Verification

1. `python build/build.py` (regenerate `dist/`).
2. Update version pins in:
   - `tests/framework/test_host_hygiene.py` (`auditor-model-tiers.md` → `1.2.0`)
   - `tests/scripts/test_test_gate_committed.py` (`4a-verify-and-ship.md` → `1.15.0`, `4c-codebase-health-audit.md` → `1.7.0`)
   - `tests/workflows/test_reconcile_topo.py` (`3d` → `2.11.0`, `3z` → `1.12.0`)
   - `tests/workflows/test_stage4_execution_verification_hardening.py` (`3d` → `2.11.0`, `4a` → `1.15.0`)
3. Add targeted semantic assertions in `tests/framework/test_host_hygiene.py`.
4. Verify all pass with exit 0:
   - `python build/validate.py .`
   - `python build/bump_guard.py`
   - `python src/scripts/floor_guard.py`
   - Targeted `pytest` across `test_no_vendor_model_ids.py`, `test_host_hygiene.py`, `test_scoped_ship_loop.py`, `test_workflow_script_crosschecks.py`, `test_reconcile_topo.py`, `test_stage4_execution_verification_hardening.py`, `test_gate_option_contracts.py`, `test_test_gate_committed.py`.

## 5. Before / After Live Comparison Criteria

After committing locally, execute two read-only probes from the **execution turn** (`gemini-helium-high`, simulating post-Phase-1 `3z`):

- **Live Test A (Simulated `3z` Step 2A — `3d` Implementer):** `inherit` from execution turn → expects logged model `gemini-helium-high` (not `gemini-4-neon-high`), `exit_plan_mode: no`, `0` child subagents.
- **Live Test B (Simulated `3z` Step 2B — `4a` `audit-only`):** `inherit` from execution turn → expects logged model `gemini-helium-high`, Spec audit executed directly (`spec_subagent_spawned: false`), exactly `1` child Standards Auditor spawned with `Model: "flash"` (logged `gemini-4-hydrogen-tiered-high`), `total_child_subagents_spawned: 1` (2 subagents total per verify pass instead of 3).

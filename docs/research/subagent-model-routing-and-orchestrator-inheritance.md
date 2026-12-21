---
type: research
title: "Research: Subagent Model Routing & Dual-Model Orchestrator Inheritance"
description: "Empirical probe of Antigravity planner/executor subagent model inheritance, alias resolution (inherit/flash/pro), CleanTechHub quota-drain incident analysis, and cross-host routing implications for 3d, 4a, and 3z."
status: stable
version: "5.4.3"
generated:
  by: 3b-create-issue
  at: "2026-12-21"
---

# Research: Subagent Model Routing & Dual-Model Orchestrator Inheritance

Companion to [[targeted-verification-and-subagent-dispatch-scoping]] and [[3z-slice-routing-efficiency-plan]].

## 1. Field Incident (CleanTechHub)

During a CleanTechHub `/3z-afk-loop` run across four slices (`BT-332`, `BT-323`, `BT-327`, `BT-325`) launched under a frontier planning model (`Gemini Neon (High)`), quota drained rapidly and triggered a `429` mid-`BT-327`:

- Roughly **10 separate subagent sessions** inherited `Neon High`: 4 `3d` implementers + 2 retries + 4 `4a` Spec auditors + Feature Acceptance Audit + polish passes.
- Only the `4a` Standards auditor (already tiered via `auditor_model: small` in `src/references/auditor-model-tiers.md`) dropped off `Neon High`.
- While the frontier model caught real cross-file bugs on `BT-323`, `BT-327`, and `BT-325`, routine `3d` execution and retries did not need frontier reasoning on every tool turn.

## 2. Options Evaluated

| Option | Verdict | Rationale |
|---|---|---|
| **A. Revert `auditor_model: small` completely** | Rejected | `small` was the *only* subagent that stayed off `Neon High`. Reverting increases quota burn without solving `inherit` cloning on `3d` or `4a` Spec audits. |
| **B. Expand into a 3-tier `fast`/`balanced`/`frontier` router + `size`-based `3d` downgrades** | Rejected | Antigravity's portable enum (`["inherit", "flash_lite", "flash", "pro"]`) has no `balanced` tier, Codex has no portable aliases, and downgrading `3d` implementation to `small` (`haiku` on Claude Code) risks extra failed TDD retries that burn *more* total quota. |
| **C. Host-owned routing + existing 2-tier `small`/`default` + explicit turn-phase boundaries** | **Adopted** | Keeps workflows host-neutral (zero vendor IDs), preserves `auditor_model: small`, moves subagent dispatch out of frontier planning turns, and removes the `audit-only` 3rd nested subagent wrap. |

## 3. Empirical Antigravity Probes (2026-12-21)

Four read-only `invoke_subagent(TypeName="self", ...)` diagnostic probes were executed in a single Antigravity conversation (user setting `Gemini Neon (High)`, running Antigravity's native planner/executor loop via `exit_plan_mode` / `enter_plan_mode`). Logged `"model"` values come directly from each conversation's `transcript.jsonl`:

| Run | Dispatched from | `Model` param | Logged `"model"` | `exit_plan_mode` | `edit_file` |
|---|---|---|---|---|---|
| Parent (steps 1–45) | Planner phase | — | `gemini-4-neon-high` | — | — |
| Parent (steps 48–64) | Executor phase | — | `gemini-helium-high` | — | — |
| **Probe 1** (`478b9f4b`) | Planner phase | `inherit` | `gemini-4-neon-high` | `no` | `yes` |
| **Probe 2** (`c21e4903`) | Executor phase | `inherit` | `gemini-helium-high` | `no` | `yes` |
| **Probe 3** (`5642316a`) | Executor phase | `flash` | `gemini-4-hydrogen-tiered-high` | `no` | `yes` |
| **Probe 4** (`6933a802`) | Executor phase | `pro` | `gemini-helium-tiered-xhigh` | `no` | `yes` |

*Caveat:* `flash_lite` and a standalone UI-selected `Orchestrator (Neon)` session were not separately probed; the table measures the actual active planner/executor split (`gemini-4-neon-high` planner, `gemini-helium-high` executor) inside one session.

### 3.1 Post-Fix Verification Probes (2026-12-21)

After applying the turn-phase and `audit-only` updates (`bf17de1`), two read-only probes were executed from the **execution turn** (`gemini-helium-high`, simulating post-Phase-1 `/3z`):

| Simulated Step | Before (Planner `inherit` / pre-fix) | After (Execution `inherit` / post-fix) |
|---|---|---|
| **`3z` Step 2A (`3d` Implementer)** | `gemini-4-neon-high` (Probe 1) | `gemini-helium-high` (`c98fe3db`), `exit_plan_mode: false`, `0` children |
| **`3z` Step 2B (`4a` `audit-only`, depth 1)** | `gemini-4-neon-high` + risk of 3rd nested Spec subagent | `gemini-helium-high` (`c6b8df52`), `spec_subagent_spawned: false`, `total_child_subagents_spawned: 1`, `std_tier: small` |
| **Standards Auditor (depth 2, `small`/`flash`)** | `gemini-4-hydrogen-tiered-high` (Probe 3) | `gemini-4-hydrogen-tiered-high` (`0cb038ab`) |
| **Outcome** | `2–3+` `gemini-4-neon-high` subagents/slice; up to `3` per verify pass | **`0` `gemini-4-neon-high` subagents/slice**; verify passes capped at **`2`** |

## 4. Key Findings

1. **`Model: "inherit"` clones the calling turn's single model — never the dual-model Orchestrator loop.** All 4 subagents reported `exit_plan_mode: no`. Dispatching `inherit` from a planning turn clones the frontier planner (`gemini-4-neon-high`); dispatching from an execution turn clones the execution model (`gemini-helium-high`).
2. **Portable host aliases shift underneath and do not map intuitively to tier labels.** On this Antigravity build:
   - `flash` resolved to `gemini-4-hydrogen-tiered-high` (stronger than a lite model).
   - `pro` resolved to `gemini-helium-tiered-xhigh` — **not** `gemini-4-neon-high`.
   - Adding a `pro` upward tier for `4a` Spec audits expecting Neon reasoning would silently miss that target.
3. **Hardcoding vendor model IDs violates framework portability.** Antigravity's tool schema instructs callers to stick to documented enum options unless explicitly requested by the user, and `tests/framework/test_no_vendor_model_ids.py` enforces zero vendor model IDs in `src/workflows/*.md`.
4. **Cross-host parity constraint:** On Claude Code, `small` maps to `haiku` (weaker than `gemini-4-hydrogen-tiered-high` for multi-file TDD). On Codex, `small` maps to `gpt-6-luna` at `high` effort. Therefore, `small` stays scoped to the narrow Standards auditor checklist, while `3d` stays on `default` (`inherit`).

## 5. Design Implications for Stratosphere-OS

- **Keep** `auditor-model-tiers.md` on the 2-tier binary contract (`small` vs. `default`) and document calling-turn `inherit` semantics + shifting alias mappings.
- **Add explicit turn-phase boundaries** in `3d` (finish Phase 0.5 plan in plan mode, exit before Phase 1), `4a` (run Phase 5 mechanical plumbing in the execution turn), and `3z` (finish Phase 1 intake/confirmation in plan mode, exit before Phase 2 subagent dispatch).
- **Surface fan-out and routing guidance** in `3z` Step 1B HITL gate (prefer interactive `/3d` → `/4a` for single or `size:large` slices on Orchestrator-capable hosts; launch multi-slice `/3z` batches from Orchestrator or a mid-tier execution model).
- **Eliminate `audit-only` double-wrapping** in `4a` Phase 2 and `3z` Step 2B: a fresh read-only `audit-only` subagent has zero `3d` edit taint, so it executes Phase 1 + the Spec Audit directly and spawns **only** the separate Standards Auditor (`auditor_model: small`) — capping verify passes at 2 subagents (1 on Phase 1 `[SKIP]`), never 3.

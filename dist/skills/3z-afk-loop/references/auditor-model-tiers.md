---
description: Host-neutral auditor_model tiers and dual-model inherit turn-phase guidance; used by 4a Phase 2 and 3z Step 2B (Standards auditor), 4c Phase 2 (Maintainability auditor), and turn-phase routing in 1c, 3d, 3z, 4a, and 4c.
version: "1.2.0"
timestamp: 2026-12-21
---

# Auditor model tiers

Only the Standards auditor (`4a`/`3z`) and the Maintainability auditor (`4c`) are tiered to `small`; the Spec, Security, Reliability, Architecture, and RAT auditors run on the default model. A tier is a name, never a model ID (host-neutral). No host model setting, or no mapping below → default model, silently. Record the tier used for `4a`/`3z` Standards as `std_tier` (`references/pr-body-and-ship.md` § Audit findings); none → omit.

| Host | `small` | default (no tier) |
|---|---|---|
| Claude Code | pass `model: haiku` on the subagent dispatch, or `model: haiku` in the subagent's frontmatter | `inherit` |
| Antigravity | `invoke_subagent` `Model` accepts the enum `["inherit", "flash_lite", "flash", "pro"]` (`flash` or `flash_lite` for `small`, `inherit` for default) or a custom subagent frontmatter `model: flash` | `inherit` |
| Codex | a custom agent file (`.codex/agents/<name>.toml`) with `model = "gpt-6-luna"` and `model_reasoning_effort = "high"`; an account without that model keeps the default | omit `model` |

## Dual-model hosts & `inherit`

- **Calling-turn cloning:** On planner/executor (Orchestrator) hosts, `inherit` clones the **calling turn's** single model — subagents do not inherit the dual-model planner/executor split. Dispatching `inherit` from a planning turn clones the frontier planner model; dispatching from an execution turn clones the execution model.
- **Shifting portable aliases:** Host tier aliases (`flash`, `pro`) map to host-chosen models that shift across releases (`pro` does not guarantee the frontier planner model). Workflows therefore stay on the binary `small` vs. `default` (`inherit`) contract, never hardcode vendor model IDs, and rely on turn-phase boundaries (plan in the planning turn, execute/dispatch in the execution turn) plus session model selection rather than adding tier matrices or upward bumps.

Provenance: each host's docs, read 2026-10-20; dual-model `inherit` and Antigravity alias behavior empirically verified 2026-12-21 via live read-only probes (`transcript.jsonl`; `inherit` cloned planner vs. executor turn with `exit_plan_mode: no`, and `pro` did not resolve to the planner model); re-verify when a host changes. Codex: agent-file `model` beats the `[agents]` default beats the parent's; `gpt-6-luna` is the documented lower-cost option for lighter subagent work, start at `high` effort; model names depend on account and CLI version.

---
description: Host-neutral auditor_model tiers and dual-model inherit turn-phase guidance; used by 4a Phase 2 and 3z Step 2B (Standards auditor), 4c Phase 2 (Maintainability auditor), and turn-phase routing in 1c, 3d, 3z, 4a, and 4c.
version: "1.2.0"
timestamp: 2026-12-21
---

# Auditor model tiers

Only the Standards auditor (`4a`/`3z`) and the Maintainability auditor (`4c`) are tiered to `small`; the Spec, Security, Reliability, Architecture, and RAT auditors run on the default model. A tier is a name, never a model ID (host-neutral). No host model setting, or no mapping below → default model, silently.

| Host | `small` | default (no tier) |
|---|---|---|
| Claude Code | pass `model: haiku` on the subagent dispatch, or `model: haiku` in the subagent's frontmatter | `inherit` |
| Antigravity | `invoke_subagent` `Model` accepts the enum `["inherit", "flash_lite", "flash", "pro"]` (`flash` or `flash_lite` for `small`, `inherit` for default) or a custom subagent frontmatter `model: flash` | `inherit` |
| Codex | a custom agent file (`.codex/agents/<name>.toml`) with `model = "gpt-6-luna"` and `model_reasoning_effort = "high"`; an account without that model keeps the default | omit `model` |

## Dual-model hosts & `inherit`
- `inherit` clones the **calling turn's** single model (planner turn → planner; execution turn → executor); subagents do not inherit dual-model mode. Exit plan mode before dispatching execution/fan-out subagents.
- Keep binary `small` vs. `default` (`inherit`) tiers — portable aliases (`flash`, `pro`) shift across releases; never hardcode vendor model IDs.

Provenance: host docs 2026-10-20; Antigravity `inherit`/alias probes 2026-12-21 (re-verify on host change). Codex: agent-file `model` > `[agents]` default > parent; `gpt-6-luna` at `high` effort depends on account/CLI.

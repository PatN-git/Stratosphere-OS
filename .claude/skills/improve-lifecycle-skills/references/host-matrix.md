---
type: reference
title: Host Matrix
description: Per-host facts StratOS depends on (AGENTS.md loading, skill directories, plugin bundle paths, manual-only fields, trust, version floors) and why the pointer files stay. Dev-only; never shipped; kept out of the always-loaded constitution.
version: "1.1.1"
generated:
  by: Claude
  at: "2026-12-23"
---

# Host Matrix

As of 2026-10-06 (plugin bundle directories and delivery modes updated 2026-11-17). Evidence and sources: `docs/research/upstream-watch-2026-10-06.md` (re-check when the watermarks in `docs/research/.upstream-watch.json` move). "reported" = from release notes or docs not re-verified here.

`AGENTS.md` §8 stays host-name-free on purpose: it is loaded in every session of every project, so each host fact there costs tokens everywhere. Every per-host fact lives here, read only when authoring or auditing skills.

## AGENTS.md loading and pointer files
| Host | Loads `AGENTS.md` | Pointer file | Trust |
|---|---|---|---|
| Cursor, Devin, Copilot | natively | none | — |
| Antigravity | natively | `GEMINI.md` (kept; shared with Gemini CLI) | — |
| Codex | natively | none | >= 0.150.0 loads project `AGENTS.md` only once the project is trusted |
| Claude Code | only when the project has no `CLAUDE.md` (>= 2.1.277; a user setting) | `CLAUDE.md` (`@AGENTS.md`) | — |
| Gemini CLI | no: loads `GEMINI.md` unless `context.fileName` lists `AGENTS.md` | `GEMINI.md` | >= 0.59.0 fails closed on untrusted workspaces (reported: skills and `GEMINI.md` too) |

- **Keep both pointer files.** The Claude fallback applies only without a `CLAUDE.md` and is a setting; older hosts need the pointer; `GEMINI.md` serves two hosts (Gemini CLI and Antigravity); the saving is under 100 tokens; scaffold treats them as never-overwritten constitution files.
- **Trust cannot be stated in `AGENTS.md`**: an untrusted project never loads it, so the note could not reach the agent. It lives in the README install section and the setup skill (Checkpoint 1); a skill cannot read host trust state, so it is documented, not checked.

## Skills
| Host | Project / global skill dirs | Plugin bundle dirs | Manual-only field |
|---|---|---|---|
| Claude Code | `.claude/skills/`, `~/.claude/skills/` (never `.agents/skills/`) | `~/.claude/plugins/cache/*/stratosphere-os/*/dist/skills/` | `disable-model-invocation` |
| Cursor, OpenClaw | `.agents/skills/` | — (use `in-repo` delivery) | `disable-model-invocation` |
| Copilot (VS Code) | `.agents/skills/`, `.github/skills/`, `.claude/skills/` | — (use `in-repo` delivery) | `disable-model-invocation` |
| Devin | `.agents/skills/` | — (use `in-repo` delivery) | `triggers: ["user"]` |
| Codex | `.agents/skills/` | — (use `in-repo` delivery) | `agents/openai.yaml` sidecar |
| Antigravity | `.agents/skills/`; app global `~/.gemini/config/skills/`, `~/.agents/skills/` (`agy >= 1.5.16`; `~/.gemini/config/skills/` wins) | `~/.gemini/config/plugins/stratosphere-os/skills/` (`agy plugin install dist`), `~/.gemini/config/plugins/*/skills/` (marketplace) | none: `description` only |
| Gemini CLI | `.agents/skills/` (reported) | — | none: `description` only |

- **Observed (`agy` 1.3.0, one run each):** the Antigravity CLI read a skill in `~/.gemini/config/skills/` and not one in `~/.gemini/antigravity-cli/skills/`, whatever its docs say.
- **Reported (`agy >= 1.5.16`, docs; runtime probe unverified on local `agy 1.3.0`):** user-global discovery checks `~/.gemini/config/skills/` before `~/.agents/skills/` (which overrides legacy `~/.gemini/skills/`). `sync_skills.py --global` keeps targeting `~/.gemini/config/skills/`.
- **Copilot** reads `.agents/skills/` natively, so StratOS writes no second copy (`SKILL_TARGETS` is `[".agents/skills"]`); `.github/skills/` would double-list.
- **Claude Code** skills arrive by marketplace cache (`~/.claude/plugins/cache/*/stratosphere-os/*/dist/skills/`), `npx skills add -a claude-code`, or a plain copy; the marketplace plugin registers the bundled suite host-wide.
- **Antigravity** honours none of the manual-only fields, so every lifecycle `description` restates its user-only status (a prompt-level signal, not enforcement).

### Skill delivery modes (`plugin` vs `in-repo`)
`scaffold.py` records `skill_delivery` in `.agents/.stratosphere-lock.json` (`delivery.py --set-mode <plugin|in-repo>` switches modes; `delivery.py --restore-skills` restores bundled skills into `.agents/skills/`):
- **`plugin` delivery (default for plugin hosts — Antigravity, Claude Code):** the host serves all 28 bundled skills directly from its plugin bundle directory above. Workspace `.agents/skills/` holds only `.gitkeep` and on-demand third-party packs (`check_suite.py suite` rejects duplicate bundled skills in `.agents/skills/`, and `scaffold.py` quarantines modified copies to `.agents/custom-skills/`).
- **`in-repo` delivery (fallback for non-plugin hosts — Cursor, Codex, Devin, OpenClaw, Copilot):** `scaffold.py` copies all 28 bundled skills into workspace `.agents/skills/<name>/` (`SKILL_TARGETS` stays `[".agents/skills"]`).

## Glob-scoped rules
`.agents/rules/` (Antigravity `trigger`/`globs`) and `.claude/rules/` (Claude Code `paths:`; >= 2.1.288 loads them when a file is written). Contract: `okf-protocol.md` §2.1.

## Adding or changing a host
1. Does it load `AGENTS.md` natively? If not, add a pointer file, never a copy of the rules.
2. Which skill directories does it read? Add it to `SKILL_TARGETS` only if `.agents/skills/` is not among them.
3. Which field makes a skill manual-only? Add the row above; if none, the `description` must say so.
4. Does it gate project instructions on trust? Update the README install note and setup Checkpoint 1.
5. Record version floors here, move the watermark, and keep `AGENTS.md` §8 free of host names (`tests/framework/test_host_hygiene.py` enforces it).

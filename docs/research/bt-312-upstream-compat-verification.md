---
type: research
title: BT-312 Upstream Compatibility Verification (@google/design.md 0.5.0 & Antigravity 1.1.0)
description: Verification verdicts for @google/design.md 0.5.0, Agent Plugins 1.1.0 / rule frontmatter schemas, and ~/.agents/skills discovery precedence, plus Phase 2 remediation summary.
status: stable
generated:
  by: 3d-implement-issue
  at: "2026-12-23"
---

# BT-312 Upstream Compatibility Verification

Verification spike and Phase 2 maintenance fix for BT-312 (local environment: Windows, Node `v26.3.0`, npm/npx `11.16.0`, `agy` CLI `1.3.0`).

> Related retired-source item (`claude-design` removal from Finding #1 of `upstream-watch-2026-12-23.md`) is tracked separately in BT-311.

## Verdicts

### 1. `@google/design.md` `0.5.0` — PASS for bump with `design_theme.py` guard

- `npx --yes -p "@google/design.md@0.5.0" designmd lint .memory/DESIGN.md` → `EXIT=0`, `0 errors, 0 warnings, 1 info` (`7 colors, 3 typography scales, 4 rounding levels, 5 spacing tokens, 1 component`).
- Probe with grouped `colors.primary.{default,hover}`, `motion`, `Motion & Micro-interaction`, and `Voice & Content Strategy`:
  - `{colors.primary.default}` resolved cleanly (`EXIT=0`, `0 errors, 1 warning` on unused `colors.primary.hover`).
  - `@colors.primary.default` was not treated as a token reference (`EXIT=0`, `0 errors, 2 warnings`).
  - `src/scripts/design/design_theme.py` previously crashed with `AttributeError: 'dict' object has no attribute 'strip'` at `is_oklch()` when given a grouped dict in `colors` or `colorsDark`.
- **Phase 2 fix applied:**
  - Bumped `src/scripts/design/package.json` (`0.4.0` → `0.5.0`) and `tests/scripts/test_design_md_toolchain.py` (`PIN = "0.5.0"`).
  - Guarded `get_color_token()` and `get_dark_var()` in `src/scripts/design/design_theme.py` to emit a CSS comment warning and fall back when a token value is non-string (e.g., grouped dict), covered by regression tests in `tests/scripts/test_design_theme.py`.

### 2. Agent Plugins `1.1.0` & `src/rules/*.md` — PASS vs live Antigravity v1 schema (`agy >= 1.5.23` CLI unverified)

- Local `agy 1.3.0` baseline: `agy plugin validate dist --strict` → `EXIT=0` (`skills: 28 processed`; agents/commands/mcpServers/hooks skipped). Note: `src/rules/*.md` are scaffolded into consumer `.agents/rules/` and are not inside `dist/`.
- Live `https://antigravity.google/schemas/v1/plugin.json`: `dist/plugin.json` satisfies every property (`additionalProperties: false`); `dist/assets/logo.png` exists; `suggestedPrompts` has 2 entries (max 3).
- Live `https://agent-plugins.org/schemas/1.1.0/plugin.schema.json`: top-level `logo` and `suggestedPrompts` are not in the portable 1.1.0 schema (clients report and ignore unrecognized top-level keys). No manifest change needed while `$schema` targets `antigravity.google/schemas/v1/plugin.json`.
- `src/rules/*.md`: `memory-protocol.md` (5,992 B, `trigger: always_on`), `output-mode.md` (3,370 B, `trigger: always_on`), `okf-protocol.md` (10,301 B, `trigger: glob`, comma-separated `globs: .memory/**/*,docs/**/*`, plus Claude Code `paths:` and metadata keys). All are under the 24,000-byte cap. Strict `agy >= 1.5.23` warnings on extra frontmatter keys remain unverified locally.

### 3. `~/.agents/skills/` vs `~/.gemini/config/skills/` — Documented (`agy >= 1.5.16` probe unverified)

- Official `antigravity.google` docs: within the global user tier, `~/.gemini/config/skills/<skill>/` overrides `~/.agents/skills/<skill>/` (which overrides legacy `~/.gemini/skills/`). Full tier order (lowest → highest): Built-in → Extension → User/Global → Workspace (`.agents/skills/`).
- **Phase 2 fix applied:** updated `src/dev-skills/improve-lifecycle-skills/references/host-matrix.md` to record `~/.agents/skills/` and precedence. `src/commands/sync-skills/scripts/sync_skills.py --global` stays on `~/.gemini/config/skills/`.
- Local state: `~/.gemini/config/skills/` and `~/.gemini/config/plugins/stratosphere-os/` exist; `~/.agents/skills/` does not. Runtime probe deferred until local `agy` is upgraded to `>= 1.5.16`.

## Follow-up Verification (Deferred)

- Re-run `agy plugin validate dist --strict`, a `.agents/rules/*.md` frontmatter check, and a `~/.agents/skills/` vs `~/.gemini/config/skills/` collision probe once local `agy` CLI is `>= 1.5.23`.

---
description: Destination ladder for candidate lessons. Routes each lesson to the cheapest durable fix, with LEARNINGS last. Cited by 0b and 0d.
version: "1.3.0"
timestamp: 2026-12-23
---

# Environment-Fix Ladder

A lesson written to `LEARNINGS.md` does not change behaviour on its own. Route each candidate to the **first** rung that fits.

## Rungs

1. **Deterministic check:** lint, test, setup file, CI, hook, or `validate_memory.py`. Wire an existing check before inventing one. Host or tooling behaviour (shell quoting, missing browser, scheduler limits, tool misuse, re-reads) lands here as a local hook or setup check (zero-prompt-tax deterministic enforcement). A new lint, test, hook or CI check is accepted only once shown failing on the motivating instance; name that instance as its acceptance test when routing. A check that enforces an existing `[LAW]` is bound to it by `Check: <path>` on that entry (a human adds it), and the 4a Standards auditor then stops judging the rule.
2. **Reviewer standard:** a rule read by the 4a Standards Auditor (`CODING_STANDARDS.md` → `[[A-xxx]]` → `code-smell-baseline.md`), not loaded into implementers. Name the file bare, with no directory prefix.
3. **Existing law covers it, first miss only:** a `[LAW]` entry or core rule. Cite it and write nothing. A `[PATTERN]` or `[ASSUMED]` LEARNINGS id is not law.
4. **Framework feedback:** a defect in an installed StratOS skill (stale path, missing guard, wrong contract). Record it as skill (`<name> under plugin bundle or .agents/skills/`) · installed `version:` · defect · evidence · suggested fix, where the citing workflow records findings (0d `## Framework feedback`, 0b handoff note). Never file it, name a repo, or edit the installed skill.
5. **Issue (resume note) / `STATUS.md` repo notes:** in-flight state (the durability gate in 0b step 4).
6. **`LEARNINGS.md`:** only if durable, non-mechanical, needed while implementing a *different* slice, and backed by evidence (it bit ≥2× or cost real time; cite the session moment or commit).

## Rules

- **Escalation:** a finding that matches any LEARNINGS id, or a law already cited on an earlier night (0d: `nights ≥ 2`), is a recurrence: rung 1 or 4, never rung 3 and never a new or duplicate entry.
- **Evidence rule:** every candidate cites a concrete session moment. Discard any that cannot.
- **Always-loaded rules (`.agents/rules/*.md`):** treat always-loaded rule files as a last resort before `LEARNINGS.md`; never propose a new rule file for invariants already stated in tool schemas, `AGENTS.md`, or existing `[LAW]` entries.
- **Hypothesis rule:** state a root cause as a hypothesis until verified.

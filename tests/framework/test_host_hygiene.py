#!/usr/bin/env python3
# md-crosscheck: constitution, host-matrix, and authoring guides vs scaffold, check_suite, and build REF_CITE
"""BT-148 host-hygiene contract: the always-loaded docs and shipped files must match what the
hosts actually do (upstream-watch 2026-10-06), and two dead artifacts must stay gone.

Pins the machine-checkable acceptance criteria only; prose wording beyond these needles is free.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CONSTITUTIONS = ["src/constitution/AGENTS.md", "AGENTS.md"]  # product source + this repo's installed copy
HOST_MATRIX = "src/dev-skills/improve-lifecycle-skills/references/host-matrix.md"
AUTHORING_SKILL = "src/dev-skills/improve-lifecycle-skills/SKILL.md"
AUTHORING_PLAYBOOK = "src/dev-skills/improve-lifecycle-skills/references/playbook.md"
HOST_NAMES = ("Claude Code", "Gemini CLI", "Antigravity", "Codex", "Cursor", "Devin", "Copilot", "OpenClaw")
HOST_SECTION_BUDGET = 700  # chars, ~175 tokens: AGENTS.md is always loaded, so per-host facts live in HOST_MATRIX
OKF_PROTOCOL = "src/rules/okf-protocol.md"


def read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def host_section(text: str) -> str:
    """The §8 bullets that used to carry per-host facts: Host activation and HITL enforcement."""
    return text[text.index("- **Host activation.**"):text.index("- **Subagent nesting.**")] + text[text.index("- **HITL enforcement"):]


@pytest.mark.parametrize("rel", CONSTITUTIONS)
def test_constitution_host_section_names_no_host_and_stays_small(rel):
    section = host_section(read(rel))
    named = [host for host in HOST_NAMES if host in section]
    assert not named, f"AGENTS.md is always loaded; per-host facts ({named}) belong in {HOST_MATRIX}"
    assert not re.search(r"\d+\.\d+\.\d+", section), "version floors belong in the host matrix"
    assert "CLAUDE.md" in section and "GEMINI.md" in section, "the two pointer files stay named"
    assert len(section) <= HOST_SECTION_BUDGET, f"host section is {len(section)} chars (budget {HOST_SECTION_BUDGET})"


@pytest.mark.parametrize("rel", CONSTITUTIONS)
def test_constitution_section_8_names_no_host(rel):
    # Whole section, not only the host bullets: the Subagent nesting bullet once said "Claude Code".
    text = read(rel)
    section = text[text.index("## 8."):]
    named = [host for host in HOST_NAMES if host in section]
    assert not named, f"{rel} section 8 is always loaded and must stay host-free; {named} belong in {HOST_MATRIX}"






CONSTITUTION_BUDGET = 9200  # chars: AGENTS.md is always loaded; the cap keeps additions deliberate


@pytest.mark.parametrize("rel", CONSTITUTIONS)
def test_constitution_stays_within_its_char_budget(rel):
    n = len(read(rel))
    assert n <= CONSTITUTION_BUDGET, \
        f"{rel} is {n} chars (budget {CONSTITUTION_BUDGET}); move per-case rules to a reference"


def test_constitution_intermediates_names_scratch_scripts_and_no_inline_code_identically():
    def bullet(rel: str) -> str:
        return next(l for l in read(rel).splitlines() if l.startswith("- **Intermediates:**"))

    assert bullet(CONSTITUTIONS[0]) == bullet(CONSTITUTIONS[1])
    text = bullet(CONSTITUTIONS[0])
    assert "scratch scripts" in text and "`.tmp/`" in text
    assert "`python -c`" in text and "heredocs" in text and "file content" in text
    assert "write it with the file-write tool, code to `.tmp/`" in text


def test_constitution_section_8_identical_across_copies():
    # Only the pre-existing trailing backtick line may differ between the product source and this repo's copy.
    def section8(rel: str) -> str:
        text = read(rel)
        return text[text.index("## 8."):].rstrip("\n`")

    assert section8(CONSTITUTIONS[0]) == section8(CONSTITUTIONS[1])


@pytest.mark.parametrize("rel", CONSTITUTIONS)
def test_constitution_skill_resolution_supports_plugin_mode(rel):
    text = read(rel)
    sec1 = text[text.index("## 1."):text.index("## 2.")]
    sec2 = text[text.index("## 2."):text.index("## 3.")]
    sec8 = text[text.index("## 8."):]
    assert "`<skills-dir>/`" in sec1 and "`.agents/skills/`" not in sec1
    assert "resolve to `<skills-dir>/`" in sec2 and "active plugin bundle" in sec2
    assert "plugin bundle" in sec8
    assert "`references/` & `assets/` resolve from `<skill-dir>`" in sec8
    assert "Without plugin support: `python .agents/scripts/delivery.py --restore-skills`" in sec8
    assert "In plugin mode, restore skills" not in sec8


@pytest.mark.parametrize("rel", CONSTITUTIONS)
def test_constitution_has_no_stray_backtick_line(rel):
    # BT-154 F5: a backtick-only last line shipped to consumers.
    text = read(rel)
    assert not re.search(r"^\s*`+\s*$", text, re.M), f"{rel} has a backtick-only line"
    assert text.endswith("\n"), f"{rel} must end with a newline"


@pytest.mark.parametrize("rel", CONSTITUTIONS)
def test_constitution_verification_mandates_targeted_execution(rel):
    text = read(rel)
    bullet = next(l for l in text.splitlines() if l.startswith("- **Verification:**"))
    assert "targeted" in bullet.lower()
    assert "touched file" in bullet.lower() or "seam" in bullet.lower()
    assert "4a" in bullet
    assert "test_gate.py record --suite" in bullet
    assert "CI" in bullet


@pytest.mark.parametrize("rel", CONSTITUTIONS)
def test_constitution_documentation_artifact_exception_mentions_0d(rel):
    text = read(rel)
    bullet = next(l for l in text.splitlines() if l.startswith("- **Documentation-artifact exception:**"))
    assert "0d" in bullet
    assert "default branch" in bullet
    assert "never pushes" in bullet


def test_pytest_ini_addopts_contains_n_auto():
    text = (REPO_ROOT / "pytest.ini").read_text(encoding="utf-8")
    addopts_line = next(l for l in text.splitlines() if l.strip().startswith("addopts"))
    assert "-n auto" in addopts_line


def test_auditor_model_tiers_documents_antigravity_model_enum():
    text = (REPO_ROOT / "src" / "references" / "auditor-model-tiers.md").read_text(encoding="utf-8")
    for val in ("inherit", "flash_lite", "flash", "pro"):
        assert val in text
    assert "invoke_subagent" in text
    assert "Model" in text
    assert 'version: "1.2.0"' in text


def test_dual_model_turn_phase_and_audit_only_cap_contracts():
    tiers = read("src/references/auditor-model-tiers.md")
    assert "Dual-model hosts" in tiers
    assert "calling turn's" in tiers
    assert "do not inherit" in tiers

    w3d = read("src/workflows/3d-implement-issue.md")
    assert "exit plan mode before Phase 1" in w3d
    assert "single-model without native plan mode" in w3d
    assert "Keep Phases 1–3 inline" in w3d

    w4a = read("src/workflows/4a-verify-and-ship.md")
    assert "audit-only` subagent" in w4a
    assert "never a 3rd nested Spec subagent" in w4a
    assert "execution turn" in w4a and "Feature Acceptance Audit" in w4a

    w3z = read("src/workflows/3z-afk-loop.md")
    assert "transition to the execution turn before dispatching Phase 2" in w3z
    assert "expected subagent fan-out" in w3z
    assert "size:large" in w3z and "Orchestrator-capable hosts" in w3z
    assert "never a 3rd nested Spec subagent" in w3z

    w4c = read("src/workflows/4c-codebase-health-audit.md")
    assert "transition to the execution turn before spawning the 4 parallel scanners" in w4c
    assert "**Maintainability Auditor**" in w4c and "auditor_model: small" in w4c
    assert (REPO_ROOT / "dist" / "skills" / "4c-codebase-health-audit" / "references" / "auditor-model-tiers.md").is_file()

    w1c = read("src/workflows/1c-concept-map.md")
    assert "transition to the execution turn before dispatching `mode:AFK` research subagents" in w1c
    assert "**RAT Audit:** Invoke a subagent on `default` (`inherit`)" in w1c
    assert (REPO_ROOT / "dist" / "skills" / "1c-concept-map" / "references" / "auditor-model-tiers.md").is_file()










def test_plan_html_hooks_json_removed():
    # Dead Stop hook in a shape no host loads (R6). Path parts, not one literal, so a grep for the dead path stays clean.
    for root in ("src", "dist"):
        dead = REPO_ROOT / root / "skills" / "plan-html" / "hooks.json"
        assert not dead.exists(), f"{dead.relative_to(REPO_ROOT).as_posix()} must stay deleted (rebuild dist after removing the source)"


def _load_module(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_host_matrix_documents_plugin_dirs_and_delivery_modes():
    text = read(HOST_MATRIX)
    check_suite_src = read("src/scripts/check_suite.py")
    scaffold_src = read("src/scripts/scaffold.py")

    for plugin_dir in (
        "~/.gemini/config/plugins/stratosphere-os/skills/",
        "~/.gemini/config/plugins/*/skills/",
        "~/.claude/plugins/cache/*/stratosphere-os/*/dist/skills/",
    ):
        assert plugin_dir in text, f"{HOST_MATRIX} must document {plugin_dir}"

    assert ".gemini" in check_suite_src and ".claude" in check_suite_src
    assert 'SKILL_TARGETS = [".agents/skills"]' in scaffold_src
    assert "SKILL_TARGETS" in text and '[".agents/skills"]' in text
    assert "`plugin`" in text and "`in-repo`" in text


def test_authoring_guides_prescribe_skill_dir_and_skills_dir_citations():
    build_mod = _load_module("build_mod_hygiene", "build/build.py")
    check_suite_mod = _load_module("check_suite_mod_hygiene", "src/scripts/check_suite.py")
    sample = "Read <skill-dir>/references/sample.md"
    assert build_mod.cited_refs(sample) == {"sample.md"}
    assert check_suite_mod.cited_refs(sample) == {"sample.md"}

    playbook = read(AUTHORING_PLAYBOOK)
    skill_md = read(AUTHORING_SKILL)

    for rel, text in ((AUTHORING_PLAYBOOK, playbook), (AUTHORING_SKILL, skill_md)):
        assert "<skill-dir>/references/<file>.md" in text, f"{rel} must prescribe <skill-dir>/references/<file>.md"
        assert "<skills-dir>/<name>/SKILL.md" in text, f"{rel} must prescribe <skills-dir>/<name>/SKILL.md"
        assert ".agents/skills/<name>/references/<file>.md" not in text, (
            f"{rel} must not prescribe hardcoded .agents/skills/<name>/references/<file>.md"
        )
        assert "`plugin`" in text and "`in-repo`" in text, f"{rel} must document plugin vs in-repo delivery"

    assert "code-simplifier" in playbook and "on disk" in playbook


def test_constitution_pointers_support_plugin_and_in_repo_skills():
    for name in ("GEMINI.md", "CLAUDE.md"):
        src_text = read(f"src/constitution/{name}")
        root_text = read(name)
        assert src_text == root_text, f"{name} drifted from src/constitution/{name}"
        assert "Check active skills (plugin bundle or .agents/skills/) for domain-specific playbooks" in src_text
        assert "Check .agents/skills for" not in src_text


def test_0b_and_0d_cite_skill_dir_environment_fix_ladder():
    for rel in ("src/workflows/0b-stop-session.md", "src/workflows/0d-nightly-consolidation.md"):
        text = read(rel)
        assert "<skill-dir>/references/environment-fix-ladder.md" in text
        assert not re.search(r"(?<!<skill-dir>/)references/environment-fix-ladder\.md", text)


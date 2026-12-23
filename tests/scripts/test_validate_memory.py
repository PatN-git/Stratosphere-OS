#!/usr/bin/env python3
"""Tests for src/scripts/validate_memory.py."""
import subprocess
import sys
from pathlib import Path

from conftest import REPO_ROOT

SCRIPT = REPO_ROOT / "src" / "scripts" / "validate_memory.py"

GLOSSARY_HEADER = """---
type: glossary
version: "1.0.0"
---
# GLOSSARY

## Active Entries

"""

LEARNINGS_HEADER = """---
type: learnings
version: "1.0.0"
---
# LEARNINGS

## Active Entries

"""


def test_glossary_autofix_does_not_corrupt_glossary(tmp_path):
    mem = tmp_path / ".memory"
    mem.mkdir()
    (mem / "GLOSSARY.md").write_text(
        GLOSSARY_HEADER
        + "- **[[G-001]] [ASSUMED] [2026-10-13]** Model Grade: a capability spec. Avoid: model tier. Source: BT-001.\n"
        + "\n## Superseded\n",
        encoding="utf-8",
    )
    (mem / "LEARNINGS.md").write_text(
        LEARNINGS_HEADER
        + "- **[[L-001]] [ASSUMED] [2026-10-05]** References [[G-001]]. Source: BT-001.\n"
        + "\n## Superseded\n",
        encoding="utf-8",
    )

    # Running validate_memory with --autofix must NOT append 'Refs:' to GLOSSARY.md
    res = subprocess.run(
        [sys.executable, str(SCRIPT), "--path", str(mem), "--autofix"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )

    glossary_content = (mem / "GLOSSARY.md").read_text(encoding="utf-8")
    assert "Refs:" not in glossary_content, (
        f"GLOSSARY.md was corrupted with Refs: {glossary_content}"
    )

    # Validate memory should remain clean without warnings or errors
    res2 = subprocess.run(
        [sys.executable, str(SCRIPT), "--path", str(mem)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res2.returncode == 0, f"Validator failed after autofix: stdout={res2.stdout}, stderr={res2.stderr}"
    assert "One-way reference" not in res2.stdout
    assert "Glossary field" not in res2.stdout


def _setup_plugin_project(tmp_path, delivery_mode="plugin", artifacts=None):
    import json

    mem = tmp_path / ".memory"
    mem.mkdir(parents=True, exist_ok=True)
    (mem / "GLOSSARY.md").write_text(
        GLOSSARY_HEADER
        + "- **[[G-001]] [ASSUMED] [2026-10-13]** Model Grade: a capability spec. Source: BT-001.\n"
        + "\n## Superseded\n",
        encoding="utf-8",
    )
    agents = tmp_path / ".agents"
    rules = agents / "rules"
    rules.mkdir(parents=True, exist_ok=True)
    lock = {
        "skill_delivery": delivery_mode,
        "installed_plugin_version": "5.5.0",
        "plugin_id": "stratosphere-os",
        "artifacts": artifacts if artifacts is not None else {},
    }
    (agents / ".stratosphere-lock.json").write_text(json.dumps(lock), encoding="utf-8")
    return mem, rules


def _parse_machine(stdout):
    import json

    marker = "# MACHINE\n"
    assert marker in stdout, f"Missing # MACHINE output: {stdout}"
    return json.loads(stdout.split(marker, 1)[1].strip())


def test_plugin_mode_warns_on_hardcoded_local_skill_rule(tmp_path):
    """BT-315: plugin mode warns (exit 2 default / exit 1 with --warnings-as-errors) on hardcoded local skill paths."""
    mem, rules = _setup_plugin_project(tmp_path, delivery_mode="plugin")
    (rules / "custom.md").write_text(
        "Always read .agents/skills/my-skill/SKILL.md before running tasks.\n",
        encoding="utf-8",
    )

    res = subprocess.run(
        [sys.executable, str(SCRIPT), "--path", str(mem)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 2, f"Expected exit 2 (warning), got {res.returncode}: {res.stdout}\n{res.stderr}"
    payload = _parse_machine(res.stdout)
    assert payload["errors"] == [] and payload["clean"] is False
    assert any("custom.md" in w and ".agents/skills/my-skill" in w for w in payload["warnings"]), payload["warnings"]

    res_strict = subprocess.run(
        [sys.executable, str(SCRIPT), "--path", str(mem), "--warnings-as-errors"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res_strict.returncode == 1, f"Expected exit 1 with --warnings-as-errors, got {res_strict.returncode}"


def test_plugin_mode_skips_bundled_lockfile_wildcard_and_fallback_rules(tmp_path):
    """BT-315: skip bundled rules, lockfile artifacts, wildcards, fallback mentions, and in-repo mode."""
    mem, rules = _setup_plugin_project(
        tmp_path,
        delivery_mode="plugin",
        artifacts={".agents/rules/managed.md": {"hash": "abc"}},
    )
    for name in ("memory-protocol.md", "okf-protocol.md", "output-mode.md", "managed.md"):
        (rules / name).write_text("See .agents/skills/foo-bar/SKILL.md\n", encoding="utf-8")
    (rules / "wildcard.md").write_text("Out of scope: .agents/skills/*\n", encoding="utf-8")
    (rules / "fallback-skilldir.md").write_text(
        "Read <skill-dir>/SKILL.md or .agents/skills/my-skill/SKILL.md.\n", encoding="utf-8"
    )
    (rules / "fallback-plugin.md").write_text(
        "Read plugin bundle or .agents/skills/my-skill/SKILL.md.\n", encoding="utf-8"
    )

    res = subprocess.run(
        [sys.executable, str(SCRIPT), "--path", str(mem)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Unexpected warnings/errors: {res.stdout}\n{res.stderr}"
    payload = _parse_machine(res.stdout)
    assert payload["clean"] is True and payload["warnings"] == []

    # in-repo mode must not warn even for unguarded consumer rules
    mem2 = tmp_path / "inrepo" / ".memory"
    _, rules2 = _setup_plugin_project(tmp_path / "inrepo", delivery_mode="in-repo")
    (rules2 / "custom.md").write_text("Read .agents/skills/my-skill/SKILL.md\n", encoding="utf-8")
    res_inrepo = subprocess.run(
        [sys.executable, str(SCRIPT), "--path", str(mem2)],
        cwd=tmp_path / "inrepo",
        capture_output=True,
        text=True,
    )
    assert res_inrepo.returncode == 0, f"in-repo should not warn: {res_inrepo.stdout}\n{res_inrepo.stderr}"


def test_delivery_status_warns_on_hardcoded_local_skill_rule(tmp_path):
    """BT-315: delivery.py --status emits non-blocking warning in plugin mode."""
    delivery_script = REPO_ROOT / "src" / "scripts" / "delivery.py"
    _, rules = _setup_plugin_project(tmp_path, delivery_mode="plugin")
    (rules / "custom.md").write_text("Read .agents/skills/my-skill/SKILL.md\n", encoding="utf-8")

    res = subprocess.run(
        [sys.executable, str(delivery_script), "--project", str(tmp_path), "--status"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"delivery.py --status should stay non-blocking: {res.stderr}"
    assert "[WARN]" in res.stdout and "custom.md" in res.stdout and ".agents/skills/my-skill" in res.stdout

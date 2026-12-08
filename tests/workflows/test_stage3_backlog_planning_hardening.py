#!/usr/bin/env python3
# md-crosscheck: Stage 3 backlog and planning workflows against BT-255 interaction streamlining plan
"""Tests for Stage 3 Backlog & Planning Pipeline Streamlining (BT-253 / Epic BT-255)."""
import shutil
import subprocess
import sys
from pathlib import Path
import pytest
from conftest import REPO_ROOT, read_src

sys.path.insert(0, str(REPO_ROOT / "src" / "scripts"))
import _versioning


def test_3b_zero_intermediate_question_halts_and_calibrated_defaults():
    text = read_src("workflows/3b-create-issue.md")
    
    # Must remove intermediate ODI fallback and size interrogation halts
    assert "HALT and ask the user for Impact and Confidence" not in text, "3b must eliminate ODI fallback halt"
    assert "never infer them" not in text, "3b must eliminate restriction against metric inference"
    assert "Prompt for **Size**" not in text and "prompt for Size" not in text.lower(), "3b must eliminate intermediate Size prompt"
    
    # Must specify calibrated defaults for Impact, Confidence, and Size
    assert "Default to `1.0 (med)`" in text or "Default to `1.0" in text, "3b must specify calibrated Impact defaults"
    assert "Default to `80% (high)`" in text or "80% (high)" in text or "80%" in text, "3b must default Confidence to 80% when unbacked"
    assert "touchpoints" in text.lower() or "files" in text, "3b must infer Size from file touchpoints"


def test_3b_single_final_verification_gate_and_summary_table():
    text = read_src("workflows/3b-create-issue.md")
    
    assert "Single Final Verification Gate" in text, "3b Phase 2 Step 5 must be named Single Final Verification Gate"
    assert "Slices Proposed for Minting" in text or "| Inferred Impact |" in text, "3b must present compact summary table"
    assert "set <field>=<value>" in text, "3b must document inline override syntax"
    assert "[Approve & Mint" in text, "3b must present single approval action prompt"


def test_3c_inline_topological_warnings_and_single_activation_gate():
    text = read_src("workflows/3c-sprint-planning.md")
    
    assert "[Activate Sprint Queue]" in text, "3c must provide consolidated single activation prompt"
    assert "Inline Warnings" in text or "inline" in text.lower(), "3c must surface warnings inline in table"


def test_3b_execution_boundary_splitting_and_consolidation_bias():
    """BT-296: Phase 2 Step 1 replaces mechanical split ceilings with execution-boundary rules and consolidation bias."""
    text = read_src("workflows/3b-create-issue.md")
    step1 = text.split("1. **Slices List:**", 1)[1].split("2. **Prioritization Metrics", 1)[0]

    # Mechanical split triggers removed
    assert "Maximum-slice ceiling" not in text, "3b must remove mechanical Maximum-slice ceiling"
    assert 'joins two outcomes with "and"' not in step1, "3b must not split mechanically on title 'and'"
    assert ">3 AC" not in step1, "3b must not split mechanically on >3 AC"
    assert "2+ independent subsystems" not in step1, "3b must not split mechanically on 2+ subsystems"
    assert "~5+ hand-written" not in step1, "3b must not split mechanically on ~5+ files"

    # Execution-boundary split criteria present
    assert "mode:HITL" in step1 and "mode:AFK" in step1, "3b must split on execution mode boundary (HITL vs AFK)"
    assert "rollback" in step1.lower() and "architectural surface" in step1.lower(), (
        "3b must split on deployment/rollback boundary and distinct architectural surfaces"
    )
    assert "blocking dependency cadence" in step1.lower(), "3b must split on blocking dependency cadence"
    assert "independent" in step1.lower() and "milestone" in step1.lower(), (
        "3b must allow splitting for >1 independent milestone"
    )

    # Consolidation bias for small related edits sharing a verification harness
    assert "consolidat" in step1.lower() and "verification" in step1.lower(), (
        "3b Phase 2 Step 1 must state consolidation bias for small related edits sharing a verification loop"
    )


def test_3b_advisory_auditor_splits_and_step5_default():
    """BT-296: Phase 2 Steps 4-5 keep auditor split findings advisory and preserve consolidated default at Step 5."""
    text = read_src("workflows/3b-create-issue.md")
    step4 = text.split("4. **Slice Draft Audit", 1)[1].split("5. **Single Final Verification Gate:**", 1)[0]
    step5 = text.split("5. **Single Final Verification Gate:**", 1)[1].split("## Phase 3:", 1)[0]

    # Old ceiling split auto-apply wording removed
    assert "over the ceiling" not in step4, "3b Step 4 must not reference removed slice ceiling"

    # Advisory-only split findings & no auto-split into .tmp/
    assert "advisory" in step4.lower(), "3b Step 4 must mark over-broad/split findings as advisory"
    assert "never auto-" in step4.lower() or "never auto-split" in step4.lower(), (
        "3b Step 4 must forbid auto-applying split findings into .tmp/ prior to user review"
    )

    # Audit-sourced branch also keeps splits advisory
    audit_sourced = step4.split("**Audit-sourced:**", 1)[1]
    assert "advisory" in audit_sourced.lower() and "step 5" in audit_sourced.lower(), (
        "3b Audit-sourced draft audit must keep split suggestions advisory for step 5"
    )

    # Safety checks preserved
    for token in ("[UNCOVERED]", "[SCOPE-CREEP]", "[RESEARCH-GAP]", "[BRIEF-GAP]"):
        assert token in step4, f"3b Step 4 must preserve safety token {token}"

    # Step 5 surfaces optional splits while keeping consolidated list as (Recommended) default
    assert "optional split" in step5.lower() or "split suggestion" in step5.lower(), (
        "3b Step 5 must surface optional auditor split suggestions"
    )
    assert "(Recommended) Approve & Mint Slices" in step5
    assert "Adjust Metrics / Slices" in step5


def test_stage3_frontmatter_version_bumps():
    for rel_path, expected_v in [
        ("workflows/3b-create-issue.md", "2.12.0"),
        ("workflows/3c-sprint-planning.md", "2.10.0"),
    ]:
        content = read_src(rel_path)
        v, _ = _versioning.read_version(content, rel_path)
        assert v == expected_v, f"{rel_path} version mismatch: expected {expected_v}, got {v}"


def test_build_and_validate_clean(tmp_path):
    shutil.copytree(REPO_ROOT / "build", tmp_path / "build", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(REPO_ROOT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(REPO_ROOT / "README.md", tmp_path / "README.md")

    res_build = subprocess.run([sys.executable, str(tmp_path / "build" / "build.py")], capture_output=True, text=True)
    assert res_build.returncode == 0, f"build.py failed: {res_build.stdout}\n{res_build.stderr}"
    
    res_val = subprocess.run([sys.executable, str(tmp_path / "build" / "validate.py"), str(tmp_path)], capture_output=True, text=True)
    assert res_val.returncode == 0, f"validate.py failed: {res_val.stdout}\n{res_val.stderr}"

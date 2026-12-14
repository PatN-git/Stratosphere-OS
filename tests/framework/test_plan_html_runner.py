"""BT-304: verify_plan_html.mjs modularization, line-count ([[A-003]]), and LF ([[L-004]]) invariants."""

from pathlib import Path
import shutil
import subprocess

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNERS_DIR = REPO_ROOT / "tests" / "runners"
ENTRY_POINT = RUNNERS_DIR / "verify_plan_html.mjs"


def test_runners_mjs_modules_under_400_lines():
    mjs_files = sorted(RUNNERS_DIR.glob("*.mjs"))
    assert ENTRY_POINT in mjs_files
    assert len(mjs_files) >= 2, "verify_plan_html.mjs must be modularized into helper module(s)"
    oversized = []
    for path in mjs_files:
        line_count = len(path.read_text(encoding="utf-8").splitlines())
        if line_count >= 400:
            oversized.append(f"{path.name}: {line_count} lines")
    assert not oversized, f"[[A-003]] runners exceed 400 lines: {', '.join(oversized)}"


def test_runners_mjs_use_lf_line_endings():
    mjs_files = sorted(RUNNERS_DIR.glob("*.mjs"))
    assert mjs_files
    crlf_files = [p.name for p in mjs_files if b"\r\n" in p.read_bytes()]
    assert not crlf_files, f"[[L-004]] CRLF line endings detected in: {', '.join(crlf_files)}"


def test_verify_plan_html_passes_all_suites():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node executable not found on PATH")
    res = subprocess.run(
        [node, str(ENTRY_POINT)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res.returncode == 0, f"verify_plan_html.mjs failed:\n{res.stdout}\n{res.stderr}"
    for marker in (
        "[1] Lossless Export & Render Validation",
        "[2] Gate Model Validation",
        "[3] Round-Trip Parser Verification",
        "[4] Boot-Path Resilience",
        "[5] Board blocked-by badge and card ID",
        "[6] Wireframe-compare 2D spatial layout, view modes, and fallback",
        "=== Behavioral Verification PASSED ===",
    ):
        assert marker in res.stdout, f"Missing expected suite marker {marker!r} in stdout"

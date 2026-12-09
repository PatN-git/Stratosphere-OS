#!/usr/bin/env python3
"""Cross-checks between workflow/reference markdown and the scripts or build output they depend on.

Kept from the per-workflow wording suites: each test here fails when markdown and code drift apart
(a literal the script rejects, a flag the CLI lacks, a reference the build does not fan out).
Phrase-presence pins live nowhere; load-bearing rules belong in build/validate.py or check_suite.
"""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

from conftest import assert_argv_accepted, write_architecture

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
WF = SRC / "workflows"
DIST = ROOT / "dist" / "skills"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rec = _load("reconcile", SRC / "scripts" / "reconcile.py")
pr_body = _load("pr_body", SRC / "scripts" / "pr_body.py")
build = _load("build", ROOT / "build" / "build.py")


def _4a() -> str:
    return (WF / "4a-verify-and-ship.md").read_text(encoding="utf-8")


def _step5() -> str:
    text = _4a()
    return text[text.index("5. **PR (one per ship unit):**"):text.index("6. **PR-link comment")]


# --- reconcile.py ---------------------------------------------------------------------------

def test_4a_step6_comment_satisfies_reconcile_pr_link():
    m = re.search(r'gh issue comment <n> --body "([^"]+)"', _4a())
    assert m, "4a step 6 has no `gh issue comment <n> --body \"...\"` literal"
    body = m.group(1).replace("<pr-url>", "https://github.com/o/r/pull/9").replace("<pr>", "9")
    drift = rec.compare({}, {"comments": [{"body": body}]}, set(), True)
    assert drift == [], f"step 6 comment {body!r} fails the reconcile PR-link check: {drift}"


def test_a_slice_without_a_github_milestone_drifts_from_its_backlog_row():
    row = {"status": "planned", "labels": set(), "milestone": "v1.0.0", "parent": "—", "blocked_by": set()}
    gh = {"labels": [{"name": "status:planned"}], "milestone": None}
    assert any("milestone" in d for d in rec.compare(row, gh, set(rec.ALL_FIELDS), False))
    gh["milestone"] = {"title": "v1.0.0"}
    assert not any("milestone" in d for d in rec.compare(row, gh, set(rec.ALL_FIELDS), False))


# md-crosscheck: 4a close literal vs the board Action
def test_4a_close_reason_is_the_one_the_board_action_maps_to_done():
    m = re.search(r"gh issue close <n> --reason (\w+)", _4a())
    assert m, "4a has no `gh issue close <n> --reason <x>` literal"
    assert m.group(1) == "completed", f"4a closes with --reason {m.group(1)}; the board Action maps only `completed` to done"
    action = (SRC / "github" / "sync-labels-to-project.yml").read_text(encoding="utf-8")
    assert re.search(r"state_reason === 'completed'[^\n]*\{\s*statusOverrideVal = 'done';", action), \
        "the board Action no longer maps a `completed` close to done"


# --- pr_body.py and the merge-risk reference --------------------------------------------------

def _risk_rules():
    """(glob regex, tag) pairs parsed from the `<glob> -> <tag>` table in the reference."""
    text = (SRC / "references" / "merge-risk-paths.md").read_text(encoding="utf-8")
    rules = []
    for row in re.findall(r"^\|\s*(`[^|]+`)\s*\|\s*`([a-z-]+)`\s*\|", text, re.M):
        for glob in re.findall(r"`([^`]+)`", row[0]):
            rx = re.escape(glob).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
            rules.append((re.compile(rf"^{rx}$"), row[1]))
    return rules


def test_merge_risk_paths_tag_sql_and_ci():
    rules = _risk_rules()

    def tags(path):
        return {t for rx, t in rules if rx.match(path)}

    assert tags("docs/database/x.sql") == {"db-migration"}
    assert tags("db/migrations/001_init.py") == {"db-migration"}
    assert tags(".github/workflows/ci.yml") == {"ci"}
    assert tags("src/workflows/4a-verify-and-ship.md") == set()


def test_pr_body_slice_id_regex_ignores_unscoped_commits():
    subjects = ["feat(BT-12): a", "fix(BT-12): b", "feat(BT-13): c", "release: prepare v1.0.0", "fix(ci): x", "chore: y"]
    assert sorted({pr_body.SCOPE_RE.match(s).group(1) for s in subjects if pr_body.SCOPE_RE.match(s)}) == ["BT-12", "BT-13"]


def test_4a_step5_builds_the_body_with_pr_body_script_using_real_flags():
    call = re.search(r"python \.agents/scripts/pr_body\.py build ([^`]+)`", _step5())
    assert call, "4a step 5 must call `pr_body.py build`"
    used = set(re.findall(r"--[a-z-]+", call.group(1)))
    sub = pr_body.build_parser()._subparsers._group_actions[0].choices["build"]
    accepted = {flag for action in sub._actions for flag in action.option_strings if flag.startswith("--")}
    assert {"--slice", "--summary", "--verdict", "--audit-rounds", "--prior-body-file"} <= used
    assert used <= accepted, f"{used - accepted} not accepted by pr_body.py"


# md-crosscheck: pr_body.py unit/build calls in 3d, 4a and 3z vs argparse
def test_workflow_pr_body_unit_and_build_calls_use_only_real_flags():
    choices = pr_body.build_parser()._subparsers._group_actions[0].choices
    accepted = {name: {f for a in sub._actions for f in a.option_strings if f.startswith("--")} for name, sub in choices.items()}
    call = re.compile(r"pr_body\.py (unit|build) ([^`]+)`")
    seen = {"unit": set(), "build": set()}
    for name in ("3d-implement-issue.md", "4a-verify-and-ship.md", "3z-afk-loop.md"):
        for sub, args in call.findall((WF / name).read_text(encoding="utf-8")):
            used = set(re.findall(r"--[a-z-]+", re.sub(r"\$\([^)]*\)", "", args)))
            assert used <= accepted[sub], f"{name}: pr_body.py {sub} {used - accepted[sub]} not accepted"
            seen[sub] |= used
    assert {"--slice", "--milestone", "--parent", "--parent-milestone"} <= seen["unit"]
    assert "--branch" in seen["unit"], "4a step 1 must check the branch with `pr_body.py unit --branch`"
    assert "--close" in seen["build"], "4a step 8 must rebuild the body with `pr_body.py build --close`"
    assert "--audit-file" not in seen["build"] and "--audit-json" not in seen["build"]
    assert "--audit-file" not in accepted["build"] and "--audit-json" not in accepted["build"]


# md-crosscheck: workflow reconcile --edges literals vs reconcile.py's real argparse
def test_workflow_reconcile_edges_literals_parse_under_the_real_argparse(tmp_path, monkeypatch):
    monkeypatch.setattr(rec, "gh_available", lambda: False)
    backlog = tmp_path / "BACKLOG_MAP.md"
    backlog.write_text("", encoding="utf-8")
    arch = tmp_path / "ARCHITECTURE.md"  # pinned local: the repo's own (gitignored) ARCHITECTURE.md may say github
    write_architecture(arch, "local")
    call = re.compile(r"python \.agents/scripts/reconcile\.py ([^`]*--edges[^`]*)`")
    seen, from_reference = 0, 0
    paths = [WF / n for n in ("4a-verify-and-ship.md", "3d-implement-issue.md", "3z-afk-loop.md", "3c-sprint-planning.md", "0b-stop-session.md")]
    paths.append(SRC / "references" / "post-merge-sync.md")
    for path in paths:
        name = path.name
        for args in call.findall(path.read_text(encoding="utf-8")):
            seen += 1
            from_reference += name == "post-merge-sync.md"
            argv = re.sub(r"<[^>]*>", "001", args).split()
            mode = argv[argv.index("--edges") + 1]
            assert mode in {"blockers", "dependents"}, f"{name}: --edges {mode}"
            assert_argv_accepted(rec.main, argv + ["--backlog", str(backlog), "--arch", str(arch)])
    assert seen >= 5
    assert from_reference, "the --edges dependents call moved to post-merge-sync.md and is no longer found there"


# md-crosscheck: build and ship loop issues.py literals vs issues.py's real argparse
def test_ship_loop_issues_literals_parse_under_the_real_argparse():
    issues = _load("issues", SRC / "scripts" / "issues.py")
    call = re.compile(r"issues\.py ([a-z][^`)\"]*)")
    seen = set()
    for name in ("3b-create-issue.md", "3d-implement-issue.md", "3z-afk-loop.md", "4a-verify-and-ship.md"):
        for args in call.findall((WF / name).read_text(encoding="utf-8")):
            argv = re.sub(r"<[^>]*>", "BT-001", args).split()
            try:
                issues.parser().parse_args(argv)
            except SystemExit:
                raise AssertionError(f"{name}: `issues.py {args}` rejected by argparse")
            seen.add(argv[0])
    assert {"ready", "check", "branch"} <= seen, seen


# --- contract_check.py ------------------------------------------------------------------------

def test_every_workflow_call_uses_only_real_contract_check_flags():
    script = SRC / "scripts" / "contract_check.py"
    out = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True).stdout
    flags = set(re.findall(r"--[a-z]+", out))
    call = re.compile(r"python \.agents/scripts/contract_check\.py ([^`]+)`")
    seen = 0
    for name in ("2a-write-prd.md", "2b-interface-design.md", "2c-reconcile-specs.md"):
        for args in call.findall((WF / name).read_text(encoding="utf-8")):
            seen += 1
            used = set(re.findall(r"--[a-z]+", args))
            assert used <= flags, f"{name}: {used - flags} not accepted by contract_check.py"
    assert seen >= 3


# --- build fan-out (dist) ---------------------------------------------------------------------

def test_build_ships_merge_risk_paths_into_4a():
    assert "merge-risk-paths.md" in build.closure_for(_4a(), SRC / "references"), \
        "4a must cite references/merge-risk-paths.md so the build fans it into 4a's references/"


def test_build_ships_post_merge_sync_into_0b_with_its_references():
    shipped = build.closure_for((WF / "0b-stop-session.md").read_text(encoding="utf-8"), SRC / "references")
    assert {"post-merge-sync.md", "terminal-sync-invariant.md"} <= shipped and "github-issue-relations.md" not in shipped,         "0b must cite references/post-merge-sync.md, which cites the two references it needs"


def test_red_flags_cite_code_smell_baseline_in_the_form_the_build_fans_out():
    """build.py copies only `references/<file>.md` citations; a bare basename left 2b and 4b without the file."""
    flags = (SRC / "references" / "design-red-flags.md").read_text(encoding="utf-8")
    assert "`references/code-smell-baseline.md`" in flags
    for skill in ("2b-interface-design", "4b-audit-architecture-drift"):
        assert (DIST / skill / "references" / "code-smell-baseline.md").is_file(), skill


# md-crosscheck: the build fans the audit-inputs reference into 4a and 3z
def test_build_fans_audit_inputs_into_4a_and_3z():
    for skill in ("4a-verify-and-ship", "3z-afk-loop"):
        assert (DIST / skill / "references" / "audit-inputs.md").is_file(), f"build did not fan audit-inputs.md into {skill}"


# md-crosscheck: the auditor tier reference has one row per supported host, and the build fans it into 4a and 3z
def test_auditor_tier_reference_has_one_row_per_host_and_is_fanned_into_4a_and_3z():
    ref = (SRC / "references" / "auditor-model-tiers.md").read_text(encoding="utf-8")
    for host in ("Claude Code", "Antigravity", "Codex"):
        assert re.search(rf"^\|\s*{host}\s*\|", ref, re.M), f"auditor-model-tiers.md has no table row for {host}"
    codex_row = re.search(r"^\|\s*Codex\s*\|.*$", ref, re.M).group(0)
    assert "gpt-6-luna" in codex_row, "the Codex row must name the documented small model, not say no alias exists"
    for skill in ("4a-verify-and-ship", "3z-afk-loop"):
        assert (DIST / skill / "references" / "auditor-model-tiers.md").is_file(), f"build did not fan the tier reference into {skill}"


# md-crosscheck: 3z Step 2B return template keeps operational fields and drops retired telemetry
def test_3z_return_template_carries_operational_fields_without_retired_telemetry():
    line = next(l for l in (WF / "3z-afk-loop.md").read_text(encoding="utf-8").splitlines() if "Return JSON:" in l and "verdict" in l)
    line = re.sub(r'\\"verdict\\": [^,]+,', "", line).replace('\\"', '"')
    template, _ = json.JSONDecoder().raw_decode(line[line.index("{"):])
    for key in ("coverage_map", "docs_read", "needs_manual_qa", "gaps", "watch", "standards"):
        assert key in template, f"3z Step 2B template missing operational field {key!r}"
    for retired in ("counts", "phase1", "std_tier", "input"):
        assert retired not in template, f"3z Step 2B template still carries retired {retired!r}"


def test_build_ships_the_ladder_into_0b():
    assert (DIST / "0b-stop-session" / "references" / "environment-fix-ladder.md").is_file()


def test_3b_ships_no_report_template():
    refs = DIST / "3b-create-issue" / "references"
    for tpl in ("health-audit-report-template.md", "arch-drift-report-template.md"):
        assert not (refs / tpl).exists(), f"3b ships {tpl}; audit-to-slices.md must not cite report templates"


# md-crosscheck: retired telemetry markers/fields absent across 4a, 3z, and references; operational contracts preserved
def test_workflows_and_references_retire_audit_telemetry():
    tc = _load("_tracker_common", SRC / "scripts" / "_tracker_common.py")
    for attr in ("AUDIT_COUNTS", "AUDIT_TIERS", "AUDIT_INPUTS", "PHASE1_RE", "validate_audit_payload"):
        assert not hasattr(tc, attr), f"_tracker_common still defines retired {attr}"
    retired_tokens = (".tmp/4a-audit-", "--audit-file", "--audit-json", "stratos:audit",
                      "std_tier", "spec_r1", "watch_r1", "std_hard_r1", "std_judg_r1")
    targets = [
        WF / "4a-verify-and-ship.md",
        WF / "3z-afk-loop.md",
        SRC / "references" / "pr-body-and-ship.md",
        SRC / "references" / "audit-inputs.md",
        SRC / "references" / "auditor-model-tiers.md",
    ]
    for path in targets:
        text = path.read_text(encoding="utf-8")
        for tok in retired_tokens:
            assert tok not in text, f"{path.name} still references retired telemetry token {tok!r}"
    assert "auditor_model: small" in _4a()
    assert "auditor_model: small" in (WF / "3z-afk-loop.md").read_text(encoding="utf-8")
    ref = (SRC / "references" / "pr-body-and-ship.md").read_text(encoding="utf-8")
    assert "Legacy `audit:` lines" in ref and "ignored" in ref


# md-crosscheck: 4a local no-PR comment call uses issues.py comment without --audit-file
def test_local_no_pr_workflows_post_shipped_comment_without_audit_file():
    text_4a = _4a()
    step6 = text_4a[text_4a.index("6. **PR-link comment"):text_4a.index("7. **Ship-status:**")]
    assert "issues.py comment" in step6 and "--audit-file" not in step6
    assert "Shipped on <branch> @ $(git rev-parse HEAD)" in step6


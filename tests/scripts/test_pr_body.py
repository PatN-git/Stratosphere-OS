"""BT-144 follow-up: `pr_body.py` builds the feature-PR body (`build`) and decides suite reuse (`suite`).

Seam: the CLI (stdout + exit code) run inside a throwaway git repo. The script is a pure builder:
it never calls `gh`; the prior PR body arrives as a file.
"""
import importlib.util
import json
import re
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import REPO_ROOT, commit, git

SCRIPT = REPO_ROOT / "src" / "scripts" / "pr_body.py"
RISK_PATHS = REPO_ROOT / "src" / "references" / "merge-risk-paths.md"


def init_repo(path, default_branch):
    git(path, "init", "-b", default_branch)
    git(path, "config", "user.name", "t")
    git(path, "config", "user.email", "t@example.com")
    (path / ".git" / "info" / "exclude").write_text(".tmp/\n", encoding="utf-8")
    commit(path, "chore: init", ["README.md"])
    git(path, "checkout", "-b", "feat/BT-10-x")
    (path / ".tmp").mkdir()
    return path


@pytest.fixture
def repo(tmp_path):
    return init_repo(tmp_path, "main")


@pytest.fixture
def develop_repo(tmp_path):
    """Default branch is `develop`: none of the main/master candidates exist, and there is no remote."""
    return init_repo(tmp_path, "develop")


def run(repo, *args, env=None):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], cwd=repo, capture_output=True, text=True, env=env)


def write_suite(repo, name="3d-suite-BT-1.json", sha=None, cmd="pytest -q", observed="5 passed"):
    sha = sha or git(repo, "rev-parse", "HEAD")
    p = repo / ".tmp" / name
    p.write_text(json.dumps({"head_sha": sha, "cmd": cmd, "observed": observed}), encoding="utf-8")
    return p


def build(repo, slice_id, *extra, prior=None, summary="did a thing", verdict="PASS", rounds=1, parent="BT-10"):
    suite = write_suite(repo, f"3d-suite-{slice_id}.json")
    args = ["build", "--slice", slice_id, "--summary", summary, "--verdict", verdict,
            "--audit-rounds", rounds, "--base", "main", "--risk-paths", RISK_PATHS,
            "--suite-json", suite, *(["--parent", parent] if parent else []), *extra]
    if prior:
        args += ["--prior-body-file", prior]
    r = run(repo, *args)
    assert r.returncode == 0, r.stderr
    return r.stdout


def block(body):
    return re.search(r"```stratos-pr\n(.*?)\n```", body, re.S).group(1)


def field(body, name):
    return re.search(rf"^{name}: (.*)$", block(body), re.M).group(1)


def slices(body):
    return re.findall(r"^  - \{id: (BT-\d+), (?:parent: BT-\d+, )?summary: (\".*?\"), verdict: (\w+), audit_rounds: (\d+)\}$",
                      block(body), re.M)


def slice_parents(body):
    """{slice id: parent id or None} from the block's slice rows."""
    rows = re.findall(r"^  - \{id: (BT-\d+), (?:parent: (BT-\d+), )?summary: ", block(body), re.M)
    return {i: p or None for i, p in rows}


def test_body_shape_closing_lines_then_block_and_parent_only_on_flag(repo):
    commit(repo, "feat(BT-11): first")
    body = build(repo, "BT-11")
    assert body.startswith("Closes #11.\n\n```stratos-pr\n")
    assert "Closes #10." not in body
    assert field(body, "features") == "[BT-010]"
    assert field(body, "head") == git(repo, "rev-parse", "HEAD")
    closed = build(repo, "BT-11", "--close-parent")
    assert closed.splitlines()[:2] == ["Closes #11.", "Closes #10."]


def test_slices_rebuilt_from_git_log_ignoring_unscoped_commits(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "fix(BT-12): second")
    commit(repo, "release: prepare v1.2.3")
    body = build(repo, "BT-11")
    assert [s[0] for s in slices(body)] == ["BT-11", "BT-12"]


def test_other_slices_keep_prior_values_and_pending_gets_no_closes_line(repo, tmp_path):
    commit(repo, "feat(BT-11): first")
    prior = repo / ".tmp" / "prior.md"
    prior.write_text(build(repo, "BT-11", summary="slice one", verdict="WAIVED", rounds=3), encoding="utf-8")
    commit(repo, "feat(BT-12): second")
    commit(repo, "feat(BT-13): third, not yet shipped")
    body = build(repo, "BT-12", prior=prior, summary="slice two")
    by_id = {s[0]: s for s in slices(body)}
    assert by_id["BT-11"][1:] == ('"slice one"', "WAIVED", "3")
    assert by_id["BT-12"][1:] == ('"slice two"', "PASS", "1")
    assert by_id["BT-13"][2] == "PENDING"
    assert "Closes #11." in body and "Closes #12." in body and "Closes #13." not in body


def test_post_merge_deviations_refs_survive_across_three_slice_ships(repo):
    commit(repo, "feat(BT-11): one")
    p1 = repo / ".tmp" / "p1.md"
    p1.write_text(build(repo, "BT-11", "--post-merge", "run migration 0007", "--deviation", "used queue not cron",
                        "--ref", "L-12"), encoding="utf-8")
    commit(repo, "feat(BT-12): two")
    p2 = repo / ".tmp" / "p2.md"
    p2.write_text(build(repo, "BT-12", "--post-merge", "flip flag", "--ref", "D-3", prior=p1), encoding="utf-8")
    commit(repo, "feat(BT-13): three")
    body = build(repo, "BT-13", "--post-merge", "run migration 0007", "--manual-qa", "--ref", "L-12", prior=p2)
    assert json.loads(field(body, "post_merge")) == ["run migration 0007", "flip flag", "manual-QA: BT-13"]
    assert json.loads(field(body, "deviations")) == ["used queue not cron"]
    assert field(body, "refs") == "[L-12, D-3]"
    assert [s[0] for s in slices(body)] == ["BT-11", "BT-12", "BT-13"]


def test_rebuild_with_same_inputs_is_idempotent(repo):
    commit(repo, "feat(BT-11): one")
    first = repo / ".tmp" / "first.md"
    first.write_text(build(repo, "BT-11", "--post-merge", "a step", "--notes", "root cause: x"), encoding="utf-8")
    again = build(repo, "BT-11", "--post-merge", "a step", prior=first)
    assert again == first.read_text(encoding="utf-8")
    assert again.rstrip().endswith("## Notes\nroot cause: x")


def test_risk_fires_on_one_way_path_from_all_changed_files_else_none(repo):
    commit(repo, "feat(BT-11): clean")
    assert field(build(repo, "BT-11"), "risk") == "[none]"
    commit(repo, "feat(BT-11): migration", ["db/migrations/001_init.sql"])
    commit(repo, "feat(BT-12): later, clean", ["src/app.py"])
    body = build(repo, "BT-12")
    assert field(body, "risk") == "[db-migration]", "risk covers every file in <base>..HEAD, not just the shipped slice"
    commit(repo, "ci(BT-12): pipeline", [".github/workflows/ci.yml"])
    assert field(build(repo, "BT-12"), "risk") == "[ci, db-migration]"


def test_risk_reads_project_one_way_paths_from_architecture(repo):
    arch = repo / ".memory" / "ARCHITECTURE.md"
    arch.parent.mkdir()
    arch.write_text("# A\n\n## One-way paths\n- `scripts/deploy_*.py` → `live-write`\n\n## Other\n", encoding="utf-8")
    commit(repo, "feat(BT-11): deploy", ["scripts/deploy_prod.py"])
    assert field(build(repo, "BT-11"), "risk") == "[live-write]"


def test_test_block_comes_from_suite_json_and_head_is_current(repo):
    c = commit(repo, "feat(BT-11): one")
    suite = write_suite(repo, "s.json", sha=c, cmd="make test", observed="9 passed")
    commit(repo, "release: prepare v2.0.0")
    r = run(repo, "build", "--slice", "BT-11", "--summary", "s", "--verdict", "PASS", "--audit-rounds", "1",
            "--base", "main", "--risk-paths", RISK_PATHS, "--suite-json", suite)
    assert r.returncode == 0, r.stderr
    assert field(r.stdout, "test") == f'{{cmd: "make test", observed: "9 passed", at: {c}}}'
    assert field(r.stdout, "head") == git(repo, "rev-parse", "HEAD") != c


def test_build_without_reusable_suite_exits_2_and_names_the_fix(repo):
    commit(repo, "feat(BT-11): one")
    r = run(repo, "build", "--slice", "BT-11", "--summary", "s", "--verdict", "PASS", "--audit-rounds", "1",
            "--base", "main", "--risk-paths", RISK_PATHS)
    assert r.returncode == 2 and "[NO-SUITE]" in r.stderr and not r.stdout


def test_out_writes_the_body_to_a_file(repo):
    commit(repo, "feat(BT-11): one")
    out = repo / ".tmp" / "body.md"
    body = build(repo, "BT-11", "--out", out)
    assert body == "" and out.read_text(encoding="utf-8").startswith("Closes #11.")


def build_raw(repo, *extra, suite=None, **kw):
    args = ["build", "--slice", "BT-11", "--summary", "s", "--verdict", "PASS", "--audit-rounds", "1",
            "--base", "main", "--risk-paths", kw.get("risk", RISK_PATHS), *extra]
    if suite is not None:
        args += ["--suite-json", suite]
    return run(repo, *args)


def assert_clean_error(r):
    assert r.returncode == 2 and r.stderr.startswith("[PR-BODY-ERROR]") and "Traceback" not in r.stderr and not r.stdout, r.stderr


def test_build_bad_suite_json_or_prior_file_is_a_clean_exit_2(repo):
    commit(repo, "feat(BT-11): one")
    assert_clean_error(build_raw(repo, suite=repo / ".tmp" / "missing.json"))
    garbage = repo / ".tmp" / "garbage.json"
    garbage.write_text("{not json", encoding="utf-8")
    assert_clean_error(build_raw(repo, suite=garbage))
    good = write_suite(repo, "good.json")
    assert_clean_error(build_raw(repo, "--prior-body-file", repo / ".tmp" / "nope.md", suite=good))


def test_build_suite_record_missing_a_field_is_a_clean_exit_2(repo):
    commit(repo, "feat(BT-11): one")
    sha = git(repo, "rev-parse", "HEAD")
    for rec in ({"head_sha": sha, "observed": "ok"}, {"head_sha": sha, "cmd": "t"}, {"cmd": "t", "observed": "ok"}):
        bad = repo / ".tmp" / "bad.json"
        bad.write_text(json.dumps(rec), encoding="utf-8")
        assert_clean_error(build_raw(repo, suite=bad))


def test_unparsed_prior_slice_line_warns_instead_of_silently_going_pending(repo):
    commit(repo, "feat(BT-11): first")
    prior = repo / ".tmp" / "prior.md"
    drifted = '  - {id: BT-11, summary: "drifted", audit_rounds: 2, verdict: PASS}'  # fields reordered
    prior.write_text(f"```stratos-pr\nfeature: BT-10\nslices:\n{drifted}\n```\n", encoding="utf-8")
    commit(repo, "feat(BT-12): second")
    r = build_raw(repo, "--prior-body-file", prior, suite=write_suite(repo))
    assert r.returncode == 0, r.stderr
    assert "[PR-BODY-WARN] unparsed prior slice line:" in r.stderr and "BT-11" in r.stderr


def test_missing_risk_paths_file_warns_that_risk_none_is_unverified(repo):
    commit(repo, "feat(BT-11): one")
    r = build_raw(repo, suite=write_suite(repo), risk=repo / "absent.md")
    assert r.returncode == 0, r.stderr
    assert "[PR-BODY-WARN] risk rules not found at" in r.stderr and "unverified" in r.stderr


def test_commit_scoped_to_the_parent_is_not_a_slice_or_closes_line(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "fix(BT-10): touches the parent itself")
    body = build(repo, "BT-11")
    assert [s[0] for s in slices(body)] == ["BT-11"]
    assert "Closes #10." not in body
    assert "Closes #10." in build(repo, "BT-11", "--close-parent")


def test_local_backend_ids_build_a_body_and_keep_prior_rows(repo, tmp_path):
    commit(repo, "feat(BT-LOCAL-a): first")
    commit(repo, "fix(BT-LOCAL-e): touches the epic itself")
    first = build(repo, "BT-LOCAL-a", "--epic", "BT-LOCAL-e", parent="BT-LOCAL-e")
    assert field(first, "features") == "[BT-LOCAL-e]" and "Closes" not in first  # a local issue has no number to close
    assert re.findall(r"^  - \{id: (\S+), parent: (\S+), ", block(first), re.M) == [("BT-LOCAL-a", "BT-LOCAL-e")]
    prior = tmp_path / "prior.md"
    prior.write_text(first, encoding="utf-8")
    commit(repo, "feat(BT-LOCAL-b): second")
    second = build(repo, "BT-LOCAL-b", "--epic", "BT-LOCAL-e", prior=prior, parent="BT-LOCAL-e")
    assert re.findall(r"^  - \{id: (\S+), parent: \S+, summary: \".*?\", verdict: (\w+)", block(second), re.M) == [
        ("BT-LOCAL-a", "PASS"), ("BT-LOCAL-b", "PASS")]
    assert field(second, "features") == "[BT-LOCAL-e]"
    bad = build_raw(repo, "--parent", "BT-LOCAL-", suite=write_suite(repo))
    assert_clean_error(bad)
    assert "--parent" in bad.stderr


def test_parent_differing_from_prior_feature_joins_features_without_a_warning(repo):
    commit(repo, "feat(BT-11): first")
    prior = repo / ".tmp" / "prior.md"
    prior.write_text("```stratos-pr\nfeature: BT-77\nslices:\n```\n", encoding="utf-8")
    r = build_raw(repo, "--prior-body-file", prior, "--parent", "BT-10", suite=write_suite(repo))
    assert r.returncode == 0, r.stderr
    assert "[PR-BODY-WARN]" not in r.stderr
    assert field(r.stdout, "features") == "[BT-077, BT-010]"


@pytest.mark.parametrize("bad", ["136", "BT-", "bt-10", "BT-10x", "BT-1 0", ""])
def test_parent_must_look_like_bt_n_else_clean_exit_2(repo, bad):
    commit(repo, "feat(BT-11): one")
    r = build_raw(repo, "--parent", bad, suite=write_suite(repo))
    assert_clean_error(r)
    assert "--parent" in r.stderr


def test_close_parent_when_the_slice_is_the_parent_emits_one_closes_line(repo):
    commit(repo, "feat(BT-10): the whole feature")
    body = build(repo, "BT-10", "--close-parent", parent="BT-10")
    assert body.count("Closes #10.") == 1
    assert body.startswith("Closes #10.\n\n```stratos-pr\n")


def test_close_parent_dedup_keeps_closes_order(repo):
    commit(repo, "feat(BT-8): first")
    prior = repo / ".tmp" / "prior.md"
    prior.write_text(build(repo, "BT-8", parent="BT-10"), encoding="utf-8")
    commit(repo, "feat(BT-10): the parent as its own slice")
    body = build(repo, "BT-10", "--close-parent", prior=prior, parent="BT-10")
    assert body.splitlines()[:3] == ["Closes #8.", "Closes #10.", ""]


# --- base resolution (B1) ---------------------------------------------------------------------

def build_no_base(repo, *extra):
    return run(repo, "build", "--slice", "BT-11", "--summary", "s", "--verdict", "PASS", "--audit-rounds", "1",
               "--risk-paths", RISK_PATHS, "--suite-json", write_suite(repo), *extra)


def set_remote_head(repo, branch, sha):
    git(repo, "update-ref", f"refs/remotes/origin/{branch}", sha)
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{branch}")


def test_base_defaults_to_the_remote_default_branch_on_a_develop_repo(develop_repo):
    set_remote_head(develop_repo, "develop", "develop")
    commit(develop_repo, "feat(BT-11): migration", ["db/migrations/001_init.sql"])
    r = build_no_base(develop_repo)
    assert r.returncode == 0, r.stderr
    assert field(r.stdout, "risk") == "[db-migration]", "risk must not silently become [none] on a non-main default"


def test_explicit_base_wins_over_the_remote_default_and_remote_default_over_main(repo):
    c1 = commit(repo, "feat(BT-11): migration", ["db/migrations/001_init.sql"])
    commit(repo, "feat(BT-12): later, clean", ["src/app.py"])
    set_remote_head(repo, "develop", c1)
    by_remote = build_no_base(repo)  # merge-base with origin/develop is c1, so the migration is outside <base>..HEAD
    assert by_remote.returncode == 0, by_remote.stderr
    assert field(by_remote.stdout, "risk") == "[none]"
    explicit = build_no_base(repo, "--base", "main")
    assert explicit.returncode == 0, explicit.stderr
    assert field(explicit.stdout, "risk") == "[db-migration]"


@pytest.mark.parametrize("default", ["main", "master"])
def test_base_falls_back_to_main_or_master_without_a_remote(tmp_path, default):
    repo = init_repo(tmp_path, default)
    commit(repo, "feat(BT-11): migration", ["db/migrations/001_init.sql"])
    r = build_no_base(repo)
    assert r.returncode == 0, r.stderr
    assert field(r.stdout, "risk") == "[db-migration]"


def test_unresolvable_base_fails_closed_and_names_the_fix(develop_repo):
    commit(develop_repo, "feat(BT-11): migration", ["db/migrations/001_init.sql"])
    r = build_no_base(develop_repo)
    assert_clean_error(r)
    assert "--base" in r.stderr
    fixed = build_no_base(develop_repo, "--base", "develop")
    assert fixed.returncode == 0, fixed.stderr
    assert field(fixed.stdout, "risk") == "[db-migration]"


def test_explicit_base_that_is_not_a_commit_fails_closed(repo):
    """A typo'd --base used to diff against nothing and report `risk: [none]` for a migration PR."""
    commit(repo, "feat(BT-11): migration", ["db/migrations/001_init.sql"])
    r = build_no_base(repo, "--base", "no-such-branch")
    assert_clean_error(r)
    assert "no-such-branch" in r.stderr and "--base" in r.stderr


# --- suite reuse (D3) -------------------------------------------------------------------------

def suite_out(repo):
    r = run(repo, "suite", "--dir", repo / ".tmp")
    return r.returncode, r.stdout


def test_suite_reused_on_exact_head_sha(repo):
    commit(repo, "feat(BT-11): one")
    write_suite(repo, cmd="pytest -q", observed="7 passed")
    rc, out = suite_out(repo)
    assert rc == 0
    assert json.loads(out) == {"cmd": "pytest -q", "observed": "7 passed", "head_sha": git(repo, "rev-parse", "HEAD")}


def test_suite_reused_across_release_only_commits(repo):
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, sha=c)
    commit(repo, "release: prepare v1.4.0")
    commit(repo, "release: prepare v1.4.1")
    rc, out = suite_out(repo)
    assert rc == 0 and json.loads(out)["head_sha"] == c


def test_suite_not_reused_when_any_other_commit_follows(repo):
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, sha=c)
    commit(repo, "release: prepare v1.4.0")
    commit(repo, "fix(BT-11): behaviour change")
    assert suite_out(repo) == (1, "")


def test_suite_not_reused_for_unknown_or_non_ancestor_sha(repo):
    commit(repo, "feat(BT-11): one")
    write_suite(repo, sha="deadbeef" * 5)
    assert suite_out(repo) == (1, "")
    git(repo, "checkout", "-q", "-b", "other", "main")
    other = commit(repo, "feat(BT-99): elsewhere")
    git(repo, "checkout", "-q", "feat/BT-10-x")
    commit(repo, "release: prepare v1.0.0")
    write_suite(repo, sha=other)
    assert suite_out(repo) == (1, "")


def test_suite_with_no_files_exits_1_silently(repo):
    assert suite_out(repo) == (1, "")


# --- suite reuse needs a clean tree (B2) ------------------------------------------------------

def dirty_tracked_readme(repo):
    (repo / "README.md").write_text("edited", encoding="utf-8")


def stage_readme(repo):
    dirty_tracked_readme(repo)
    git(repo, "add", "README.md")


def untracked_src(repo):
    (repo / "generated.txt").write_text("x", encoding="utf-8")


@pytest.mark.parametrize("dirty", [dirty_tracked_readme, stage_readme, untracked_src],
                         ids=["modified", "staged", "untracked"])
def test_suite_not_reused_when_the_tree_is_dirty_outside_the_ignored_dirs(repo, dirty):
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, sha=c)
    dirty(repo)
    assert suite_out(repo) == (1, "")


def test_suite_not_reused_across_a_release_commit_when_the_tree_is_dirty(repo):
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, sha=c)
    commit(repo, "release: prepare v1.4.0")
    untracked_src(repo)
    assert suite_out(repo) == (1, "")


def test_suite_not_reused_when_a_rename_moves_a_file_out_of_the_ignored_dirs(repo):
    commit(repo, "feat(BT-11): one", ["docs/a.md"])
    write_suite(repo)
    git(repo, "mv", "docs/a.md", "moved.md")
    assert suite_out(repo) == (1, "")


def test_suite_still_reused_when_only_memory_docs_and_tmp_drift(repo):
    c = commit(repo, "feat(BT-11): one", ["docs/prd.md", ".memory/notes.md"])
    write_suite(repo, sha=c)
    (repo / "docs" / "prd.md").write_text("edited", encoding="utf-8")  # tracked, modified
    (repo / ".memory" / "new.md").write_text("x", encoding="utf-8")  # untracked
    (repo / "docs" / "nightly").mkdir()
    (repo / "docs" / "nightly" / "n.md").write_text("x", encoding="utf-8")  # untracked dir
    (repo / ".tmp" / "scratch.log").write_text("x", encoding="utf-8")
    rc, out = suite_out(repo)
    assert rc == 0 and json.loads(out)["head_sha"] == c


def test_build_default_suite_lookup_exits_no_suite_on_a_dirty_tree(repo):
    commit(repo, "feat(BT-11): one")
    write_suite(repo)
    assert build_raw(repo).returncode == 0
    untracked_src(repo)
    r = build_raw(repo)
    assert r.returncode == 2 and "[NO-SUITE]" in r.stderr and not r.stdout


# --- BT-183: a scoped run is never "the suite"; the reason a record is not reusable is named ---------------------

SCOPED_CMDS = [
    "npx vitest run tests/ingestion/BT235_IngestionOfflineFallback.test.js tests/ingestion/BT164_StuttgartShootoutIngest.test.js",
    "python .agents/scripts/test_gate.py record -- python -m pytest -q tests/workflows tests/framework",
    "pytest tests/x.py::test_y", "pytest -k foo", "pytest -kfoo", "pytest -m slow", "pytest --ignore=tests/a",
    "pytest --last-failed", "vitest run --changed", "npx vitest run ingestion", "npm run test:ingestion",
    "pytest tests", "npm test -- src/lib", "bash -c 'npx vitest run src/lib'",
    "python -m unittest tests.test_x", "python -m unittest tests/test_x.py", "python -m unittest discover -k foo",
    "python -m unittest -k foo", "python -m unittest discover -s",
]
FULL_CMDS = [
    "pytest", "pytest -q", "python -m pytest -n 6 --dist worksteal", "python -m pytest -n auto -q -p no:cacheprovider",
    "bash scripts/check.sh", "npm test", "make test", "npx vitest run", "py -m pytest -q",
    "python .agents/scripts/test_gate.py record -- python -m pytest -q",
    "python .agents/scripts/test_gate.py record --suite BT-5 -- bash scripts/check.sh",
    "bash scripts/check.sh && python -m pytest tests/framework -q",
    "npm test && python .agents/scripts/validate_memory.py --path .memory",
    'bash -c "python -m pytest -q; bash scripts/check.sh"',
    "python -m unittest", "python -m unittest discover", "python3 -m unittest discover -v", "py -m unittest -q",
    "python -m unittest discover -s tests -p 'test_*.py' -t .",
    "python .agents/scripts/test_gate.py record --suite BT-5 -- python -m unittest discover -s tests",
]


def suite_run(repo):
    return run(repo, "suite", "--dir", repo / ".tmp")


@pytest.mark.parametrize("cmd", SCOPED_CMDS)
def test_scoped_records_are_not_reusable(repo, cmd):
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, sha=c, cmd=cmd)
    r = suite_run(repo)
    assert (r.returncode, r.stdout) == (1, "")
    assert "[NO-SUITE] scoped" in r.stderr


@pytest.mark.parametrize("cmd", FULL_CMDS)
def test_full_suite_commands_stay_reusable(repo, cmd):
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, sha=c, cmd=cmd)
    r = suite_run(repo)
    assert r.returncode == 0 and json.loads(r.stdout)["cmd"] == cmd


def load_pr_body():
    spec = importlib.util.spec_from_file_location("pr_body_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_quoting_round_trip_gives_the_same_verdict_at_record_and_read_time():
    import shlex
    pb = load_pr_body()
    full = ["bash", "-c", "python -m pytest -q; bash scripts/check.sh"]
    scoped = ["bash", "-c", "npx vitest run src/lib"]
    assert pb.is_scoped(shlex.join(full)) is False
    assert pb.is_scoped(shlex.join(scoped)) is True


def test_no_suite_reasons_none_head_moved_dirty_tree_scoped(repo):
    assert "[NO-SUITE] none" in suite_run(repo).stderr
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, sha=c)
    commit(repo, "fix(BT-11): behaviour change")
    assert "[NO-SUITE] head moved" in suite_run(repo).stderr
    write_suite(repo)  # a record at the current HEAD
    untracked_src(repo)
    assert "[NO-SUITE] dirty tree" in suite_run(repo).stderr


def test_build_rejects_a_scoped_suite_json(repo):
    c = commit(repo, "feat(BT-11): one")
    scoped = write_suite(repo, "scoped.json", sha=c, cmd="pytest tests/x.py")
    r = build_raw(repo, suite=scoped)
    assert_clean_error(r)
    assert "scoped" in r.stderr


def test_build_allows_scoped_suite_for_intermediate_slice(repo):
    c = commit(repo, "feat(BT-11): one")
    scoped = write_suite(repo, "scoped.json", sha=c, cmd="pytest tests/x.py")
    r = build_raw(repo, "--parent", "BT-10", suite=scoped)
    assert r.returncode == 0, r.stderr
    assert "pytest tests/x.py" in r.stdout


def test_suite_allows_scoped_when_flag_passed(repo):
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, "3d-suite-BT-11.json", sha=c, cmd="pytest tests/x.py")
    assert "[NO-SUITE] scoped" in suite_run(repo).stderr
    r = run(repo, "suite", "--allow-scoped")
    assert r.returncode == 0, r.stderr
    assert "pytest tests/x.py" in r.stdout


def test_build_no_suite_message_names_the_recorder(repo):
    commit(repo, "feat(BT-11): one")
    r = build_raw(repo)
    assert r.returncode == 2 and "[NO-SUITE]" in r.stderr
    assert "test_gate.py record --suite" in r.stderr and "none" in r.stderr


def test_suite_not_reused_across_a_docs_only_commit(repo):
    """Reuse is deliberately not widened: tests read docs/ and .memory/, so any new commit moves HEAD."""
    c = commit(repo, "feat(BT-11): one")
    write_suite(repo, sha=c)
    commit(repo, "docs(BT-11): notes", ["docs/notes.md"])
    assert suite_out(repo) == (1, "")


def test_pr_body_is_registered_like_contract_check():
    spec = importlib.util.spec_from_file_location("scaffold", REPO_ROOT / "src" / "scripts" / "scaffold.py")
    scaffold = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scaffold)
    placed = {rel for _, _, rel in scaffold.get_bundled_project_scripts(Path("proj"))}
    assert ".agents/scripts/pr_body.py" in placed, "scaffold must ship pr_body.py to .agents/scripts/"
    verify = (REPO_ROOT / "tests" / "runners" / "verify_scripts.py").read_text(encoding="utf-8")
    assert 'rel_str == "scripts/pr_body.py"' in verify and ".agents/scripts/pr_body.py" in verify


def write_backlog(repo, *rows):
    """Throwaway local-tracker store (the `<repo>/issues` branch, issues.py); each row is (id, labels[, parent])."""
    sys.path.insert(0, str(SCRIPT.parent))
    import issues
    files = {}
    for i, labels, *parent in rows:
        issue = {k: None for k in issues.FIELDS} | {
            "type": "issue", "id": i, "title": "t", "status": "planned", "blocked_by": [], "body": "", "comments": [],
            "labels": [l.strip() for l in labels.split(",")], "parent": parent[0] if parent else None}
        files[issues.path_of(issue)] = issues.render_issue(issue)
    cwd = Path.cwd()
    try:
        os.chdir(repo)
        ref = f"refs/heads/{issues.branch_name()}"
        old = issues.head(ref)
        assert issues.update_ref(ref, issues.commit([old] if old else [], None, files, "fixture"), old)
    finally:
        os.chdir(cwd)


def test_dropped_prior_row_is_kept_without_a_closes_line(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "feat(BT-12): deferred then dropped")
    prior = repo / ".tmp" / "prior.md"
    prior.write_text("```stratos-pr\nfeature: BT-10\nslices:\n"
                     '  - {id: BT-12, summary: "closed not planned", verdict: DROPPED, audit_rounds: 2}\n```\n',
                     encoding="utf-8")
    commit(repo, "feat(BT-13): third")
    body = build(repo, "BT-13", prior=prior)
    by_id = {s[0]: s for s in slices(body)}
    assert by_id["BT-12"][2] == "DROPPED"
    assert "Closes #13." in body and "Closes #12." not in body


@pytest.mark.parametrize("map_id", ["BT-007", "BT-7"])
def test_epic_scoped_commit_adds_no_slice_row(repo, map_id):
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc for the epic")
    write_backlog(repo, (map_id, "type:feature, tier:epic"), ("BT-11", "tier:slice"))
    body = build(repo, "BT-11")
    assert [s[0] for s in slices(body)] == ["BT-11"]
    assert "Closes #7." not in body


def test_epic_label_must_be_an_exact_token(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): not an epic")
    write_backlog(repo, ("BT-7", "tier:epic-ish, xtier:epic, tier:slice"))
    assert [s[0] for s in slices(build(repo, "BT-11"))] == ["BT-7", "BT-11"]


def test_without_a_backlog_map_epic_commits_stay_pending(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc")
    by_id = {s[0]: s for s in slices(build(repo, "BT-11"))}
    assert by_id["BT-7"][2] == "PENDING"


def test_shipped_slice_is_never_filtered_as_an_epic(repo):
    commit(repo, "feat(BT-11): first")
    write_backlog(repo, ("BT-11", "tier:epic"), ("BT-LOCAL-1", "tier:epic"))
    body = build(repo, "BT-11")
    assert [s[0] for s in slices(body)] == ["BT-11"] and "Closes #11." in body


def test_non_numeric_epic_ids_are_ignored_and_unreadable_map_fails_open(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc")
    write_backlog(repo, ("BT-LOCAL-1", "tier:epic"))
    assert [s[0] for s in slices(build(repo, "BT-11"))] == ["BT-7", "BT-11"]
    subprocess.run(["git", "branch", "-D", f"{repo.name}/issues"], cwd=repo, check=True, capture_output=True)
    assert [s[0] for s in slices(build(repo, "BT-11"))] == ["BT-7", "BT-11"]


# --- --epic: name the epics explicitly, for a clone or CI without .memory/BACKLOG_MAP.md -----------------------

def test_epic_flag_drops_epic_commits_without_a_backlog_map(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc for the epic")
    body = build(repo, "BT-11", "--epic", "BT-7")
    assert [s[0] for s in slices(body)] == ["BT-11"] and "Closes #7." not in body


def test_epic_flag_repeats_and_accepts_padded_ids(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc")
    commit(repo, "docs(BT-8): other epic doc")
    body = build(repo, "BT-11", "--epic", "BT-007", "--epic", "BT-8")
    assert [s[0] for s in slices(body)] == ["BT-11"]


def test_epic_flag_adds_to_the_backlog_epics(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc")
    commit(repo, "docs(BT-8): other epic doc")
    write_backlog(repo, ("BT-7", "tier:epic"))
    assert [s[0] for s in slices(build(repo, "BT-11", "--epic", "BT-8"))] == ["BT-11"]


def test_epic_flag_never_filters_the_shipped_slice(repo):
    commit(repo, "feat(BT-11): first")
    body = build(repo, "BT-11", "--epic", "BT-11")
    assert [s[0] for s in slices(body)] == ["BT-11"] and "Closes #11." in body


def test_epic_flag_rejects_a_malformed_id_cleanly(repo):
    commit(repo, "feat(BT-11): one")
    suite = write_suite(repo, "s.json")
    r = build_raw(repo, "--epic", "oops", suite=suite)
    assert_clean_error(r)
    assert "--epic" in r.stderr


# --- BT-191: several epics per PR (`features:`, per-slice `parent:`, repeatable `--close`) --------------------

def two_epic_prior(repo):
    """Ship BT-11 (epic BT-10), then BT-21 (epic BT-20) on top of it; return (path of the 2nd body, its text)."""
    commit(repo, "feat(BT-11): first")
    first = repo / ".tmp" / "first.md"
    first.write_text(build(repo, "BT-11", parent="BT-10"), encoding="utf-8")
    commit(repo, "feat(BT-21): second")
    second = repo / ".tmp" / "second.md"
    text = build(repo, "BT-21", prior=first, parent="BT-20")
    second.write_text(text, encoding="utf-8")
    return second, text


def test_two_epics_accumulate_in_features_with_per_slice_parents(repo):
    _, body = two_epic_prior(repo)
    assert field(body, "features") == "[BT-010, BT-020]"
    assert slice_parents(body) == {"BT-11": "BT-010", "BT-21": "BT-020"}
    assert body.startswith("Closes #11.\nCloses #21.\n\n")
    assert "Closes #10." not in body and "Closes #20." not in body


def test_close_is_repeatable_ordered_after_slice_lines_and_deduped(repo):
    prior, _ = two_epic_prior(repo)
    body = build(repo, "BT-21", "--close", "BT-10", "--close", "BT-20", "--close", "BT-11", prior=prior, parent="BT-20")
    assert body.splitlines()[:5] == ["Closes #11.", "Closes #21.", "Closes #10.", "Closes #20.", ""]
    only_parent = build(repo, "BT-21", "--close-parent", prior=prior, parent="BT-20")
    assert only_parent.splitlines()[:4] == ["Closes #11.", "Closes #21.", "Closes #20.", ""]


def test_commits_scoped_to_any_feature_epic_are_not_slices(repo):
    prior, _ = two_epic_prior(repo)
    commit(repo, "fix(BT-10): touches epic one")
    commit(repo, "docs(BT-20): touches epic two")
    body = build(repo, "BT-21", prior=prior, parent="BT-20")
    assert [s[0] for s in slices(body)] == ["BT-11", "BT-21"]
    assert "Closes #10." not in body and "Closes #20." not in body


def test_shipped_slice_equal_to_a_feature_epic_is_never_filtered(repo):
    prior, _ = two_epic_prior(repo)
    commit(repo, "feat(BT-20): the epic as its own slice")
    body = build(repo, "BT-20", prior=prior, parent="BT-20")
    assert [s[0] for s in slices(body)] == ["BT-11", "BT-20", "BT-21"]


LEGACY_PRIOR = ("```stratos-pr\nfeature: BT-10\nhead: abc\nslices:\n"
                '  - {id: BT-11, summary: "one", verdict: PASS, audit_rounds: 1}\n```\n')


def test_legacy_single_feature_prior_upgrades_and_the_rebuild_is_idempotent(repo):
    commit(repo, "feat(BT-11): one")
    commit(repo, "feat(BT-21): two")
    legacy = repo / ".tmp" / "legacy.md"
    legacy.write_text(LEGACY_PRIOR, encoding="utf-8")
    body = build(repo, "BT-21", prior=legacy, parent="BT-20")
    assert field(body, "features") == "[BT-010, BT-020]"
    assert slice_parents(body) == {"BT-11": "BT-010", "BT-21": "BT-020"}
    upgraded = repo / ".tmp" / "upgraded.md"
    upgraded.write_text(body, encoding="utf-8")
    assert build(repo, "BT-21", prior=upgraded, parent="BT-20") == body


def test_legacy_single_feature_prior_without_a_parent_flag_keeps_its_feature(repo):
    commit(repo, "feat(BT-11): one")
    legacy = repo / ".tmp" / "legacy.md"
    legacy.write_text(LEGACY_PRIOR, encoding="utf-8")
    r = build_raw(repo, "--prior-body-file", legacy, suite=write_suite(repo))
    assert r.returncode == 0, r.stderr
    assert field(r.stdout, "features") == "[BT-010]"


@pytest.mark.parametrize("bad", ["oops", "10", "BT-", "bt-10", ""])
def test_close_must_look_like_bt_n_else_clean_exit_2(repo, bad):
    commit(repo, "feat(BT-11): one")
    r = build_raw(repo, "--close", bad, suite=write_suite(repo))
    assert_clean_error(r)
    assert "--close" in r.stderr


def test_pending_row_parent_comes_from_the_backlog_parent_column(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "feat(BT-12): has a parent")
    commit(repo, "feat(BT-13): no parent")
    write_backlog(repo, ("BT-012", "tier:slice", "BT-030"), ("BT-013", "tier:slice"))
    body = build(repo, "BT-11")
    assert slice_parents(body) == {"BT-11": "BT-010", "BT-12": "BT-030", "BT-13": None}
    assert field(body, "features") == "[BT-010, BT-030]"


def test_standalone_slice_with_no_parent_and_no_prior_is_its_own_feature(repo):
    commit(repo, "feat(BT-11): solo")
    r = build_raw(repo, suite=write_suite(repo))
    assert r.returncode == 0, r.stderr
    assert field(r.stdout, "features") == "[BT-011]" and slice_parents(r.stdout) == {"BT-11": None}


# --- BT-191: `unit` resolves the ship unit (D1) ---------------------------------------------------------------

NONE = "—"


def unit(repo, *args):
    return run(repo, "unit", *args)


def unit_ok(repo, *args):
    r = unit(repo, *args)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def assert_unit_error(r):
    assert r.returncode == 2 and r.stderr.startswith("[SHIP-UNIT-ERROR]") and "Traceback" not in r.stderr and not r.stdout, r.stderr


@pytest.mark.parametrize("milestone,parent,parent_ms,unit_key,kind", [
    ("v1.2.5", "BT-51", None, "v1.2", "release"),
    ("v1.2.0", "BT-51", None, "v1.2", "release"),
    (NONE, "BT-51", "v1.3.0", "v1.3", "release"),   # a milestone-less child inherits its epic's release
    ("", "BT-51", "v1.3.0", "v1.3", "release"),
    ("-", "BT-51", "v1.3.0", "v1.3", "release"),
    ("v1.2.5", "BT-51", "v1.9.0", "v1.2", "release"),  # own milestone wins over the epic's
    (NONE, "BT-51", NONE, "BT-051", "epic"),
    (NONE, "BT-51", None, "BT-051", "epic"),
    ("v1.2.5", NONE, None, "BT-070", "issue"),     # a standalone issue keeps its own unit even with a milestone
    (NONE, NONE, None, "BT-070", "issue"),
    ("v1.2.5", None, "v1.2.0", "BT-070", "issue"),
])
def test_unit_resolution_table(repo, milestone, parent, parent_ms, unit_key, kind):
    args = ["--slice", "BT-070", "--milestone", milestone]
    if parent is not None:
        args += ["--parent", parent]
    if parent_ms is not None:
        args += ["--parent-milestone", parent_ms]
    out = unit_ok(repo, *args)
    assert (out["unit"], out["kind"]) == (unit_key, kind)


def test_unit_globs_put_the_legacy_epic_glob_first(repo):
    out = unit_ok(repo, "--slice", "BT-70", "--milestone", "v1.2.5", "--parent", "BT-51")
    assert out["globs"] == ["*/BT-051-*", "*/v1.2-*"]
    assert unit_ok(repo, "--slice", "BT-70", "--milestone", NONE, "--parent", "BT-51")["globs"] == ["*/BT-051-*"]
    assert unit_ok(repo, "--slice", "BT-70", "--milestone", "v1.2.5")["globs"] == ["*/BT-070-*"]


def test_unit_epic_flag_uses_its_own_milestone_else_its_own_id(repo):
    assert unit_ok(repo, "--slice", "BT-51", "--epic", "--milestone", "v1.2.0")["unit"] == "v1.2"
    child = unit_ok(repo, "--slice", "BT-70", "--milestone", NONE, "--parent", "BT-51")
    bare = unit_ok(repo, "--slice", "BT-51", "--epic", "--milestone", NONE)
    assert bare["unit"] == "BT-051" and bare["kind"] == "epic" and bare["unit"] == child["unit"]


def test_unit_flags_only_an_epic_slice_with_no_release_milestone(repo):
    assert unit_ok(repo, "--slice", "BT-70", "--milestone", NONE, "--parent", "BT-51")["needs_milestone"] is True
    for args in (["--milestone", "v1.2.5", "--parent", "BT-51"],
                 ["--milestone", NONE, "--parent", "BT-51", "--parent-milestone", "v1.2.0"],
                 ["--milestone", NONE]):
        assert "needs_milestone" not in unit_ok(repo, "--slice", "BT-70", *args)
    assert "needs_milestone" not in unit_ok(repo, "--slice", "BT-51", "--epic", "--milestone", NONE)


def test_epics_of_one_release_share_a_unit_and_v1_2_is_not_v1_20(repo):
    a = unit_ok(repo, "--slice", "BT-51", "--epic", "--milestone", "v1.2.5")
    b = unit_ok(repo, "--slice", "BT-204", "--epic", "--milestone", "v1.2.6")
    assert a["unit"] == b["unit"] == "v1.2"
    assert unit_ok(repo, "--slice", "BT-70", "--milestone", "v1.2.9", "--parent", "BT-51")["unit"] == "v1.2"
    assert unit_ok(repo, "--slice", "BT-71", "--milestone", "v1.20.1", "--parent", "BT-51")["unit"] == "v1.20"


BASE_UNIT = ["--slice", "BT-70", "--milestone", "v1.2.5", "--parent", "BT-51"]


@pytest.mark.parametrize("args", [
    ["--slice", "BT-70", "--milestone", "1.2.3"],
    ["--slice", "BT-70", "--milestone", "v1.2"],
    ["--slice", "BT-70", "--milestone", "v1.2.x"],
    ["--slice", "BT-70", "--milestone", "v1.2.3-rc1"],
    [*BASE_UNIT, "--parent-milestone", "v1.2"],
    ["--slice", "BT-70", "--milestone", "v1.2.5", "--parent", "51"],
    ["--slice", "BT-70", "--milestone", "v1.2.5", "--parent", "BT-"],
    [*BASE_UNIT, "--type", "Feat"],
    [*BASE_UNIT, "--type", "f1"],
    ["--slice", "70", "--milestone", "v1.2.5"],
], ids=str)
def test_unit_rejects_malformed_inputs_cleanly(repo, args):
    assert_unit_error(unit(repo, *args))


def test_unit_branch_name_from_type_and_slug(repo):
    out = unit_ok(repo, *BASE_UNIT, "--type", "fix", "--slug", "Offline Sync: v2!")
    assert out["branch"] == "fix/v1.2-offline-sync-v2"
    default_type = unit_ok(repo, "--slice", "BT-70", "--milestone", NONE, "--parent", "BT-51", "--slug", "Epic name")
    assert default_type["branch"] == "feat/BT-051-epic-name"
    long = unit_ok(repo, "--slice", "BT-70", "--milestone", NONE, "--slug", "word " * 20)
    assert len(long["branch"].split("BT-070-", 1)[1]) <= 40 and not long["branch"].endswith("-")


def test_unit_empty_slug_after_slugify_is_an_error(repo):
    assert_unit_error(unit(repo, "--slice", "BT-70", "--milestone", NONE, "--slug", "!!!"))
    assert "branch" not in unit_ok(repo, "--slice", "BT-70", "--milestone", NONE)


@pytest.mark.parametrize("branch,ok", [
    ("feat/v1.2-x", True),
    ("origin/feat/v1.2-x", True),
    ("feat/BT-051-x", True),          # a mid-flight per-epic branch stays valid for its own epic
    ("feat/BT-204-x", False),
    ("feat/v1.20-x", False),
    ("main", False),
])
def test_unit_branch_ok(repo, branch, ok):
    assert unit_ok(repo, *BASE_UNIT, "--branch", branch)["branch_ok"] is ok


def test_unit_branch_ok_rejects_a_branch_of_a_longer_local_id(repo):
    write_backlog(repo, ("BT-LOCAL-login", "tier:slice"), ("BT-LOCAL-login-form", "tier:slice"))
    args = ["--slice", "BT-LOCAL-login", "--milestone", NONE]
    assert unit_ok(repo, *args, "--branch", "feature/BT-LOCAL-login-x")["branch_ok"] is True
    assert unit_ok(repo, *args, "--branch", "origin/feature/BT-LOCAL-login-form-x")["branch_ok"] is False
    assert unit_ok(repo, "--slice", "BT-LOCAL-login-form", "--milestone", NONE,
                   "--branch", "feature/BT-LOCAL-login-form-x")["branch_ok"] is True


def test_unit_branch_ok_guards_the_parent_epics_glob_and_fails_open_without_a_store(repo):
    args = ["--slice", "BT-LOCAL-s", "--parent", "BT-LOCAL-auth", "--milestone", NONE, "--branch"]
    assert unit_ok(repo, *args, "feature/BT-LOCAL-auth-v2-x")["branch_ok"] is True  # no store: the glob alone
    write_backlog(repo, ("BT-LOCAL-auth", "tier:epic"), ("BT-LOCAL-auth-v2", "tier:epic"),
                  ("BT-LOCAL-s", "tier:slice", "BT-LOCAL-auth"))
    assert unit_ok(repo, *args, "feature/BT-LOCAL-auth-v2-x")["branch_ok"] is False
    assert unit_ok(repo, *args, "feature/BT-LOCAL-auth-x")["branch_ok"] is True


def test_unit_smoke_matches_the_plan(repo):
    out = unit_ok(repo, "--slice", "BT-070", "--milestone", "v1.2.5", "--parent", "BT-051", "--type", "feat",
                  "--slug", "Offline sync", "--branch", "feat/BT-051-old")
    assert (out["unit"], out["branch"], out["branch_ok"]) == ("v1.2", "feat/v1.2-offline-sync", True)


def test_resolve_unit_is_importable_and_pure():
    pb = load_pr_body()  # puts the scripts dir on sys.path
    from _tracker_common import resolve_unit
    assert resolve_unit("BT-51", "v1.2.5", "BT-12")["unit"] == "v1.2"
    assert resolve_unit("BT-51", None, "BT-12", "v1.4.0")["unit"] == "v1.4"
    assert resolve_unit("BT-51", "—", None, epic=True)["unit"] == "BT-051"
    assert pb.slugify("Offline Sync: v2!") == "offline-sync-v2"
    with pytest.raises(ValueError):
        resolve_unit("BT-51", "1.2", "BT-12")


def test_epic_ids_are_padded_and_padding_variants_collapse(repo):
    commit(repo, "feat(BT-11): first")
    prior = repo / ".tmp" / "prior.md"
    prior.write_text("```stratos-pr\nfeature: BT-10\nslices:\n```\n", encoding="utf-8")
    r = build_raw(repo, "--prior-body-file", prior, "--parent", "BT-010", "--close", "BT-10", suite=write_suite(repo))
    assert r.returncode == 0, r.stderr
    assert field(r.stdout, "features") == "[BT-010]" and slice_parents(r.stdout) == {"BT-11": "BT-010"}
    assert r.stdout.splitlines()[:3] == ["Closes #11.", "Closes #10.", ""]


# --- BT-202: the `audit:` findings line ---------------------------------------------------------

AUDIT = {"spec_r1": 2, "spec_final": 0, "std_hard": 1, "std_judg": 3, "phase1": "trigger:size", "std_tier": "small", "input": "lean"}

# Frozen copy of the pre-BT-202 reader (SLICE_RE and parse_prior): old vendored pr_body.py copies must keep reading new bodies.
OLD_STR = r'"(?:[^"\\]|\\.)*"'
OLD_SLICE_RE = re.compile(rf"\{{id: (BT-\d+), (?:parent: (BT-\d+), )?summary: ({OLD_STR}|[^,}}]*), verdict: (\w+), audit_rounds: (\d+)\}}")


def old_parse_prior(pb, text):
    m = re.search(r"```stratos-pr\n(.*?)\n```", text, re.S)
    blk = m.group(1) if m else ""
    legacy = re.search(r"^feature: (BT-\d+)", blk, re.M)
    feats = re.search(r"^features: \[(.*)\]$", blk, re.M)
    features = ([f for f in re.split(r"\s*,\s*", feats.group(1).strip()) if pb.PARENT_RE.fullmatch(f)] if feats
                else [legacy.group(1)] if legacy else [])
    row_default = legacy.group(1) if legacy and not feats else pb.NO_PARENT
    prior, unparsed = {}, []
    for s in OLD_SLICE_RE.findall(blk):
        row_parent = s[1] or row_default
        prior[int(s[0][3:])] = (s[0], pb.NO_PARENT if row_parent == pb.NO_PARENT else pb.canon(row_parent), *s[2:])
    for line in blk.splitlines():
        if line.startswith("  - {id:") and not OLD_SLICE_RE.search(line):
            unparsed.append(line)
    lists = {}
    for name in ("post_merge", "deviations"):
        f = re.search(rf"^{name}: (\[.*\])$", blk, re.M)
        lists[name] = json.loads(f.group(1)) if f else []
    return features, prior, lists, unparsed


def audit_of(body):
    return json.loads(field(body, "audit"))


def audit_run(repo, payload, *extra):
    return build_raw(repo, "--audit-json", payload if isinstance(payload, str) else json.dumps(payload), *extra,
                     suite=write_suite(repo))


def test_audit_entry_is_written_as_a_top_level_line_keyed_by_slice_id(repo):
    commit(repo, "feat(BT-11): one")
    body = build(repo, "BT-11", "--audit-json", json.dumps(AUDIT))
    assert audit_of(body) == {"BT-11": AUDIT}
    assert [s[0] for s in slices(body)] == ["BT-11"] and slices(body)[0][3] == "1"


def test_the_watch_count_round_trips_next_to_the_other_findings(repo):
    commit(repo, "feat(BT-11): one")
    first = repo / ".tmp" / "p1.md"
    first.write_text(build(repo, "BT-11", "--audit-json", json.dumps({**AUDIT, "watch": 3})), encoding="utf-8")
    assert audit_of(first.read_text(encoding="utf-8")) == {"BT-11": {**AUDIT, "watch": 3}}
    assert build(repo, "BT-11", prior=first) == first.read_text(encoding="utf-8")  # a rebuild without the flag keeps it


def test_a_missing_audit_field_stays_absent_never_zero(repo):
    commit(repo, "feat(BT-11): one")
    assert audit_of(build(repo, "BT-11", "--audit-json", json.dumps({"spec_r1": 1}))) == {"BT-11": {"spec_r1": 1}}


def test_a_body_without_audit_data_has_no_audit_line(repo):
    commit(repo, "feat(BT-11): one")
    assert "audit:" not in build(repo, "BT-11")


def test_audit_entries_union_across_slices_and_survive_a_rebuild_without_the_flag(repo):
    commit(repo, "feat(BT-11): one")
    p1 = repo / ".tmp" / "p1.md"
    p1.write_text(build(repo, "BT-11", "--audit-json", json.dumps(AUDIT)), encoding="utf-8")
    commit(repo, "feat(BT-12): two")
    p2 = repo / ".tmp" / "p2.md"
    second = {"spec_r1": 0, "std_hard": 4}
    p2.write_text(build(repo, "BT-12", "--audit-json", json.dumps(second), prior=p1), encoding="utf-8")
    assert audit_of(p2.read_text(encoding="utf-8")) == {"BT-11": AUDIT, "BT-12": second}
    # 4a step 8 rebuilds the body with no audit flag: the entries and the whole body stay identical
    assert build(repo, "BT-12", prior=p2) == p2.read_text(encoding="utf-8")


def test_the_fresh_audit_flag_replaces_that_slices_prior_entry_only(repo):
    commit(repo, "feat(BT-11): one")
    commit(repo, "feat(BT-12): two")
    p1 = repo / ".tmp" / "p1.md"
    p1.write_text(build(repo, "BT-11", "--audit-json", json.dumps(AUDIT)), encoding="utf-8")
    body = build(repo, "BT-12", "--audit-json", json.dumps({"std_hard": 9}), prior=p1)
    again = repo / ".tmp" / "again.md"
    again.write_text(body, encoding="utf-8")
    body = build(repo, "BT-11", "--audit-json", json.dumps({"spec_r1": 5}), prior=again)
    assert audit_of(body) == {"BT-11": {"spec_r1": 5}, "BT-12": {"std_hard": 9}}


def test_audit_file_equals_audit_json(repo):
    commit(repo, "feat(BT-11): one")
    f = repo / ".tmp" / "audit.json"
    f.write_text(json.dumps(AUDIT), encoding="utf-8")
    assert audit_of(build(repo, "BT-11", "--audit-file", f)) == {"BT-11": AUDIT}


@pytest.mark.parametrize("payload", [
    "not json", "[1]", '{"spec_r1": "2"}', '{"spec_r1": -1}', '{"spec_r1": true}', '{"surprise": 1}', '{"watch": -1}', '{"watch": "3"}',
    '{"watch_r1": -1}', '{"watch_r1": true}', '{"watch_r1": "1"}', '{"watch_r1": 1.5}',
    '{"std_hard_r1": -1}', '{"std_hard_r1": false}', '{"std_judg_r1": -1}', '{"std_judg_r1": true}',
    '{"spec": 0}', '{"input": "medium"}', '{"phase1": 3}', '{"phase1": true}', '{"phase1": ""}',
    '{"phase1": "audit-only"}', '{"phase1": "PASS|FAIL"}', '{"phase1": "flash"}', '{"phase1": "sonnet"}', '{"phase1": "skip"}',
    '{"phase1": "trigger:"}', '{"phase1": "trigger:AFK"}', '{"phase1": "trigger:bad space"}', '{"phase1": "trigger:afk\\n"}',
    '{"std_tier": ""}', '{"std_tier": true}', '{"std_tier": 1}', '{"std_tier": "small|default"}',
    '{"std_tier": "audit-only"}', '{"std_tier": "flash"}', '{"std_tier": "sonnet"}', '{"std_tier": "skip"}',
])
def test_a_bad_audit_payload_is_a_clean_exit_2(repo, payload):
    commit(repo, "feat(BT-11): one")
    assert_clean_error(audit_run(repo, payload))


def test_validate_audit_payload_exported_from_tracker_common():
    pb = load_pr_body()
    tc = sys.modules["_tracker_common"]
    assert set(tc.AUDIT_COUNTS) == {"spec_r1", "spec_final", "std_hard", "std_judg", "watch", "watch_r1", "std_hard_r1", "std_judg_r1"}
    assert tc.AUDIT_INPUTS == ("lean", "full")
    assert pb.AUDIT_COUNTS is tc.AUDIT_COUNTS
    assert pb.AUDIT_INPUTS is tc.AUDIT_INPUTS
    assert pb.validate_audit_payload is tc.validate_audit_payload
    sample = {"spec_r1": 1, "watch_r1": 2, "std_hard_r1": 0, "std_judg_r1": 3, "phase1": "trigger:afk", "std_tier": "small", "input": "lean"}
    assert tc.validate_audit_payload(sample) == sample
    for bad in (
        {"phase1": "audit-only"}, {"phase1": "flash"}, {"std_tier": "sonnet"}, {"std_tier": "skip"},
        {"watch_r1": -1}, {"std_hard_r1": True}, {"std_judg_r1": "0"}, {"unknown": 1}, ["not", "dict"],
    ):
        with pytest.raises(ValueError):
            tc.validate_audit_payload(bad)


def test_r1_counts_round_trip_and_survive_rebuild(repo):
    commit(repo, "feat(BT-11): one")
    entry = {**AUDIT, "watch": 1, "watch_r1": 4, "std_hard_r1": 2, "std_judg_r1": 5}
    first = repo / ".tmp" / "p1_r1.md"
    first.write_text(build(repo, "BT-11", "--audit-json", json.dumps(entry)), encoding="utf-8")
    assert audit_of(first.read_text(encoding="utf-8")) == {"BT-11": entry}
    assert build(repo, "BT-11", prior=first) == first.read_text(encoding="utf-8")


@pytest.mark.parametrize("fields", [
    {"phase1": "bypass"},
    {"phase1": "trigger:afk", "std_tier": "small"},
    {"phase1": "trigger:security", "std_tier": "default"},
    {"phase1": "trigger:prd8"},
    {"phase1": "trigger:a_b-1:2"},
])
def test_valid_phase1_and_std_tier_values_accepted(repo, fields):
    commit(repo, "feat(BT-11): one")
    body = build(repo, "BT-11", "--audit-json", json.dumps(fields))
    assert audit_of(body) == {"BT-11": fields}


def test_prior_body_file_preserves_legacy_audit_entries_unmodified(repo):
    commit(repo, "feat(BT-11): one")
    commit(repo, "feat(BT-12): two")
    commit(repo, "feat(BT-13): three")
    legacy_audit = {
        "BT-11": {"spec_r1": 1, "std_hard": 0, "phase1": "audit-only", "std_tier": "flash", "input": "lean"},
        "BT-12": {"phase1": "skip", "std_tier": "sonnet"},
    }
    prior = repo / ".tmp" / "prior_legacy.md"
    prior.write_text(
        "```stratos-pr\nfeatures: [BT-010]\nslices:\n"
        '  - {id: BT-11, parent: BT-010, summary: "one", verdict: PASS, audit_rounds: 1}\n'
        '  - {id: BT-12, parent: BT-010, summary: "two", verdict: SKIP, audit_rounds: 0}\n'
        f"audit: {json.dumps(legacy_audit)}\n```\n",
        encoding="utf-8",
    )
    rebuilt_only = build(repo, "BT-12", prior=prior, verdict="SKIP", rounds=0, summary="two")
    assert audit_of(rebuilt_only) == legacy_audit
    new_entry = {"spec_r1": 0, "spec_final": 0, "watch_r1": 1, "watch": 0, "phase1": "trigger:afk", "std_tier": "small", "input": "lean"}
    bt13_file = repo / ".tmp" / "bt13.json"
    bt13_file.write_text(json.dumps(new_entry), encoding="utf-8")
    with_new = build(repo, "BT-13", "--audit-file", bt13_file, prior=prior, summary="three")
    assert audit_of(with_new) == {**legacy_audit, "BT-13": new_entry}


def test_audit_json_and_audit_file_together_or_a_missing_file_are_a_clean_exit_2(repo):
    commit(repo, "feat(BT-11): one")
    f = repo / ".tmp" / "audit.json"
    f.write_text(json.dumps(AUDIT), encoding="utf-8")
    assert_clean_error(audit_run(repo, AUDIT, "--audit-file", f))
    suite = write_suite(repo)
    r = build_raw(repo, "--audit-file", repo / ".tmp" / "missing.json", suite=suite)
    assert_clean_error(r)


def test_pre_bt_202_readers_still_read_a_body_with_an_audit_line(repo, capsys):
    pb = load_pr_body()
    commit(repo, "feat(BT-11): one")
    commit(repo, "feat(BT-12): two")
    p1 = repo / ".tmp" / "p1.md"
    p1.write_text(build(repo, "BT-11", "--post-merge", "step", "--audit-json", json.dumps(AUDIT)), encoding="utf-8")
    body = build(repo, "BT-12", "--audit-json", json.dumps({"std_hard": 1}), prior=p1)
    assert field(body, "audit")
    rows = [ln for ln in block(body).splitlines() if ln.startswith("  - {id:")]
    assert rows and all(OLD_SLICE_RE.search(ln) for ln in rows)  # no PENDING reversion by an old reader
    features, prior, lists, unparsed = old_parse_prior(pb, body)
    assert unparsed == [] and sorted(prior) == [11, 12] and prior[11][3] == "PASS"
    assert lists["post_merge"] == ["step"]
    assert features == pb.parse_prior(body)[0] and prior == pb.parse_prior(body)[1]


def test_a_malformed_prior_audit_line_warns_and_keeps_the_rest(repo):
    commit(repo, "feat(BT-11): one")
    prior = repo / ".tmp" / "prior.md"
    prior.write_text("```stratos-pr\nfeatures: [BT-010]\nslices:\n  - {id: BT-11, parent: BT-010, summary: \"x\", "
                     "verdict: PASS, audit_rounds: 1}\npost_merge: [\"keep\"]\naudit: {oops\n```\n", encoding="utf-8")
    r = build_raw(repo, "--prior-body-file", prior, "--parent", "BT-10", suite=write_suite(repo))
    assert r.returncode == 0 and "[PR-BODY-WARN]" in r.stderr and "audit" in r.stderr
    assert json.loads(field(r.stdout, "post_merge")) == ["keep"] and "audit:" not in r.stdout


# --- tracker: github: epic detection and parents come from GitHub, and fail closed (BT-195) -----------------

def _load_pr_body():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("pr_body_gh_mode", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _node(num, tags, parent=None):
    return {"number": num, "state": "OPEN", "milestone": None, "labels": {"nodes": [{"name": t} for t in tags]},
            "parent": {"number": parent, "state": "OPEN", "milestone": None, "labels": {"nodes": []}} if parent else None,
            "blockedBy": {"nodes": []}}


def _tracker(repo, key):
    (repo / ".memory").mkdir(exist_ok=True)
    (repo / ".memory" / "ARCHITECTURE.md").write_text(f"---\ntype: architecture\ntracker: {key}\nversion: \"1.0.0\"\n---\n", encoding="utf-8")


def _build_in_process(mod, repo, capsys, slice_id, *extra):
    suite = write_suite(repo, f"3d-suite-{slice_id}.json")
    code = mod.main(["build", "--slice", slice_id, "--summary", "did a thing", "--verdict", "PASS", "--audit-rounds", "1",
                     "--base", "main", "--risk-paths", str(RISK_PATHS), "--suite-json", str(suite), "--parent", "BT-10", *extra])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_github_mode_reads_epics_and_parents_from_github_with_no_map(repo, monkeypatch, capsys):
    mod = _load_pr_body()
    import reconcile
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc for the epic")
    commit(repo, "feat(BT-12): pending sibling")
    _tracker(repo, "github")
    asked = []
    monkeypatch.chdir(repo)
    monkeypatch.setattr(reconcile, "fetch_nodes", lambda nums, comments=False, edges=False: asked.append(sorted(nums)) or {
        7: _node(7, ["tier:epic", "status:in progress"]), 11: _node(11, ["tier:slice"], parent=7),
        12: _node(12, ["tier:slice"], parent=9)})
    code, out, err = _build_in_process(mod, repo, capsys, "BT-11")
    assert code == 0, err
    assert [s[0] for s in slices(out)] == ["BT-11", "BT-12"] and "Closes #7." not in out
    assert slice_parents(out)["BT-12"] == "BT-009"
    assert asked == [[7, 11, 12]], "one batched fetch for every commit-scoped id"
    assert not (repo / ".memory" / "BACKLOG_MAP.md").exists()


def test_github_mode_fails_closed_when_github_is_unreachable(repo, monkeypatch, capsys):
    mod = _load_pr_body()
    import reconcile
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc for the epic")
    _tracker(repo, "github")
    monkeypatch.chdir(repo)

    def down(nums, comments=False, edges=False):
        raise reconcile.GhError("gh api graphql failed after 4 attempts: HTTP 502")
    monkeypatch.setattr(reconcile, "fetch_nodes", down)
    code, out, err = _build_in_process(mod, repo, capsys, "BT-11")
    assert code == 2 and out == "" and "[PR-BODY-ERROR]" in err and "HTTP 502" in err


def test_local_tracker_still_fails_open_and_never_asks_github(repo, monkeypatch, capsys):
    mod = _load_pr_body()
    import reconcile
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc")
    _tracker(repo, "local")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(reconcile, "fetch_nodes", lambda *a, **k: pytest.fail("local mode must not ask GitHub"))
    code, out, err = _build_in_process(mod, repo, capsys, "BT-11")
    assert code == 0 and {s[0]: s[2] for s in slices(out)}["BT-7"] == "PENDING"


def test_github_mode_still_honors_the_epic_flag(repo, monkeypatch, capsys):
    mod = _load_pr_body()
    import reconcile
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc")
    _tracker(repo, "github")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(reconcile, "fetch_nodes", lambda nums, comments=False, edges=False: {
        7: _node(7, ["tier:slice"]), 11: _node(11, ["tier:slice"])})
    code, out, err = _build_in_process(mod, repo, capsys, "BT-11", "--epic", "BT-7")
    assert code == 0 and [s[0] for s in slices(out)] == ["BT-11"]


def test_an_unknown_tracker_value_is_an_error_not_a_local_guess(repo, monkeypatch, capsys):
    mod = _load_pr_body()
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-7): plan doc")
    _tracker(repo, "gitlab")
    monkeypatch.chdir(repo)
    code, out, err = _build_in_process(mod, repo, capsys, "BT-11")
    assert code == 2 and out == "" and "[PR-BODY-ERROR]" in err and "tracker: gitlab" in err


def test_numbered_local_ids_bt_l_nnn_build_unit_and_longer_globs(repo, tmp_path):
    commit(repo, "feat(BT-L-001-a): first")
    commit(repo, "fix(BT-L-000-e): touches the epic itself")
    first = build(repo, "BT-L-001-a", "--epic", "BT-L-000-e", parent="BT-L-000-e")
    assert field(first, "features") == "[BT-L-000-e]" and "Closes" not in first
    assert re.findall(r"^  - \{id: (\S+), parent: (\S+), ", block(first), re.M) == [("BT-L-001-a", "BT-L-000-e")]
    prior = tmp_path / "prior_bt_l.md"
    prior.write_text(first, encoding="utf-8")
    commit(repo, "feat(BT-L-002-b): second")
    second = build(repo, "BT-L-002-b", "--epic", "BT-L-000-e", prior=prior, parent="BT-L-000-e")
    assert re.findall(r"^  - \{id: (\S+), parent: \S+, summary: \".*?\", verdict: (\w+)", block(second), re.M) == [
        ("BT-L-001-a", "PASS"), ("BT-L-002-b", "PASS")]
    assert field(second, "features") == "[BT-L-000-e]"

    write_backlog(repo, ("BT-L-001-login", "tier:slice"), ("BT-L-001-login-form", "tier:slice"))
    out = unit_ok(repo, "--slice", "BT-L-001-login", "--milestone", NONE, "--branch", "feature/BT-L-001-login-x")
    assert out["unit"] == "BT-L-001-login" and out["branch_ok"] is True
    assert unit_ok(repo, "--slice", "BT-L-001-login", "--milestone", NONE,
                   "--branch", "origin/feature/BT-L-001-login-form-x")["branch_ok"] is False



def _isolated_env(home: Path, **extra):
    env = {k: v for k, v in os.environ.items() if k != "STRATOSPHERE_PLUGIN_SKILLS"}
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env.update(extra)
    return env


def test_omitted_risk_paths_resolves_plugin_bundle_and_src_references_without_warn(repo, tmp_path):
    commit(repo, "feat(BT-11): migration", ["db/migrations/001_init.sql"])
    suite = write_suite(repo, "3d-suite-BT-11.json")
    home = tmp_path / "home"
    home.mkdir()

    # 1. STRATOSPHERE_PLUGIN_SKILLS fallback
    plugin_skills = tmp_path / "env_skills"
    ref_dst = plugin_skills / "4a-verify-and-ship" / "references" / "merge-risk-paths.md"
    ref_dst.parent.mkdir(parents=True)
    ref_dst.write_text(RISK_PATHS.read_text(encoding="utf-8"), encoding="utf-8")

    base_args = ["build", "--slice", "BT-11", "--summary", "did a thing", "--verdict", "PASS",
                 "--audit-rounds", "1", "--base", "main", "--suite-json", str(suite), "--parent", "BT-10"]
    r_env = run(repo, *base_args, env=_isolated_env(home, STRATOSPHERE_PLUGIN_SKILLS=str(plugin_skills)))
    assert r_env.returncode == 0, r_env.stderr
    assert "[PR-BODY-WARN]" not in r_env.stderr
    assert field(r_env.stdout, "risk") == "[db-migration]"

    # 2. Installed plugin bundle fallback (~/.gemini/config/plugins/<id>/skills)
    mk_ref = home / ".gemini" / "config" / "plugins" / "12345" / "skills" / "4a-verify-and-ship" / "references" / "merge-risk-paths.md"
    mk_ref.parent.mkdir(parents=True)
    mk_ref.write_text(RISK_PATHS.read_text(encoding="utf-8"), encoding="utf-8")
    r_mk = run(repo, *base_args, env=_isolated_env(home))
    assert r_mk.returncode == 0, r_mk.stderr
    assert "[PR-BODY-WARN]" not in r_mk.stderr
    assert field(r_mk.stdout, "risk") == "[db-migration]"

    # 3. src/references/ fallback in dev repo
    empty_home = tmp_path / "empty_home"
    empty_home.mkdir()
    src_ref = repo / "src" / "references" / "merge-risk-paths.md"
    src_ref.parent.mkdir(parents=True)
    src_ref.write_text(RISK_PATHS.read_text(encoding="utf-8"), encoding="utf-8")
    r_src = run(repo, *base_args, env=_isolated_env(empty_home))
    assert r_src.returncode == 0, r_src.stderr
    assert "[PR-BODY-WARN]" not in r_src.stderr
    assert field(r_src.stdout, "risk") == "[db-migration]"

    # 4. When no rules file exists anywhere and --risk-paths is omitted, warns with DEFAULT_RISK_PATHS
    src_ref.unlink()
    r_none = run(repo, *base_args, env=_isolated_env(empty_home))
    assert r_none.returncode == 0, r_none.stderr
    assert "[PR-BODY-WARN] risk rules not found at .agents/skills/4a-verify-and-ship/references/merge-risk-paths.md" in r_none.stderr
    assert field(r_none.stdout, "risk") == "[none]"


def test_explicit_missing_risk_paths_warns_even_when_plugin_bundle_exists(repo, tmp_path):
    commit(repo, "feat(BT-11): migration", ["db/migrations/001_init.sql"])
    suite = write_suite(repo, "3d-suite-BT-11.json")
    home = tmp_path / "home"
    mk_ref = home / ".gemini" / "config" / "plugins" / "12345" / "skills" / "4a-verify-and-ship" / "references" / "merge-risk-paths.md"
    mk_ref.parent.mkdir(parents=True)
    mk_ref.write_text(RISK_PATHS.read_text(encoding="utf-8"), encoding="utf-8")

    r = run(repo, "build", "--slice", "BT-11", "--summary", "s", "--verdict", "PASS", "--audit-rounds", "1",
            "--base", "main", "--risk-paths", str(repo / "missing.md"), "--suite-json", str(suite),
            env=_isolated_env(home, STRATOSPHERE_PLUGIN_SKILLS=str(mk_ref.parents[2])))
    assert r.returncode == 0, r.stderr
    assert "[PR-BODY-WARN] risk rules not found at" in r.stderr
    assert field(r.stdout, "risk") == "[none]"


# --- BT-282: preserve prior standalone and epic-as-slice rows; accumulate standalone features ---------------

def test_two_standalone_slices_keep_both_rows_closes_and_features(repo):
    commit(repo, "feat(BT-286): first standalone")
    p1 = repo / ".tmp" / "p1_standalone.md"
    p1.write_text(build(repo, "BT-286", parent=None, summary="first standalone", verdict="WAIVED", rounds=2),
                  encoding="utf-8")
    commit(repo, "feat(BT-285): second standalone")
    body = build(repo, "BT-285", parent=None, prior=p1, summary="second standalone", verdict="PASS", rounds=1)
    by_id = {s[0]: s for s in slices(body)}
    assert set(by_id) == {"BT-285", "BT-286"}
    assert by_id["BT-286"][1:] == ('"first standalone"', "WAIVED", "2")
    assert by_id["BT-285"][1:] == ('"second standalone"', "PASS", "1")
    assert slice_parents(body) == {"BT-285": None, "BT-286": None}
    assert "Closes #286." in body and "Closes #285." in body
    assert field(body, "features") == "[BT-286, BT-285]"
    again = repo / ".tmp" / "p2_standalone.md"
    again.write_text(body, encoding="utf-8")
    assert build(repo, "BT-285", parent=None, prior=again, summary="second standalone", verdict="PASS", rounds=1) == body


def test_two_local_standalone_slices_accumulate_features(repo):
    commit(repo, "feat(BT-L-001-alpha): first")
    p1 = repo / ".tmp" / "p1_local.md"
    p1.write_text(build(repo, "BT-L-001-alpha", parent=None, summary="first local"), encoding="utf-8")
    commit(repo, "feat(BT-L-002-beta): second")
    body = build(repo, "BT-L-002-beta", parent=None, prior=p1, summary="second local")
    assert field(body, "features") == "[BT-L-001-alpha, BT-L-002-beta]"
    assert "Closes" not in body
    assert re.findall(r"^  - \{id: (\S+), summary: \".*?\", verdict: (\w+)", block(body), re.M) == [
        ("BT-L-001-alpha", "PASS"), ("BT-L-002-beta", "PASS")]


def test_standalone_slice_followed_by_epic_slice_preserves_standalone_row_and_filters_epic(repo):
    commit(repo, "feat(BT-286): standalone first")
    p1 = repo / ".tmp" / "p1_mix.md"
    p1.write_text(build(repo, "BT-286", parent=None, summary="solo slice", verdict="PASS", rounds=2),
                  encoding="utf-8")
    commit(repo, "feat(BT-11): epic slice")
    commit(repo, "docs(BT-10): touches epic ten")
    body = build(repo, "BT-11", prior=p1, parent="BT-10", summary="epic child")
    by_id = {s[0]: s for s in slices(body)}
    assert set(by_id) == {"BT-11", "BT-286"}
    assert by_id["BT-286"][1:] == ('"solo slice"', "PASS", "2")
    assert slice_parents(body) == {"BT-11": "BT-010", "BT-286": None}
    assert "Closes #286." in body and "Closes #11." in body and "Closes #10." not in body
    assert field(body, "features") == "[BT-286, BT-010]"


def test_epic_as_slice_followed_by_child_slice_preserves_shipped_epic_row(repo):
    commit(repo, "feat(BT-20): epic as own slice")
    p1 = repo / ".tmp" / "p1_epic_slice.md"
    p1.write_text(build(repo, "BT-20", parent="BT-20", summary="epic self slice", verdict="SKIP", rounds=0),
                  encoding="utf-8")
    commit(repo, "feat(BT-22): child slice")
    commit(repo, "docs(BT-30): unrelated epic commit")
    write_backlog(repo, ("BT-20", "tier:epic"), ("BT-22", "tier:slice", "BT-20"), ("BT-30", "tier:epic"))
    body = build(repo, "BT-22", prior=p1, parent="BT-20", summary="child slice")
    by_id = {s[0]: s for s in slices(body)}
    assert [s[0] for s in slices(body)] == ["BT-20", "BT-22"]
    assert by_id["BT-20"][1:] == ('"epic self slice"', "SKIP", "0")
    assert slice_parents(body) == {"BT-20": "BT-020", "BT-22": "BT-020"}
    assert "Closes #20." in body and "Closes #22." in body and "Closes #30." not in body
    assert field(body, "features") == "[BT-020]"


def test_prior_pending_row_can_still_be_filtered_as_epic(repo):
    commit(repo, "feat(BT-11): first")
    commit(repo, "docs(BT-10): epic commit")
    prior = repo / ".tmp" / "prior_pending.md"
    prior.write_text("```stratos-pr\nfeatures: [BT-010]\nslices:\n"
                     '  - {id: BT-10, summary: "docs", verdict: PENDING, audit_rounds: 0}\n'
                     '  - {id: BT-11, parent: BT-010, summary: "first", verdict: PASS, audit_rounds: 1}\n```\n',
                     encoding="utf-8")
    commit(repo, "feat(BT-12): second")
    body = build(repo, "BT-12", prior=prior, parent="BT-10", summary="second")
    assert [s[0] for s in slices(body)] == ["BT-11", "BT-12"]
    assert "Closes #10." not in body


def test_local_ship_audit_payload_persists_through_issues_and_reconcile_without_github(repo, tmp_path, monkeypatch, capsys):
    sys.path.insert(0, str(SCRIPT.parent))
    import issues
    import reconcile

    monkeypatch.setattr(reconcile, "gh_available", lambda: pytest.fail("local mode must not call gh"))
    monkeypatch.setattr(reconcile, "fetch_nodes", lambda *a, **k: pytest.fail("local mode must not call GitHub"))
    _tracker(repo, "local")
    arch = repo / ".memory" / "ARCHITECTURE.md"
    monkeypatch.chdir(repo)

    assert issues.main(["init"], out=lambda _: None) == 0
    created = []
    assert issues.main(["create", "--title", "Local ship slice", "--label", "type:improvement,mode:AFK,tier:slice,size:medium"], out=created.append) == 0
    s1 = created[0]
    sha = commit(repo, f"improvement({s1}): implement")
    audit_file = repo / ".tmp" / f"4a-audit-{s1}.json"
    payload = {"spec_r1": 1, "spec_final": 0, "watch_r1": 1, "watch": 0, "std_hard_r1": 0, "std_hard": 0,
               "std_judg_r1": 1, "std_judg": 0, "phase1": "trigger:afk", "std_tier": "small", "input": "lean"}
    audit_file.write_text(json.dumps(payload), encoding="utf-8")

    assert issues.main(["comment", s1, "--body", f"Shipped on feat/BT-10-x @ {sha}", "--audit-file", str(audit_file)], out=lambda _: None) == 0
    assert issues.main(["close", s1], out=lambda _: None) == 0

    got_lines = []
    assert issues.main(["get", s1], out=got_lines.append) == 0
    got = json.loads("\n".join(got_lines))
    assert got["audit"] == payload
    assert issues._tip_sha(got["comments"][0]) == sha
    assert issues.main(["check"], out=lambda _: None) == 0
    assert reconcile.main(["--ids", s1, "--pr-id", s1, "--expect", f"{s1}:status=done", "--arch", str(arch)]) == 0
    assert f"[MIRROR-OK {s1}]" in capsys.readouterr().out


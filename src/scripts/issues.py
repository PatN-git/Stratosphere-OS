#!/usr/bin/env python3
"""issues.py — the local tracker backend (`tracker: local`): one markdown file per issue on the `<repo>/issues` branch.

The store is never in the working tree or in a feature branch: issue files live at `docs/issues/<id>.md` (closed ones
under `docs/issues/archive/`) on the tracker branch, so every branch and worktree reads one state, as on GitHub.
The branch is the `tracker_branch:` key of `.memory/ARCHITECTURE.md`, else `<repo>/issues` (`<repo>` = the `origin`
URL's last segment, else the top-level folder name). Writes use git plumbing (a temporary index, `commit-tree`,
then `update-ref <ref> <new> <old>`): the compare-and-set makes every write atomic, so two `claim` calls never both
win; a lost race re-reads and retries, never forces. Agents never edit issue files by hand.

  reads (JSON)   get <id> | list [--status S] [--label L] [--milestone M] [--parent P] [--all] | wip | children <id>
                 | blockers <id> | branch
  ready          3c/3z candidate lines (`ice_read.py candidates` format) whose effective blockers have cleared,
                 plus [MISSING-LABELS] and [BLOCKED <id> <- <blocker>] lines
  writes         create | set | comment | claim | close | reopen | label
  merge state    merged [--close]   (open `in review` issues whose shipped tip SHA or branch is in the default branch)
  views          board [--milestone M] [--parent P] [--md [file] | --web [--out F] [--open]]   (text kanban, a Markdown
                 export, or an interactive HTML page whose copied move payload is `apply-moves` input)
                 summary [--milestone M] [--parent P]   (concise markdown table of open issues)
  human moves    apply-moves [file|-] [--dry-run] [--force]   (batch status writer for the board's payload)
  maintenance    init | check | sync [--remote origin] | migrate [--map .memory/BACKLOG_MAP.md]

Exit: 0 ok; 1 a finding, a refused write ([CLAIMED], [ERROR …]) or an unknown id.
"""
import argparse
import datetime
import json
import os
import re
import fnmatch
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from html import escape as html_escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ice import candidates, ice_from_body
from _tracker_common import (NONE_TOKENS, csv_list, edge_verdict, effective_blockers, longer_id_globs, make_row,
                             resolve_unit, validate_audit_payload)

ROOT = 'docs/issues'
ARCHIVE = f'{ROOT}/archive'
README = f'{ROOT}/README.md'
ARCH_DEFAULT = '.memory/ARCHITECTURE.md'
MAP_DEFAULT = '.memory/BACKLOG_MAP.md'
FIELDS = ('type', 'id', 'title', 'status', 'labels', 'milestone', 'parent', 'blocked_by', 'claimed_by',
          'created', 'updated', 'closed', 'close_reason')
STATUSES = ('needs_spec', 'planned', 'in progress', 'in review', 'blocked', 'done')
GUARDED = ('in progress', 'in review', 'done')   # apply-moves refuses a move into these while a blocker is open
REASONS = ('completed', 'not planned')
LOCAL_NUM_RE = re.compile(r'^BT-(?:L|LOCAL)-0*(\d+)(?:-|$)')
SHORT_NUM_RE = re.compile(r'^(?:#|BT-(?:L|LOCAL)-)?0*(\d+)$')


def _local_number(bt):
    m = LOCAL_NUM_RE.match(bt or '')
    return int(m.group(1)) if m else None
# The canonical label vocabulary of references/label-taxonomy.md (a test pins the two equal); `area:*` slugs are the
# project's own and live in the store's README.
CANONICAL = {
    'type': ('bug', 'content', 'feature', 'improvement', 'maintenance', 'research'),
    'mode': ('HITL', 'AFK'),
    'tier': ('epic', 'slice'),
    'priority': ('high', 'medium', 'low'),
    'size': ('large', 'medium', 'small'),
    'scope': ('baseline', 'differentiator', 'deferred'),
    'concept': ('map', 'research', 'grilling', 'prototype', 'task'),
    'risk': ('one-way',),
}
README_TEXT = (
    "# Issues\n\n"
    "Local tracker store (`tracker: local`). Read and write it only with `python .agents/scripts/issues.py`; "
    "label rules: `references/label-taxonomy.md`.\n\n"
    "## Area labels\n")
MAX_RETRIES = 3
COMMENTS = '\n<!-- issues.py: comments -->\n## Comments\n'  # the marker keeps a body's own `## Comments` heading body text
AUDIT_MARKER_RE = re.compile(r'<!--\s*stratos:audit\s+(\{[^\n]*?\})\s*-->')


class IssuesError(RuntimeError):
    """A refused read or write; the message is the one line to print."""


class AmbiguousIssueError(IssuesError):
    """A shorthand identifier matched more than one issue."""


def today():
    return datetime.date.today().isoformat()


def now():
    """`updated`: a UTC timestamp, so sync's newest-wins merge orders two edits made on one day."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


# --- git ------------------------------------------------------------------------------------------------------------

def _git(*args, data=None, env=None, check=True):
    """stdout of one git call (bytes when `data` is bytes, else text). IssuesError on a non-zero exit when `check`."""
    binary = isinstance(data, bytes)
    r = subprocess.run(['git', *args], input=data, capture_output=True, text=not binary,
                       env={**os.environ, **(env or {})})
    if check and r.returncode:
        err = r.stderr.decode('utf-8', 'replace') if binary else r.stderr
        raise IssuesError(f"[ERROR] git {args[0]}: {(err.strip() or f'exit {r.returncode}').splitlines()[0]}")
    return r.stdout if check else (r.returncode, r.stdout)


def _identity():
    """Author/committer env for commit-tree when the repo has no user configured (CI, a fresh container)."""
    rc, _ = _git('config', 'user.email', check=False)
    if rc == 0:
        return {}
    return {'GIT_AUTHOR_NAME': 'issues.py', 'GIT_AUTHOR_EMAIL': 'issues.py@localhost',
            'GIT_COMMITTER_NAME': 'issues.py', 'GIT_COMMITTER_EMAIL': 'issues.py@localhost'}


def frontmatter_key(path, key):
    """A scalar frontmatter value of a markdown file, None when the file or key is absent."""
    try:
        text = Path(path).read_text(encoding='utf-8-sig')
    except OSError:
        return None
    fm = text.split('---', 2)[1] if text.startswith('---') else ''
    m = re.search(rf'^{re.escape(key)}:\s*(\S+)\s*$', fm, re.M)
    return m.group(1).strip('"\'') if m else None


def repo_name():
    rc, url = _git('remote', 'get-url', 'origin', check=False)
    if rc == 0 and url.strip():
        # https://host/o/r.git, git@host:o/r.git, C:\path\r.git: the last segment on any separator
        return re.sub(r'\.git$', '', re.split(r'[/\\:]', url.strip().rstrip('/\\'))[-1])
    return Path(_git('rev-parse', '--show-toplevel').strip()).name


def at_top(path):
    """A relative path resolved against the repository top level (issues.py may run from a subdirectory)."""
    p = Path(path)
    if p.is_absolute():
        return p
    rc, top = _git('rev-parse', '--show-toplevel', check=False)
    return Path(top.strip()) / p if rc == 0 and top.strip() else p


def branch_name(arch=ARCH_DEFAULT):
    """The `tracker_branch:` key (a template placeholder like `<repo>/issues` does not count), else `<repo>/issues`."""
    key = frontmatter_key(at_top(arch), 'tracker_branch')
    return key if key and '<' not in key else f"{repo_name()}/issues"


def head(ref):
    rc, out = _git('rev-parse', '--verify', '-q', f'{ref}^{{commit}}', check=False)
    return out.strip() if rc == 0 else None


def read_tree(sha):
    """{path: text} of every file under docs/issues/ at commit `sha`, in two git calls."""
    paths = [p for p in _git('ls-tree', '-r', '-z', '--full-tree', '--name-only', sha, '--', ROOT).split('\0') if p]
    if not paths:
        return {}
    out = _git('cat-file', '--batch', data=''.join(f'{sha}:{p}\n' for p in paths).encode())
    files, pos = {}, 0
    for p in paths:
        header_end = out.index(b'\n', pos)
        size = int(out[pos:header_end].split()[2])
        files[p] = out[header_end + 1:header_end + 1 + size].decode('utf-8')
        pos = header_end + 1 + size + 1
    return files


def commit(parents, base, changes, message):
    """A commit whose tree is `base` (a commit or None) with `changes` ({path: text | None}) applied. Returns its sha."""
    index = str(Path(_git('rev-parse', '--absolute-git-dir').strip()) / f'issues-index-{uuid.uuid4().hex}')
    env = {'GIT_INDEX_FILE': index}
    try:
        _git('read-tree', *([base] if base else ['--empty']), env=env)
        lines = []
        for path, text in sorted(changes.items()):
            if text is None:
                lines.append(f"0 {'0' * 40}\t{path}")
            else:
                sha = _git('hash-object', '-w', '--stdin', '--no-filters', data=text.encode('utf-8')).decode().strip()
                lines.append(f"100644 {sha}\t{path}")
        _git('update-index', '--index-info', data=('\n'.join(lines) + '\n').encode(), env=env)
        tree = _git('write-tree', env=env).strip()
    finally:
        Path(index).unlink(missing_ok=True)
    args = ['commit-tree', tree]
    for p in parents:
        args += ['-p', p]
    return _git(*args, '-m', message, env=_identity()).strip()


def update_ref(ref, new, old):
    """Compare-and-set: True when `ref` moved from `old` (None = must not exist) to `new`."""
    rc, _ = _git('update-ref', ref, new, old or '', check=False)
    return rc == 0


# --- issue files ----------------------------------------------------------------------------------------------------

def _scalar(text):
    text = text.strip()
    if text in ('', 'null', '~'):
        return None
    if text.startswith('"'):
        return json.loads(text)
    return text


def _emit(value):
    if value is None:
        return 'null'
    if isinstance(value, list):
        return '[' + ', '.join(_emit(v) for v in value) + ']'
    plain = (re.fullmatch(r'[A-Za-z0-9][\w.:/@<>()+-]*( [\w.:/@<>()+-]+)*', value) and ': ' not in value
             and value.lower() not in ('null', 'true', 'false', 'yes', 'no', 'on', 'off'))
    return value if plain else json.dumps(value, ensure_ascii=False)


def parse_issue(text):
    """{fields…, body, comments} of an issue file. IssuesError when there is no frontmatter."""
    if not text.startswith('---\n') or '\n---\n' not in text[3:]:
        raise IssuesError("[ERROR] issue file without frontmatter")
    fm, rest = text[4:].split('\n---\n', 1)
    issue = {k: None for k in FIELDS}
    for line in fm.split('\n'):  # not splitlines(): a title may hold U+2028 or \x85, which json.dumps leaves raw
        key, _, value = line.partition(':')
        value = value.strip()
        if value.startswith('['):
            inner = value[1:-1].strip()
            issue[key] = [_scalar(v) for v in re.findall(r'"(?:[^"\\]|\\.)*"|[^,]+', inner)] if inner else []
        else:
            issue[key] = _scalar(value)
    for key in ('labels', 'blocked_by'):
        issue[key] = [v for v in (issue[key] or []) if v]
    body, sep, comments = rest.rpartition(COMMENTS)
    if not sep:
        body, comments = rest, ''
    issue['body'] = body.strip('\n')
    issue['comments'] = re.findall(r'^- .*(?:\n  .*)*', comments, re.M)
    return issue


def render_issue(issue):
    fm = '\n'.join(f"{k}: {_emit(issue.get(k))}" for k in FIELDS)
    text = f"---\n{fm}\n---\n{issue.get('body') or ''}\n"
    if issue.get('comments'):
        text += COMMENTS + '\n'.join(issue['comments']) + '\n'
    return text


def path_of(issue):
    return f"{ARCHIVE if issue.get('closed') else ROOT}/{issue['id']}.md"


def effective_status(issue):
    """The board/move status: a closed issue is `done` whatever its stored status says."""
    return 'done' if issue.get('closed') else issue.get('status')


class Store:
    """The issues at one commit of the tracker branch: {id: issue}, plus the README's area slugs."""

    def __init__(self, files):
        self.files = files
        self.issues = {}
        for path, text in files.items():
            if path.endswith('.md') and path != README:
                issue = parse_issue(text)
                issue['_path'] = path
                self.issues[issue['id']] = issue
        self.areas = re.findall(r'^- (area:\S+)\s*$', files.get(README, ''), re.M)

    def resolve(self, ident):
        """Resolve an exact id or unambiguous numeric shorthand to its issue dict."""
        if ident in self.issues:
            return self.issues[ident]
        m = SHORT_NUM_RE.fullmatch(ident) if isinstance(ident, str) else None
        if m:
            n = int(m.group(1))
            hits = [self.issues[k] for k in sorted(self.issues) if _local_number(k) == n]
            if len(hits) == 1:
                return hits[0]
            if len(hits) > 1:
                raise AmbiguousIssueError(f"[AMBIGUOUS {ident}] matches multiple issues: {', '.join(i['id'] for i in hits)}")
        raise IssuesError(f"[UNKNOWN {ident}]")

    def get(self, bt):
        return self.resolve(bt)

    def changes(self, issue):
        """{path: text | None} that writes `issue` and drops its old path when close/reopen moved it."""
        out = {path_of(issue): render_issue(issue)}
        if issue.get('_path') and issue['_path'] != path_of(issue):
            out[issue['_path']] = None
        return out

    def rows(self):
        """reconcile.py's row shape {id: {status, labels, milestone, parent, blocked_by}}; closed issues are done."""
        return {bt: make_row('done' if i['closed'] else i['status'], i['labels'], i['milestone'], i['parent'],
                             i['blocked_by']) for bt, i in self.issues.items()}


class Tracker:
    def __init__(self, arch=ARCH_DEFAULT, map_path=MAP_DEFAULT):
        self.branch = branch_name(arch)
        self.ref = f'refs/heads/{self.branch}'
        self.map_path = at_top(map_path).as_posix()

    def store(self):
        sha = head(self.ref)
        if sha is None:
            if Path(self.map_path).exists():
                raise IssuesError(f"[MIGRATE-FIRST] {self.map_path} exists and branch {self.branch} does not: "
                                  "run `python .agents/scripts/issues.py migrate`")
            raise IssuesError(f"[NO-STORE] branch {self.branch} does not exist: run `python .agents/scripts/issues.py init`")
        return Store(read_tree(sha))

    def write(self, mutate, message, allow_new=False):
        """Apply `mutate(store) -> (changes, result)` as one commit, retried when the ref moved meanwhile."""
        for _ in range(MAX_RETRIES + 1):
            old = head(self.ref)
            if old is None and not allow_new:
                self.store()  # raises the right halt
            changes, result = mutate(Store(read_tree(old)) if old else Store({}))
            if not changes:
                return result
            if update_ref(self.ref, commit([old] if old else [], old, changes, message), old):
                _refresh_views(self)
                return result
        raise IssuesError(f"[CONFLICT] {self.branch} moved {MAX_RETRIES + 1} times during the write; nothing written")


# --- reads ----------------------------------------------------------------------------------------------------------

def summary(issue):
    return {k: issue[k] for k in FIELDS if k != 'type'} | {'state': 'CLOSED' if issue['closed'] else 'OPEN'}


def _latest_audit(comments):
    """Latest valid `<!-- stratos:audit <json> -->` dict from an issue's comments, else None."""
    found = None
    for comment in comments or ():
        for raw in AUDIT_MARKER_RE.findall(comment):
            try:
                found = validate_audit_payload(json.loads(raw))
            except (json.JSONDecodeError, ValueError):
                continue
    return found


def full(issue):
    """`get`'s JSON: the summary plus the body, comment lines, and parsed audit telemetry (tracker_switch.read_rows reads the same)."""
    return summary(issue) | {'body': issue['body'], 'comments': issue['comments'], 'audit': _latest_audit(issue['comments'])}


def select(store, status=None, labels=(), milestone=None, parent=None, include_closed=False):
    out = []
    for issue in sorted(store.issues.values(), key=lambda i: i['id']):
        if issue['closed'] and not include_closed:
            continue
        if status and issue['status'] != status:
            continue
        if any(l not in issue['labels'] for l in labels):
            continue
        if milestone and issue['milestone'] != milestone:
            continue
        if parent and issue['parent'] != parent:
            continue
        out.append(summary(issue))
    return out


def as_gh(issue):
    """The `gh issue list --json` shape _ice.candidates reads, keyed by `id` instead of `number`."""
    return {'id': issue['id'], 'title': issue['title'],
            'labels': [{'name': l} for l in issue['labels']] + [{'name': f"status:{issue['status']}"}],
            'milestone': {'title': issue['milestone']} if issue['milestone'] else None, 'body': issue['body']}


def open_as_gh(store):
    return [as_gh(i) for i in sorted(store.issues.values(), key=lambda i: i['id']) if not i['closed']]


def default_branch():
    rc, out = _git('symbolic-ref', '-q', '--short', 'refs/remotes/origin/HEAD', check=False)
    if rc == 0 and out.strip():
        return out.strip()
    return next((b for b in ('main', 'master') if head(f'refs/heads/{b}')), None)


def _is_ancestor(sha, target):
    return _git('merge-base', '--is-ancestor', sha, target, check=False)[0] == 0


def _tip_sha(comment):
    m = re.search(r'Shipped.*?@\s*([0-9a-f]{7,40})', comment) or re.search(r'Shipped\s+([0-9a-f]{7,40})', comment)
    return m.group(1) if m else None


def _recorded_tips(store, bt):
    """(newest, older) recorded ship tips of an issue. 4a posts `Shipped on <branch> @ <sha>` on each shipped slice
    (closed at ship), so an epic's sources are its child slices too. Per source only the NEWEST tip (last comment)
    is `newest`; the rest are `older`."""
    sources = [i for i in store.issues.values() if i['id'] == bt or i['parent'] == bt]
    newest, older = [], []
    for src in sources:
        tips = [s for s in (_tip_sha(c) for c in src.get('comments', [])) if s]
        if tips:
            newest.append(tips[-1])
            older += tips[:-1]
    return newest, older


def make_merged_of(store):
    """`merged_of(bt)` for _tracker_common.edge_verdict without a PR host: the blocker's ship-unit branches (pr_body
    globs) are merged when every local or remote-tracking one is an ancestor of the default branch. With no such
    branch (deleted) the recorded `Shipped on <branch> @ <sha>` tips decide ('merged' when each newest tip is an
    ancestor, else 'open'); 'none' only when no tip was ever recorded (a Spike with no code), 'open' otherwise."""
    target = default_branch()
    refs = _git('for-each-ref', '--format=%(refname:short)', 'refs/heads', 'refs/remotes').split()

    def merged_of(bt):
        i = store.issues.get(bt)
        if i is None or target is None:
            return None
        parent = store.issues.get(i['parent']) if i['parent'] else None
        try:
            globs = resolve_unit(bt, i['milestone'] or '—', i['parent'] or '—',
                                 (parent or {}).get('milestone') or '—', 'tier:epic' in i['labels'])['globs']
        except ValueError:
            return None
        def local(r):
            return r.split('/', 1)[1] if r.startswith('origin/') else r
        longer = longer_id_globs([bt, i['parent']], store.issues)
        hits = [r for r in refs if any(fnmatch.fnmatch(local(r), g) for g in globs)
                and not any(fnmatch.fnmatch(local(r), g) for g in longer)]
        if not hits:
            # A deleted branch proves nothing: judge by the tip 4a recorded (the blocker's, or its child slices'),
            # 'none' only when nothing was ever shipped (a Spike or a manual close, no code).
            newest, _ = _recorded_tips(store, bt)
            if not newest:
                return 'none'
            return 'merged' if all(_is_ancestor(s, target) for s in newest) else 'open'
        return 'merged' if all(_is_ancestor(r, target) for r in hits) else 'open'
    return merged_of


def ready(store, merged_of=None):
    """(candidate lines, other lines): open leaves whose effective blockers all clear, then [BLOCKED]/[MISSING-LABELS]."""
    rows = store.rows()
    merged_of = merged_of or make_merged_of(store)
    free, blocked = [], []
    for issue in open_as_gh(store):
        bt = issue['id']
        unmet = [(blk, why) for blk in sorted(effective_blockers(bt, rows))
                 for verdict, _, why in [edge_verdict(bt, blk, rows, merged_of)] if verdict != 'OK']
        if unmet:
            blocked += [f"[BLOCKED {bt} <- {blk}] {why}" for blk, why in unmet]
        else:
            free.append(issue)
    lines, missing = candidates(free)
    if blocked:
        shown = {line.split(' |', 1)[0] for line in lines + [m.split(' ')[1] for m in missing]}
        wanted = candidate_ids(store)
        blocked = [b for b in blocked if b.split(' ')[1] in wanted and b.split(' ')[1] not in shown]
    return lines, missing + blocked


def candidate_ids(store):
    lines, missing = candidates(open_as_gh(store))
    return {l.split(' |', 1)[0] for l in lines} | {m.split(' ')[1] for m in missing}


def _detect_merged(store, bt):
    """Return ('merged', reason) | ('stale', reason) | ('advisory', reason) | None for an open issue."""
    issue = store.issues.get(bt)
    if not issue:
        return None
    target = default_branch()
    if not target:
        return None

    # 1. Recorded tip SHAs (_recorded_tips): merged when every source's newest tip is an ancestor of the target.
    newest, older = _recorded_tips(store, bt)
    is_ancestor = lambda sha: _is_ancestor(sha, target)

    if newest:
        unmerged = [s for s in newest if not is_ancestor(s)]
        if not unmerged:
            return ('merged', f"newest tip {newest[-1][:7]} is ancestor of {target}")
        stale = [s for s in older if is_ancestor(s)]
        if stale:
            return ('stale', f"newest tip {unmerged[0][:7]} is not in {target}; older tip {stale[0][:7]} is")

    # 2. Check branch ancestry via make_merged_of logic
    merged_of = make_merged_of(store)
    state = merged_of(bt)
    if state == 'merged':
        return ('merged', f"branch is ancestor of {target}")

    # 3. Squash commit fallback (advisory only)
    # Only a commit made at or after the recorded ship (the newest tip's committer date; the comment's date is
    # day-granular) that is not a `docs(` commit: 2a/2b's `docs(<epic>): PRD` names the id long before any merge.
    since = max((int(t) for t in (_git('show', '-s', '--format=%ct', s, check=False)[1].strip() for s in newest)
                 if t.isdigit()), default=None)
    rc, out = _git('log', target, '--grep', f"({bt})", '--format=%h%x09%ct%x09%s', check=False)
    for line in (out.splitlines() if rc == 0 else []):
        sha, ct, subject = (line.split('\t', 2) + ['', ''])[:3]
        if not subject.startswith('docs(') and (since is None or int(ct) >= since):
            return ('advisory', f"squash commit {sha} matches id in {target}")

    return None


def cmd_merged(store, a):
    candidates = [i for i in store.issues.values() if not i['closed'] and i['status'] == 'in review']
    changes = {}
    lines = []
    for issue in sorted(candidates, key=lambda x: x['id']):
        bt = issue['id']
        res = _detect_merged(store, bt)
        if not res:
            continue
        kind, reason = res
        if kind == 'merged':
            if a.close:
                _close_issue(issue, 'completed')
                changes.update(store.changes(issue))
            lines.append(f"[MERGED {bt}]")
        elif kind == 'stale':
            lines.append(f"[STALE-TIP {bt}] ({reason}; re-shipped, not merged)")
        elif kind == 'advisory':
            lines.append(f"[PROBABLY-MERGED {bt}] ({reason}; confirm before close)")

    out_text = '\n'.join(lines) if lines else '[NO-MERGES]'
    return changes, out_text


def _parse_version_key(v_str):
    """Sort key for semantic version directories like 1.0.0, 1.10.0, v1.8.0."""
    cleaned = v_str.lstrip('v')
    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in re.split(r'[-.+_]', cleaned))


def _claude_cache_version(path: Path, cache_root: Path):
    """Extract version sort key from a path inside ~/.claude/plugins/cache."""
    rel = path.relative_to(cache_root).parts
    if 'stratosphere-os' in rel:
        idx = rel.index('stratosphere-os')
        if idx + 1 < len(rel):
            return _parse_version_key(rel[idx + 1])
    if 'skills' in rel:
        idx = rel.index('skills')
        if idx >= 2 and rel[idx - 1] == 'dist':
            return _parse_version_key(rel[idx - 2])
        if idx >= 1:
            return _parse_version_key(rel[idx - 1])
    return _parse_version_key('')


def _find_board_template():
    rel_tpl = Path('plan-html') / 'assets' / 'templates' / 'board.html'
    candidates = [
        at_top(f'.agents/skills/{rel_tpl.as_posix()}'),
        at_top(f'src/skills/{rel_tpl.as_posix()}'),
        at_top(f'dist/skills/{rel_tpl.as_posix()}'),
    ]
    env_skills = os.environ.get('STRATOSPHERE_PLUGIN_SKILLS')
    if env_skills:
        candidates.append(Path(env_skills) / rel_tpl)
    home = Path.home()
    candidates.extend([
        *sorted((home / '.gemini' / 'config' / 'plugins').glob(f'*/skills/{rel_tpl.as_posix()}'), reverse=True),
        home / '.gemini' / 'config' / 'plugins' / 'stratosphere-os' / 'skills' / rel_tpl,
        home / '.gemini' / 'antigravity' / 'plugins' / 'stratosphere-os' / 'skills' / rel_tpl,
        home / '.gemini' / 'config' / 'skills' / rel_tpl,
        home / '.claude' / 'skills' / rel_tpl,
    ])
    claude_cache = home / '.claude' / 'plugins' / 'cache'
    if claude_cache.is_dir():
        hits = list(claude_cache.glob(f'**/{rel_tpl.as_posix()}'))
        candidates.extend(sorted(hits, key=lambda p: (_claude_cache_version(p, claude_cache), str(p)), reverse=True))
    candidates.append(Path(__file__).resolve().parent.parent / 'skills' / rel_tpl)
    for p in candidates:
        if p.is_file():
            return p
    raise IssuesError("[ERROR] board.html template not found in .agents/skills, src/skills, dist/skills, or installed plugin bundles")


_WRITE_LOCK = threading.Lock()


def _atomic_write(path: Path, text: str):
    """Write UTF-8 LF text via same-directory temp file + os.replace to avoid partial reads or Windows locks."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        with _WRITE_LOCK:
            for attempt in range(5):
                try:
                    os.replace(tmp_name, path)
                    return
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.02 * (attempt + 1))
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _is_gitignored(rel_path: str) -> bool:
    top = at_top('.')
    rc, _ = _git('-C', str(top), 'check-ignore', '-q', rel_path, check=False)
    return rc == 0


def _unmet_blockers_fn(store):
    rows = store.rows()
    merged_of = None

    def unmet(bt):
        nonlocal merged_of
        blks = sorted(effective_blockers(bt, rows))
        if not blks:
            return []
        if merged_of is None:
            merged_of = make_merged_of(store)
        return [blk for blk in blks if edge_verdict(bt, blk, rows, merged_of)[0] != 'OK']

    return unmet


def _issue_details(issue):
    parts = []
    if issue.get('body'):
        parts.append(issue['body'])
    if issue.get('comments'):
        parts.append("## Comments\n" + '\n'.join(issue['comments']))
    return '\n\n'.join(parts)


def _build_board_html(store, issues_list):
    tpl_path = _find_board_template()
    tpl_text = tpl_path.read_text(encoding='utf-8')
    unmet_for = _unmet_blockers_fn(store)

    STATUS_LABELS = {
        'needs_spec': 'Needs Spec',
        'planned': 'Planned',
        'in progress': 'In Progress',
        'in review': 'In Review',
        'blocked': 'Blocked',
        'done': 'Done'
    }
    columns = [{'id': st, 'label': STATUS_LABELS.get(st, st.replace('_', ' ').title())} for st in STATUSES]

    cards = []
    for issue in sorted(issues_list, key=lambda x: x['id']):
        st = effective_status(issue)
        labels = [l for l in issue.get('labels', []) if not l.startswith('status:')]
        if st == 'planned':
            pill = 'blocked' if unmet_for(issue['id']) else 'ready'
            if pill not in labels:
                labels.append(pill)
        priority = next((l.split(':')[1] for l in labels if l.startswith('priority:')), None)
        tier = next((l.split(':')[1] for l in labels if l.startswith('tier:')), None)
        meta = {}
        if priority:
            meta['priority'] = priority
        if issue.get('parent'):
            meta['parent'] = issue['parent']
        if tier:
            meta['tier'] = tier
        if issue.get('blocked_by'):
            meta['blocked_by'] = ','.join(sorted(issue['blocked_by']))
        if issue.get('milestone'):
            meta['milestone'] = issue['milestone']
        ice = ice_from_body(issue.get('body') or '', issue.get('labels') or [])
        if ice is not None:
            meta['ice'] = f"{ice:g}"
        if issue.get('claimed_by'):
            meta['claimed_by'] = issue['claimed_by']

        card = {
            'id': issue['id'],
            'label': issue['title'],
            'column': st,
            'labels': labels,
            'meta': meta
        }
        if st != 'done':
            details = _issue_details(issue)
            if details:
                card['details'] = details
        cards.append(card)

    title = f"{repo_name()} Backlog Board"
    data = {
        'title': title,
        'columns': columns,
        'cards': cards,
        # the page's copy payload is exactly this command's stdin: a header line plus `<id> -> <status>` lines
        'apply_cmd': 'python .agents/scripts/issues.py apply-moves -',
    }

    # Titles, labels and ids are data: one JSON blob, with every character that could end the script element or the
    # line (`<`, `>`, `&`, U+2028/9) written as a \u escape. str.replace only, never a re replacement template.
    data_json = json.dumps(data, indent=2, ensure_ascii=False)
    for ch in '<>&\u2028\u2029':
        data_json = data_json.replace(ch, f'\\u{ord(ch):04x}')
    block = '<script id="plan-data" type="application/json">'
    placeholder = f'{block}{{}}</script>'
    if placeholder not in tpl_text:
        raise IssuesError("[ERROR] board.html template has no empty plan-data block")
    html = tpl_text.replace('{{title}}', html_escape(title)).replace(placeholder, f'{block}\n{data_json}\n</script>', 1)
    return html, len(cards)


def _render_board_html(store, issues_list, a):
    html, count = _build_board_html(store, issues_list)
    out_file = at_top(a.out or '.tmp/render/board.html')
    _atomic_write(out_file, html)

    # a browser is launched only on request: an agent run must never pop a window
    if a.open:
        try:
            import webbrowser
            webbrowser.open(out_file.resolve().as_uri())
        except Exception:
            pass

    return f"[BOARD] wrote {out_file} ({count} card(s)) — {out_file.resolve().as_uri()}"


def _format_board_item_meta(issue):
    parts = []
    if issue.get('claimed_by'):
        parts.append(f"claimed: `{issue['claimed_by']}`")
    if issue.get('milestone'):
        parts.append(f"milestone: `{issue['milestone']}`")
    if issue.get('parent'):
        parts.append(f"parent: `{issue['parent']}`")
    return f" ({', '.join(parts)})" if parts else ""


def render_board_md(store, branch, sha, board_uri=None):
    """Render `.memory/BOARD.md` from `store` at `branch`@`sha`."""
    unmet_for = _unmet_blockers_fn(store)
    short_sha = sha[:7] if sha else '—'
    lines = [
        "<!-- GENERATED BY issues.py — DO NOT EDIT -->",
        "# Backlog Board",
        "",
        f"- **Branch:** {branch}",
        f"- **Ref:** {branch}@{short_sha}",
        f"- **Updated:** {now()}",
    ]
    if board_uri:
        lines.append(f"- **Board:** <{board_uri}>")
    lines.append("")

    open_issues = [i for i in store.issues.values() if not i.get('closed') and effective_status(i) != 'done']
    unmet = {i['id']: unmet_for(i['id']) for i in open_issues}

    in_progress = sorted((i for i in open_issues if effective_status(i) == 'in progress'), key=lambda x: x['id'])
    lines.append("## In Progress")
    if in_progress:
        for i in in_progress:
            lines.append(f"- **{i['id']}** {i['title']}{_format_board_item_meta(i)}")
    else:
        lines.append("_None_")
    lines.append("")

    ready_items = []
    for i in open_issues:
        st = effective_status(i)
        lbls = i.get('labels', [])
        if (st in ('planned', 'needs_spec') and 'tier:epic' not in lbls and 'scope:deferred' not in lbls
                and not any(l.startswith('concept:') for l in lbls) and not unmet[i['id']]):
            scope_rank = 0 if 'scope:baseline' in lbls else 1 if 'scope:differentiator' in lbls else 2
            is_spike = 0 if st == 'planned' else 1
            ice = ice_from_body(i.get('body') or '', lbls) if st == 'planned' else None
            ready_items.append(((scope_rank, is_spike, 0 if ice is not None else 1, -(ice or 0.0), i['id']), i, st, ice))
    ready_items.sort(key=lambda item: item[0])

    lines.append("## Ready / Next")
    if ready_items:
        for _, i, st, ice in ready_items:
            spike_tag = " [SPIKE]" if st == 'needs_spec' else ""
            ice_tag = f" (ICE {ice:g})" if ice is not None else ""
            lines.append(f"- **{i['id']}** {i['title']}{spike_tag}{ice_tag}{_format_board_item_meta(i)}")
    else:
        lines.append("_None_")
    lines.append("")

    in_review = sorted((i for i in open_issues if effective_status(i) == 'in review'), key=lambda x: x['id'])
    lines.append("## In Review")
    if in_review:
        for i in in_review:
            lines.append(f"- **{i['id']}** {i['title']}{_format_board_item_meta(i)}")
    else:
        lines.append("_None_")
    lines.append("")

    blocked_items = sorted(
        (i for i in open_issues
         if effective_status(i) == 'blocked' or (effective_status(i) in ('planned', 'needs_spec') and unmet[i['id']])),
        key=lambda x: x['id'],
    )
    lines.append("## Blocked")
    if blocked_items:
        for i in blocked_items:
            st = effective_status(i)
            blks = unmet[i['id']]
            if st == 'blocked':
                extra = f" (blocked by {', '.join(blks)})" if blks else ""
                lines.append(f"- **{i['id']}** {i['title']} — on hold{extra}{_format_board_item_meta(i)}")
            else:
                spike_tag = " [SPIKE]" if st == 'needs_spec' else ""
                lines.append(f"- **{i['id']}** {i['title']}{spike_tag} — blocked by {', '.join(blks)}{_format_board_item_meta(i)}")
    else:
        lines.append("_None_")
    lines.append("")

    open_epics = sorted((i for i in open_issues if 'tier:epic' in i.get('labels', [])), key=lambda x: x['id'])
    open_milestones = sorted({i['milestone'] for i in open_issues if i.get('milestone')})
    lines.append("## Open Epics / Milestones")
    if open_epics or open_milestones:
        for ep in open_epics:
            children = [c for c in store.issues.values() if c.get('parent') == ep['id']]
            done_n = sum(1 for c in children if effective_status(c) == 'done')
            ms_txt = f" (`{ep['milestone']}`)" if ep.get('milestone') else ""
            lines.append(f"- **{ep['id']}** {ep['title']} — {done_n}/{len(children)} slices done{ms_txt}")
        for ms in open_milestones:
            ms_all = [x for x in store.issues.values() if x.get('milestone') == ms]
            done_n = sum(1 for x in ms_all if effective_status(x) == 'done')
            lines.append(f"- **Milestone `{ms}`** — {done_n}/{len(ms_all)} done")
    else:
        lines.append("_None_")

    return '\n'.join(lines).rstrip() + '\n'


def _refresh_views(tracker, force=False):
    """Project gitignored `.memory/BOARD.md` and `.memory/board.html` from post-CAS `head(tracker.ref)`."""
    sha = head(tracker.ref)
    if sha is None:
        if force:
            tracker.store()
        return None
    write_md = force or _is_gitignored('.memory/BOARD.md')
    write_html = force or _is_gitignored('.memory/board.html')
    if not write_md and not write_html:
        return None

    store = Store(read_tree(sha))
    board_md = at_top('.memory/BOARD.md')
    board_html = at_top('.memory/board.html')
    board_uri = board_html.resolve().as_uri()

    if write_md:
        _atomic_write(board_md, render_board_md(store, tracker.branch, sha, board_uri))
    if write_html:
        try:
            html, _ = _build_board_html(store, list(store.issues.values()))
            _atomic_write(board_html, html)
        except IssuesError:
            if force:
                raise
    return board_md, board_html, board_uri


def _filter_issues(store, items, a):
    """Filter issues by optional `--milestone` and resolved `--parent` (matching parent or itself)."""
    if a.milestone:
        items = [i for i in items if i['milestone'] == a.milestone]
    if a.parent:
        parent_id = store.resolve(a.parent)['id']
        items = [i for i in items if i['parent'] == parent_id or i['id'] == parent_id]
    return items


def cmd_board(store, a):
    if getattr(a, 'open', False):
        a.web = True
    issues_list = _filter_issues(store, list(store.issues.values()), a)

    if a.web:
        return _render_board_html(store, issues_list, a)

    lines = []
    as_md = bool(a.md)
    for st in STATUSES:
        group = [i for i in issues_list if effective_status(i) == st]
        if not group:
            continue
        title = st.replace('_', ' ').title()
        if as_md:
            lines.append(f"## {title} ({len(group)})")
        else:
            lines.append(f"=== {title} ({len(group)}) ===")
        for i in sorted(group, key=lambda x: x['id']):
            size = next((l.split(':')[1] for l in i['labels'] if l.startswith('size:')), None)
            size_txt = f"  [size:{size}]" if (size and not as_md) else (f" `size:{size}`" if size else "")
            blk_txt = ""
            if i['blocked_by']:
                blk = ','.join(sorted(i['blocked_by']))
                blk_txt = f" [BLOCKED by {blk}]" if not as_md else f" *(blocked by {blk})*"
            if as_md:
                lines.append(f"- **{i['id']}** {i['title']}{size_txt}{blk_txt}")
            else:
                lines.append(f"{i['id']}  {i['title']}{size_txt}{blk_txt}")
        lines.append("")

    text = '\n'.join(lines).strip()
    if a.md:
        path = Path(a.md)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + '\n', encoding='utf-8')
        return f"[BOARD] wrote {path}"
    return text or "[BOARD-EMPTY]"


def cmd_summary(store, a):
    issues_list = _filter_issues(store, [i for i in store.issues.values() if effective_status(i) != 'done'], a)
    if not issues_list:
        return "[NO-ISSUES] no open issues match"
    rows = ["| ID | Title | Status | Milestone | Blocked By | Claimed By |",
            "|:---|:---|:---|:---|:---|:---|"]
    for i in sorted(issues_list, key=lambda x: x['id']):
        mid = i['id']
        title = i['title'].replace('|', '/')
        st = effective_status(i)
        ms = i.get('milestone') or '—'
        blk = ','.join(sorted(i.get('blocked_by') or [])) or '—'
        clm = i.get('claimed_by') or '—'
        rows.append(f"| {mid} | {title} | {st} | {ms} | {blk} | {clm} |")
    return '\n'.join(rows)




# --- writes ---------------------------------------------------------------------------------------------------------

def slug(title):
    words = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-').split('-')
    out = ''
    for w in words:
        if len(out) + len(w) + 1 > 40 and out:
            break
        out = f"{out}-{w}" if out else w
    return out or 'issue'


def new_id(store, title):
    nxt = max((_local_number(k) or 0 for k in store.issues), default=0) + 1
    return f"BT-L-{nxt:03d}-{slug(title)}"


def _status(value):
    if value not in STATUSES:
        raise IssuesError(f"[ERROR] status {value!r} is not one of {', '.join(STATUSES)}")
    return value


def _labels(values):
    out = []
    for v in values or ():
        out += csv_list(v)
    return out


def _resolve_ref(store, ident, what):
    """Resolve an exact id or numeric shorthand to its canonical stored id; preserve [AMBIGUOUS] errors."""
    try:
        return store.resolve(ident)['id']
    except AmbiguousIssueError:
        raise
    except IssuesError as e:
        raise IssuesError(f"[ERROR] {what} {ident} not found") from e


def _cycle(store, start):
    """The blocked-by cycle through `start` (a list of ids) or None."""
    stack, seen = [(start, [start])], set()
    while stack:
        node, trail = stack.pop()
        for nxt in store.issues.get(node, {}).get('blocked_by', []):
            if nxt == start:
                return trail + [start]
            if nxt not in seen:
                seen.add(nxt)
                stack.append((nxt, trail + [nxt]))
    return None


def _body(path):
    return Path(path).read_text(encoding='utf-8-sig').replace('\r\n', '\n').strip('\n') if path else ''


def cmd_create(store, a):
    labels = _labels(a.label)
    status = next((l[7:] for l in labels if l.startswith('status:')), None)
    labels = [l for l in labels if not l.startswith('status:')]
    raw_parent = None if (a.parent or '—') in NONE_TOKENS else a.parent
    parent = _resolve_ref(store, raw_parent, 'parent or blocker') if raw_parent else None
    blockers = list(dict.fromkeys(_resolve_ref(store, b, 'parent or blocker') for b in csv_list(a.blocked_by)))
    bt = new_id(store, a.title)
    issue = {'type': 'issue', 'id': bt, 'title': a.title, 'status': _status(a.status or status or 'planned'),
             'labels': labels, 'milestone': None if (a.milestone or '—') in NONE_TOKENS else a.milestone,
             'parent': parent, 'blocked_by': blockers, 'claimed_by': None, 'created': today(), 'updated': now(),
             'closed': None, 'close_reason': None, 'body': _body(a.body_file), 'comments': []}
    store.issues[bt] = issue
    return store.changes(issue), bt


def cmd_set(store, a):
    issue = store.get(a.id)
    bt = issue['id']
    if a.status:
        if issue['closed'] and a.status != 'done':
            raise IssuesError(f"[ERROR] {bt} is closed: `reopen` it first")
        issue['status'] = _status(a.status)
        if a.status == 'done' and not issue['closed']:  # done == closed, as on GitHub: archive it now
            issue.update(closed=today(), close_reason='completed', claimed_by=None)
    for l in _labels(a.add_label):
        if l.startswith('status:'):
            raise IssuesError("[ERROR] status is a field: use --status")
        if l not in issue['labels']:
            issue['labels'].append(l)
    issue['labels'] = [l for l in issue['labels'] if l not in _labels(a.remove_label)]
    if a.milestone is not None:
        issue['milestone'] = None if a.milestone in NONE_TOKENS else a.milestone
    if a.parent is not None:
        if a.parent in NONE_TOKENS:
            issue['parent'] = None
        else:
            parent = _resolve_ref(store, a.parent, 'parent')
            if parent == bt:
                raise IssuesError(f"[ERROR] {bt} cannot be its own parent")
            issue['parent'] = parent
    add = [_resolve_ref(store, b, 'blocker') for b in csv_list(a.add_blocker)]
    if bt in add:
        raise IssuesError(f"[ERROR] {bt} cannot block itself")
    rem = set()
    for b in csv_list(a.remove_blocker):
        try:
            rem.add(store.resolve(b)['id'])
        except AmbiguousIssueError:
            raise
        except IssuesError:
            rem.add(b)  # allow removing a dangling literal id when cleaning up broken refs
    issue['blocked_by'] = [b for b in issue['blocked_by'] + [b for b in add if b not in issue['blocked_by']] if b not in rem]
    if add and (cyc := _cycle(store, bt)):
        raise IssuesError(f"[ERROR] blocked-by cycle: {' <- '.join(cyc)}")
    if a.title:
        issue['title'] = a.title
    if a.body_file:
        issue['body'] = _body(a.body_file)
    issue['updated'] = now()
    return store.changes(issue), bt


def _comment_entry(text):
    lines = text.replace('\r\n', '\n').strip('\n').split('\n')
    return '\n'.join([f"- {today()}: {lines[0]}"] + [f"  {l}" for l in lines[1:]])


def _read_audit(a):
    """Parse and validate optional `--audit-json` / `--audit-file` as one audit telemetry dict, or None."""
    audit_json = getattr(a, 'audit_json', None)
    audit_file = getattr(a, 'audit_file', None)
    if audit_json is not None and audit_file is not None:
        raise IssuesError("[ERROR] give --audit-json or --audit-file, not both")
    raw = audit_json
    if audit_file is not None:
        try:
            raw = Path(audit_file).read_text(encoding='utf-8-sig')
        except (OSError, ValueError) as e:
            raise IssuesError(f"[ERROR] cannot read --audit-file: {e}") from e
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise IssuesError(f"[ERROR] audit findings are not JSON: {e}") from e
    try:
        return validate_audit_payload(data)
    except ValueError as e:
        raise IssuesError(f"[ERROR] {e}") from e


def cmd_comment(store, a):
    audit = getattr(a, '_audit', None)
    if audit is None and (getattr(a, 'audit_json', None) is not None or getattr(a, 'audit_file', None) is not None):
        audit = _read_audit(a)
    issue = store.get(a.id)
    bt = issue['id']
    text = a.body if a.body is not None else _body(a.body_file)
    if text.lstrip().startswith('<!-- stratos:resume -->'):
        # A resume note is folder state: one gitignored file per issue, replaced whole (tracker-verbs-local.md).
        note = at_top('.memory/resume') / f"{bt}.md"
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(text, encoding='utf-8')
        return {}, bt
    if audit is not None:
        marker = f"<!-- stratos:audit {json.dumps(audit, separators=(',', ':'), ensure_ascii=False)} -->"
        text = f"{text.rstrip()}\n{marker}" if text.strip() else marker
    issue['comments'].append(_comment_entry(text))
    issue['updated'] = now()
    return store.changes(issue), bt


def current_branch():
    rc, out = _git('branch', '--show-current', check=False)
    return out.strip() if rc == 0 and out.strip() else 'unknown'


def cmd_claim(store, a):
    issue = store.get(a.id)
    bt = issue['id']
    who = a.by or current_branch()
    if issue['closed'] or issue['status'] == 'done':
        raise IssuesError(f"[ERROR] {bt} is done")
    if issue['claimed_by'] not in (None, who):
        raise IssuesError(f"[CLAIMED {bt} by {issue['claimed_by']}]")
    if issue['status'] == 'in progress' and issue['claimed_by'] == who:
        return {}, bt
    issue.update(status='in progress', claimed_by=who, updated=now())
    return store.changes(issue), bt


def _close_issue(issue, reason):
    issue.update(status='done', closed=issue['closed'] or today(), close_reason=reason, claimed_by=None, updated=now())


def _reopen_issue(issue, status):
    issue.update(status=_status(status), closed=None, close_reason=None, updated=now())


def cmd_close(store, a):
    issue = store.get(a.id)
    bt = issue['id']
    if a.reason not in REASONS:
        raise IssuesError(f"[ERROR] --reason must be one of {', '.join(REASONS)}")
    if issue['closed'] and issue['close_reason'] == a.reason:
        return {}, bt
    _close_issue(issue, a.reason)
    return store.changes(issue), bt


def cmd_reopen(store, a):
    issue = store.get(a.id)
    bt = issue['id']
    _reopen_issue(issue, a.status or 'planned')
    return store.changes(issue), bt


def cmd_label(store, a):
    if not re.fullmatch(r'area:[\w<>-]+', a.name):
        raise IssuesError(f"[ERROR] only project `area:*` labels are added locally; {a.name!r} needs a "
                          "label-taxonomy change")
    if a.name in store.areas:
        return {}, a.name
    return {README: store.files.get(README, README_TEXT).rstrip('\n') + f"\n- {a.name}\n"}, a.name


def cmd_apply_moves(store, a):
    """Batch status writer for human-driven moves (the board's payload). Grammar, one move per line: `<id> [anything]
    -> <status>`; blank lines, `#` comments and the board's `Please apply ...` header are ignored; the status is what
    follows the LAST `->`, in any case, with `_` or spaces (`Needs Spec`, `in_progress`). Atomic: any line that does
    not parse, an unknown id or status, or a refused move applies nothing (exit 1, every offending line listed). A card
    that ends the batch in `in progress`, `in review` or `done` with an open blocker (as `ready` judges) is refused."""
    text = getattr(a, '_moves_text', None)  # a lost write race re-runs this function; stdin can be read only once
    if text is None:
        source = a.file
        if source == '-' or not source:
            text = sys.stdin.read()
        else:
            p = at_top(source)
            if not p.is_file():
                raise IssuesError(f"[ERROR] file not found: {source}")
            text = p.read_text(encoding='utf-8-sig')
        a._moves_text = text

    spellings = {st.replace('_', ' '): st for st in STATUSES}
    cur_branch = current_branch()
    force = a.force
    problems, applied, touched, moved_at, merged_ok = [], [], {}, {}, {}

    def merged(bt):
        if bt not in merged_ok:
            res = _detect_merged(store, bt)
            merged_ok[bt] = bool(res) and res[0] == 'merged'
        return merged_ok[bt]

    n_moves = 0
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or (line.startswith('#') and not re.match(r'^#\d+(?::|\s)', line)) or line.startswith('Please apply'):
            continue
        n_moves += 1
        left, arrow, right = line.rpartition('->')
        if not arrow or not left.strip():
            problems.append(f"line {n}: not a move (expected `<id> ... -> <status>`): {line}")
            continue
        raw_bt = left.split(None, 1)[0].rstrip(':')
        target = spellings.get(' '.join(right.lower().replace('_', ' ').split()))
        try:
            issue = store.resolve(raw_bt)
        except AmbiguousIssueError as e:
            problems.append(f"line {n}: {e}")
            continue
        except IssuesError:
            problems.append(f"line {n}: unknown id {raw_bt}")
            continue
        bt = issue['id']
        if target is None:
            problems.append(f"line {n}: unknown status {right.strip()!r} (one of: {', '.join(STATUSES)})")
            continue
        old = effective_status(issue)
        if old == target:
            continue
        if issue.get('claimed_by') and issue['claimed_by'] != cur_branch and not force:
            problems.append(f"line {n}: [CLAIMED {bt} by {issue['claimed_by']}] use --force to move")
            continue
        # "the merge closes": an epic or standalone issue in review is closed by its merge, never by a drag
        if (target == 'done' and old == 'in review' and ('tier:epic' in issue['labels'] or not issue['parent'])
                and not force and not merged(bt)):
            problems.append(f"line {n}: {bt} is in review and not merged (its merge closes it; `issues.py merged "
                            "--close` does it); use --force to override")
            continue
        if target == 'done':
            _close_issue(issue, 'completed')
        elif issue.get('closed'):
            _reopen_issue(issue, target)
        else:
            issue.update(status=target, updated=now())
        touched[bt], moved_at[bt] = issue, n
        applied.append(f"{bt}: {old} -> {target}")

    # a blocker is judged on the batch end state, so a blocker moved to done in the same payload clears its dependent
    if not force:
        rows, merged_of = store.rows(), None
        for bt, issue in touched.items():
            if effective_status(issue) not in GUARDED:
                continue
            for blk in sorted(effective_blockers(bt, rows)):
                if merged_of is None:  # make_merged_of reads git: only once a guarded move needs it
                    merged_of = make_merged_of(store)
                verdict, _, why = edge_verdict(bt, blk, rows, merged_of)
                if verdict != 'OK':
                    problems.append(f"line {moved_at[bt]}: [BLOCKED {bt} <- {blk}] {why}; use --force to move")

    if not n_moves and not problems:
        raise IssuesError("[ERROR] apply-moves: no moves found (expected lines `<id> ... -> <status>`)")
    if problems:
        raise IssuesError("[ERROR] apply-moves refused, nothing applied:\n" + '\n'.join(f"  {p}" for p in problems))

    dry = a.dry_run
    summary = (f"[APPLY-MOVES] dry run: {len(applied)} move(s) would apply, nothing written" if dry
               else f"[APPLY-MOVES] applied {len(applied)} move(s)" + ('' if applied else ' (already in place)'))
    changes = {}
    if not dry:
        for issue in touched.values():
            changes.update(store.changes(issue))
    return changes, '\n'.join(applied + [summary])


# --- check ----------------------------------------------------------------------------------------------------------

def known_label(label, areas):
    prefix, _, value = label.partition(':')
    return value in CANONICAL.get(prefix, ()) or (prefix == 'area' and label in areas)


def check(store):
    findings = []
    for bt, i in sorted(store.issues.items()):
        def bad(why):
            findings.append(f"[CHECK-FAIL {bt}] {why}")
        if i['_path'] != path_of(i):
            bad(f"file {i['_path']} does not match its id or closed state")
        if i['status'] not in STATUSES:
            bad(f"status {i['status']!r}")
        if i['closed'] and i['status'] != 'done':
            bad("closed but not done")
        for l in i['labels']:
            if l.startswith('status:'):
                bad(f"status label {l} (status is a field)")
            elif not known_label(l, store.areas):
                bad(f"unknown label {l}")
        if not any(l.startswith('concept:') for l in i['labels']):
            count = {p: sum(l.startswith(p + ':') for l in i['labels']) for p in ('type', 'mode', 'size')}
            if 'tier:slice' in i['labels'] and any(count[p] != 1 for p in count):
                bad("a slice needs exactly one type:, mode: and size:")
            if 'tier:epic' in i['labels'] and (count['type'] != 1 or count['mode'] or count['size']):
                bad("an epic needs one type: and no mode: or size:")
        if i['parent'] == bt:
            bad("its own parent")
        if i['status'] == 'done' and not i['closed']:
            bad("done but not closed: run `issues.py close`")
        if i['parent'] and i['parent'] not in store.issues:
            bad(f"parent {i['parent']} not found")
        for b in i['blocked_by']:
            if b == bt or b not in store.issues:
                bad(f"blocker {b} {'is itself' if b == bt else 'not found'}")
        if (cyc := _cycle(store, bt)) and bt == min(cyc):
            bad(f"blocked-by cycle: {' <- '.join(cyc)}")
    return findings


# --- sync -----------------------------------------------------------------------------------------------------------

def _merge_issue(base, ours, theirs):
    """Field merge of one issue changed on both sides: a field one side left at base takes the other side; both
    changed -> the newer `updated` (ours on a tie); comment lines are a union in order."""
    newer = theirs if (theirs.get('updated') or '') > (ours.get('updated') or '') else ours
    merged = {}
    for key in FIELDS + ('body',):
        b = base.get(key) if base else None
        o, t = ours.get(key), theirs.get(key)
        merged[key] = t if o == b else o if t == b else newer.get(key)
    seen = list(ours['comments'])
    merged['comments'] = seen + [c for c in theirs['comments'] if c not in seen]
    merged['_path'] = ours['_path']
    return merged


def merge_stores(base, ours, theirs):
    """{path: text | None} that turns `ours` into the merge of `ours` and `theirs` over `base`."""
    changes = {}
    for bt in sorted(set(ours.issues) | set(theirs.issues)):
        b, o, t = base.issues.get(bt), ours.issues.get(bt), theirs.issues.get(bt)
        if t is None or (o is not None and render_issue(t) == render_issue(o)):
            continue
        if o is None:
            merged = dict(t, _path=None)
        elif b is not None and render_issue(o) == render_issue(b):
            merged = dict(t, _path=o['_path'])
        else:
            merged = _merge_issue(b, o, t)
        if o is None or render_issue(merged) != render_issue(o) or path_of(merged) != o['_path']:
            changes.update(ours.changes(merged))
    for area in theirs.areas:
        if area not in ours.areas:
            ours.areas.append(area)
            changes[README] = ours.files.get(README, README_TEXT).rstrip('\n') + '\n' + '\n'.join(
                f"- {a}" for a in ours.areas if f"- {a}" not in ours.files.get(README, '')) + '\n'
    return changes


def cmd_sync(tracker, remote):
    rc, _ = _git('fetch', '-q', remote, f'+{tracker.ref}:refs/remotes/{remote}/{tracker.branch}', check=False)
    theirs = head(f'refs/remotes/{remote}/{tracker.branch}') if rc == 0 else None
    if theirs is None:
        return f"[SYNC-LOCAL-ONLY] {remote} has no {tracker.branch}; push it with the next ship push"
    for _ in range(MAX_RETRIES + 1):
        ours = head(tracker.ref)
        if ours == theirs:
            return "[SYNC-UP-TO-DATE]"
        if ours is None or _git('merge-base', '--is-ancestor', ours, theirs, check=False)[0] == 0:
            if update_ref(tracker.ref, theirs, ours):
                _refresh_views(tracker)
                return "[SYNC-FF]"
            continue
        if _git('merge-base', '--is-ancestor', theirs, ours, check=False)[0] == 0:
            return f"[SYNC-AHEAD] local {tracker.branch} has commits {remote} lacks; push it with the next ship push"
        base = _git('merge-base', ours, theirs).strip()
        o = Store(read_tree(ours))
        changes = merge_stores(Store(read_tree(base)), o, Store(read_tree(theirs)))
        new = commit([ours, theirs], ours, changes, f"issues: merge {remote}/{tracker.branch}")
        if update_ref(tracker.ref, new, ours):
            _refresh_views(tracker)
            return f"[SYNC-MERGED] {len(changes)} file(s) field-merged"
    raise IssuesError(f"[CONFLICT] {tracker.branch} kept moving during sync; nothing written")


# --- migrate (one-shot: a v5 BACKLOG_MAP.md becomes the store) -----------------------------------------------------

def _ice_lines(cell):
    m = re.search(r'I:\s*([0-9.]+)\s*,\s*C:\s*([0-9.]+\s*%?)', cell or '')
    return [f"- **Impact:** {m.group(1)}", f"- **Confidence:** {m.group(2).replace(' ', '')}"] if m else []


def _row_cells(line):
    """(BT id, raw `|`-split cells) of a BACKLOG_MAP data row, else None (header, separator, placeholder)."""
    if not line.lstrip().startswith('|'):
        return None
    raw = line.split('|')
    if len(raw) < 11:  # leading + trailing empty cells around 9 columns
        return None
    bt = raw[1].strip()
    if not re.match(r'^BT-((?:L|LOCAL)-)?\S+$', bt) or bt == 'BT-XXX':
        return None
    return bt, raw


def map_rows(text):
    """The 9-cell v5 BACKLOG_MAP data rows as [{id, title, status, labels, milestone, parent, blocked_by, ice, refs}]
    (the cells as written, none tokens dropped from the lists). Pure."""
    out = []
    for line in text.splitlines():
        hit = _row_cells(line)
        if hit:
            bt, raw = hit
            c = [x.strip() for x in raw]
            out.append({'id': bt, 'title': c[2], 'status': c[3], 'labels': csv_list(c[4]), 'milestone': c[5],
                        'parent': c[6], 'blocked_by': csv_list(c[7]), 'ice': c[8], 'refs': c[9]})
    return out


def parse_backlog(path):
    """{BT-id: {status, labels, milestone, parent, blocked_by}} of a map file, in reconcile.py's row shape."""
    return {r['id']: make_row(r['status'], r['labels'], r['milestone'], r['parent'], r['blocked_by'])
            for r in map_rows(Path(path).read_text(encoding='utf-8'))}


def migrate_issues(map_text, map_path):
    """{path: text} of the store a BACKLOG_MAP holds: one file per row (done rows archived), README with its areas."""
    files, areas = {}, []
    for line in map_text.splitlines():
        if '**Area (`area:xxx`)**' in line:
            areas = [a for a in re.findall(r'`(area:[^`]+)`', line) if '<' not in a and a != 'area:xxx']
    for r in map_rows(map_text):
        done = r['status'] == 'done'
        body = [f"Migrated from `{map_path}`."]
        if ice := _ice_lines(r['ice']):
            body.append('\n'.join(ice))
        if r['refs'] not in NONE_TOKENS:
            body.append(f"Refs: {r['refs']}")
        issue = {'type': 'issue', 'id': r['id'], 'title': r['title'],
                 'status': r['status'] if r['status'] in STATUSES else 'planned',
                 'labels': [l for l in r['labels'] if not l.startswith('status:')],
                 'milestone': None if r['milestone'] in NONE_TOKENS else r['milestone'],
                 'parent': None if r['parent'] in NONE_TOKENS else r['parent'], 'blocked_by': r['blocked_by'],
                 'claimed_by': None, 'created': today(), 'updated': today(),
                 'closed': today() if done else None, 'close_reason': 'completed' if done else None,
                 'body': '\n\n'.join(body), 'comments': []}
        files[path_of(issue)] = render_issue(issue)
    files[README] = README_TEXT + ''.join(f"- {a}\n" for a in areas)
    return files


def cmd_migrate(tracker, map_path):
    src = at_top(map_path)
    if not src.exists():
        raise IssuesError(f"[ERROR] {map_path} not found: nothing to migrate")
    old = head(tracker.ref)
    if old and Store(read_tree(old)).issues:
        raise IssuesError(f"[ERROR] branch {tracker.branch} already holds issues: the map was migrated before")
    files = migrate_issues(src.read_text(encoding='utf-8'), map_path)  # an `init`-only branch is built upon
    if not update_ref(tracker.ref, commit([old] if old else [], old, files, f"issues: migrate {map_path}"), old):
        raise IssuesError(f"[CONFLICT] {tracker.branch} appeared during the migration; nothing written")
    dest = src.parent / 'archive' / f"BACKLOG_MAP.{today()}.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    src.replace(dest)
    _refresh_views(tracker)
    return f"[MIGRATED] {len(files) - 1} issue(s) to {tracker.branch}; map moved to {dest.relative_to(at_top('.')).as_posix()}"


# --- CLI ------------------------------------------------------------------------------------------------------------

def parser():
    ap = argparse.ArgumentParser(description="Local tracker backend: one file per issue on the <repo>/issues branch.")
    ap.add_argument('--arch', default=ARCH_DEFAULT, help="ARCHITECTURE.md holding `tracker_branch:`")
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('get'); p.add_argument('id')
    p = sub.add_parser('list')
    p.add_argument('--status'); p.add_argument('--label', action='append'); p.add_argument('--milestone')
    p.add_argument('--parent'); p.add_argument('--all', action='store_true')
    sub.add_parser('wip')
    p = sub.add_parser('children'); p.add_argument('id')
    p = sub.add_parser('blockers'); p.add_argument('id')
    sub.add_parser('ready')
    sub.add_parser('branch')
    p = sub.add_parser('create')
    p.add_argument('--title', required=True); p.add_argument('--label', action='append')
    p.add_argument('--status'); p.add_argument('--milestone'); p.add_argument('--parent')
    p.add_argument('--blocked-by'); p.add_argument('--body-file')
    p = sub.add_parser('set'); p.add_argument('id')
    p.add_argument('--status'); p.add_argument('--add-label', action='append'); p.add_argument('--remove-label', action='append')
    p.add_argument('--milestone'); p.add_argument('--parent'); p.add_argument('--add-blocker'); p.add_argument('--remove-blocker')
    p.add_argument('--title'); p.add_argument('--body-file')
    p = sub.add_parser('comment'); p.add_argument('id')
    g = p.add_mutually_exclusive_group(required=True); g.add_argument('--body'); g.add_argument('--body-file')
    p.add_argument('--audit-json', help='audit telemetry JSON object for this slice')
    p.add_argument('--audit-file', help='path to audit telemetry JSON file (PowerShell-safe)')
    p = sub.add_parser('claim'); p.add_argument('id'); p.add_argument('--by')
    p = sub.add_parser('close'); p.add_argument('id'); p.add_argument('--reason', default='completed')
    p = sub.add_parser('reopen'); p.add_argument('id'); p.add_argument('--status')
    p = sub.add_parser('label'); p.add_argument('name')
    sub.add_parser('init')
    sub.add_parser('check')
    sub.add_parser('refresh', help='regenerate .memory/BOARD.md and .memory/board.html')
    p = sub.add_parser('sync'); p.add_argument('--remote', default='origin')
    p = sub.add_parser('migrate'); p.add_argument('--map', default=MAP_DEFAULT)
    p = sub.add_parser('merged'); p.add_argument('--close', action='store_true')
    p = sub.add_parser('board')
    p.add_argument('--milestone')
    p.add_argument('--parent')
    p.add_argument('--md', nargs='?', const='.tmp/board.md', default=None)
    p.add_argument('--web', action='store_true', help='render interactive HTML board')
    p.add_argument('--out', default='.tmp/render/board.html', help='output HTML path')
    p.add_argument('--open', action='store_true', help='launch the browser on the page (never done by default)')
    p = sub.add_parser('summary', help='output a concise markdown table of open issues')
    p.add_argument('--milestone')
    p.add_argument('--parent')
    p = sub.add_parser('apply-moves')
    p.add_argument('file', nargs='?', default='-', help='file with moves (default: stdin)')
    p.add_argument('--force', action='store_true', help='move claimed issues; close an unmerged epic or standalone issue; move past an open blocker')
    p.add_argument('--dry-run', action='store_true', help='parse and validate, print the moves, write nothing')
    return ap


WRITES = {'create': cmd_create, 'set': cmd_set, 'comment': cmd_comment, 'claim': cmd_claim, 'close': cmd_close,
          'reopen': cmd_reopen, 'label': cmd_label, 'apply-moves': cmd_apply_moves}


def _dump(value):
    return json.dumps(value, ensure_ascii=False)


def run(a, out):
    if frontmatter_key(at_top(a.arch), 'tracker') == 'github':  # a stale local store must not read as the live one
        raise IssuesError("[TRACKER-GITHUB] issues.py is the local backend; use the gh forms (references/tracker-verbs-github.md)")
    tracker = Tracker(a.arch)
    if a.cmd == 'branch':
        out(tracker.branch)
    elif a.cmd == 'init':
        made = tracker.write(lambda s: ({} if s.files else {README: README_TEXT}, bool(not s.files)),
                             "issues: init", allow_new=True)
        out(f"[INIT {tracker.branch}]" if made else f"[INIT-EXISTS {tracker.branch}]")
    elif a.cmd == 'sync':
        out(cmd_sync(tracker, a.remote))
    elif a.cmd == 'migrate':
        out(cmd_migrate(tracker, a.map))
    elif a.cmd == 'merged':
        if a.close:
            out(tracker.write(lambda s: cmd_merged(s, a), "issues: merged --close"))
        else:
            _, text = cmd_merged(tracker.store(), a)
            out(text)
    elif a.cmd == 'board':
        out(cmd_board(tracker.store(), a))
    elif a.cmd == 'refresh':
        board_md, board_html, board_uri = _refresh_views(tracker, force=True)
        out(f"[REFRESH] wrote {board_md} and {board_html} ({board_uri})")
    elif a.cmd == 'summary':
        out(cmd_summary(tracker.store(), a))
    elif a.cmd in WRITES:
        if a.cmd == 'comment':
            a._audit = _read_audit(a)
        out(tracker.write(lambda s: WRITES[a.cmd](s, a), f"issues: {a.cmd} {getattr(a, 'id', '') or getattr(a, 'title', '') or getattr(a, 'name', '') or getattr(a, 'file', '')}".strip()))
    else:
        store = tracker.store()
        if a.cmd == 'get':
            out(_dump(full(store.get(a.id))))
        elif a.cmd == 'list':
            parent = store.resolve(a.parent)['id'] if a.parent else None
            out(_dump(select(store, status=a.status, labels=a.label or (), milestone=a.milestone, parent=parent,
                             include_closed=a.all)))
        elif a.cmd == 'wip':
            out(_dump(select(store, status='in progress')))
        elif a.cmd == 'children':
            bt = store.get(a.id)['id']
            out(_dump(select(store, parent=bt, include_closed=True)))
        elif a.cmd == 'blockers':
            rows = store.rows()
            out(_dump([{'id': b, 'title': store.issues[b]['title'] if b in rows else None,
                        'status': rows[b]['status'] if b in rows else None} for b in store.get(a.id)['blocked_by']]))
        elif a.cmd == 'ready':
            lines, other = ready(store)
            out('\n'.join(lines + other))
        elif a.cmd == 'check':
            findings = check(store)
            out('\n'.join(findings) if findings else f"[CHECK-OK {len(store.issues)} issue(s)]")
            return 1 if findings else 0
    return 0


def main(argv=None, out=print):
    a = parser().parse_args(argv)
    try:
        return run(a, out)
    except IssuesError as e:
        out(str(e))
        return 1


if __name__ == '__main__':
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())

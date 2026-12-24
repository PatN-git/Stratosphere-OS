#!/usr/bin/env python3
"""nightly_scan.py — read-only session pre-pass for 0d Phase 1: tool calls and failures per session.

  nightly_scan.py [--since ISO] [--project PATH] [--json]
                  [--claude-root DIR] [--agy-root DIR] [--state FILE]

Scans the transcripts of BOTH hosts for sessions with activity since a watermark, scoped to one project:
  Claude Code  <claude-root>/<project slug>/*.jsonl   (default ~/.claude/projects; the slug is the project path
                with every non-alphanumeric character replaced by `-`; worktree folders `<slug>--claude-worktrees-*` count)
  Antigravity  <agy-root>/*/.system_generated/logs/transcript.jsonl   (default ~/.gemini/antigravity/brain;
                sessions are not keyed by project: one belongs here when a majority of its non-infra tool-call
                paths (Cwd / AbsolutePath / TargetFile / Path; ~/.gemini, ~/.claude, and OS temp dirs excluded
                from denominator; same-repo ~/.gemini/antigravity/worktrees/<project.name>/* counted in-project)
                land under --project; string args may be JSON-quoted, those keys are unquoted)
--since defaults to `last_run` in --state (default <project>/docs/nightly/.last-run.json, loaded read-only through
nightly_state.py), else 24 hours ago. A session is listed when it has records at or after the watermark; only
those records are counted. Its start is its first such record.

Claude Code subagent transcripts (<slug>/<session>/subagents/*.jsonl) are scanned too and listed as their own
`sub` lines named <session>/<agent file>; `tool-results/` folders are not transcripts and are ignored.

Prints, per host, sessions / tool calls / errors; per session id, start, calls, errors, repeats (most errors first,
which is 0d's sampling order; `repeats` = calls whose tool and command/target already appeared in the same session,
the redundant-call signal); per failing call the tool name and its command/target, whitespace-collapsed, secret-looking
values masked, cut at 120 chars. Claude: the tool_use whose tool_result has is_error. Antigravity: each call of a
step whose status is ERROR/INVALID or that carries `error` (a failing step counts once, however many calls it has),
with an optional masked single-line `error` snippet (cut at 100 chars, omitted when empty) from `rec["error"]`;
call-less GENERIC steps correlate in FIFO order against the prior non-failing PLANNER_RESPONSE's tool_calls
(falling back to the last call only if the queue was never drained, else GENERIC).
Closes with `skipped: N unparsable/unknown records`. The transcript formats are undocumented host internals, so an
unreadable record is counted, never fatal.

Never prints message text, thinking, tool output or any key name from a record: only the fixed fields above
(including the masked, 100-char-capped `error` snippet on failing Antigravity calls).
Writes nothing. Stdlib only.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nightly_state  # noqa: E402  (read-only `load` for the watermark)

LIMIT = 120
ERROR_LIMIT = 100
MAX_SHOWN = 8  # failing calls listed per session in text mode (--json has all)
CLAUDE_TARGET_KEYS = ('command', 'file_path', 'path', 'notebook_path', 'pattern', 'url')
AGY_SCOPE_KEYS = ('Cwd', 'AbsolutePath', 'TargetFile', 'Path')
AGY_TARGET_KEYS = ('CommandLine', 'TargetFile', 'AbsolutePath', 'Path')
AGY_RANGE_KEYS = ('StartLine', 'EndLine', 'offset', 'limit')
MUTATING_TOOLS = frozenset({
    'edit_file', 'write_file', 'replace_file_content', 'multi_replace_file_content',
    'write_to_file', 'Edit', 'MultiEdit', 'Write', 'NotebookEdit',
})
READ_TOOLS = frozenset({'read_file', 'view_file', 'Read'})
NAME_RE = re.compile(r'^[\w.:\-]{1,60}$')
MASKS = ((re.compile(r'\beyJ[\w-]+\.[\w-]+\.[\w-]+'), '***'),
         (re.compile(r'(?i)\bbearer\s+\S+'), 'Bearer ***'),
         (re.compile(r'(?i)(--[\w-]*(?:token|password|passwd|secret|api-?key)[\w-]*)[ =]\S+'), r'\1=***'),
         (re.compile(r'(?i)\b(\w*(?:token|secret|passw(?:or)?d|api[_-]?key|authorization)\w*)\s*[=:]\s*\S+'), r'\1=***'),
         (re.compile(r'\b(?:gh[pousr]_|sk-|xox[abp]-|AKIA)[A-Za-z0-9_\-]{8,}'), '***'))


def parse_ts(value):
    """Aware datetime from an ISO string or epoch seconds/milliseconds; naive means local time; else None."""
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return datetime.datetime.fromtimestamp(value / 1000 if value > 1e11 else value, datetime.timezone.utc)
        if isinstance(value, str):
            dt = datetime.datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
            return dt if dt.tzinfo else dt.astimezone()
    except (ValueError, OverflowError, OSError):
        pass
    return None


def fmt(dt):
    return dt.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if dt else '-'


def claude_slug(project):
    """Claude Code's project folder name: every non-alphanumeric character of the path becomes `-`."""
    return re.sub(r'[^A-Za-z0-9]', '-', str(project))


def trim(text, limit=LIMIT):
    """One line, secret-looking values masked, cut at limit characters."""
    text = ' '.join(str(text).split())
    for rx, sub in MASKS:
        text = rx.sub(sub, text)
    return text if len(text) <= limit else text[:limit - 1] + '…'


def tool_name(value):
    return value if isinstance(value, str) and NAME_RE.match(value) else '?'


def first_str(mapping, keys):
    """Value of the first fixed key holding a non-empty string (cut early so a pending call stays small)."""
    if isinstance(mapping, dict):
        for k in keys:
            v = mapping.get(k)
            if isinstance(v, str) and v:
                return v[:LIMIT * 4]
    return ''


def records(path):
    """Yield one parsed JSON object per line; None for a line (or an unreadable file) that cannot be parsed."""
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as f:
            for line in f:
                if line.strip():
                    try:
                        yield json.loads(line)
                    except ValueError:
                        yield None
    except OSError:
        yield None


def _read_span(args):
    """Extract (start, end) tuple for line-range/offset reads, else (None, None)."""
    if isinstance(args, dict):
        if 'StartLine' in args or 'EndLine' in args:
            return (unquote(args.get('StartLine')), unquote(args.get('EndLine')))
        if 'offset' in args or 'limit' in args:
            return (unquote(args.get('offset')), unquote(args.get('limit')))
    return (None, None)


def _norm_path(path):
    return os.path.normcase(os.path.normpath(path)) if path else ''


class Session:
    def __init__(self, sid, sub=False):
        self.id, self.sub, self.start, self.calls, self.errors, self.repeats = sid, sub, None, 0, 0, 0
        self.failing, self.seen, self.called = [], False, set()

    def call(self, tool, target, live, span=(None, None)):
        """Count one tool call; exclude mutating edits/writes from repeats, key reads by range,
        and invalidate seen-read keys for a target path when mutated."""
        if live:
            self.calls += 1
        if tool in MUTATING_TOOLS:
            if target:
                norm = _norm_path(target)
                self.called = {k for k in self.called if not (k[0] in READ_TOOLS and _norm_path(k[1]) == norm)}
            return
        key = (tool, target, span[0], span[1]) if tool in READ_TOOLS else (tool, target)
        if live and target and key in self.called:
            self.repeats += 1
        self.called.add(key)

    def touch(self, ts):
        self.seen = True
        if ts and (self.start is None or ts < self.start):
            self.start = ts

    def fail(self, tool, target):
        self.errors += 1
        self.failing.append({'tool': tool, 'target': trim(target)})

    def as_dict(self):
        return {'id': self.id, 'sub': self.sub, 'start': fmt(self.start), 'tool_calls': self.calls,
                'errors': self.errors, 'repeats': self.repeats, 'failing': self.failing}


def scan_claude(path, since):
    """(Session | None, skipped). tool_use blocks are paired with their tool_result by id. A subagent transcript
    (<session>/subagents/<agent>.jsonl) is a `sub` session named <session>/<agent>."""
    sub = path.parent.name == 'subagents'
    s = Session(f"{path.parent.parent.name}/{path.stem}" if sub else path.stem, sub)
    skipped, pending, seen, last = 0, {}, set(), None
    for rec in records(path):
        if not isinstance(rec, dict) or not isinstance(rec.get('type'), str):
            skipped += 1
            continue
        ts = parse_ts(rec.get('timestamp')) or last
        last = ts
        live = ts is not None and ts >= since
        if live:
            s.touch(ts)
        msg = rec.get('message')
        content = msg.get('content') if isinstance(msg, dict) else None
        bad = False
        for item in content if isinstance(content, list) else ():
            kind = item.get('type') if isinstance(item, dict) else None
            if kind == 'tool_use':
                iid, name = item.get('id'), item.get('name')
                if not isinstance(iid, str) or not isinstance(name, str):
                    bad = True
                elif iid not in seen:
                    seen.add(iid)
                    inp = item.get('input')
                    t_name = tool_name(name)
                    target = first_str(inp, CLAUDE_TARGET_KEYS)
                    pending[iid] = (t_name, target)
                    s.call(t_name, target, live, _read_span(inp) if t_name in READ_TOOLS else (None, None))
            elif kind == 'tool_result' and item.get('is_error') is True and live:
                s.fail(*pending.get(item.get('tool_use_id'), ('?', '')))
        skipped += bad
    return (s if s.seen else None), skipped


def unquote(v):
    """Antigravity stores string args JSON-quoted (`"c:\\\\Users\\\\x"`): decode those, leave anything else as is."""
    if isinstance(v, str) and len(v) >= 2 and v[0] == v[-1] == '"':
        try:
            d = json.loads(v)
            return d if isinstance(d, str) else v
        except ValueError:
            return v[1:-1]
    return v


def under(path, root):
    if not isinstance(path, str) or not path:
        return False
    n = os.path.normcase(os.path.normpath(path))
    return n == root or n.startswith(root.rstrip(os.sep) + os.sep)


def _ignored_scope_roots():
    """Global host/infra and OS temp prefixes excluded from AGY attribution denominator."""
    home = Path.home()
    roots = [str(home / '.gemini'), str(home / '.claude'), tempfile.gettempdir()]
    return tuple(dict.fromkeys(_norm_path(r) for r in roots if r))


def _agy_worktrees_root():
    """Parent directory of all AGY worktrees: ~/.gemini/antigravity/worktrees."""
    return _norm_path(str(Path.home() / '.gemini' / 'antigravity' / 'worktrees'))


def _agy_worktree_root(root):
    """AGY worktree directory prefix for the same repo: ~/.gemini/antigravity/worktrees/<project.name>."""
    name = Path(root).name
    return _norm_path(str(Path.home() / '.gemini' / 'antigravity' / 'worktrees' / name)) if name else ''


def scan_agy(path, since, root):
    """(Session | None, skipped). Scoped to the project by modal/majority workspace paths across all steps
    (excluding global host/infra and temp paths; counting same-repo AGY worktrees as in-project).
    Call-less GENERIC steps pop from a FIFO queue populated by non-failing PLANNER_RESPONSE tool_calls."""
    s, skipped, last = Session(path.parents[2].name), 0, None
    in_root, other_paths = 0, 0
    ignored_roots = _ignored_scope_roots()
    all_wt_root = _agy_worktrees_root()
    wt_root = _agy_worktree_root(root)
    call_queue, last_calls, queue_drained = [], [], False
    for rec in records(path):
        if not isinstance(rec, dict) or not ({'type', 'status', 'tool_calls'} & rec.keys()):
            skipped += 1
            continue
        ts = parse_ts(rec.get('created_at')) or last
        last = ts
        live = ts is not None and ts >= since
        raw = rec.get('tool_calls')
        calls = [c for c in raw if isinstance(c, dict)] if isinstance(raw, list) else []
        argv = []
        for c in calls:
            a = c.get('args')
            if isinstance(a, str):
                try:
                    a = json.loads(a)
                except ValueError:
                    a = None
            a = a if isinstance(a, dict) else {}
            argv.append((tool_name(c.get('name')),
                         {k: unquote(a[k]) for k in AGY_SCOPE_KEYS + AGY_TARGET_KEYS + AGY_RANGE_KEYS if k in a}))
        for _, a in argv:
            for k in AGY_SCOPE_KEYS:
                p = a.get(k)
                if not isinstance(p, str) or not p:
                    continue
                if under(p, root) or (wt_root and under(p, wt_root)):
                    in_root += 1
                elif os.path.isabs(p) and (
                    under(p, all_wt_root) or not any(under(p, excl) for excl in ignored_roots)
                ):
                    other_paths += 1
        rec_type = rec.get('type')
        status = rec.get('status')
        is_err = (isinstance(status, str) and status.upper() in ('ERROR', 'INVALID')) or bool(rec.get('error'))
        matched = None
        if not argv and rec_type == 'GENERIC':
            if call_queue:
                matched = [call_queue.pop(0)]
                queue_drained = True
            elif not queue_drained and last_calls:
                matched = last_calls[-1:]
                queue_drained = True
        elif rec_type == 'PLANNER_RESPONSE' and argv and not is_err:
            call_queue = list(argv)
            last_calls = list(argv)
            queue_drained = False
        elif argv and not is_err:
            call_queue = []
            last_calls = list(argv)
            queue_drained = False
        for name, a in argv:
            s.call(name, first_str(a, AGY_TARGET_KEYS), live, _read_span(a) if name in READ_TOOLS else (None, None))
        if not live:
            continue
        s.touch(ts)
        if is_err:
            if not argv and rec_type in ('ERROR_MESSAGE', 'PLANNER_RESPONSE'):
                continue
            s.errors += 1
            raw_err = rec.get('error')
            err_sn = trim(raw_err, limit=ERROR_LIMIT) if isinstance(raw_err, str) and raw_err else ''
            fail_calls = matched if matched is not None else (argv or [(tool_name(rec_type), {})])
            for name, a in fail_calls:
                entry = {'tool': name, 'target': trim(first_str(a, AGY_TARGET_KEYS))}
                if err_sn:
                    entry['error'] = err_sn
                s.failing.append(entry)
    mine = in_root > 0 and in_root >= other_paths
    return (s if mine and s.seen else None), skipped


def scan_host(files, scanner, since):
    sessions, skipped = [], 0
    for f in files:
        try:
            if since and f.stat().st_mtime < since.timestamp():
                continue  # untouched since the watermark: cannot hold a live record
        except OSError:
            skipped += 1
            continue
        s, n = scanner(f)
        skipped += n
        if s:
            sessions.append(s)
    sessions.sort(key=lambda x: (-x.errors, x.start or datetime.datetime.max.replace(tzinfo=datetime.timezone.utc)))
    return sessions, skipped


def claude_files(root, slug):
    if not root.is_dir():
        return None
    want = slug.casefold()
    out = []
    for d in sorted(root.iterdir()):
        n = d.name.casefold()
        if d.is_dir() and (n == want or n.startswith(want + '--claude-worktrees-')):
            out += sorted(d.glob('*.jsonl')) + sorted(d.glob('*/subagents/*.jsonl'))
    return out


def agy_files(root):
    return sorted(root.glob('*/.system_generated/logs/transcript.jsonl')) if root.is_dir() else None


def render(report):
    lines = [f"[NIGHTLY-SCAN since {report['since']} · project {report['project']}]"]
    for host in ('claude', 'agy'):
        h = report['hosts'][host]
        if h is None:
            lines.append(f"{host}: transcript root not found")
            continue
        subs = sum(s['sub'] for s in h['sessions'])
        lines.append(f"{host}: {len(h['sessions']) - subs} sessions · {sum(s['tool_calls'] for s in h['sessions'])} tool calls"
                     f" · {sum(s['errors'] for s in h['sessions'])} errors" + (f" · {subs} subagent transcripts" if subs else ""))
        for s in h['sessions']:
            lines.append(f"  {'sub ' if s['sub'] else ''}{s['id']} {s['start']} calls={s['tool_calls']} "
                         f"errors={s['errors']} repeats={s['repeats']}")
            for f in s['failing'][:MAX_SHOWN]:
                line = f"    ! {f['tool']}  {f['target']}".rstrip()
                if f.get('error'):
                    line += f"  [{f['error']}]"
                lines.append(line)
            if len(s['failing']) > MAX_SHOWN:
                lines.append(f"    … +{len(s['failing']) - MAX_SHOWN} more failing calls (--json lists all)")
    lines.append(f"skipped: {report['skipped']} unparsable/unknown records")
    return "\n".join(lines)


def warn_stale_watermark(project, local_since):
    """Best-effort check whether default branch holds a newer .last-run.json than working tree."""
    try:
        def _git(*args):
            r = subprocess.run(['git', '-C', str(project), *args],
                               capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=5)
            return r.stdout.strip() if r.returncode == 0 else None

        remote_head = _git('symbolic-ref', '-q', '--short', 'refs/remotes/origin/HEAD')
        if remote_head:
            local_name = remote_head.split('/', 1)[1] if '/' in remote_head else remote_head
            refs = [local_name, remote_head]
        else:
            refs = ['main', 'master', 'origin/main', 'origin/master']

        best_ref, best_ts = None, None
        for ref in refs:
            raw = _git('show', f'{ref}:{nightly_state.STATE.as_posix()}')
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            ts = parse_ts(data.get('last_run')) if isinstance(data, dict) else None
            if ts and (best_ts is None or ts > best_ts):
                best_ref, best_ts = ref, ts

        if best_ts and (local_since is None or best_ts > local_since):
            local_desc = fmt(local_since) if local_since else 'missing'
            print(f"[STALE-WATERMARK] {best_ref}:{nightly_state.STATE.as_posix()} has newer last_run "
                  f"({fmt(best_ts)}) than working tree ({local_desc})", file=sys.stderr)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only per-session tool-call and failure scan (0d Phase 1).")
    ap.add_argument('--since', help="ISO 8601 watermark (default: last_run in --state, else 24 hours ago)")
    ap.add_argument('--project', default='.', help="project root the sessions are scoped to (default: cwd)")
    ap.add_argument('--state', help="nightly_state file read for the default --since "
                                    "(default: <project>/docs/nightly/.last-run.json)")
    ap.add_argument('--claude-root', default=str(Path.home() / '.claude' / 'projects'))
    ap.add_argument('--agy-root', default=str(Path.home() / '.gemini' / 'antigravity' / 'brain'))
    ap.add_argument('--json', action='store_true', help="machine-readable output")
    args = ap.parse_args(argv)

    project = Path(args.project).resolve()
    if args.since:
        since = parse_ts(args.since)
        if since is None:
            ap.error(f"--since is not an ISO 8601 timestamp: {args.since}")
    else:
        state = Path(args.state) if args.state else project / nightly_state.STATE
        local_ts = parse_ts(nightly_state.load(state)['last_run'])
        if not args.state:
            warn_stale_watermark(project, local_ts)
        since = local_ts or datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=24)

    root = os.path.normcase(os.path.normpath(str(project)))
    cfiles = claude_files(Path(args.claude_root), claude_slug(project))
    afiles = agy_files(Path(args.agy_root))
    claude, c_skip = scan_host(cfiles or (), lambda f: scan_claude(f, since), since)
    agy, a_skip = scan_host(afiles or (), lambda f: scan_agy(f, since, root), since)
    report = {'since': fmt(since), 'project': str(project), 'skipped': c_skip + a_skip,
              'hosts': {'claude': None if cfiles is None else {'sessions': [s.as_dict() for s in claude]},
                        'agy': None if afiles is None else {'sessions': [s.as_dict() for s in agy]}}}
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else render(report))
    return 0


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except AttributeError:
            pass
    sys.exit(main())

"""Tests for scripts/build.py.

The pure-logic surface first: run/git error handling, notes resolution (flags and
changelog), sidecar reading, the reuse proof, release verification, and argument
parsing. Then the preflight gates, the build lifecycle (the _version.py
generate-and-always-delete contract), and main()'s exit codes. Then the cleanup
step.

A fully successful release removes the local build artifacts: everything inside
build/ (spec, work directory, sidecar) and dist/ (the uploaded exe), because the
published release is the source of truth. Unrelated files are never destroyed, and
missing directories are tolerated. The module under test is imported from scripts/
and its ROOT is redirected at a sandbox directory, so the real build/ and dist/
are never touched.
"""
import argparse
import datetime
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import build


def _sandbox(tmp_path):
    """A fake build tree: build/{workdir, spec, sidecar} and dist/{exe}."""
    (tmp_path / 'build' / 'Py5e_2026_12_06').mkdir(parents=True)  # PyInstaller workdir
    (tmp_path / 'build' / 'Py5e_2026_12_06.spec').write_text('spec')
    (tmp_path / 'build' / 'Py5e_2026_12_06.exe.json').write_text('{}')
    (tmp_path / 'dist').mkdir()
    (tmp_path / 'dist' / 'Py5e_2026_12_06.exe').write_bytes(b'exe')
    return tmp_path


def test_cleanup_removes_the_artifacts_and_dist(tmp_path, monkeypatch):
    sandbox = _sandbox(tmp_path)
    monkeypatch.setattr(build, 'ROOT', sandbox)
    build.cleanup({'tag': '2026_12_06'})
    # both directories are removed entirely, not just their contents
    assert not (sandbox / 'build').exists()
    assert not (sandbox / 'dist').exists()


def test_cleanup_keeps_unrelated_files_in_dist(tmp_path, monkeypatch):
    sandbox = _sandbox(tmp_path)
    (sandbox / 'dist' / 'notes.txt').write_text('keep me')
    monkeypatch.setattr(build, 'ROOT', sandbox)
    build.cleanup({'tag': '2026_12_06'})
    assert (sandbox / 'dist' / 'notes.txt').exists()
    assert not (sandbox / 'dist' / 'Py5e_2026_12_06.exe').exists()


def test_cleanup_keeps_build_when_a_file_cannot_be_removed(tmp_path, monkeypatch):
    # a locked file (antivirus, an open folder view) is reported, not fatal:
    # build/ is kept with whatever could not be removed; dist/ is unaffected
    sandbox = _sandbox(tmp_path)
    monkeypatch.setattr(build, 'ROOT', sandbox)
    real_unlink = Path.unlink
    def flaky(self, *args, **kwargs):
        if self.name.endswith('.spec'):
            raise OSError('the file is being used by another process')
        real_unlink(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'unlink', flaky)
    build.cleanup({'tag': '2026_12_06'})
    assert (sandbox / 'build' / 'Py5e_2026_12_06.spec').exists()  # kept, reported
    assert not (sandbox / 'build' / 'Py5e_2026_12_06.exe.json').exists()  # the rest was removed
    assert not (sandbox / 'dist').exists()


def test_cleanup_tolerates_missing_directories(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)  # no build/, no dist/ at all
    build.cleanup({'tag': '2026_12_06'})  # must not raise
    assert list(tmp_path.iterdir()) == []  # and it leaves nothing behind: no dirs created, no strays


# ---------------- run/git: the subprocess seam ----------------

def test_run_returns_the_completed_process():
    proc = build.run([sys.executable, '-c', 'pass'])
    assert proc.returncode == 0

def test_run_raises_on_a_nonzero_exit():
    with pytest.raises(build.BuildError, match=r'exit 3'):
        build.run([sys.executable, '-c', 'import sys; sys.exit(3)'])

def test_run_includes_the_stderr_tail_when_captured():
    # a git/gh failure is diagnosable: the captured stderr rides in the message
    with pytest.raises(build.BuildError, match='boom'):
        build.run([sys.executable, '-c', 'import sys; sys.stderr.write("boom\\n"); sys.exit(2)'],
                  capture_output=True, text=True)

def test_run_raises_when_the_binary_is_missing():
    with pytest.raises(build.BuildError, match='cannot run'):
        build.run(['py5e_no_such_command'])  # FileNotFoundError (an OSError) becomes a BuildError

def test_git_passes_the_capture_defaults(monkeypatch):
    # git() is run() with the captured-output defaults every git caller needs
    seen = {}
    def fake_run(cmd, **kwargs):
        seen['cmd'] = cmd; seen['kwargs'] = kwargs  # the return value is irrelevant: git() only forwards it
    monkeypatch.setattr(build, 'run', fake_run)
    build.git('status', '--porcelain')
    assert seen['cmd'] == ['git', 'status', '--porcelain']
    assert seen['kwargs']['capture_output'] is True
    assert seen['kwargs']['text'] is True
    assert seen['kwargs']['timeout'] == build.GIT_TIMEOUT


# ---------------- notes resolution ----------------

CHANGELOG = """# Changelog

- **2026-12-13** - Bug Fix: first entry of the day
- **2026-12-12** - Cleanup: an older day
- **2026/12/13** - Backend: slash-format entry

"""

def test_notes_from_changelog_matches_both_date_formats(monkeypatch, tmp_path):
    # the dash format is current, the slash format is the project's older one;
    # a date with no entries is a process error, never a bare release
    (tmp_path / 'CHANGELOG.md').write_text(CHANGELOG, encoding='utf-8')
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    notes = build.notes_from_changelog('2026_12_13')
    assert notes == ('- **2026-12-13** - Bug Fix: first entry of the day\n'
                     '- **2026/12/13** - Backend: slash-format entry\n')

def test_notes_from_changelog_without_entries_raises(monkeypatch, tmp_path):
    (tmp_path / 'CHANGELOG.md').write_text('# Changelog\n\n- **2026-12-12** - Cleanup: older\n', encoding='utf-8')
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    with pytest.raises(build.BuildError, match='2026-12-13'):  # the dashed form names the missing date
        build.notes_from_changelog('2026_12_13')

def test_resolve_notes_rejects_both_notes_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    args = argparse.Namespace(notes='x', notes_file='y')
    with pytest.raises(build.BuildError, match='not both'):
        build.resolve_notes('2026_12_13', args)

def test_resolve_notes_from_flag_adds_exactly_one_newline(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    assert build.resolve_notes('2026_12_13', argparse.Namespace(notes='Body', notes_file=None)) == 'Body\n'
    assert build.resolve_notes('2026_12_13', argparse.Namespace(notes='Body\n', notes_file=None)) == 'Body\n'

def test_resolve_notes_reads_the_file_relative_or_absolute(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    (tmp_path / 'n.md').write_text('File body\n', encoding='utf-8')
    rel = build.resolve_notes('2026_12_13', argparse.Namespace(notes=None, notes_file='n.md'))
    assert rel == 'File body\n'  # a relative path resolves against ROOT, not the CWD
    absolute = build.resolve_notes('2026_12_13', argparse.Namespace(notes=None, notes_file=str(tmp_path / 'n.md')))
    assert absolute == 'File body\n'

def test_resolve_notes_missing_file_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    with pytest.raises(build.BuildError, match='not found'):
        build.resolve_notes('2026_12_13', argparse.Namespace(notes=None, notes_file='gone.md'))

def test_resolve_notes_falls_back_to_the_changelog(monkeypatch, tmp_path):
    (tmp_path / 'CHANGELOG.md').write_text('- **2026-12-13** - Dev: entry\n', encoding='utf-8')
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    args = argparse.Namespace(notes=None, notes_file=None)
    assert build.resolve_notes('2026_12_13', args) == '- **2026-12-13** - Dev: entry\n'


# ---------------- sidecar and the reuse proof ----------------

def test_sha256_matches_hashlib(tmp_path):
    content = b'x' * ((1 << 20) * 2 + 5)  # more than one chunk: exercises the read loop
    path = tmp_path / 'blob.bin'
    path.write_bytes(content)
    assert build.sha256(path) == hashlib.sha256(content).hexdigest()  # the expected value computed independently

def test_read_sidecar_missing_corrupt_and_valid(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    tag = '2026_12_13'
    assert build.read_sidecar(tag) is None  # nothing there: no proof -> rebuild
    side = build.sidecar_path(tag)
    side.parent.mkdir(parents=True)
    side.write_text('{not json', encoding='utf-8')
    assert build.read_sidecar(tag) is None  # corrupt: treated as no proof, never as a crash
    side.write_text(json.dumps({'tag': tag, 'commit': 'abc'}), encoding='utf-8')
    assert build.read_sidecar(tag) == {'tag': tag, 'commit': 'abc'}

def test_reuse_problem_reports_each_mismatch(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    tag = '2026_12_13'
    exe = build.exe_path(tag)
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b'binary')
    state = {'tag': tag, 'head': 'a' * 40}
    good = {'tag': tag, 'commit': 'a' * 40, 'sha256': build.sha256(exe)}
    problem = build.reuse_problem(exe, {**good, 'tag': '2026_12_12'}, state)
    assert "sidecar is for tag '2026_12_12'" in problem
    problem = build.reuse_problem(exe, {**good, 'commit': 'b' * 40}, state)
    assert 'built from bbbbbbb' in problem and 'HEAD is aaaaaaa' in problem  # the short forms name both commits
    problem = build.reuse_problem(exe, {**good, 'sha256': 'deadbeef'}, state)
    assert 'no longer matches' in problem
    assert build.reuse_problem(exe, good, state) is None  # fully proven: reuse it

def test_resolve_binary_reuses_a_proven_build_and_rebuilds_otherwise(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    tag = '2026_12_13'
    exe = build.exe_path(tag)
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b'binary')
    side = build.sidecar_path(tag)
    side.parent.mkdir(parents=True)
    good = {'tag': tag, 'commit': 'a' * 40, 'sha256': build.sha256(exe), 'built_at': '2026-12-13T00:00:00+00:00'}
    side.write_text(json.dumps(good), encoding='utf-8')
    state = {'tag': tag, 'head': 'a' * 40}
    calls = []
    monkeypatch.setattr(build, 'build', lambda st: calls.append(st) or (exe, good))
    assert build.resolve_binary(state) == (exe, good)  # proven: reused, no rebuild
    assert calls == []
    state['head'] = 'b' * 40  # source changed since the build
    assert build.resolve_binary(state) == (exe, good)  # the fake build's return...
    assert len(calls) == 1  # ...but only after a real rebuild was requested

def test_resolve_binary_rebuilds_without_a_sidecar(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    tag = '2026_12_13'
    exe = build.exe_path(tag)
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b'binary')  # an exe with no sidecar cannot be proven to match HEAD
    calls = []
    monkeypatch.setattr(build, 'build', lambda st: calls.append(st) or (exe, {}))
    build.resolve_binary({'tag': tag, 'head': 'a' * 40})
    assert len(calls) == 1


# ---------------- release verification: the updater's contract ----------------

def _fake_gh(data):
    # the run() seam: verify_release consumes one gh release view JSON payload
    return lambda *a, **k: SimpleNamespace(stdout=json.dumps(data), returncode=0)

def test_verify_release_rejects_an_asset_less_release(monkeypatch):
    monkeypatch.setattr(build, 'run', _fake_gh({'assets': [], 'url': 'u'}))
    with pytest.raises(build.BuildError, match='carries no'):
        build.verify_release('2026_12_13', 'abc123')  # the updater would reject it

def test_verify_release_rejects_a_missing_or_wrong_digest(monkeypatch):
    monkeypatch.setattr(build, 'run', _fake_gh({'assets': [{'name': 'Py5e_2026_12_13.exe'}]}))
    with pytest.raises(build.BuildError, match='no sha256 digest'):
        build.verify_release('2026_12_13', 'abc123')
    monkeypatch.setattr(build, 'run', _fake_gh({'assets': [{'name': 'Py5e_2026_12_13.exe', 'digest': 'sha256:deadbeef'}]}))
    with pytest.raises(build.BuildError, match='digest mismatch'):
        build.verify_release('2026_12_13', 'abc123')

def test_verify_release_accepts_a_matching_digest(monkeypatch, capsys):
    monkeypatch.setattr(build, 'run', _fake_gh({'assets': [{'name': 'Py5e_2026_12_13.exe', 'digest': 'sha256:ABC123'}], 'url': 'https://example.invalid'}))
    build.verify_release('2026_12_13', 'abc123')  # must not raise: the digest comparison is case-insensitive
    assert 'verified' in capsys.readouterr().out


# ---------------- argument parsing ----------------

def test_parse_args_defaults():
    args = build.parse_args([])
    assert args.tag is None  # main() falls back to today's date
    assert not args.release and not args.yes and not args.no_test and not args.smoke
    assert args.notes is None and args.notes_file is None

def test_parse_args_full():
    args = build.parse_args(['--tag', '2026_12_13', '--release', '--yes', '--no-test', '--smoke',
                             '--notes', 'Body', '--notes-file', 'n.md'])
    assert args.tag == '2026_12_13'
    assert args.release and args.yes and args.no_test and args.smoke
    assert args.notes == 'Body' and args.notes_file == 'n.md'


# ---------------- preflight: the gates every build passes ----------------

def _fake_git(tag_list='', status='', head='a' * 40, ls_remote='', behind='0', ahead='0', describe=''):
    # the git() seam, dispatched on the command: every preflight gate gets its
    # own answer, and an unexpected call is a test error, not a silent pass
    def fake(*args, **kwargs):
        cmd = list(args)
        if cmd[:2] == ['tag', '--list']: return SimpleNamespace(stdout=tag_list)
        if cmd[:2] == ['status', '--porcelain']: return SimpleNamespace(stdout=status)
        if cmd[:2] == ['rev-parse', 'HEAD']: return SimpleNamespace(stdout=head)
        if cmd[0] == 'ls-remote': return SimpleNamespace(stdout=ls_remote)
        if cmd[0] == 'describe': return SimpleNamespace(stdout=describe)
        if cmd[:2] == ['rev-list', '--count']:
            return SimpleNamespace(stdout=behind if cmd[2] == 'HEAD..origin/main' else ahead)
        raise AssertionError(f'unexpected git call: {cmd}')
    return fake

def test_preflight_rejects_a_bad_tag(monkeypatch):
    # validate_tag is the app's own contract (update.py), reused here: a wrong
    # shape fails before any git call, and the message teaches the right form
    with pytest.raises(build.BuildError, match=r'Pass --tag YYYY_MM_DD'):
        build.preflight('2026-12-13', argparse.Namespace(no_test=True))

def test_preflight_rejects_an_existing_local_tag(monkeypatch):
    monkeypatch.setattr(build, 'git', _fake_git(tag_list='2026_12_13'))
    with pytest.raises(build.BuildError, match='already exists locally'):
        build.preflight('2026_12_13', argparse.Namespace(no_test=True, resume=False))

def test_preflight_rejects_a_dirty_tree(monkeypatch):
    # every exe is traceable to a commit: an uncommitted tree blocks the build
    monkeypatch.setattr(build, 'git', _fake_git(status=' M sheet.5e'))
    with pytest.raises(build.BuildError, match='not clean'):
        build.preflight('2026_12_13', argparse.Namespace(no_test=True))

def test_preflight_requires_pyinstaller(monkeypatch):
    monkeypatch.setattr(build, 'git', _fake_git())
    monkeypatch.setattr(build.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=1, stdout=''))
    with pytest.raises(build.BuildError, match='PyInstaller is not available'):
        build.preflight('2026_12_13', argparse.Namespace(no_test=True))

def test_preflight_runs_the_suite_and_returns_state(monkeypatch):
    monkeypatch.setattr(build, 'git', _fake_git(head='b' * 40))
    monkeypatch.setattr(build.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=0, stdout='6.22.3\n'))
    runs = []
    monkeypatch.setattr(build, 'run', lambda cmd, **k: runs.append(list(cmd)))
    state = build.preflight('2026_12_13', argparse.Namespace(no_test=False))
    assert state == {'tag': '2026_12_13', 'head': 'b' * 40, 'pyinstaller': '6.22.3'}
    assert runs == [[sys.executable, '-m', 'pytest', '-q']]  # the suite is the last gate

def test_preflight_no_test_skips_the_suite(monkeypatch):
    monkeypatch.setattr(build, 'git', _fake_git())
    monkeypatch.setattr(build.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=0, stdout='6'))
    runs = []
    monkeypatch.setattr(build, 'run', lambda cmd, **k: runs.append(list(cmd)))
    build.preflight('2026_12_13', argparse.Namespace(no_test=True))
    assert runs == []


# ---------------- preflight_release: the gates --release adds ----------------

def _gh_env(monkeypatch, auth_returncode=0):
    monkeypatch.setattr(build, 'run', lambda *a, **k: None)  # gh --version succeeds
    monkeypatch.setattr(build.subprocess, 'run',
                        lambda *a, **k: SimpleNamespace(returncode=auth_returncode, stdout='', stderr=''))

def test_preflight_release_requires_gh_auth(monkeypatch):
    _gh_env(monkeypatch, auth_returncode=1)
    with pytest.raises(build.BuildError, match='not authenticated'):
        build.preflight_release({'tag': '2026_12_13'}, argparse.Namespace(notes=None, notes_file=None))

def test_preflight_release_rejects_an_origin_tag(monkeypatch):
    _gh_env(monkeypatch)
    monkeypatch.setattr(build, 'git', _fake_git(ls_remote='abc\trefs/tags/2026_12_13'))
    with pytest.raises(build.BuildError, match='already exists on origin'):
        build.preflight_release({'tag': '2026_12_13'}, argparse.Namespace(notes=None, notes_file=None, resume=False))

def test_preflight_release_rejects_a_behind_main(monkeypatch):
    _gh_env(monkeypatch)
    monkeypatch.setattr(build, 'git', _fake_git(behind='2', ahead='5'))
    with pytest.raises(build.BuildError, match='has 2 commit'):
        build.preflight_release({'tag': '2026_12_13'}, argparse.Namespace(notes=None, notes_file=None))

def test_preflight_release_records_ahead_and_notes(monkeypatch, tmp_path):
    _gh_env(monkeypatch)
    monkeypatch.setattr(build, 'git', _fake_git(behind='0', ahead='5'))
    (tmp_path / 'CHANGELOG.md').write_text('- **2026-12-13** - Dev: entry\n', encoding='utf-8')
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    state = {'tag': '2026_12_13'}
    build.preflight_release(state, argparse.Namespace(notes=None, notes_file=None))
    assert state['ahead'] == '5'
    assert state['notes'] == '- **2026-12-13** - Dev: entry\n'  # the changelog fallback, resolved eagerly


# ---------------- build: the _version.py lifecycle and the sidecar ----------------

def test_build_refuses_when_version_file_exists(tmp_path, monkeypatch):
    # a leftover _version.py means an earlier build did not clean up: refuse
    # rather than overwrite evidence or embed a stale version
    sentinel = tmp_path / '_version.py'
    sentinel.write_text('# leftover\n', encoding='utf-8')
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    with pytest.raises(build.BuildError, match='already exists'):
        build.build({'tag': '2026_12_13', 'head': 'a' * 40, 'pyinstaller': '6'})
    assert sentinel.read_text(encoding='utf-8') == '# leftover\n'  # untouched: the refusal comes first

def test_build_generates_the_version_file_and_the_sidecar(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    state = {'tag': '2026_12_13', 'head': 'a' * 40, 'pyinstaller': '6.22.3'}
    recorded = []
    during = []
    def fake_run(cmd, **kwargs):
        recorded.append([str(c) for c in cmd])
        during.append((tmp_path / '_version.py').read_text(encoding='utf-8'))  # the file exists while PyInstaller runs
        exe = build.exe_path(state['tag'])
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b'fake-exe')  # stand in for PyInstaller's output
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(build, 'run', fake_run)
    exe, sidecar = build.build(state)
    assert recorded[0][:8] == [sys.executable, '-m', 'PyInstaller', '--noconfirm', '-F', '-w', '--name', 'Py5e_2026_12_13']
    assert "VERSION = '2026_12_13'" in during[0]  # the tag is embedded for the frozen build
    assert not (tmp_path / '_version.py').exists()  # ...and deleted: the tree never keeps a generated version
    assert exe.exists()
    assert sidecar['tag'] == '2026_12_13'
    assert sidecar['commit'] == 'a' * 40
    assert sidecar['sha256'] == hashlib.sha256(b'fake-exe').hexdigest()  # the proof of what was built
    assert sidecar['size'] == len(b'fake-exe')
    assert sidecar['pyinstaller'] == '6.22.3'
    assert sidecar['python'] == sys.version.split()[0]
    assert json.loads(build.sidecar_path('2026_12_13').read_text(encoding='utf-8')) == sidecar  # on disk too

def test_build_removes_the_version_file_even_when_pyinstaller_fails(tmp_path, monkeypatch):
    # the safety-critical pin: the finally-cleanup runs on the failure path too,
    # so a failed build never leaves a generated version file in the tree
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    def failing_run(cmd, **kwargs):
        raise build.BuildError('command failed (exit 1): pyinstaller')
    monkeypatch.setattr(build, 'run', failing_run)
    with pytest.raises(build.BuildError, match='command failed'):
        build.build({'tag': '2026_12_13', 'head': 'a' * 40, 'pyinstaller': '6'})
    assert not (tmp_path / '_version.py').exists()

def test_build_fails_when_the_exe_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    monkeypatch.setattr(build, 'run', lambda cmd, **k: SimpleNamespace(returncode=0))  # PyInstaller "succeeds", produces nothing
    with pytest.raises(build.BuildError, match='is missing'):
        build.build({'tag': '2026_12_13', 'head': 'a' * 40, 'pyinstaller': '6'})
    assert not (tmp_path / '_version.py').exists()  # the cleanup still ran


# ---------------- main: the exit codes and the flow ----------------

def _main_env(monkeypatch, tag='2026_12_13'):
    # the seams main() drives: everything past preflight is recorded, never run
    seen = {'preflight': [], 'release_preflight': [], 'resolve': [], 'release': [], 'smoke': []}
    monkeypatch.setattr(build, 'preflight', lambda t, a: seen['preflight'].append((t, a)) or {'tag': t, 'head': 'a' * 40, 'pyinstaller': '6'})
    monkeypatch.setattr(build, 'preflight_release', lambda s, a: seen['release_preflight'].append(s['tag']))
    monkeypatch.setattr(build, 'resolve_binary', lambda s: seen['resolve'].append(s['tag']) or (Path('dist') / f'Py5e_{s["tag"]}.exe', {'sha256': 'abc', 'size': 1000}))
    monkeypatch.setattr(build, 'release', lambda s, e, side, a: seen['release'].append((s['tag'], a.yes)))
    monkeypatch.setattr(build, 'smoke_test', lambda e: seen['smoke'].append(e))
    return seen

def test_main_build_error_exits_1(monkeypatch, capfd):
    def boom(tag, args): raise build.BuildError('disk on fire')
    monkeypatch.setattr(build, 'preflight', boom)
    assert build.main([]) == 1  # a reportable failure: exit 1, the message on stderr
    assert 'disk on fire' in capfd.readouterr().err

def test_main_keyboard_interrupt_exits_130(monkeypatch, capfd):
    def abort(tag, args): raise KeyboardInterrupt
    monkeypatch.setattr(build, 'preflight', abort)
    assert build.main([]) == 130  # the conventional interrupted-exit code
    assert 'aborted.' in capfd.readouterr().err

def test_main_build_only_flow(monkeypatch, capfd):
    seen = _main_env(monkeypatch)
    assert build.main(['--tag', '2026_12_13']) == 0
    out = capfd.readouterr().out
    assert seen['preflight'] and seen['resolve'] == ['2026_12_13']
    assert seen['release_preflight'] == [] and seen['release'] == []  # build-only touches nothing remote
    assert 'nothing was tagged' in out
    assert 'python scripts/build.py --tag 2026_12_13 --release' in out  # the deploy hint names the exact command
    assert seen['smoke'] == []  # no --smoke: the exe is never launched
    # the default tag is today, computed the same way the script computes it
    seen['preflight'].clear()
    build.main([])
    assert seen['preflight'][0][0] == datetime.date.today().strftime('%Y_%m_%d')

def test_main_release_flow(monkeypatch):
    seen = _main_env(monkeypatch)
    assert build.main(['--release', '--yes', '--tag', '2026_12_13']) == 0
    assert seen['release_preflight'] == ['2026_12_13']  # the release gates run before anything is built
    assert seen['release'] == [('2026_12_13', True)]  # --yes reaches the publish confirmation

def test_main_smoke_flag_launches_the_exe(monkeypatch):
    seen = _main_env(monkeypatch)
    assert build.main(['--smoke', '--tag', '2026_12_13']) == 0
    assert seen['smoke'] == [Path('dist') / 'Py5e_2026_12_13.exe']  # the resolved binary is what gets launched


# ---------------- resume: continuing a half-published release ----------------
# A --release run can die mid-deploy (the tag pushed while gh release create
# failed), and the tag-exists gates then block the very re-run that would finish
# the job. --resume stands those gates down and makes the two side-effecting
# steps idempotent: an existing local tag is reused, and an existing release is
# verified instead of re-created. The probe is resume-gated - the normal path
# adds no extra API call.

RESUME_TAG = '2026_12_13'
RESUME_EXE = Path('dist') / 'Py5e_2026_12_13.exe'
RESUME_HASH = 'abc123'

def _resume_state():
    return {'tag': RESUME_TAG, 'head': 'a' * 40, 'notes': 'Body\n', 'ahead': '0'}

def _resume_sidecar():
    return {'size': 8, 'sha256': RESUME_HASH}

def _resume_args(resume):
    return argparse.Namespace(yes=True, resume=resume)

def _valid_assets():
    # the post-verify's view: the correctly-named asset with the matching digest
    return [{'name': f'Py5e_{RESUME_TAG}.exe', 'digest': f'sha256:{RESUME_HASH}'}]

def _release_env(tmp_path, monkeypatch, *, local_tag='', assets=None, view_fails_first=False):
    # the run()/git() seams for release(): every command is recorded; gh release
    # view answers from the assets payload, optionally failing its FIRST call -
    # the resume probe - to simulate a release that does not exist yet
    monkeypatch.setattr(build, 'ROOT', tmp_path)
    runs = []
    views = []
    def fake_run(cmd, **kwargs):
        cmd = [str(c) for c in cmd]
        runs.append(cmd)
        if cmd[:3] == ['gh', 'release', 'view']:
            views.append(cmd)
            if view_fails_first and len(views) == 1:
                raise build.BuildError('release not found')
            return SimpleNamespace(stdout=json.dumps({'assets': assets if assets is not None else [], 'url': 'u'}), returncode=0)
        return SimpleNamespace(returncode=0, stdout='')
    monkeypatch.setattr(build, 'run', fake_run)
    monkeypatch.setattr(build, 'git', _fake_git(tag_list=local_tag))
    return runs, views

def test_parse_args_resume():
    assert build.parse_args([]).resume is False
    assert build.parse_args(['--resume']).resume is True

def test_preflight_resume_skips_the_local_tag_gate(monkeypatch):
    monkeypatch.setattr(build, 'git', _fake_git(tag_list=RESUME_TAG))
    monkeypatch.setattr(build.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=0, stdout='6'))
    monkeypatch.setattr(build, 'run', lambda cmd, **k: None)
    state = build.preflight(RESUME_TAG, argparse.Namespace(no_test=True, resume=True))
    assert state['tag'] == RESUME_TAG  # the gate stood down; the rest of preflight still ran

def test_preflight_release_resume_skips_the_origin_tag_gate(monkeypatch):
    _gh_env(monkeypatch)
    monkeypatch.setattr(build, 'git', _fake_git(ls_remote='abc\trefs/tags/' + RESUME_TAG, behind='0', ahead='3'))
    state = {'tag': RESUME_TAG}
    build.preflight_release(state, argparse.Namespace(notes='Body', notes_file=None, resume=True))
    assert state['ahead'] == '3' and state['notes'] == 'Body\n'  # proceeded past the gate

def test_release_normal_path_tags_and_creates(tmp_path, monkeypatch):
    # characterization of the untouched path: fresh tag, create, one view (the post-verify)
    runs, views = _release_env(tmp_path, monkeypatch, assets=_valid_assets())
    build.release(_resume_state(), RESUME_EXE, _resume_sidecar(), _resume_args(False))
    assert [c for c in runs if c[:2] == ['git', 'tag']] == [['git', 'tag', RESUME_TAG]]
    assert len([c for c in runs if c[:3] == ['gh', 'release', 'create']]) == 1
    assert len(views) == 1  # no resume probe on the normal path: the verify is the only view

def test_release_resume_reuses_the_local_tag_and_creates_a_missing_release(tmp_path, monkeypatch):
    runs, views = _release_env(tmp_path, monkeypatch, local_tag=RESUME_TAG, assets=_valid_assets(), view_fails_first=True)
    build.release(_resume_state(), RESUME_EXE, _resume_sidecar(), _resume_args(True))
    assert [c for c in runs if c[:2] == ['git', 'tag']] == []  # the existing tag is reused, not re-created
    assert len([c for c in runs if c[:3] == ['gh', 'release', 'create']]) == 1  # the missing release is created
    assert len(views) == 2  # the probe (failed) + the post-verify

def test_release_resume_verifies_an_existing_release(tmp_path, monkeypatch):
    runs, views = _release_env(tmp_path, monkeypatch, local_tag=RESUME_TAG, assets=_valid_assets())
    build.release(_resume_state(), RESUME_EXE, _resume_sidecar(), _resume_args(True))
    assert [c for c in runs if c[:2] == ['git', 'tag']] == []
    assert [c for c in runs if c[:3] == ['gh', 'release', 'create']] == []  # exists: verify instead of re-create
    assert len(views) == 2  # the probe (succeeded) + the verify

def test_main_resume_flag_reaches_the_gates(monkeypatch):
    seen = _main_env(monkeypatch)
    assert build.main(['--release', '--resume', '--yes', '--tag', RESUME_TAG]) == 0
    assert seen['preflight'][0][1].resume is True  # the flag flows into the gates and release()


# ---------------- check-release: the detection half of the recovery story ----------------
# A --release run that dies after pushing its tag leaves the latest tag without a
# published release - invisible to clients (the updater only ever looks at the
# latest release) and silent to the repo until something checks. --check-release
# is that something: read-only, run by CI on every push and by hand after any
# resume scare. The missing-release message names the recovery command; the
# asset-shape checks are verify_release's own contract minus the hash comparison
# (there is no local sidecar to compare against).

def _check_env(monkeypatch, describe=RESUME_TAG, assets=None, view_fails=False):
    # the git/run seams: describe resolves the latest tag; every gh release view
    # answers from the assets payload, or fails (the missing-release case)
    monkeypatch.setattr(build, 'git', _fake_git(describe=describe))
    def fake_run(cmd, **kwargs):
        if cmd[:3] == ['gh', 'release', 'view'] and view_fails:
            # the real gh shape: run()'s BuildError carries the stderr tail, and
            # the probe keys on the not-found wording inside it
            raise build.BuildError('command failed (exit 1): gh release view 2026_12_13\nrelease not found')
        return SimpleNamespace(stdout=json.dumps({'assets': assets if assets is not None else _valid_assets(), 'url': 'u'}), returncode=0)
    monkeypatch.setattr(build, 'run', fake_run)

def test_parse_args_check_release():
    assert build.parse_args([]).check_release is False
    assert build.parse_args(['--check-release']).check_release is True

def test_check_release_passes_on_a_consistent_release(monkeypatch):
    _check_env(monkeypatch)
    build.check_release()  # no exception: the latest tag's release is complete

def test_check_release_missing_release_names_the_resume_fix(monkeypatch):
    # the failure mode --resume recovers from, detected: the message must name
    # the recovery command, not just fail with gh's raw error
    _check_env(monkeypatch, view_fails=True)
    with pytest.raises(build.BuildError, match=r'--release --resume --tag 2026_12_13'):
        build.check_release()

def test_check_release_missing_asset(monkeypatch):
    # the release exists but the asset does not: verify_release's own message
    # carries the fix (gh release upload); --resume would not help here
    _check_env(monkeypatch, assets=[])
    with pytest.raises(build.BuildError, match='carries no Py5e_2026_12_13.exe asset'):
        build.check_release()

def test_check_release_asset_without_digest(monkeypatch):
    _check_env(monkeypatch, assets=[{'name': 'Py5e_2026_12_13.exe'}])
    with pytest.raises(build.BuildError, match='no sha256 digest'):
        build.check_release()

def test_check_release_without_tags(monkeypatch):
    _check_env(monkeypatch, describe='')
    with pytest.raises(build.BuildError, match='no release tag'):
        build.check_release()

def test_verify_release_with_no_hash_checks_shape_only(monkeypatch):
    # --check-release has no local sidecar: the digest's presence is the
    # contract, not its value - a mismatched hash must not fail the check
    monkeypatch.setattr(build, 'run', lambda cmd, **k: SimpleNamespace(stdout=json.dumps({'assets': [{'name': 'Py5e_2026_12_13.exe', 'digest': 'sha256:deadbeef'}], 'url': 'u'}), returncode=0))
    build.verify_release('2026_12_13', expected_hash=None)

def test_main_check_release_short_circuits(monkeypatch):
    # read-only: the check runs and returns 0 - no preflight, no build, no release
    seen = _main_env(monkeypatch)
    calls = []
    monkeypatch.setattr(build, 'check_release', lambda: calls.append(True))
    assert build.main(['--check-release']) == 0
    assert calls == [True]
    assert seen['preflight'] == [] and seen['release'] == [] and seen['smoke'] == []


# the false alarm's two halves, pinned: gh's exit code cannot tell a missing
# release from a failure to determine, so the probe matches gh's real not-found
# wording ("release not found" - verified by running gh against a nonexistent
# tag) and lets every other failure propagate. The first CI run of the check
# read an unauthenticated gh's auth failure as "no published release" and turned
# the push red with misleading resume guidance.

def test_release_exists_answers_false_only_for_gh_s_not_found(monkeypatch):
    def failing(message):
        def fake(cmd, **kwargs):
            raise build.BuildError(message)
        return fake
    monkeypatch.setattr(build, 'run', failing('command failed (exit 1): gh release view 2026_12_13\nrelease not found'))
    assert build.release_exists('2026_12_13') is False
    monkeypatch.setattr(build, 'run', failing('command failed (exit 1): gh release view 2026_12_13\ngh: Bad credentials (HTTP 401)'))
    with pytest.raises(build.BuildError, match='Bad credentials'):
        build.release_exists('2026_12_13')
    monkeypatch.setattr(build, 'run', failing('command failed (exit 1): gh release view 2026_12_13\nauthentication required'))
    with pytest.raises(build.BuildError, match='authentication required'):
        build.release_exists('2026_12_13')

def test_check_release_indeterminate_does_not_claim_missing(monkeypatch):
    # the honest answer when the probe cannot determine: the underlying error -
    # not "no published release", and not resume guidance
    monkeypatch.setattr(build, 'git', _fake_git(describe=RESUME_TAG))
    def failing(cmd, **kwargs):
        raise build.BuildError('command failed (exit 1): gh release view 2026_12_13\nauthentication required')
    monkeypatch.setattr(build, 'run', failing)
    with pytest.raises(build.BuildError, match='authentication required'):
        build.check_release()

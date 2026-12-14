"""Tests for scripts/build.py.

The pure-logic surface first: run/git error handling, notes resolution (flags and
changelog), sidecar reading, the reuse proof, release verification, and argument
parsing. Then the cleanup step.

A fully successful release removes the local build artifacts: everything inside
build/ (spec, work directory, sidecar) and dist/ (the uploaded exe), because the
published release is the source of truth. Unrelated files are never destroyed, and
missing directories are tolerated. The module under test is imported from scripts/
and its ROOT is redirected at a sandbox directory, so the real build/ and dist/
are never touched.
"""
import argparse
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

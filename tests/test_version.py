"""Tests for version.get_version().

The version is never hardcoded: frozen builds read the _version.py module that
scripts/build.py embeds at build time, source runs fall back to the most recent
release tag, and FALLBACK ('unknown') is the last resort. Every external input
(sys.frozen, the embedded module, git) is stubbed here, so the tests are
hermetic and pass in any environment - including the shallow CI checkout, which
fetches no tags and therefore exercises the fallback path in real runs.
"""
import subprocess
import sys
import types

import version


def _stub_git(monkeypatch, returncode, stdout=''):
    """Replace subprocess.run with a fake returning one canned git result."""
    calls = []
    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, returncode, stdout, '')
    monkeypatch.setattr(subprocess, 'run', fake_run)
    return calls


def test_frozen_build_uses_the_embedded_version(monkeypatch):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    embedded = types.ModuleType('_version')
    embedded.VERSION = '2026_12_06'
    monkeypatch.setitem(sys.modules, '_version', embedded)
    assert version.get_version() == '2026_12_06'


def test_frozen_build_without_embedded_version_reports_and_falls_back(monkeypatch):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    # a None entry in sys.modules makes `from _version import ...` raise ImportError
    monkeypatch.setitem(sys.modules, '_version', None)
    logged = []
    monkeypatch.setattr('crashlog.write_crash', lambda *args: logged.append(args))
    assert version.get_version() == version.FALLBACK
    assert len(logged) == 1  # a broken build is diagnosable, not silent


def test_source_run_uses_the_latest_release_tag(monkeypatch):
    monkeypatch.delattr(sys, 'frozen', raising=False)
    calls = _stub_git(monkeypatch, 0, '2026_07_18\n')
    assert version.get_version() == '2026_07_18'
    # anchored at the repository root (not the CWD) and bounded by a timeout
    cmd, kwargs = calls[0]
    assert cmd == ['git', 'describe', '--tags', '--abbrev=0']
    assert kwargs['cwd'] == version.REPO_ROOT
    assert kwargs['timeout'] == 5


def test_source_run_without_any_tag_falls_back(monkeypatch):
    # git exits non-zero when no tag is reachable (shallow clone, tagless repo)
    monkeypatch.delattr(sys, 'frozen', raising=False)
    _stub_git(monkeypatch, 128)
    assert version.get_version() == version.FALLBACK


def test_source_run_without_git_falls_back(monkeypatch):
    monkeypatch.delattr(sys, 'frozen', raising=False)
    def missing(cmd, **kwargs):
        raise OSError('git is not installed')
    monkeypatch.setattr(subprocess, 'run', missing)
    assert version.get_version() == version.FALLBACK


def test_get_version_never_raises_and_always_returns_a_string():
    # real git, real repo: whatever this machine resolves to, the contract holds
    assert isinstance(version.get_version(), str)

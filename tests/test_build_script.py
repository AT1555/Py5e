"""Tests for the cleanup step of scripts/build.py.

A fully successful release removes the local build artifacts: everything inside
build/ (spec, work directory, sidecar) and dist/ (the uploaded exe), because the
published release is the source of truth. Unrelated files are never destroyed, and
missing directories are tolerated. The module under test is imported from scripts/
and its ROOT is redirected at a sandbox directory, so the real build/ and dist/
are never touched.
"""
import sys
from pathlib import Path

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

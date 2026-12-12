"""Runtime version resolution for Py5e.

The version is never hardcoded in the source tree. scripts/build.py is the
single source of truth: it generates the version from the release tag and
embeds it in the executable at build time. get_version() resolves it once at
startup, in two branches:

- Frozen (PyInstaller) builds read the value the build script embedded. The
  script writes a one-line _version.py (VERSION = 'YYYY_MM_DD') next to this
  module before running PyInstaller and deletes it afterwards, so the exe
  carries the tag it was built from. The file is gitignored and never exists
  in a clean source checkout; the import happens inside the frozen branch
  only, so source runs are unaffected by any leftover copy.
- Source runs fall back to the most recent release tag reachable from HEAD
  (git describe --tags --abbrev=0), anchored at the repository root so the
  answer does not depend on the current working directory. Release tags and
  published GitHub releases are the same dates, so this equals the latest
  published version - which keeps UpdateWorker's comparison (tag <= version)
  in its up-to-date branch and the updater never fires during development.

If neither branch can produce a version, FALLBACK ('unknown') is returned.
It is safe by construction: it sorts after any YYYY_MM_DD date string, so the
updater still treats the newest release as not newer (no download loop), and
it is inert in character sheets (the sheet's version stamp is read on load but
not yet used by any load logic).

The resolved version is stamped into saved sheets (Character.currentversion ->
the app-version key written by sheetfile.save) and crashlog headers, so
whenever git is available the source-run fallback is a real tag, never a
sentinel.
"""
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
FALLBACK = 'unknown'

def get_version():
    """Return the running version as a string. Never raises."""
    if getattr(sys, 'frozen', False):
        try:
            from _version import VERSION
            return VERSION
        except ImportError:
            # Should never happen for an exe built by scripts/build.py. Log it
            # so a broken build is diagnosable instead of silently misbehaving.
            from crashlog import write_crash
            write_crash('version resolution - embedded _version.py is missing', None, None)
            return FALLBACK
    return _latest_release_tag()

def _latest_release_tag():
    """The most recent release tag reachable from HEAD, or FALLBACK.

    git describe --tags --abbrev=0 prints only the tag name (no commit
    suffix). A shallow clone, a tagless repository, or a missing git binary
    all exit non-zero or raise; every case yields FALLBACK.
    """
    try:
        proc = subprocess.run(
            ['git', 'describe', '--tags', '--abbrev=0'],
            cwd=REPO_ROOT, capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return FALLBACK
    tag = proc.stdout.strip()
    return tag if proc.returncode == 0 and tag else FALLBACK

"""Build the Py5e Windows executable - and, on request, publish it as a GitHub release.

Dev-only tooling (like scripts/make_logo.py): run it from anywhere,

    python scripts/build.py                  # build only (the default)
    python scripts/build.py --release        # build (or reuse) and publish a release
    python scripts/build.py --check-release  # verify the latest release is complete

WORKFLOW - build, test by hand, deploy:
  1. `python scripts/build.py` produces `dist/Py5e_<tag>.exe` plus a sidecar in
     `build/` recording the commit, timestamp, and SHA-256. Nothing is tagged,
     pushed, or published; the run ends with the exact `--release` command to
     run once the exe has been tested by hand.
  2. `python scripts/build.py --release` reuses that exact binary when the
     sidecar proves it was built from the current HEAD and is unmodified -
     otherwise it rebuilds and says why - then tags, pushes, and creates the
     GitHub release, verifies the published asset against the local hash, and
     cleans up the local build artifacts (the release is the source of truth
     now). If the calendar day rolled over between the two runs, pass the
     original `--tag` so the tested binary is found and reused.

VERSION HANDLING:
  The tag is generated into a one-line _version.py before PyInstaller runs and
  deleted afterwards, so the exe embeds the version it was built from (see
  version.py). The source tree never contains a version constant.

RELEASE CONTRACT (enforced by update.py in every shipped exe - keep in sync):
  - the tag must be a zero-padded date, YYYY_MM_DD (update.validate_tag)
  - the release asset must be named exactly Py5e_<tag>.exe
  - the asset must carry a sha256: digest (GitHub computes it on upload); the
    updater verifies the download against it and refuses the release otherwise
  - the running exe's embedded version is compared to the tag as plain strings,
    so it MUST equal the tag or clients would re-download the release forever

Full documentation - prerequisites, every flag, the sidecar format, failure
modes, and the release checklist - is in BUILDING.md at the repository root.
"""
import argparse
import datetime
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so `from update import validate_tag` works from any CWD

try:
    from update import validate_tag  # the tag contract lives in the app itself; reuse it
except ImportError as exc:
    raise SystemExit(f'scripts/build.py must run in the Py5e dev environment (pip install -r requirements.txt): {exc}') from exc

EXE_NAME = 'Py5e_{tag}.exe'          # the updater looks for exactly this asset name
SIDECAR_NAME = 'Py5e_{tag}.exe.json'  # build proof: commit, timestamp, hash (see BUILDING.md)
SMOKE_SECONDS = 8
GIT_TIMEOUT = 60

class BuildError(Exception):
    """An expected, reportable failure (bad tag, dirty tree, stale binary, ...)."""

def run(cmd, **kwargs):
    """Run a command from the repo root; return the CompletedProcess.

    Output streams to the console by default (build logs are meant to be seen);
    pass capture_output=True/text=True to consume it instead. A missing binary
    or a non-zero exit raises BuildError; when output was captured, the stderr
    tail is included so git/gh failures are diagnosable.
    """
    kwargs.setdefault('cwd', ROOT)
    try:
        proc = subprocess.run([str(c) for c in cmd], **kwargs)
    except OSError as exc:
        raise BuildError(f'cannot run {" ".join(str(c) for c in cmd)}: {exc}') from exc
    if proc.returncode != 0:
        detail = ''
        if kwargs.get('capture_output') and proc.stderr and proc.stderr.strip():
            detail = '\n' + proc.stderr.strip()
        raise BuildError(f'command failed (exit {proc.returncode}): {" ".join(str(c) for c in cmd)}{detail}')
    return proc

def git(*args, **kwargs):
    """Run a git command with captured output; returns the CompletedProcess."""
    kwargs.setdefault('timeout', GIT_TIMEOUT)
    return run(['git', *args], capture_output=True, text=True, **kwargs)

# ---------------------------------------------------------------- preflight

def preflight(tag, args):
    """Checks every build needs; returns the shared state dict."""
    err = validate_tag(tag)
    if err is not None:
        raise BuildError(f'{err}. Pass --tag YYYY_MM_DD (today would be {datetime.date.today():%Y_%m_%d}).')
    if git('tag', '--list', tag).stdout.strip():
        # --resume: a previous --release run got as far as tagging; the gate that
        # prevents double-publishing would also block the re-run that finishes the
        # job, so the resume flag stands it down (release() reuses the tag)
        if not args.resume:
            raise BuildError(f'tag {tag} already exists locally - pick another date, or delete it with: git tag -d {tag}')
        print(f'Tag {tag} already exists locally - resuming: a previous run got as far as tagging.')
    status = git('status', '--porcelain').stdout.strip()
    if status:
        raise BuildError('the working tree is not clean - commit or stash first, so every exe is traceable to a commit:\n' + status)
    head = git('rev-parse', 'HEAD').stdout.strip()
    proc = subprocess.run([sys.executable, '-m', 'PyInstaller', '--version'], cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        raise BuildError('PyInstaller is not available in this environment - pip install pyinstaller')
    if not args.no_test:
        print('Running the test suite (pass --no-test to skip)...')
        run([sys.executable, '-m', 'pytest', '-q'])
    return {'tag': tag, 'head': head, 'pyinstaller': proc.stdout.strip()}

def preflight_release(state, args):
    """Checks only --release needs; extends the state dict. The only place the
    remote is consulted before anything is changed."""
    run(['gh', '--version'], capture_output=True, text=True, timeout=GIT_TIMEOUT)
    auth = subprocess.run(['gh', 'auth', 'status'], cwd=ROOT, capture_output=True, text=True)
    if auth.returncode != 0:
        raise BuildError('the GitHub CLI is not authenticated - run: gh auth login')
    tag = state['tag']
    if git('ls-remote', '--tags', 'origin', f'refs/tags/{tag}').stdout.strip():
        # --resume: the tag is already on origin (a previous run pushed it); the
        # published-release guard would block the recovery re-run, so it stands
        # down and release() decides: an existing release is verified, a missing
        # one is created
        if not args.resume:
            raise BuildError(f'tag {tag} already exists on origin - the release may already be published.')
        print(f'Tag {tag} exists on origin - resuming: the release steps are idempotent (an existing release is verified, a missing one is created).')
    behind = git('rev-list', '--count', 'HEAD..origin/main').stdout.strip()
    ahead = git('rev-list', '--count', 'origin/main..HEAD').stdout.strip()
    if behind != '0':
        raise BuildError(f'origin/main has {behind} commit(s) that HEAD does not - run: git pull, then build again.')
    state['ahead'] = ahead
    state['notes'] = resolve_notes(tag, args)

def resolve_notes(tag, args):
    """The release body: --notes, --notes-file, or the CHANGELOG entries for the date."""
    if args.notes is not None and args.notes_file is not None:
        raise BuildError('pass either --notes or --notes-file, not both.')
    if args.notes is not None:
        return args.notes if args.notes.endswith('\n') else args.notes + '\n'
    if args.notes_file is not None:
        path = Path(args.notes_file)
        if not path.is_absolute():
            path = ROOT / path
        if not path.exists():
            raise BuildError(f'--notes-file not found: {path}')
        return path.read_text(encoding='utf-8')
    return notes_from_changelog(tag)

def notes_from_changelog(tag):
    """The CHANGELOG.md entries for the tag's date, verbatim, as the release body.

    Matches the current dash format (**2026-12-06**) and the older slash format
    (**2026/12/06**). The changelog is the project's source of truth, so a date
    with no entries is treated as a process error, not silently published bare.
    """
    dashed = tag.replace('_', '-')
    slashed = tag.replace('_', '/')
    lines = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8').splitlines()
    hits = [line for line in lines if f'**{dashed}**' in line or f'**{slashed}**' in line]
    if not hits:
        raise BuildError(f'CHANGELOG.md has no entries for {dashed} - add them first (project convention), or pass --notes / --notes-file to supply the release body another way.')
    return '\n'.join(hits) + '\n'

# ---------------------------------------------------------------- build

def exe_path(tag):
    return ROOT / 'dist' / EXE_NAME.format(tag=tag)

def sidecar_path(tag):
    return ROOT / 'build' / SIDECAR_NAME.format(tag=tag)

def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

def read_sidecar(tag):
    """The sidecar dict, or None when absent/unreadable (no proof -> rebuild)."""
    path = sidecar_path(tag)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None

def reuse_problem(exe, sidecar, state):
    """Why the existing binary cannot be released as-is, or None if it can."""
    if sidecar.get('tag') != state['tag']:
        return f"its sidecar is for tag {sidecar.get('tag')!r}, not {state['tag']!r}"
    if sidecar.get('commit') != state['head']:
        return f'it was built from {str(sidecar.get("commit"))[:7]}, but HEAD is {state["head"][:7]} (the source changed since the build)'
    actual = sha256(exe)
    if actual != sidecar.get('sha256'):
        return 'the file no longer matches its sidecar hash (modified or corrupted since the build)'
    return None

def resolve_binary(state):
    """Return (exe, sidecar): reuse the tested binary when provable, else build."""
    tag = state['tag']
    exe = exe_path(tag)
    sidecar = read_sidecar(tag)
    if exe.exists() and sidecar is not None:
        problem = reuse_problem(exe, sidecar, state)
        if problem is None:
            print(f'Reusing dist/{exe.name} - built {sidecar.get("built_at", "?")} from {state["head"][:7]}, hash verified.')
            return exe, sidecar
        print(f'Rebuilding dist/{exe.name}: {problem}.')
    elif exe.exists():
        print(f'Rebuilding dist/{exe.name}: no sidecar, so it cannot be proven to match HEAD.')
    return build(state)

def build(state):
    """Generate _version.py, run PyInstaller, delete _version.py, record the sidecar."""
    tag = state['tag']
    version_file = ROOT / '_version.py'
    if version_file.exists():
        raise BuildError('_version.py already exists - an earlier build did not clean up after itself. Delete it and run again.')
    version_file.write_text(f"# Generated by scripts/build.py - do not edit or commit.\nVERSION = '{tag}'\n", encoding='utf-8')
    try:
        cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '-F', '-w', '--name', f'Py5e_{tag}']
        icon = ROOT / 'data' / 'logo.ico'
        if icon.exists():
            cmd += ['--icon', str(icon)]
        else:
            print(f'warning: {icon.relative_to(ROOT)} is missing - building without an exe icon.')
        # -F one-file, -w windowed (no console), data/ bundled for the frozen icon
        # (gui/common.py reads it via sys._MEIPASS); --specpath keeps the root clean.
        # All input paths are absolute: --specpath changes how PyInstaller resolves
        # relative ones (a relative 'data;data' would look for build/data, not ./data).
        cmd += ['--specpath', 'build', '--add-data', f'{ROOT / "data"};data', str(ROOT / 'Py5e.py')]
        print(f'Building Py5e_{tag} (one-file, windowed; this takes a minute)...')
        run(cmd)
    finally:
        version_file.unlink(missing_ok=True)  # the tree must never keep a generated version
    exe = exe_path(tag)
    if not exe.exists():
        raise BuildError(f'PyInstaller finished but {exe} is missing.')
    sidecar = {
        'tag': tag,
        'commit': state['head'],
        'built_at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
        'sha256': sha256(exe),
        'size': exe.stat().st_size,
        'pyinstaller': state['pyinstaller'],
        'python': sys.version.split()[0],
    }
    path = sidecar_path(tag)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sidecar, indent=2) + '\n', encoding='utf-8')
    return exe, sidecar

def verify(exe, sidecar):
    print(f'\nBuild verified: dist/{exe.name}')
    print(f'  size:   {sidecar["size"] / 1_000_000:.1f} MB')
    print(f'  sha256: {sidecar["sha256"]}')

def smoke_test(exe):
    """Best-effort launch check: the exe must survive SMOKE_SECONDS without dying.

    Runs from a scratch folder to keep the process CWD out of the repo; the app itself
    anchors its data (spell cache, updates) at the exe's folder, so a missing spell
    cache is downloaded into dist/ on the first run. The update worker touches the
    network, so a crashlog entry is reported as a warning with its tail; process
    death is a failure. Uses taskkill (the one-file bootloader spawns a child),
    which matches the Windows-only artifact.
    """
    scratch = Path(tempfile.mkdtemp(prefix='py5e_smoke_'))
    crashlog = Path(tempfile.gettempdir()) / 'py5e_crash.log'
    before = crashlog.stat().st_size if crashlog.exists() else 0
    print(f'Smoke test: launching for {SMOKE_SECONDS}s in a scratch folder...')
    proc = subprocess.Popen([str(exe)], cwd=scratch)
    try:
        proc.wait(timeout=SMOKE_SECONDS)  # exited on its own within the window: a startup failure
        raise BuildError(f'the exe exited on its own within {SMOKE_SECONDS}s (code {proc.returncode}) - see %TEMP%\\py5e_crash.log')
    except subprocess.TimeoutExpired:
        pass  # still alive after the full window: the check passes
    finally:
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], cwd=ROOT, capture_output=True)
        shutil.rmtree(scratch, ignore_errors=True)
    after = crashlog.stat().st_size if crashlog.exists() else 0
    if after > before:
        print(f'warning: the crashlog grew by {after - before} bytes during the smoke test; tail:')
        with open(crashlog, 'rb') as f:
            f.seek(before)
            print(f.read().decode('utf-8', errors='replace'))
    else:
        print(f'Smoke test passed: alive after {SMOKE_SECONDS}s, crashlog untouched.')

# ---------------------------------------------------------------- release

def release_exists(tag):
    """True when the tag's GitHub release exists; False only when gh says so.

    gh release view exits non-zero both for a missing release ("release not
    found") and for any failure to determine - no token, a rejected one, a
    network error, missing gh. The old version answered False to all of them,
    which read a CI auth problem as "no release" and turned every push red with
    misleading resume guidance; only gh's not-found wording is a False, and
    anything else propagates as the BuildError it is.
    """
    try:
        run(['gh', 'release', 'view', tag], capture_output=True, text=True)
        return True
    except BuildError as exc:
        if 'release not found' in str(exc).lower():
            return False
        raise

def release(state, exe, sidecar, args):
    """Tag, push, and publish - the only function that changes anything remote."""
    tag = state['tag']
    notes = state['notes']
    print('\nRelease summary')
    print(f'  tag:     {tag}')
    print(f'  commit:  {state["head"]}')
    print(f'  exe:     dist/{exe.name} ({sidecar["size"] / 1_000_000:.1f} MB)')
    print(f'  sha256:  {sidecar["sha256"]}')
    print('  notes:')
    print('\n'.join('    ' + line for line in notes.splitlines()))
    if not args.yes:
        if not sys.stdin.isatty():
            raise BuildError('refusing to prompt without a terminal - re-run with --yes to confirm automatically.')
        answer = input(f'Publish release {tag} to GitHub? [y/N] ')
        if answer.strip().lower() not in ('y', 'yes'):
            print('Aborted - nothing was published.')
            return
    if state['ahead'] != '0':
        print(f'Pushing main ({state["ahead"]} commit(s) ahead of origin)...')
        run(['git', 'push', 'origin', 'main'])
    if git('tag', '--list', tag).stdout.strip():
        # a previous run got as far as tagging (the normal path cannot reach
        # here: preflight rejects an existing local tag): reuse it instead of
        # failing on `git tag`
        print(f'Tag {tag} already exists locally - resuming: reusing it.')
    else:
        print(f'Tagging {state["head"][:7]} as {tag}...')
        run(['git', 'tag', tag])
    print(f'Pushing tag {tag}...')
    run(['git', 'push', 'origin', f'refs/tags/{tag}'])
    if args.resume and release_exists(tag):
        # the release (or a failed upload's partial) already exists: verifying it
        # is the recovery; re-creating would fail with "release already exists"
        print(f'Release {tag} already exists - resuming: verifying the published asset instead of creating it.')
    else:
        with tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8') as handle:
            handle.write(notes)
            notes_path = handle.name
        try:
            print('Creating the GitHub release...')
            # --title is passed explicitly: gh does not infer the release name from
            # the tag when --notes-file is used, and the project's releases are named
            # after their tag (see BUILDING.md).
            run(['gh', 'release', 'create', tag, str(exe), '--title', tag, '--notes-file', notes_path])
        finally:
            Path(notes_path).unlink(missing_ok=True)
    verify_release(tag, sidecar['sha256'])
    cleanup(state)  # only after the release is published AND verified

def verify_release(tag, expected_hash=None):
    """The updater's contract, checked against what GitHub actually published.

    expected_hash is the local sidecar's sha256: when given (a --release run),
    the published digest must equal it exactly. When None (--check-release,
    where no local binary exists to compare), only the contract's shape is
    checked: the asset is present and carries a sha256 digest.
    """
    proc = run(['gh', 'release', 'view', tag, '--json', 'assets,url'], capture_output=True, text=True)
    data = json.loads(proc.stdout)
    name = EXE_NAME.format(tag=tag)
    asset = next((a for a in data.get('assets', []) if a.get('name') == name), None)
    if asset is None:
        raise BuildError(f'the release exists but carries no {name} asset - the updater would reject it. Fix: gh release upload {tag} dist/{name}')
    digest = asset.get('digest') or ''
    if not digest.startswith('sha256:'):
        raise BuildError(f'the uploaded asset has no sha256 digest (got {digest!r}) - the updater would reject it. Delete the asset and re-upload it.')
    if expected_hash is not None and digest[7:].strip().lower() != expected_hash:
        raise BuildError(f'digest mismatch: GitHub computed {digest}, the local exe is sha256:{expected_hash} - the upload is corrupt. Delete the asset and re-upload it.')
    print(f'\nReleased: {data.get("url", "(url unavailable)")}')
    if expected_hash is None:
        print(f'Asset {name} verified: published and carrying a sha256 digest.')
    else:
        print(f'Asset {name} verified: its GitHub-computed digest matches the local binary.')
        print('Installed clients will pick the release up at their next startup.')

def cleanup(state):
    """Remove the build artifacts after a successful release.

    The published release is the source of truth now - clients receive the exe
    through the updater - so build/ (spec, work directory, sidecar) and dist/
    (the uploaded exe) are removed, directories included. Best effort: a locked
    file (antivirus, an open folder view) is reported, never fatal, since the
    release itself has already succeeded and been verified at this point. A
    directory holding anything it could not remove (or, for dist/, files that
    are not the released exe) is kept and reported.
    """
    problems = []
    build_dir = ROOT / 'build'
    if build_dir.exists():
        for path in sorted(build_dir.iterdir()):
            try:
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
            except OSError as exc:
                problems.append(f'build/{path.name}: {exc}')
        leftover = sorted(p.name for p in build_dir.iterdir())
        if not leftover:
            try:
                build_dir.rmdir()
            except OSError as exc:
                problems.append(f'build/: {exc}')
        else:
            problems.append(f'build/ kept - it still holds {leftover}')
    dist_dir = ROOT / 'dist'
    exe = exe_path(state['tag'])
    if exe.exists():
        try:
            exe.unlink()
        except OSError as exc:
            problems.append(f'dist/{exe.name}: {exc}')
    if dist_dir.exists():
        leftover = sorted(p.name for p in dist_dir.iterdir())
        if not leftover:
            try:
                dist_dir.rmdir()
            except OSError as exc:
                problems.append(f'dist/: {exc}')
        else:
            problems.append(f'dist/ kept - it still holds {leftover}')
    if problems:
        print('\nwarning: cleanup was incomplete:')
        for problem in problems:
            print(f'  {problem}')
    else:
        print('Cleanup done: build/ and dist/ removed - the published release is the source of truth now.')

def check_release():
    """Verify the latest release tag carries a complete, well-formed release.

    The detection half of the recovery story: a --release run that dies after
    pushing its tag leaves the latest tag without a published release, and the
    in-app updater only ever looks at the latest release - so the gap is
    invisible to clients and silent to the repo until something checks. CI runs
    this on every push; the failure message names the recovery command.
    Read-only: nothing is built, tagged, pushed, or published.
    """
    tag = git('describe', '--tags', '--abbrev=0').stdout.strip()
    if not tag:
        raise BuildError('no release tags reachable from HEAD - nothing to check yet (the first release creates the first tag)')
    if not release_exists(tag):
        raise BuildError(f'the latest tag {tag} has no published release - clients see no update and the gap stays silent until it is filled. Resume the publish: python scripts/build.py --release --resume --tag {tag}')
    verify_release(tag, expected_hash=None)  # shape only: there is no local sidecar to compare against

# ---------------------------------------------------------------- entry point

WORKFLOW_EPILOG = """\
workflow (build -> manual test -> deploy):
  python scripts/build.py                build dist/Py5e_<today>.exe and stop
                                         (nothing is tagged, pushed, or published)
  ...test the exe by hand...
  python scripts/build.py --release      reuse the tested binary when it still
                                         matches HEAD (otherwise rebuild), then
                                         tag, push, and publish the release.
                                         Pass the original --tag if the date
                                         rolled over since the build.

recovery:
  python scripts/build.py --release --resume
                                         continue a half-published release:
                                         the tag-exists gates stand down, an
                                         existing local tag is reused, and an
                                         existing release is verified instead
                                         of re-created

version handling:
  the tag is generated into _version.py at build time and embedded in the exe;
  the source tree never contains a version constant (see version.py).
"""

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog='scripts/build.py',
        description='Build the Py5e Windows executable and, on request, publish it as a GitHub release. Build-only is the default: nothing is tagged, pushed, or published unless --release is given.',
        epilog=WORKFLOW_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--tag', metavar='YYYY_MM_DD', help="release tag (default: today's date)")
    parser.add_argument('--release', action='store_true', help='after building (or reusing a verified binary), tag, push, and create the GitHub release')
    parser.add_argument('--yes', action='store_true', help='skip the publish confirmation (required for non-interactive runs)')
    parser.add_argument('--no-test', action='store_true', help='skip the test-suite preflight (the CI workflow runs it on every push anyway)')
    parser.add_argument('--smoke', action='store_true', help='launch the built exe for a few seconds to check it starts cleanly (best effort; the update worker touches the network)')
    parser.add_argument('--notes', help="release notes text (default: the CHANGELOG.md entries for the tag's date)")
    parser.add_argument('--notes-file', help='read the release notes from a UTF-8 file instead')
    parser.add_argument('--resume', action='store_true', help="continue a half-published release (with --release): the tag-exists gates stand down, an existing local tag is reused, and an existing release is verified instead of re-created")
    parser.add_argument('--check-release', action='store_true', help='verify the latest release tag carries a complete, well-formed GitHub release (read-only; the detection half of the --resume recovery story) and stop')
    return parser.parse_args(argv)

def main(argv=None):
    sys.stdout.reconfigure(line_buffering=True)  # keep status lines in order when piped
    args = parse_args(argv)
    tag = args.tag or datetime.date.today().strftime('%Y_%m_%d')
    try:
        if args.check_release:
            check_release()  # read-only: no preflight, no build, no release
            return 0
        state = preflight(tag, args)
        if args.release:
            preflight_release(state, args)
        exe, sidecar = resolve_binary(state)
        verify(exe, sidecar)
        if args.smoke:
            smoke_test(exe)
        if args.release:
            release(state, exe, sidecar, args)
        else:
            print('\nBuild-only run complete - nothing was tagged, pushed, or published.')
            print(f'Test dist/{exe.name} by hand, then deploy with:')
            print(f'  python scripts/build.py --tag {tag} --release')
        return 0
    except BuildError as exc:
        print(f'\nerror: {exc}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('\naborted.', file=sys.stderr)
        return 130

if __name__ == '__main__':
    sys.exit(main())

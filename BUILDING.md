# Building Py5e

How to produce a Py5e executable from the source tree, and how to publish one as a
GitHub release. The tooling is [`scripts/build.py`](scripts/build.py); this document is
the reference for both humans and the agents that work on this repository. Run
`python scripts/build.py --help` at any time for the flag summary and workflow epilog.

## The workflow at a glance

1. **Land your changes.** The build requires a clean working tree, so every exe is
   traceable to a commit: `git status` must be empty (the changelog entry for the
   release date belongs in that commit too).
2. **Build (no deploy):** `python scripts/build.py` -> `dist/Py5e_<tag>.exe` plus a
   sidecar proof in `build/`. Nothing is tagged, pushed, or published. The run prints
   the exact deploy command to use afterwards.
3. **Test the exe by hand** (see [Manual testing](#manual-testing-before-deploying)).
4. **Deploy:** `python scripts/build.py --release` (add the original `--tag` if the
   date rolled over since the build). The script reuses the exact binary you tested -
   proven by the sidecar - then tags, pushes, and creates the GitHub release, and
   verifies the published asset against the local hash.

## Prerequisites

- **Windows** - the artifact is a Windows one-file executable and the build passes the
  Windows `--add-data` separator (`data;data`). Building from another OS is out of scope.
- **Python 3.15** with the project dependencies: `pip install -r requirements-dev.txt`
  (the runtime pins from requirements.txt plus the dev tools - pytest, ruff, and
  PyInstaller - all pinned in the same file).
- **git** on PATH (every mode uses it for the clean-tree check and the tag).
- **GitHub CLI (`gh`), authenticated** - only for `--release` (`gh auth login`).
- Build-only runs work offline (the remote checks happen exclusively under `--release`).

## Quick reference

| Command | Effect | Remote side effects |
| --- | --- | --- |
| `python scripts/build.py` | Build `dist/Py5e_<today>.exe`; stop | none |
| `python scripts/build.py --tag 2026_12_06` | Same, with an explicit tag | none |
| `python scripts/build.py --smoke` | Build, then launch-check the exe for 8 s | none |
| `python scripts/build.py --no-test` | Skip the test-suite preflight | none |
| `python scripts/build.py --release` | Build/reuse, confirm, tag, push, publish | pushes `main` (if ahead), pushes the tag, creates the release |
| `python scripts/build.py --release --yes` | Same without the prompt (required for non-interactive runs) | same |
| `python scripts/build.py --release --resume` | Recover a half-published release: the tag gates stand down, an existing local tag is reused, and an existing release is verified instead of re-created | same as `--release`, minus the steps already done |
| `python scripts/build.py --check-release` | Verify the latest tag's release is complete (read-only) | none |
| `--notes "text"` / `--notes-file path` | Replace the changelog-derived release body | - |

Exit codes: `0` success, `1` a reported `BuildError` (the message names the fix),
`130` keyboard interrupt.

## What the build does - and what it never does

**Preflight (every mode):** the tag matches `update.validate_tag`'s contract
(`YYYY_MM_DD`); the tag does not already exist locally (with `--resume` this gate
stands down for recovery); the working tree is clean;
PyInstaller is importable; and the test suite passes (~25 s; `--no-test` skips it -
CI runs the suite on every push anyway).

**Build:** writes a generated `_version.py` (`VERSION = '<tag>'`), runs
`PyInstaller --noconfirm -F -w --name Py5e_<tag> --icon data/logo.ico --specpath
build --add-data data;data Py5e.py` (the flags the historical manual command used,
plus naming/icon/spec hygiene), deletes `_version.py` in a `finally` block, records the
sidecar, and prints the exe's size and SHA-256.

**Never, without `--release`:** no tagging, no pushing, no network writes, no GitHub
API calls beyond the read-only suite run. A build-only run cannot publish anything.

**Cleanup** runs only after a fully successful, verified release: `build/` (spec,
work directory, sidecar) and `dist/` (the uploaded exe) are removed - directories
included - because the published release is the source of truth and clients receive
the exe through the updater. Cleanup is best effort - a locked file is reported,
never fatal - and a directory holding anything it could not remove (or, for
`dist/`, files that are not the released exe) is kept and reported. Cleanup never
runs after a build-only run or a failed release, so artifacts survive for testing
and for recovery.

## The version system

The source tree contains **no version constant** - that is deliberate, and `version.py`
is the whole mechanism:

- **Frozen builds** read the version embedded at build time: `scripts/build.py`
  generates `_version.py` (gitignored) before PyInstaller runs, so the exe carries the
  tag it was built from. The generated file is deleted after every build and must never
  be committed.
- **Source runs** fall back to the most recent release tag reachable from HEAD
  (`git describe --tags --abbrev=0`, anchored at the repo root). Release tags and
  published releases are the same dates, so this equals the latest published version -
  which keeps the in-app updater in its up-to-date branch during development.
- **Last resort:** `'unknown'`, which sorts after any date tag (so the updater still
  never fires) and is inert in sheets (the sheet's version stamp is read on load but not
  yet used by any logic).

The resolved version flows to the crashlog excepthook, the update worker, the select
window, and `Character.app_version` - the value stamped into every saved sheet as
the `app-version` key. It is resolved once, inside the `__main__` block of `Py5e.py`.

## Manual testing before deploying

- Run `dist/Py5e_<tag>.exe` in place (the app reads sheets, downloads spell data, and writes
  updates relative to the folder the exe lives in - that folder must be **writable**; see the README).
- The exe reports itself up to date (its embedded tag is newer than the latest
  published release), so no update window interferes with testing.
- First run downloads the 5e.tools spell data into that folder; that is normal.
- When satisfied, deploy with the exact command the build printed. **If the date rolled
  over since the build, pass the original `--tag`** - the default tag is today's date,
  and the reuse check matches on tag, commit, and hash.

## Deploying (`--release`)

Additional preflight: `gh` installed and authenticated; the tag does not exist on
origin (with `--resume` the gate stands down and the release steps become
idempotent); `HEAD` is not behind `origin/main` (if `main` is ahead, the script pushes it
after confirmation); and release notes resolve - by default the `CHANGELOG.md` entries
for the tag's date (both the `**YYYY-MM-DD**` and older `**YYYY/MM/DD**` formats),
overridable with `--notes` / `--notes-file`.

**What gets released is the binary you tested.** `--release` reuses
`dist/Py5e_<tag>.exe` only when its sidecar proves it was built from the current HEAD
and the file still hashes to the recorded value; a missing, stale, or modified binary
triggers a rebuild (the script says why). Deploy order: push `main` (if ahead) ->
`git tag` -> push the tag -> `gh release create` (release name = tag, matching the
project's existing releases) -> **post-verify**: the published asset must be named
exactly `Py5e_<tag>.exe` and carry a `sha256:` digest equal to the local file's hash
(the same check the in-app updater performs before installing). On success, `build/`
and `dist/` are cleaned up automatically (see
[What the build does](#what-the-build-does--and-what-it-never-does)).

If a step fails mid-deploy, the script stops and names the recovered state (for
example: the tag may already be pushed while `gh release create` failed). A plain
`--release` re-run is blocked by the tag-exists gates - they prevent double-publishing,
but they also block the very re-run that would finish the job. That is what `--resume`
is for: `--release --resume` (plus the original `--tag` if the date rolled over)
stands the gates down, reuses an existing local tag, and makes the publish step
idempotent - a missing release is created, an existing one is verified instead of
re-created - after which post-verify and cleanup run as normal. The sidecar and
hash remain valid, so the binary you tested is still what gets published. If the
release exists but its asset is missing or corrupt, the verify fails by design and
names the exact `gh release upload` fix.

Detection is automatic: the CI `release-check` job runs `python scripts/build.py
--check-release` on every push - a run that died after pushing its tag leaves the
next push red within minutes instead of the gap staying silent. The same command
reports the state on demand, locally.

## The release contract (why each rule exists)

Every shipped exe enforces these rules through `update.py`; the build script and the
app must agree on all four. Change one side only together with the other (and tests).

| Contract item | Enforced by |
| --- | --- |
| Tag is a zero-padded `YYYY_MM_DD` date | `update.py` `TAG_RE` / `validate_tag` |
| Release asset named exactly `Py5e_<tag>.exe` | `update.py` `UpdateWorker._check` (asset lookup) |
| Asset carries a `sha256:` digest; downloads are verified against it | `update.py` `UpdateWorker._download_exe` |
| The running exe's version equals the tag (plain-string compare) | `update.py` `UpdateWorker._check` (`tag <= self.version`) |

The last rule is why the embedded version must equal the tag: an exe built with a
stale version would compare itself as older than the release and re-download it
forever. The build script makes that impossible by generating the version from the
same tag it releases under.

## The sidecar format

`build/Py5e_<tag>.exe.json` (gitignored, regenerated on every build):

| Field | Meaning |
| --- | --- |
| `tag` | The release tag the exe was built for |
| `commit` | Full HEAD commit hash the build started from |
| `built_at` | UTC ISO-8601 timestamp |
| `sha256` | Hash of the exe as built (the reuse and post-verify checks compare against this) |
| `size` | Exe size in bytes |
| `pyinstaller` / `python` | Toolchain versions the build used |

## Troubleshooting

| Message | Fix |
| --- | --- |
| `working tree is not clean` | Commit or stash; the release must point at exactly this code |
| `tag ... already exists` | Pick another date, or delete the local tag (`git tag -d <tag>`) |
| `_version.py already exists` | An interrupted build left it; delete it and re-run |
| `PyInstaller is not available` | `pip install pyinstaller` |
| `gh is not authenticated` | `gh auth login` (only needed for `--release`) |
| `CHANGELOG.md has no entries for <date>` | Add the changelog entry (project convention) or pass `--notes` |
| `origin/main has N commit(s) that HEAD does not` | `git pull`, then rebuild |
| Release refuses: digest mismatch / missing digest | The upload is corrupt or incomplete; delete the asset and re-upload (`gh release upload <tag> dist/Py5e_<tag>.exe`) |

## Checklist: cutting a release

1. All changes committed; `git status` clean; `main` pushed.
2. `CHANGELOG.md` has entries dated for the release (they become the release notes).
3. `python scripts/build.py` - note the tag it prints.
4. Test `dist/Py5e_<tag>.exe` by hand (sheets, saves, updates, icon).
5. `python scripts/build.py --tag <tag> --release` - confirm the summary, let it run.
6. Verify the release page shows the asset; installed clients pick it up at next launch.

## Notes for future maintainers and agents

- **Exes are built only through `scripts/build.py`.** The version embedding (the
  generated `_version.py`), the sidecar, and the release contract all depend on it;
  a hand-run PyInstaller command produces an exe with no embedded version.
- **Never reintroduce a version constant** into the source tree, and never commit
  `_version.py`, `build/`, `dist/`, or `*.spec` (all gitignored for a reason).
- The release contract table above is shared with `update.py`; the build script imports
  `validate_tag` from it precisely so the tag rule cannot drift. Any change to the
  asset name, digest handling, or version comparison must be mirrored in both places
  and covered by tests (`tests/test_update.py`, `tests/test_version.py`).
- The test suite (`python -m pytest -q`, ~25 s) is the safety net for every change in
  this area; the build script runs it as a preflight by default.
- `version.py`'s docstring explains the resolution order and why each fallback is safe;
  read it before touching anything version-related.

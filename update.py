import json
import hashlib
import os
import re
import tempfile
import threading
import time
from pathlib import Path

import requests
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QApplication, QVBoxLayout, QHBoxLayout, QPushButton, QWidget, QLabel

from gui.common import QMainWindow5e
from crashlog import write_crash, crash_details
from utilities import app_dir
from spells import valid_spell_database

TIMEOUT = (5, 30)            # (connect, read) seconds, per request
# seconds for the whole worker run. Sized for the ~52 MB exe download, which on a
# congested connection takes far longer than the old 30 s allowed (300 s covers it
# down to ~175 KB/s sustained). A progressing download is never cut off early; a dead
# connection is still caught by the (5, 30) read timeout above, and closing the select
# window cancels the run at any point.
TOTAL_BUDGET = 300
CHUNK_SIZE = 1 << 20         # 1 MB stream chunks
RELEASE_API = 'https://api.github.com/repos/AT1555/Py5e/releases/latest'
MANUAL_FALLBACK = 'https://github.com/AT1555/Py5e/releases'  # where to get the exe by hand when the updater cannot
SPELL_INDEX = 'https://raw.githubusercontent.com/5etools-mirror-3/5etools-src/refs/heads/main/data/spells/index.json'
SPELL_BASE = 'https://raw.githubusercontent.com/5etools-mirror-3/5etools-src/refs/heads/main/data/spells/'
TAG_RE = re.compile(r'\d{4}_\d{2}_\d{2}')

class UpdateError(Exception):
    """An expected, reportable update failure (bad tag, bad checksum, missing asset)."""

class _DeadlineExceeded(Exception):
    """Internal: the total budget for the worker run was used up."""

class _Canceled(Exception):
    """Internal: the user closed the select window while the worker ran."""

def validate_tag(tag):
    """Return an error sentence if tag is not a zero-padded YYYY_MM_DD date, else None.

    Zero-padded dates compare correctly as plain strings, so the version
    comparison is a simple string compare (the old int() hack is gone).
    """
    if not isinstance(tag, str) or not TAG_RE.fullmatch(tag): return f'unexpected release tag: {tag!r}'
    return None

def new_session():
    session = requests.Session()
    session.headers.setdefault('User-Agent', 'Py5e-updater')
    return session

def _new_part_path(target):
    #A unique partial-download name in the target's own directory: two Py5e
    #instances sharing a folder (or two downloads of the same target) never hold
    #the same '.part' file, so neither instance's os.replace or cleanup can
    #collide with the other's open handle - on Windows, replacing or unlinking a
    #file another process has open raises PermissionError, and in download_spells
    #the loser's finally-clause unlink would abort the whole download loop. Same
    #principle as sheetfile.save's mkstemp-based atomic save. The '.part' suffix
    #and the directory stay, so the rename keeps its atomicity and .gitignore,
    #the cleanup contract, and the 'no partial survives' pins are unchanged. The
    #file is created here and closed immediately: the download loops reopen it by
    #name for writing.
    fd, path = tempfile.mkstemp(prefix=target.name + '.', suffix='.part', dir=str(target.parent))
    os.close(fd)
    return Path(path)

def _valid_spell_filename(name):
    #A spell index entry must name a plain file inside the cache directory: a
    #non-empty string with no separator in either style, no drive colon (a Windows
    #drive-relative join discards the cache prefix), and no '..' component. The
    #index comes from the network, so a crafted entry must never be able to write
    #outside speldir. (Pinned directly by tests - the dangerous shapes are never
    #given to the filesystem.)
    if not isinstance(name, str) or not name: return False
    return not any(c in name for c in '/\\:') and '..' not in name

class UpdateWindow(QMainWindow5e):
    closed = Signal()
    def __init__(self,VERSION,latest):
        super().__init__()
        self.setWindowTitle("Py5e Updater")
        self._quitting=False
        layout=QVBoxLayout()
        message=QLabel(f'Latest update ({VERSION} \u2192 {latest}) downloaded. Please exit and relaunch.')
        layout.addWidget(message)
        sublayout=QHBoxLayout()
        layout.addLayout(sublayout)
        quitbutton = QPushButton("Exit",clicked=self.full_quit)
        sublayout.addWidget(quitbutton)
        useoldbutton = QPushButton("Launch Old Version",clicked=self.close)
        sublayout.addWidget(useoldbutton)
        widget = QWidget()
        widget.setLayout(layout)
        self.setCentralWidget(widget)
    def full_quit(self):
        self._quitting=True #do not signal the select window: the whole app is about to quit
        self.close()
        QApplication.instance().quit()
    def closeEvent(self, event):
        if not self._quitting: self.closed.emit() #"Launch Old Version" (or the window X) returns control to the select window
        super().closeEvent(event)

class UpdateWorker(QThread):
    progress = Signal(str)    # status text for the select window's label
    done = Signal(object)     # result dict (see _result)
    download_progress = Signal(int, int, float, float)  # (bytes done, total, bytes/sec, seconds left); total 0 = unknown, eta -1 = unknown

    def __init__(self, version, session=None):
        super().__init__()
        self.version = version
        self._cancel = threading.Event()
        self._deadline = None
        self._step = 'start'
        self._latest = None
        self._part = None
        self._session = session if session is not None else new_session()

    def cancel(self):
        self._cancel.set()

    def _check_limits(self):
        #cooperative guard, checked between steps and inside the stream loops
        if self._cancel.is_set():
            raise _Canceled()
        if self._deadline is not None and time.monotonic() > self._deadline:
            raise _DeadlineExceeded('update deadline exceeded')

    def _remove_part(self):
        if self._part is not None:
            try: self._part.unlink(missing_ok=True)
            except OSError: pass
            self._part = None

    @staticmethod
    def _result(status, detail, **overrides):
        result = {'status': status, 'latest': None, 'detail': detail, 'crashlog': None, 'exe_path': None}
        result.update(overrides)
        return result

    def _failure_message(self, exc, path):
        #name the step that failed and classify the cause, so a slow or unreachable
        #network reads as what it is. The old message said "checking for updates" for
        #every failure - including ones where the check had succeeded and the download
        #was well underway, which is exactly what made a budget timeout look like a
        #connectivity problem. requests' exception types already distinguish the cases.
        step_action = {'release check': 'checking for updates', 'exe download': 'downloading the update',
                       'checksum verify': 'verifying the update', 'spell download': 'downloading spell data'}
        action = step_action.get(self._step, 'checking for updates')
        if isinstance(exc, _DeadlineExceeded):
            cause = f'the {TOTAL_BUDGET}-second deadline was reached - the connection may be too slow right now'
        elif isinstance(exc, requests.exceptions.ConnectionError):  # DNS failure and connect timeouts land here too
            cause = 'could not reach GitHub - check your network or VPN'
        elif isinstance(exc, requests.exceptions.Timeout):          # read timeout: the connection stalled mid-transfer
            cause = 'GitHub did not respond in time'
        elif isinstance(exc, requests.exceptions.HTTPError):
            resp = getattr(exc, 'response', None)  # not every HTTPError carries one
            code = resp.status_code if resp is not None else 'unknown'
            cause = 'GitHub is rate-limiting this network (HTTP 429)' if code == 429 else f'GitHub returned HTTP {code}'
        else:
            cause = str(exc)  # UpdateError and anything unexpected already carry their own precise wording
        return f'Error while {action}: {cause}. If the problem persists, you can download the update manually from {MANUAL_FALLBACK}. {crash_details(path)}'

    def run(self):
        # NEVER raises: every exception becomes an error result with a crashlog.
        try:
            self._deadline = time.monotonic() + TOTAL_BUDGET
            result = self._check()
        except _Canceled:
            self._remove_part()
            result = self._result('canceled', 'Update check canceled.', latest=self._latest)
        except Exception as exc:
            self._remove_part()
            path = write_crash(f'update worker - {self._step}', self.version, exc)
            result = self._result('error', self._failure_message(exc, path), latest=self._latest, crashlog=str(path) if path is not None else None)
        self.done.emit(result)

    def _fetch_release(self):
        # step 1: release check via the GitHub REST API; returns (tag, data)
        self._step = 'release check'
        self._check_limits()
        self.progress.emit('Checking for updates...')
        resp = self._session.get(RELEASE_API, timeout=TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        tag = data.get('tag_name')
        err = validate_tag(tag)
        if err is not None:
            self._latest = tag
            raise UpdateError(err)
        self._latest = tag
        return tag, data

    def _download_exe(self, tag, asset):
        # step 2: stream the new EXE with SHA-256 verification, then rename into place
        self._step = 'exe download'
        self._check_limits()
        if asset is None or 'browser_download_url' not in asset or 'digest' not in asset: raise UpdateError(f'release {tag} has no verifiable Py5e_{tag}.exe asset')
        digest = asset['digest']
        if not isinstance(digest, str) or not digest.startswith('sha256:'): raise UpdateError(f'release {tag} asset digest is not sha256')
        expected = digest[7:].strip().lower()
        final = app_dir() / f'Py5e_{tag}.exe'  #next to the executable, not wherever the process was launched from
        self._part = _new_part_path(final)  #unique per download: a second instance's rename or cleanup cannot collide with this file's open handle
        self.progress.emit(f'Downloading Py5e_{tag}.exe...')
        hashobj = hashlib.sha256()
        size = asset.get('size')  # GitHub publishes the asset's byte size; 0 = unknown (indeterminate bar)
        total = size if isinstance(size, (int, float)) else 0
        with self._session.get(asset['browser_download_url'], timeout=TIMEOUT, stream=True) as dl:
            dl.raise_for_status()
            start = time.monotonic()  # transfer start: connection time is excluded from the speed/ETA
            done = 0
            with open(self._part, 'wb') as f:
                for chunk in dl.iter_content(chunk_size=CHUNK_SIZE):
                    self._check_limits()
                    if chunk:
                        f.write(chunk)
                        hashobj.update(chunk)
                        done += len(chunk)
                        elapsed = time.monotonic() - start
                        speed = done / elapsed if elapsed > 0 else 0.0
                        eta = (total - done) / speed if (total > 0 and speed > 0) else -1.0
                        self.download_progress.emit(done, total, speed, eta)
        self._step = 'checksum verify'
        self._check_limits()
        self.progress.emit('Verifying download...')
        if hashobj.hexdigest().lower() != expected:
            self._remove_part()
            raise UpdateError('download failed checksum')
        os.replace(self._part, final) #atomic rename into place (next to the executable)
        self._part = None
        return final

    def _check(self):
        tag, data = self._fetch_release()
        if tag <= self.version:
            # not newer: keep the local spell data up to date
            self._step = 'spell download'
            message = download_spells(force=False, session=self._session, budget=self._deadline, cancel=self._cancel, progress=self.progress)
            return self._result('up_to_date', f'Py5e is up to date ({self.version}).\n' + message, latest=tag)
        asset = next((a for a in (data.get('assets') or []) if a.get('name') == f'Py5e_{tag}.exe'), None)
        #the check succeeded and a newer version exists: say so before the long download
        #begins, so "GitHub is reachable" and the size are known before the first byte arrives
        size = (asset or {}).get('size')
        size_str = f' ({size / 1e6:.1f} MB)' if isinstance(size, (int, float)) and size else ''
        self.progress.emit(f'GitHub is reachable - Py5e_{tag}.exe{size_str} available.')
        final = self._download_exe(tag, asset)
        # step 3: force a fresh spell download after an update
        self._step = 'spell download'
        message = download_spells(force=True, session=self._session, budget=self._deadline, cancel=self._cancel, progress=self.progress)
        return self._result('updated', f'Py5e is out of date ({tag} available, current: {self.version}).\n' + message, latest=tag, exe_path=str(final))

def download_spells(force=False, session=None, budget=None, cancel=None, progress=None):
    #automatically get spell data from 5e.tools
    if session is None: session = new_session()
    def check_limits(): #same cooperative guards as the worker, bound to the caller's budget/cancel
        if cancel is not None and cancel.is_set(): raise _Canceled()
        if budget is not None and time.monotonic() > budget: raise _DeadlineExceeded('update deadline exceeded during spell download')
    speldir = app_dir() / '5etools_spells'  #the cache lives next to the app, not wherever the process was launched from
    speldir.mkdir(parents=True, exist_ok=True)
    download_count=0
    resp=session.get(SPELL_INDEX, timeout=TIMEOUT)
    resp.raise_for_status() #an HTTP error page is not JSON: fail with the status instead of a confusing JSONDecodeError in the crashlog
    sources=json.loads(resp.text)
    if not isinstance(sources, dict): raise UpdateError('the spell index is not a JSON object') #a crafted or broken index fails with a named error instead of an AttributeError from .values()
    #a non-string value would make sorted() raise TypeError before the loop's
    #_valid_spell_filename skip could run, aborting every download on one bad entry:
    #non-string entries are crashlogged and skipped here, exactly like malformed
    #filenames are inside the loop (one bad entry does not abort the rest)
    names=[]
    for key, value in sources.items():
        if isinstance(value, str): names.append(value)
        else: write_crash(f'update worker - spell index ({key!r})', None, UpdateError(f'index entry is not a string (got {type(value).__name__}); skipped'))
    names=sorted(names)
    total=len(names)
    for i, name in enumerate(names):
        check_limits()
        if not _valid_spell_filename(name):
            write_crash(f'update worker - spell index ({name!r})', None, UpdateError('index entry is not a plain filename; skipped'))
            continue #one bad index entry does not abort the remaining downloads, same as one bad file
        if progress is not None: progress.emit(f'Downloading spells ({i+1}/{total})...')
        target = speldir / name
        if target.exists() and not force: continue
        part = _new_part_path(target)  #unique per file: a second instance's rename or cleanup cannot collide with this file's open handle
        try:
            with session.get(SPELL_BASE + name, timeout=TIMEOUT, stream=True) as resp:
                resp.raise_for_status()
                with open(part, 'wb') as f:
                    for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                        check_limits()
                        if chunk: f.write(chunk)
            #validate before the rename into the cache: a proxy/CDN error page or a
            #truncated body is a complete HTTP-200 download but not a spell database,
            #and the exists() guard above would keep it there forever (crashlogged and
            #skipped on every launch). A validation failure is a download failure: the
            #per-file handler below crashlogs it, the finally-clause removes the partial,
            #and the remaining files continue.
            with open(part, encoding='utf-8') as f:
                data = json.load(f)
            if not valid_spell_database(data):
                raise UpdateError(f'{name} is not a 5e.tools spell database (no "spell" list)')
            os.replace(part, target) #no corrupt-partial files on interruption
            download_count+=1
        except (_Canceled, _DeadlineExceeded): raise #control-flow exits, not failures: stop cleanly, no crashlog
        except Exception as exc: write_crash(f'update worker - spell download ({name})', None, exc) #one bad file does not abort the remaining downloads
        finally: part.unlink(missing_ok=True) #cleans the partial on failure; a no-op after a successful rename
    if download_count>0: return f'{download_count} 5e.tools spells repositories downloaded. '
    else: return 'All 5e.tools spells repositories are present.'

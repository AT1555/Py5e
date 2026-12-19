"""Tests for update.py: tag validation (pure logic, no network), the
spell-index fetch's failure handling, and the spell cache's app-dir anchoring."""
import hashlib
import json
import threading

import pytest
import requests

import update
from update import download_spells, validate_tag


def test_valid_tags():
    assert validate_tag('2026_12_05') is None
    assert validate_tag('2021_03_15') is None
    assert validate_tag('2000_01_01') is None


def test_non_string_is_rejected():
    assert validate_tag(None) is not None
    assert validate_tag(20261205) is not None
    assert validate_tag(['2026_12_05']) is not None


def test_malformed_tags_rejected():
    assert validate_tag('') is not None
    assert validate_tag('not_a_date') is not None
    assert validate_tag('2026_1_5') is not None        # not zero-padded
    assert validate_tag('26_12_05') is not None        # year not 4 digits
    assert validate_tag('2026-12-05') is not None      # wrong separator
    assert validate_tag('2026_12_05_extra') is not None  # trailing junk
    assert validate_tag('2026_12_05\n') is not None    # trailing newline


def test_error_message_includes_tag():
    msg = validate_tag('bad')
    assert 'bad' in msg


# --- the spell-index fetch (fake session: no network) ---

class _FakeResponse:
    def __init__(self, text='', status=200):
        self.text = text
        self.status_code = status
    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'{self.status_code} error for url')

class _FakeSession:
    def __init__(self, response):
        self._response = response
    def get(self, url, timeout=None):
        return self._response


def test_spell_index_http_error_surfaces_as_the_http_status():
    # the index request used to go straight into json.loads: a 404/500 HTML page
    # surfaced as a confusing JSONDecodeError in the crashlog; raise_for_status
    # turns it into the HTTP status instead
    session = _FakeSession(_FakeResponse('<html>Not Found</html>', status=404))
    with pytest.raises(requests.HTTPError):
        download_spells(session=session)


def test_spell_index_parses_a_valid_empty_index():
    # the happy path: a JSON index is accepted as-is (an empty index means
    # nothing to download, no network beyond the index itself)
    session = _FakeSession(_FakeResponse(json.dumps({})))
    message = download_spells(session=session)
    assert message == 'All 5e.tools spells repositories are present.'

def test_download_spells_writes_into_the_app_dir_not_the_cwd(monkeypatch, tmp_path):
    # the spell cache is written to Py5e's own folder (utilities.app_dir), not the
    # process CWD: launching from anywhere else must not scatter downloads around
    app = tmp_path / 'app'
    cwd = tmp_path / 'cwd'
    cwd.mkdir()
    monkeypatch.setattr(update, 'app_dir', lambda: app)
    monkeypatch.chdir(cwd)

    class _FileResponse:  # one streamed spell file (used inside a `with`, like requests' responses)
        status_code = 200
        def __init__(self, content):
            self.content = content
        def raise_for_status(self):
            pass
        def iter_content(self, chunk_size=None):
            yield self.content
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False

    class _IndexResponse:
        status_code = 200
        text = json.dumps({'phb': 'spells-phb.json'})
        def raise_for_status(self):
            pass

    class _Session:
        def get(self, url, timeout=None, stream=False):
            if url.endswith('index.json'):
                return _IndexResponse()
            return _FileResponse(b'{"spell": []}')

    download_spells(session=_Session())
    target = app / '5etools_spells' / 'spells-phb.json'
    assert target.exists()  # written under the app dir
    assert target.read_text(encoding='utf-8') == '{"spell": []}'
    assert not (cwd / '5etools_spells').exists()  # nothing under the CWD


def test_spell_download_writes_through_a_unique_part_name(monkeypatch, tmp_path):
    #the partial is a unique file in the target's own directory, not the fixed
    #'<name>.part': two instances sharing the app folder never hold the same
    #partial open, so neither instance's rename or cleanup can collide with the
    #other's handle (Windows: PermissionError, and in download_spells the loser's
    #finally-clause unlink would abort the whole download loop). Observed
    #mid-stream via the directory listing: the '.part' suffix and the directory
    #stay, so the 'no partial survives' contract is unchanged.
    app = tmp_path / 'app'
    monkeypatch.setattr(update, 'app_dir', lambda: app)
    speldir = app / '5etools_spells'
    seen = []
    class _Stream:
        status_code = 200
        def __init__(self, content):
            self.content = content
        def raise_for_status(self):
            pass
        def iter_content(self, chunk_size=None):
            seen.append(sorted(p.name for p in speldir.glob('*.part')))  # mid-stream: the partial exists
            yield self.content
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
    class _Session:
        def get(self, url, timeout=None, stream=False):
            if url.endswith('index.json'):
                return _FakeResponse(json.dumps({'phb': 'spells-phb.json'}))
            return _Stream(b'{"spell": []}')
    download_spells(session=_Session())
    assert len(seen) == 1
    name = seen[0][0]
    assert name != 'spells-phb.json.part'  # the fixed, collision-prone name is gone
    assert name.startswith('spells-phb.json.') and name.endswith('.part')
    assert (speldir / 'spells-phb.json').exists()  # the final file lands
    assert not list(speldir.glob('*.part'))  # and no partial survives the rename


# --- deadline and cancel are control-flow exits, not failures: both are checked inside
# --- the stream loops and must stop the download cleanly. A deadline overrun used to fall
# --- into the per-file 'except Exception' handler instead: one bogus crashlog entry per
# --- file, and with a single file in the index the overrun was swallowed entirely and
# --- reported as success.

class _MidstreamSession:
    #fake session serving one streamed spell file; between the chunks it runs on_chunk,
    #so a test can spend the budget or set the cancel while the file is streaming
    def __init__(self, on_chunk):
        self._on_chunk = on_chunk
    def get(self, url, timeout=None, stream=False):
        if url.endswith('index.json'):
            return _FakeResponse(json.dumps({'phb': 'spells-phb.json'}))
        on_chunk = self._on_chunk
        class _StreamResponse:
            status_code = 200
            def raise_for_status(self):
                pass
            def iter_content(self, chunk_size=None):
                yield b'first'
                on_chunk()
                yield b'second'
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
        return _StreamResponse()


def test_deadline_exceeded_midstream_propagates_without_a_crashlog(monkeypatch, tmp_path):
    #the budget overrun is control flow, not a failure: it must propagate out of
    #download_spells without a crashlog entry, and the interrupted download must
    #clean up its partial file
    monkeypatch.setattr(update, 'app_dir', lambda: tmp_path / 'app')
    clock = [0.0]
    monkeypatch.setattr(update.time, 'monotonic', lambda: clock[0])
    crashlog = []
    monkeypatch.setattr(update, 'write_crash', lambda *args: crashlog.append(args))
    with pytest.raises(update._DeadlineExceeded):
        download_spells(session=_MidstreamSession(lambda: clock.__setitem__(0, 999.0)), budget=100.0)
    assert crashlog == []
    speldir = tmp_path / 'app' / '5etools_spells'
    assert not list(speldir.glob('*.part'))  # the interrupted download cleans up its partial (the name is unique now, so the pin is 'no .part at all', not the old fixed name)
    assert not (speldir / 'spells-phb.json').exists()


def test_cancel_midstream_propagates_without_a_crashlog(monkeypatch, tmp_path):
    #the existing control-flow contract, pinned: a user cancel stops the download
    #cleanly, with no crashlog
    monkeypatch.setattr(update, 'app_dir', lambda: tmp_path / 'app')
    crashlog = []
    monkeypatch.setattr(update, 'write_crash', lambda *args: crashlog.append(args))
    cancel = threading.Event()
    with pytest.raises(update._Canceled):
        download_spells(session=_MidstreamSession(cancel.set), cancel=cancel)
    assert crashlog == []


# --- download validation: a file enters the cache only if the app can consume it,
# --- and an index entry may only name a plain file inside the cache directory. A
# --- poisoned download (a proxy error page, a truncated body, a JSON error payload)
# --- is a download failure - crashlogged, partial cleaned up, the remaining files
# --- continue - and never a permanent cache poisoning: the exists() guard would
# --- otherwise keep the bad file forever (crashlogged and skipped on every launch),
# --- and a crafted index entry ('..\evil.json') could write outside the cache.

class _PoisonSession:
    #fake session serving an index plus one streamed body per spell file name;
    #a name without a served body 404s (raise_for_status fires inside the loop)
    def __init__(self, index, bodies):
        self._index = index
        self._bodies = bodies
    def get(self, url, timeout=None, stream=False):
        if url.endswith('index.json'):
            return _FakeResponse(self._index)
        name = url[len(update.SPELL_BASE):]
        if name not in self._bodies:
            return _FakeResponse('<html>Not Found</html>', status=404)
        body = self._bodies[name]
        if isinstance(body, str):
            body = body.encode('utf-8')
        class _Stream:
            status_code = 200
            def raise_for_status(self):
                pass
            def iter_content(self, chunk_size=None):
                yield body
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
        return _Stream()

@pytest.mark.parametrize('poison', [
    '<html><body>proxy error</body></html>', #an HTTP-200 error page: not JSON at all
    '{"spell": [',                            #a truncated body: JSONDecodeError
    '{"message": "Not Found"}',               #valid JSON, but not a spell database
])
def test_spell_download_rejects_a_poisoned_body(monkeypatch, tmp_path, poison):
    #the poisoned file must not land (the exists() guard would keep it in the cache
    #forever), the healthy sibling must still download (one bad file does not abort
    #the rest), and the failure is recorded once with the file named
    app = tmp_path / 'app'
    monkeypatch.setattr(update, 'app_dir', lambda: app)
    crashlog = []
    monkeypatch.setattr(update, 'write_crash', lambda *args: crashlog.append(args))
    index = json.dumps({'phb': 'spells-phb.json', 'xphb': 'spells-xphb.json'})
    session = _PoisonSession(index, {'spells-phb.json': poison, 'spells-xphb.json': '{"spell": []}'})
    message = download_spells(session=session)
    speldir = app / '5etools_spells'
    assert not (speldir / 'spells-phb.json').exists() #the poison never lands
    assert (speldir / 'spells-xphb.json').exists()    #the healthy file still downloads
    assert not list(app.rglob('*.part'))              #no partial survives
    assert len(crashlog) == 1                         #one bad file: one crashlog entry
    assert 'spells-phb.json' in str(crashlog[0])
    assert message == '1 5e.tools spells repositories downloaded. '

def test_spell_download_skips_index_entries_that_are_not_plain_filenames(monkeypatch, tmp_path):
    #'..\evil.json' is served a valid body so the pre-fix code actually performs the
    #escape (speldir / '..\evil.json' resolves to the app dir, one level above the
    #cache); post-fix every malformed entry is crashlogged and skipped before any
    #request, and nothing is written outside the cache directory
    app = tmp_path / 'app'
    monkeypatch.setattr(update, 'app_dir', lambda: app)
    crashlog = []
    monkeypatch.setattr(update, 'write_crash', lambda *args: crashlog.append(args))
    index = json.dumps({'phb': 'spells-phb.json', 'evil': '..\\evil.json', 'nested': 'sub\\dir.json'})
    session = _PoisonSession(index, {'spells-phb.json': '{"spell": []}', '..\\evil.json': '{"spell": []}', 'sub\\dir.json': '{"spell": []}'})
    download_spells(session=session)
    speldir = app / '5etools_spells'
    assert (speldir / 'spells-phb.json').exists() #the healthy entry still downloads
    assert not (app / 'evil.json').exists()       #no escape: nothing lands outside the cache
    assert not (app / 'sub').exists()             #no subdirectory is created either
    assert not list(app.rglob('*.part'))
    contexts = ' '.join(str(entry) for entry in crashlog)
    assert 'evil.json' in contexts and 'dir.json' in contexts #both bad entries are recorded

def test_spell_download_skips_index_entries_that_are_not_strings(monkeypatch, tmp_path):
    #a non-string value (5, null, a list, an object) would make sorted(sources.values())
    #raise TypeError before _valid_spell_filename could skip it, aborting the whole run
    #with zero files downloaded: the healthy entry must still come through, and each bad
    #value is crashlogged and skipped, exactly like a malformed filename is
    app = tmp_path / 'app'
    monkeypatch.setattr(update, 'app_dir', lambda: app)
    crashlog = []
    monkeypatch.setattr(update, 'write_crash', lambda *args: crashlog.append(args))
    index = json.dumps({'phb': 'spells-phb.json', 'num': 5, 'nul': None, 'lst': ['spells-xphb.json'], 'obj': {'name': 'x'}})
    session = _PoisonSession(index, {'spells-phb.json': '{"spell": []}', 'spells-xphb.json': '{"spell": []}'})
    message = download_spells(session=session)
    speldir = app / '5etools_spells'
    assert (speldir / 'spells-phb.json').exists() #the healthy entry still downloads
    assert not (speldir / 'spells-xphb.json').exists() #a list value is never searched for a filename: it is skipped whole
    assert not list(app.rglob('*.part'))
    contexts = ' '.join(str(entry) for entry in crashlog)
    assert 'num' in contexts and 'nul' in contexts and 'lst' in contexts and 'obj' in contexts #each bad value is recorded by its key
    assert message == '1 5e.tools spells repositories downloaded. '

@pytest.mark.parametrize('name,expected', [
    ('spells-phb.json', True),
    ('spells-xphb.json', True),
    ('', False),               #empty: not a filename
    (None, False),             #not a string
    (5, False),                #not a string
    ('..', False),             #the parent directory itself
    ('..\\evil.json', False),  #traversal, Windows separator
    ('../evil.json', False),   #traversal, POSIX separator
    ('sub/dir.json', False),   #a directory component (the loop never mkdirs one)
    ('sub\\dir.json', False),
    ('C:evil.json', False),    #Windows drive-relative: the join discards the cache prefix
    ('/abs.json', False),      #absolute: the join discards the cache prefix
])
def test_valid_spell_filename(name, expected):
    #the dangerous shapes are pinned directly, never given to the filesystem
    assert update._valid_spell_filename(name) is expected

@pytest.mark.parametrize('data,expected', [
    ({'spell': []}, True),
    ({'spell': [{'name': 'Fire Bolt'}]}, True),
    ({'message': 'Not Found'}, False), #a JSON error payload: valid JSON, wrong shape
    ({'spell': {}}, False),            #'spell' must be a list
    ({'spell': 'x'}, False),
    ([], False),                       #not an object
    ('text', False),
    (None, False),
])
def test_valid_spell_database(data, expected):
    #the consumer contract (spells.py owns it): a file failing this is a file
    #load_spells would only crashlog and skip
    from spells import valid_spell_database
    assert valid_spell_database(data) is expected


# --- UpdateWorker / UpdateWindow contracts: the code that downloads and verifies an
# --- executable. All tests inject a fake session (update.py's seam): the suite makes
# --- no network request - the conftest _no_network guard makes that impossible, not
# --- merely intended. run() is called directly on the test thread (the QThread
# --- start/wait mechanics are Qt's; run() is the contract), except for one test that
# --- pins the cross-thread signal delivery itself.

class _FakeJsonResponse:
    #canned JSON response for the release API and the spell index
    def __init__(self, payload):
        self._payload = payload
        self.status_code = 200
        self.text = json.dumps(payload)
    def raise_for_status(self):
        pass
    def json(self):
        return self._payload


class _FakeStreamResponse:
    #canned streamed download, used inside a `with` like requests' responses;
    #fail_after makes iter_content raise mid-stream after that many chunks
    def __init__(self, content=b'', fail_after=None):
        self._content = content
        self._fail_after = fail_after
        self.status_code = 200
    def raise_for_status(self):
        pass
    def iter_content(self, chunk_size=None):
        yield self._content
        if self._fail_after is not None:
            raise requests.ConnectionError('connection dropped mid-stream')
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False


class _FakeWorkerSession:
    #routes by URL like requests does: the release API, the spell index, and the
    #downloaded files (EXE or spell repositories) served from canned content;
    #records every URL fetched so a test can prove an unexpected one was never touched
    def __init__(self, release=None, index=None, files=None):
        self.release = release if release is not None else {}
        self.index = index if index is not None else {}
        self.files = files or {}
        self.calls = []
    def get(self, url, timeout=None, stream=False):
        self.calls.append(url)
        if url == update.RELEASE_API:
            return _FakeJsonResponse(self.release)
        if url == update.SPELL_INDEX:
            return _FakeJsonResponse(self.index)
        content = self.files[url]
        if isinstance(content, bytes):
            content = _FakeStreamResponse(content)  # the download paths use it inside a `with`
        return content


def _run_worker(session, version='2020_01_01'):
    #run() directly on this thread: the done signal fires synchronously into the
    #collector; run() must emit done exactly once and never raise
    worker = update.UpdateWorker(version, session=session)
    results = []
    worker.done.connect(results.append)
    worker.run()
    assert len(results) == 1, 'run() must emit done exactly once'
    return results[0], worker


@pytest.fixture
def worker_env(monkeypatch, tmp_path):
    #app_dir sandbox + crashlog capture: the worker writes the EXE and spell data
    #under the (fake) app dir and records every crashlog call instead of writing one
    app = tmp_path / 'app'
    app.mkdir()  # production guarantees the app dir exists; _download_exe writes into it
    monkeypatch.setattr(update, 'app_dir', lambda: app)
    crashlog = []
    def fake_write_crash(*args):
        crashlog.append(args)
        return tmp_path / 'crash.log'
    monkeypatch.setattr(update, 'write_crash', fake_write_crash)
    return app, crashlog


EXE_CONTENT = b'PY5E-EXE'
EXE_URL = 'https://example.invalid/Py5e_2026_12_13.exe'
GOOD_DIGEST = 'sha256:' + hashlib.sha256(EXE_CONTENT).hexdigest()

def _release(assets, tag='2026_12_13'):
    return {'tag_name': tag, 'assets': assets}

def test_worker_run_never_raises_a_session_failure(worker_env):
    #the contract: every exception becomes an error result with a crashlog path
    app, crashlog = worker_env
    class _BrokenSession:
        def get(self, url, timeout=None, stream=False):
            raise RuntimeError('the network exploded')
    result, _ = _run_worker(_BrokenSession())
    assert result['status'] == 'error'
    assert 'the network exploded' in result['detail']
    assert result['crashlog'] is not None
    assert len(crashlog) == 1


def test_worker_cancel_before_run_stops_cleanly(worker_env):
    #a cancel is control flow, not a failure: the session is never touched
    app, crashlog = worker_env
    session = _FakeWorkerSession(release=_release([]))
    worker = update.UpdateWorker('2020_01_01', session=session)
    worker.cancel()
    results = []
    worker.done.connect(results.append)
    worker.run()
    assert results[0]['status'] == 'canceled'
    assert session.calls == []
    assert crashlog == []


def test_worker_deadline_overrun_becomes_an_error_result(worker_env, monkeypatch):
    #pins the current contract: a budget overrun reaches run()'s generic handler and
    #becomes an error result with a crashlog (whether that is the right UX is a
    #separate question - the test documents today's behavior)
    app, crashlog = worker_env
    monkeypatch.setattr(update, 'TOTAL_BUDGET', -1)  # the deadline was already spent
    session = _FakeWorkerSession(release=_release([]))
    result, _ = _run_worker(session)
    assert result['status'] == 'error'
    assert 'deadline' in result['detail'].lower()
    assert session.calls == []  # the very first check fires, before any request
    assert len(crashlog) == 1


def test_slow_but_progressing_download_completes_under_the_real_budget(worker_env, monkeypatch):
    #regression: the old 30 s total budget killed a ~52 MB download mid-stream on a
    #congested connection - the transfer was working, the budget was not. A download
    #that keeps making progress must complete under the real TOTAL_BUDGET: the fake
    #clock spends ~100 s across two chunks (far beyond the old 30, well inside the
    #new 300), and the run still ends 'updated'. Fails against the old 30 - the
    #deadline fires on the second chunk - which is the mutation check for this fix.
    app, crashlog = worker_env
    clock = [0.0]
    monkeypatch.setattr(update.time, 'monotonic', lambda: clock[0])
    class _SlowStream(_FakeStreamResponse):
        def iter_content(self, chunk_size=None):
            yield b'PY5E-'
            clock[0] += 50.0   # half the old budget gone on the first chunk alone
            yield b'EXE'
            clock[0] += 50.0   # ~100 s total: > 30 (old), < 300 (new)
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': GOOD_DIGEST}
    session = _FakeWorkerSession(release=_release([asset]), files={EXE_URL: _SlowStream()})
    result, _ = _run_worker(session)
    assert result['status'] == 'updated'
    assert (app / 'Py5e_2026_12_13.exe').read_bytes() == EXE_CONTENT
    assert crashlog == []


# --- failure feedback: the step that failed is named and the cause is classified, so a
# --- slow or unreachable network reads as what it is. The old message said "checking for
# --- updates" for every failure - including a download that died mid-transfer, which is
# --- exactly what made a budget timeout look like a connectivity problem.

class _RaisingSession:
    # raises a configured exception on the first request (the release check): pins the
    # error classification without a network
    def __init__(self, exc):
        self._exc = exc
        self.calls = []
    def get(self, url, timeout=None, stream=False):
        self.calls.append(url)
        raise self._exc

def _http_error(status):
    exc = requests.exceptions.HTTPError(f'{status} error')
    exc.response = requests.Response()
    exc.response.status_code = status
    return exc

def test_connection_error_reads_as_unreachable(worker_env):
    app, crashlog = worker_env
    result, _ = _run_worker(_RaisingSession(requests.exceptions.ConnectionError('DNS lookup failed')))
    assert result['status'] == 'error'
    assert 'could not reach GitHub' in result['detail']
    assert 'checking for updates' in result['detail']
    assert update.MANUAL_FALLBACK in result['detail']  # always a way out

def test_read_timeout_reads_as_a_stalled_connection(worker_env):
    app, crashlog = worker_env
    result, _ = _run_worker(_RaisingSession(requests.exceptions.ReadTimeout('read timed out')))
    assert 'did not respond in time' in result['detail']

def test_http_429_reads_as_rate_limiting(worker_env):
    app, crashlog = worker_env
    result, _ = _run_worker(_RaisingSession(_http_error(429)))
    assert 'rate-limiting' in result['detail'] and '429' in result['detail']

def test_other_http_error_reads_as_the_status(worker_env):
    app, crashlog = worker_env
    result, _ = _run_worker(_RaisingSession(_http_error(500)))
    assert 'HTTP 500' in result['detail']

def test_download_phase_failure_is_not_reported_as_a_check_failure(worker_env):
    # the regression that confused users: a download dying mid-transfer was reported as
    # "Error when checking for updates". The check has succeeded here, so the step named
    # must be the download, and the message must not claim a check failure.
    app, crashlog = worker_env
    class _DownloadFails:
        def get(self, url, timeout=None, stream=False):
            if url == update.RELEASE_API:
                asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': GOOD_DIGEST}
                return _FakeJsonResponse({'tag_name': '2026_12_13', 'assets': [asset]})
            raise requests.exceptions.ConnectionError('connection dropped')
    result, _ = _run_worker(_DownloadFails())
    assert result['status'] == 'error'
    assert 'downloading the update' in result['detail']
    assert 'checking for updates' not in result['detail']

def test_reachability_message_reports_the_size_before_downloading(worker_env):
    # the check succeeded and a newer version exists: the user is told GitHub is reachable
    # and how big the update is, before the first byte arrives
    app, crashlog = worker_env
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': GOOD_DIGEST, 'size': 52317925}
    session = _FakeWorkerSession(release=_release([asset]), files={EXE_URL: EXE_CONTENT})
    worker = update.UpdateWorker('2020_01_01', session=session)
    progress = []
    worker.progress.connect(progress.append)
    results = []
    worker.done.connect(results.append)
    worker.run()
    assert any('GitHub is reachable' in p and '52.3 MB' in p for p in progress)
    assert results[0]['status'] == 'updated'

def test_download_progress_emits_done_total_speed_and_eta(worker_env, monkeypatch):
    #the worker drives the GUI's progress bar: every chunk received emits
    #(bytes done, total, bytes/sec, seconds left). With a fake clock the numbers are exact.
    app, crashlog = worker_env
    clock = [1000.0]
    monkeypatch.setattr(update.time, 'monotonic', lambda: clock[0])
    content = b'A' * 500 + b'B' * 500
    class _Stream(_FakeStreamResponse):
        def iter_content(self, chunk_size=None):
            yield b'A' * 500
            clock[0] += 1.0   #one second between the two chunks
            yield b'B' * 500
    digest = 'sha256:' + hashlib.sha256(content).hexdigest()
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': digest, 'size': 1000}
    session = _FakeWorkerSession(release=_release([asset]), files={EXE_URL: _Stream()})
    worker = update.UpdateWorker('2020_01_01', session=session)
    emissions = []
    worker.download_progress.connect(lambda d, t, s, e: emissions.append((d, t, s, e)))
    results = []
    worker.done.connect(results.append)
    worker.run()
    assert results[0]['status'] == 'updated'
    assert emissions[0][:2] == (500, 1000)    #first chunk: 500 of 1000 bytes done
    assert emissions[-1][:2] == (1000, 1000)  #last chunk: complete
    assert emissions[-1][2] == 1000.0         #1000 bytes over 1.0 s
    assert emissions[-1][3] == 0.0            #nothing left

def test_download_progress_unknown_size_is_indeterminate(worker_env):
    #an asset without a size emits total 0 and eta -1, so the GUI renders a busy bar
    app, crashlog = worker_env
    content = b'A' * 100
    class _Stream(_FakeStreamResponse):
        def iter_content(self, chunk_size=None):
            yield content
    digest = 'sha256:' + hashlib.sha256(content).hexdigest()
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': digest}  #no size
    session = _FakeWorkerSession(release=_release([asset]), files={EXE_URL: _Stream()})
    worker = update.UpdateWorker('2020_01_01', session=session)
    emissions = []
    worker.download_progress.connect(lambda d, t, s, e: emissions.append((d, t, s, e)))
    results = []
    worker.done.connect(results.append)
    worker.run()
    assert results[0]['status'] == 'updated'
    assert emissions and all(t == 0 and e == -1.0 for (_, t, _, e) in emissions)


def test_worker_bad_tag_is_an_error_result(worker_env):
    #a malformed release tag is an expected, reportable failure - no download starts
    app, crashlog = worker_env
    session = _FakeWorkerSession(release=_release([], tag='not_a_date'))
    result, _ = _run_worker(session)
    assert result['status'] == 'error'
    assert 'unexpected release tag' in result['detail']
    assert result['latest'] == 'not_a_date'  # recorded for the error message


def test_worker_up_to_date_path_refreshes_spell_data(worker_env):
    #tag <= version: no EXE download, the spell data is kept fresh (force=False, so
    #an existing file is skipped and nothing further is fetched)
    app, crashlog = worker_env
    (app / '5etools_spells').mkdir(parents=True)
    (app / '5etools_spells' / 'spells-phb.json').write_text('{}', encoding='utf-8')
    session = _FakeWorkerSession(release=_release([], tag='2019_01_01'),
                                 index={'phb': 'spells-phb.json'})
    result, _ = _run_worker(session, version='2020_01_01')
    assert result['status'] == 'up_to_date'
    assert 'up to date' in result['detail']
    assert result['latest'] == '2019_01_01'
    assert session.calls == [update.RELEASE_API, update.SPELL_INDEX]  # no file downloads


def test_worker_picks_the_named_asset(worker_env):
    #the asset lookup is by exact name: a decoy earlier in the list is never fetched
    app, crashlog = worker_env
    decoy = {'name': 'Py5e_2026_12_13.pdb', 'browser_download_url': 'https://example.invalid/decoy'}
    good = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': GOOD_DIGEST}
    session = _FakeWorkerSession(release=_release([decoy, good]), files={EXE_URL: EXE_CONTENT})
    result, _ = _run_worker(session)
    assert result['status'] == 'updated'
    assert 'decoy' not in session.calls
    assert (app / 'Py5e_2026_12_13.exe').read_bytes() == EXE_CONTENT


def test_worker_missing_asset_is_an_error(worker_env):
    #a release without the expected exe asset cannot be verified: refuse it
    app, crashlog = worker_env
    session = _FakeWorkerSession(release=_release([]))
    result, _ = _run_worker(session)
    assert result['status'] == 'error'
    assert 'no verifiable' in result['detail']
    assert not (app / 'Py5e_2026_12_13.exe').exists()


def test_worker_non_sha256_digest_is_an_error(worker_env):
    #only sha256 digests are accepted; anything else is refused before any download
    app, crashlog = worker_env
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': 'md5:abc123'}
    session = _FakeWorkerSession(release=_release([asset]))
    result, _ = _run_worker(session)
    assert result['status'] == 'error'
    assert 'not sha256' in result['detail']


def test_worker_verified_download_lands_in_the_app_dir(worker_env):
    #the happy path: checksum matches, the EXE is renamed into place (next to the
    #app, not the CWD), the spell data is force-refreshed, and no partial is left
    app, crashlog = worker_env
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': GOOD_DIGEST}
    session = _FakeWorkerSession(release=_release([asset]), files={EXE_URL: EXE_CONTENT})
    result, _ = _run_worker(session)
    assert result['status'] == 'updated'
    assert result['exe_path'] == str(app / 'Py5e_2026_12_13.exe')
    assert (app / 'Py5e_2026_12_13.exe').read_bytes() == EXE_CONTENT
    assert not list(app.glob('*.part'))
    assert crashlog == []


def test_new_part_path_is_unique_per_call(tmp_path):
    #the partial-download name is unique per call (mkstemp in the target's own
    #directory): two downloads never share a '.part' file, so one instance's
    #os.replace or cleanup cannot collide with another's open handle (Windows:
    #PermissionError). The '.part' suffix and the directory stay, so the rename
    #keeps its atomicity and the cleanup pins keep their meaning.
    target = tmp_path / 'Py5e_2026_12_13.exe'
    a = update._new_part_path(target)
    b = update._new_part_path(target)
    assert a != b
    assert a.parent == b.parent == tmp_path
    assert a.name.startswith('Py5e_2026_12_13.exe.') and a.name.endswith('.part')
    assert a.exists() and b.exists()  # mkstemp created both; the loops reopen by name


def test_worker_streams_to_a_unique_part_name_not_the_fixed_one(worker_env):
    #the EXE download writes through a unique partial name, not '<final>.part':
    #observed mid-stream, while the file is open for writing
    app, crashlog = worker_env
    holder = {}
    class _SpyStream(_FakeStreamResponse):
        def iter_content(self, chunk_size=None):
            holder['part'] = holder['worker']._part  # the path being written, mid-stream
            yield self._content
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': GOOD_DIGEST}
    session = _FakeWorkerSession(release=_release([asset]), files={EXE_URL: _SpyStream(EXE_CONTENT)})
    worker = update.UpdateWorker('2020_01_01', session=session)
    holder['worker'] = worker
    results = []
    worker.done.connect(results.append)
    worker.run()
    assert results[0]['status'] == 'updated'
    part = holder['part']
    assert part.parent == app  # same directory: the rename stays atomic on one filesystem
    assert part.name != 'Py5e_2026_12_13.exe.part'  # no longer the fixed, collision-prone name
    assert part.name.startswith('Py5e_2026_12_13.exe.') and part.name.endswith('.part')
    assert crashlog == []


def test_worker_checksum_mismatch_aborts_without_a_final_file(worker_env):
    #the download's whole point: a file whose hash does not match the published
    #digest never lands, and its partial is cleaned up
    app, crashlog = worker_env
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': 'sha256:' + '0' * 64}
    session = _FakeWorkerSession(release=_release([asset]), files={EXE_URL: EXE_CONTENT})
    result, _ = _run_worker(session)
    assert result['status'] == 'error'
    assert 'checksum' in result['detail']
    assert not (app / 'Py5e_2026_12_13.exe').exists()
    assert not list(app.glob('*.part'))
    assert len(crashlog) == 1


def test_worker_midstream_failure_cleans_up_the_partial(worker_env):
    #a dropped connection mid-stream: the partial file never survives the failure
    app, crashlog = worker_env
    asset = {'name': 'Py5e_2026_12_13.exe', 'browser_download_url': EXE_URL, 'digest': GOOD_DIGEST}
    session = _FakeWorkerSession(release=_release([asset]),
                                 files={EXE_URL: _FakeStreamResponse(EXE_CONTENT, fail_after=1)})
    result, _ = _run_worker(session)
    assert result['status'] == 'error'
    assert not (app / 'Py5e_2026_12_13.exe').exists()
    assert not list(app.glob('*.part'))


def test_worker_result_shape(worker_env):
    #every result carries the five keys the select window reads - never a partial dict
    app, crashlog = worker_env
    session = _FakeWorkerSession(release=_release([], tag='2019_01_01'), index={})
    result, _ = _run_worker(session, version='2020_01_01')
    assert set(result) == {'status', 'latest', 'detail', 'crashlog', 'exe_path'}


def test_worker_done_signal_fires_across_threads(qapp, worker_env):
    #the QThread wiring itself: start()/wait() and an event-loop pass deliver the
    #result to the collector on the main thread
    app, crashlog = worker_env
    session = _FakeWorkerSession(release=_release([], tag='2019_01_01'), index={})
    worker = update.UpdateWorker('2020_01_01', session=session)
    results = []
    worker.done.connect(results.append)
    worker.start()
    assert worker.wait(10000)
    qapp.processEvents()
    assert len(results) == 1
    assert results[0]['status'] == 'up_to_date'


def test_update_window_full_quit_ends_the_app(qapp, monkeypatch):
    #"Exit" quits the whole app and does NOT signal the select window (the session
    #is ending: there is nothing to return to)
    quits = []
    monkeypatch.setattr(qapp, 'quit', lambda: quits.append(1))
    window = update.UpdateWindow('2020_01_01', '2026_12_13')
    closed = []
    window.closed.connect(lambda: closed.append(1))
    window.full_quit()
    assert window._quitting is True
    assert window.isHidden()
    assert quits == [1]
    assert closed == []


def test_update_window_launch_old_version_signals_the_select_window(qapp):
    #"Launch Old Version" (or the window X) returns control to the select window
    window = update.UpdateWindow('2020_01_01', '2026_12_13')
    closed = []
    window.closed.connect(lambda: closed.append(1))
    window.close()
    assert closed == [1]

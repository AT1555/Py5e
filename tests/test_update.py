"""Tests for update.py: tag validation (pure logic, no network), the
spell-index fetch's failure handling, and the spell cache's app-dir anchoring."""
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
    assert not (speldir / 'spells-phb.json.part').exists()  # the interrupted download cleans up its partial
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

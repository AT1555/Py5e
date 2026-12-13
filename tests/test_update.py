"""Tests for update.py: tag validation (pure logic, no network) and the
spell-index fetch's failure handling."""
import json

import pytest
import requests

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

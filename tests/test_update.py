"""Tests for update.py's tag validation (pure logic, no network)."""
from update import validate_tag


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

"""Pure-logic tests for utilities.py (no Qt required)."""
import sys

import pytest

from utilities import numsuffix, statmod, rgb2hex, basename, parse_color, normalize_color, parse_ability_scores, app_dir


def test_numsuffix_ordinals():
    assert numsuffix(0) == '0th'
    assert numsuffix(1) == '1st'
    assert numsuffix(2) == '2nd'
    assert numsuffix(3) == '3rd'
    assert numsuffix(4) == '4th'


def test_numsuffix_teens_take_th():
    # regression: 11-13 once rendered as 11st/12nd/13rd
    assert numsuffix(11) == '11th'
    assert numsuffix(12) == '12th'
    assert numsuffix(13) == '13th'


def test_numsuffix_tens_and_hundreds():
    assert numsuffix(21) == '21st'
    assert numsuffix(22) == '22nd'
    assert numsuffix(23) == '23rd'
    assert numsuffix(101) == '101st'
    assert numsuffix(111) == '111th'
    assert numsuffix(112) == '112th'
    assert numsuffix(113) == '113th'


def test_numsuffix_accepts_strings():
    assert numsuffix('1') == '1st'
    assert numsuffix('4') == '4th'


def test_statmod():
    assert statmod(10) == 0
    assert statmod(8) == -1
    assert statmod(18) == 4
    assert statmod(1) == -5
    assert statmod(28) == 9
    assert statmod(30) == 10


def test_rgb2hex():
    assert rgb2hex([236, 230, 220]) == '#ece6dc'
    assert rgb2hex([0, 0, 0]) == '#000000'
    assert rgb2hex([255, 255, 255]) == '#ffffff'
    assert rgb2hex([115, 0, 0]) == '#730000'


def test_parse_color_valid():
    assert parse_color('236,230,220', [0, 0, 0]) == [236, 230, 220]
    assert parse_color('0,0,0', [1, 2, 3]) == [0, 0, 0]
    assert parse_color('255,255,255', [1, 2, 3]) == [255, 255, 255]
    assert parse_color('236, 230, 220', [0, 0, 0]) == [236, 230, 220]  # whitespace tolerated


def test_parse_color_malformed_keeps_default():
    default = [236, 230, 220]
    assert parse_color('236,230', default) == default  # too few components
    assert parse_color('1,2,3,4', default) == default  # too many
    assert parse_color('a,b,c', default) == default  # not integers
    assert parse_color('', default) == default  # empty value
    assert parse_color('300,0,0', default) == default  # component above 255
    assert parse_color('-1,0,0', default) == default  # negative component


def test_parse_color_malformed_does_not_alias_the_default():
    # the result must be a fresh list: aliasing the caller's default would let
    # a later in-place mutation of either leak into the other
    default = [236, 230, 220]
    result = parse_color('a,b,c', default)
    assert result == default
    assert result is not default


def test_normalize_color_accepts_both_forms_and_rejects_bools():
    # the canonical color accepts the 'r,g,b' string form and [r,g,b] lists;
    # anything malformed keeps the default - including bools, which int() would
    # silently coerce to 1/0 (every other numeric path in the format layer
    # rejects them, so colors do too)
    assert normalize_color('1,2,3', [0, 0, 0]) == [1, 2, 3]
    assert normalize_color([4, 5, 6], [0, 0, 0]) == [4, 5, 6]
    assert normalize_color([True, False, False], [236, 230, 220]) == [236, 230, 220]
    assert normalize_color([1, 2], [236, 230, 220]) == [236, 230, 220]  # too few components
    assert normalize_color([1, 2, 300], [236, 230, 220]) == [236, 230, 220]  # out of range
    assert normalize_color('not,a,color', [236, 230, 220]) == [236, 230, 220]
    default = [236, 230, 220]
    result = normalize_color(7, default)  # not iterable: keeps the default, fresh list
    assert result == default
    assert result is not default


def test_basename_handles_both_separators():
    #the window-title logic must extract the basename from Windows-style and POSIX-style paths on any host
    assert basename('C:\\Users\\AT\\Desktop\\Py5e\\Autumn.5e') == 'Autumn.5e'
    assert basename('C:/Users/AT/Py5e/Autumn.5e') == 'Autumn.5e'
    assert basename('/home/AT/Py5e/Autumn.5e') == 'Autumn.5e'
    assert basename('Autumn.5e') == 'Autumn.5e'
    assert basename('C:/data\\sheet.5e') == 'sheet.5e'  #mixed separators
    assert basename('\\\\server\\share\\sheet.5e') == 'sheet.5e'  #UNC

def test_app_dir_source_run_is_the_project_root(monkeypatch):
    #a source run anchors at the module's own directory (the repo root), never the
    #CWD: Py5e.py, the spell-data folder, and the bundled sheet all live there
    monkeypatch.delattr(sys, 'frozen', raising=False)
    root = app_dir()
    assert (root / 'Py5e.py').exists()
    assert (root / 'tests').is_dir()

def test_app_dir_frozen_build_is_next_to_the_executable(monkeypatch, tmp_path):
    #a frozen build anchors at the folder containing the executable, wherever it
    #was launched from (a shortcut's 'Start in', a terminal, Run as administrator)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(tmp_path / 'Py5e.exe'))
    assert app_dir() == tmp_path

# --- parse_ability_scores: the one definition of a valid casting-stat list -------

def test_parse_ability_scores_normalizes_case_dedupes_and_orders():
    #case-insensitive, de-duplicated, returned in ABILITY_SCORES order regardless of input order
    assert parse_ability_scores(['wis', 'INT', 'str', 'INT'], 'test') == ['STR', 'INT', 'WIS']
    assert parse_ability_scores(['CHA', 'STR'], 'test') == ['STR', 'CHA']
    assert parse_ability_scores([], 'test') == []
    assert parse_ability_scores(['CHA'], 'test') == ['CHA']

def test_parse_ability_scores_tolerates_surrounding_whitespace():
    assert parse_ability_scores([' INT '], 'test') == ['INT']

@pytest.mark.parametrize('bad', ['WIZARD', '', 'X', 'STR+', 5, None, True])
def test_parse_ability_scores_rejects_non_scores(bad):
    #the sets are closed: anything that is not one of the six scores raises, naming source and value
    with pytest.raises(ValueError) as excinfo:
        parse_ability_scores([bad], 'character.dc_stats')
    assert 'character.dc_stats' in str(excinfo.value)

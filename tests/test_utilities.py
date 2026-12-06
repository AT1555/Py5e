"""Pure-logic tests for utilities.py (no Qt required)."""
from utilities import numsuffix, statmod, rgb2hex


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

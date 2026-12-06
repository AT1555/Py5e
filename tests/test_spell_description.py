"""Tests for spells.process_spell_description."""
from spells import process_spell_description


def test_plain_string():
    assert process_spell_description(['Hello world.']) == 'Hello world.'


def test_multiple_strings_are_joined():
    r = process_spell_description(['First.', 'Second.'])
    assert 'First.' in r
    assert 'Second.' in r


def test_list_entries():
    r = process_spell_description([{'type': 'list', 'items': ['alpha', 'beta', 'gamma']}])
    assert 'alpha' in r
    assert 'beta' in r
    assert 'gamma' in r


def test_entries_type_with_name():
    r = process_spell_description([{'type': 'entries', 'name': 'At Higher Levels', 'entries': ['When you cast this spell using a 2nd-level slot...']}])
    assert 'At Higher Levels:' in r
    assert 'When you cast this spell' in r


def test_at_damage_notation_resolved():
    # real 5e.tools notation from Fireball
    r = process_spell_description(['Each creature takes {@damage 8d6} fire damage.'])
    assert r == 'Each creature takes 8d6 fire damage.'
    assert '@' not in r


def test_area_of_effect_marker_removed():
    r = process_spell_description(['[Area of Effect] Some description.'])
    assert '[Area of Effect]' not in r


def test_table_rows_rendered():
    entry = {'type': 'table', 'caption': 'Damage', 'colLabels': ['Distance', 'Damage'],
             'rows': [['Self', '5 feet'], ['Other', '10 feet']]}
    r = process_spell_description([entry])
    assert 'Damage' in r
    assert 'Distance: Self' in r


# --- brace-scanner robustness (regression: the old sentinel-based scan crashed
# --- on a '{' at index 0 or an unclosed '{', and mis-located multiple segments)

def test_brace_at_index_zero_does_not_crash():
    assert process_spell_description(['{@damage 8d6} fire damage.']) == '8d6 fire damage.'


def test_unclosed_brace_does_not_crash():
    result = process_spell_description(['damage {@damage 8d6'])
    assert '{' not in result
    assert '}' not in result


def test_multiple_bracketed_segments():
    assert process_spell_description(['{@damage 8d6} and {@damage 10d6}']) == '8d6 and 10d6'


def test_adjacent_bracketed_segments():
    assert process_spell_description(['{@damage 8d6}{@damage 10d6}']) == '8d610d6'

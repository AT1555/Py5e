"""Tests for Spell.load's handling of the 5etools spell database: an entry that is
malformed or unexpectedly shaped must not block the sheet from loading - the spell
falls back to its sheet-stored level with a placeholder description, and the failure
is recorded in the crashlog."""
from unittest import mock

from spells import Spell


WELL_FORMED = {  # the same shape 5etools actually ships (verified against spells-aag.json)
    'level': 1, 'school': 'V',
    'time': [{'number': 1, 'unit': 'action'}],
    'range': {'type': 'point', 'distance': {'type': 'feet', 'amount': 30}},
    'components': {'v': True, 's': True},
    'duration': [{'type': 'instant'}],
    'entries': ['A test effect.'],
}

def _install(character, name, entry):
    #masterspellsdict is a process-wide cache shared by every Character; tests must
    #remove their entry afterwards or it leaks into the rest of the session
    character.masterspellsdict[name] = entry

def test_malformed_entry_falls_back_without_crash(character):
    _install(character, 'Broken Spell', {'school': 'V'})  # no level, no time, nothing else
    try:
        with mock.patch('spells.write_crash') as crash:
            spell = Spell({'NAME': 'Broken', 'LOOKUP': 'Broken Spell', 'LEVEL': '3'}, character)
        crash.assert_called_once()
        assert spell.level == 3  # the sheet's own LEVEL marker is the fallback
        assert spell.description == '3rd-level spell (description unavailable)'
    finally:
        del character.masterspellsdict['Broken Spell']

def test_unknown_school_falls_back(character):
    _install(character, 'Wrong School', dict(WELL_FORMED, school='ZZ'))
    try:
        with mock.patch('spells.write_crash') as crash:
            spell = Spell({'NAME': 'Wrong School', 'LOOKUP': 'Wrong School', 'LEVEL': '1'}, character)
        crash.assert_called_once()
        assert spell.level == 1
        assert 'description unavailable' in spell.description
    finally:
        del character.masterspellsdict['Wrong School']

def test_fallback_keeps_custom_text(character):
    _install(character, 'Broken Spell', {'school': 'V'})
    try:
        with mock.patch('spells.write_crash'):
            spell = Spell({'NAME': 'Broken', 'LOOKUP': 'Broken Spell', 'LEVEL': '3', 'TEXT': 'My own note.'}, character)
        assert spell.description.startswith('3rd-level spell (description unavailable)')
        assert 'My own note.' in spell.description  # user text still appended after the placeholder
    finally:
        del character.masterspellsdict['Broken Spell']

def test_wellformed_entry_still_builds_full_description(character):
    #regression guard for the extraction into build_spell_description: the normal path is unchanged
    _install(character, 'Test Effect', dict(WELL_FORMED))
    try:
        spell = Spell({'NAME': 'Test Effect', 'LOOKUP': 'Test Effect'}, character)
        assert '1st-level evocation' in spell.description
        assert 'Casting Time: 1 action' in spell.description
        assert 'Range: 30 feet' in spell.description
        assert 'Duration: instant' in spell.description
        assert 'A test effect.' in spell.description
        assert 'description unavailable' not in spell.description
    finally:
        del character.masterspellsdict['Test Effect']

def test_unknown_lookup_still_uses_sheet_level(character):
    #a lookup that is simply absent from the database: no crashlog, level from the sheet
    with mock.patch('spells.write_crash') as crash:
        spell = Spell({'NAME': 'Custom', 'LOOKUP': 'A Spell That Does Not Exist', 'LEVEL': '4'}, character)
    crash.assert_not_called()
    assert spell.level == 4
    assert spell.description == ''
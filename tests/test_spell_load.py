"""Tests for Spell.load's handling of the 5etools spell database: an entry that is
malformed or unexpectedly shaped must not block the sheet from loading - the spell
falls back to its sheet-stored level with a placeholder description, and the failure
is recorded in the crashlog. Plus the database read's app-dir anchoring."""
import json
from unittest import mock

import pytest

import spells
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
            spell = Spell({'name': 'Broken', 'lookup': 'Broken Spell', 'level': 3}, character)
        crash.assert_called_once()
        assert spell.level == 3  # the sheet's own LEVEL marker is the fallback
        assert spell.description == '3rd-level spell (description unavailable)'
    finally:
        del character.masterspellsdict['Broken Spell']

def test_unknown_school_falls_back(character):
    _install(character, 'Wrong School', dict(WELL_FORMED, school='ZZ'))
    try:
        with mock.patch('spells.write_crash') as crash:
            spell = Spell({'name': 'Wrong School', 'lookup': 'Wrong School', 'level': 1}, character)
        crash.assert_called_once()
        assert spell.level == 1
        assert 'description unavailable' in spell.description
    finally:
        del character.masterspellsdict['Wrong School']

def test_fallback_keeps_custom_text(character):
    _install(character, 'Broken Spell', {'school': 'V'})
    try:
        with mock.patch('spells.write_crash'):
            spell = Spell({'name': 'Broken', 'lookup': 'Broken Spell', 'level': 3, 'text': 'My own note.'}, character)
        assert spell.description.startswith('3rd-level spell (description unavailable)')
        assert 'My own note.' in spell.description  # user text still appended after the placeholder
        #a blank line separates the spell text from the user's flavor text
        assert '(description unavailable)\n\nMy own note.' in spell.description
    finally:
        del character.masterspellsdict['Broken Spell']

def test_custom_text_separated_by_blank_line(character):
    #a looked-up spell with user flavor text: the text must not run into the spell description
    _install(character, 'Test Effect', dict(WELL_FORMED))
    try:
        spell = Spell({'name': 'Test Effect', 'lookup': 'Test Effect', 'text': 'A homebrew addition.'}, character)
        assert 'A test effect.\n\nA homebrew addition.' in spell.description
        assert spell.text == 'A homebrew addition.'
    finally:
        del character.masterspellsdict['Test Effect']

def test_custom_text_on_custom_spell_has_no_leading_blank_line(character):
    #no database entry: the flavor text is the whole description
    spell = Spell({'name': 'Homebrew', 'lookup': '0', 'level': 2, 'text': 'My own spell.'}, character)
    assert spell.description == 'My own spell.'

def test_empty_custom_text_adds_no_trailing_blank_line(character):
    #TEXT='' must not leave a stray blank line (or newline) at the end of the description
    _install(character, 'Test Effect', dict(WELL_FORMED))
    try:
        spell = Spell({'name': 'Test Effect', 'lookup': 'Test Effect', 'text': ''}, character)
        assert spell.description.endswith('A test effect.')
    finally:
        del character.masterspellsdict['Test Effect']

def test_wellformed_entry_still_builds_full_description(character):
    #regression guard for build_spell_description: the normal path builds the full header
    #and body (wording follows the 5e.tools classic style after the spelltext port)
    _install(character, 'Test Effect', dict(WELL_FORMED))
    try:
        spell = Spell({'name': 'Test Effect', 'lookup': 'Test Effect'}, character)
        assert '1st-level evocation' in spell.description
        assert 'Casting Time: 1 action' in spell.description
        assert 'Range: 30 feet' in spell.description
        assert 'Duration: Instantaneous' in spell.description
        assert 'A test effect.' in spell.description
        assert 'description unavailable' not in spell.description
    finally:
        del character.masterspellsdict['Test Effect']

def test_unknown_lookup_still_uses_sheet_level(character):
    #a lookup that is simply absent from the database: no crashlog, level from the sheet
    with mock.patch('spells.write_crash') as crash:
        spell = Spell({'name': 'Custom', 'lookup': 'A Spell That Does Not Exist', 'level': 4}, character)
    crash.assert_not_called()
    assert spell.level == 4
    assert spell.description == ''

# --- the downloaded database's level must satisfy the same rule the file boundary
# --- enforces on saved sheets (valid_spell_level): an int 0-9. A malformed level
# --- used to slip past Spell.load: the level picks the spellbook column and is
# --- written back on save, so 10 crashed the open (KeyError) and a stringified
# --- level saved a sheet the file boundary could never read again.

@pytest.mark.parametrize('bad', [None, '3', True, False, 10, -1, 3.5])
def test_malformed_database_level_falls_back_to_the_sheet_level(character, bad):
    _install(character, 'Weird Level', dict(WELL_FORMED, level=bad))
    try:
        with mock.patch('spells.write_crash') as crash:
            spell = Spell({'name': 'Weird', 'lookup': 'Weird Level', 'level': 3}, character)
        crash.assert_called_once()
        assert spell.level == 3  # the sheet's own LEVEL marker is the fallback
        assert spell.description == '3rd-level spell (description unavailable)'
        # the postcondition every consumer relies on: an int in 0-9, whatever the database held
        assert isinstance(spell.level, int) and 0 <= spell.level <= 9
    finally:
        del character.masterspellsdict['Weird Level']

@pytest.mark.parametrize('level,header', [(0, 'Evocation cantrip'), (9, '9th-level evocation')])
def test_valid_boundary_levels_from_the_database_are_used(character, level, header):
    # the boundaries of the rule: 0 (a cantrip) and 9, both taken from the database as-is
    _install(character, 'Boundary', dict(WELL_FORMED, level=level))
    try:
        with mock.patch('spells.write_crash') as crash:
            spell = Spell({'name': 'Boundary', 'lookup': 'Boundary'}, character)
        crash.assert_not_called()
        assert spell.level == level
        assert header in spell.description
        assert 'description unavailable' not in spell.description
    finally:
        del character.masterspellsdict['Boundary']

# --- the database is read from Py5e's own folder (utilities.app_dir), not the
# --- process CWD: launching from anywhere else must not hide the spell data

def test_load_spells_reads_the_app_dir_not_the_cwd(monkeypatch, tmp_path):
    app = tmp_path / 'app'
    (app / '5etools_spells').mkdir(parents=True)
    (app / '5etools_spells' / 'spells-phb.json').write_text(
        json.dumps({'spell': [{'name': 'Fireball'}]}), encoding='utf-8')
    monkeypatch.setattr(spells, 'app_dir', lambda: app)
    monkeypatch.setattr(spells, '_spells_cache', None)  # force a re-read; the real cache is restored afterwards
    result = spells.load_spells()
    # only the fake app-dir database: the CWD (the project root) carries a real,
    # much larger 5etools_spells folder, so a CWD-based read would show up here
    assert list(result) == ['Fireball']
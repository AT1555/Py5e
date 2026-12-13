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

# --- name collisions in load_spells: when several sources publish the same spell name,
# --- the later source wins the plain key (REPRINT_PRIORITY keeps newer printings last)
# --- and every displaced printing keeps a '(Legacy)' slot: the newest displaced entry
# --- takes '(Legacy)', older ones shift up to '(Legacy 2)', '(Legacy 3)', ... A third
# --- source used to overwrite the '(Legacy)' slot and lose the first printing entirely.
# --- A saved sheet's lookup='X (Legacy)' must keep resolving to the same entry it did.

def _write_sources(directory, **sources):
    #one fake 5etools source file per source code
    for code, entries in sources.items():
        (directory / f'spells-{code}.json').write_text(json.dumps({'spell': entries}), encoding='utf-8')

@pytest.fixture
def spell_db(monkeypatch, tmp_path):
    #point load_spells at a fake app dir and force a re-read; the real cache is restored afterwards
    db = tmp_path / '5etools_spells'
    db.mkdir()
    monkeypatch.setattr(spells, 'app_dir', lambda: tmp_path)
    monkeypatch.setattr(spells, '_spells_cache', None)
    return db

def test_two_source_collision_keeps_the_older_printing_as_legacy(spell_db):
    #the designed phb/xphb case: the newer printing wins the plain key, the older
    #one stays reachable at 'X (Legacy)' exactly as it always did
    _write_sources(spell_db,
                   saa=[{'name': 'Fire Bolt', 'tag': 'A'}],
                   sab=[{'name': 'Fire Bolt', 'tag': 'B'}])
    db = spells.load_spells()
    assert db['Fire Bolt']['tag'] == 'B'
    assert db['Fire Bolt (Legacy)']['tag'] == 'A'

def test_three_source_collision_keeps_every_printing(spell_db):
    #every displaced printing must keep a slot: the plain key holds the newest,
    #'(Legacy)' holds the one displaced most recently (the value it held even before
    #the cascade existed), and '(Legacy 2)' recovers the first
    _write_sources(spell_db,
                   saa=[{'name': 'Fire Bolt', 'tag': 'A'}],
                   sab=[{'name': 'Fire Bolt', 'tag': 'B'}],
                   sac=[{'name': 'Fire Bolt', 'tag': 'C'}])
    db = spells.load_spells()
    assert db['Fire Bolt']['tag'] == 'C'
    assert db['Fire Bolt (Legacy)']['tag'] == 'B'
    assert db['Fire Bolt (Legacy 2)']['tag'] == 'A'

def test_a_real_legacy_named_spell_survives_a_later_collision(spell_db):
    #a source publishing a spell literally named 'Fire Bolt (Legacy)': when the plain
    #name collides later, the real entry shifts up instead of being clobbered
    _write_sources(spell_db,
                   saa=[{'name': 'Fire Bolt', 'tag': 'A'}, {'name': 'Fire Bolt (Legacy)', 'tag': 'REAL'}],
                   sab=[{'name': 'Fire Bolt', 'tag': 'B'}])
    db = spells.load_spells()
    assert db['Fire Bolt']['tag'] == 'B'
    assert db['Fire Bolt (Legacy)']['tag'] == 'A'  #the displaced printing takes the slot
    assert db['Fire Bolt (Legacy 2)']['tag'] == 'REAL'

def test_a_saved_legacy_lookup_resolves_to_the_same_entry(spell_db):
    #a sheet saved against a three-source database stored lookup='Fire Bolt (Legacy)':
    #Spell.load must resolve it to the same printing it would have resolved to before
    #the cascade existed
    _write_sources(spell_db,
                   saa=[dict(WELL_FORMED, name='Fire Bolt', tag='A', level=1)],
                   sab=[dict(WELL_FORMED, name='Fire Bolt', tag='B', level=3)],
                   sac=[dict(WELL_FORMED, name='Fire Bolt', tag='C', level=5)])
    db = spells.load_spells()
    class _Owner:  #Spell.load only needs masterspellsdict
        masterspellsdict = db
    spell = Spell({'name': 'Fire Bolt', 'lookup': 'Fire Bolt (Legacy)', 'level': 1}, _Owner())
    assert spell.level == 3  #B's level: the slot still resolves to the most recently displaced printing


# --- source ordering: REPRINT_PRIORITY is the only thing keeping newer printings from
# --- being shadowed by the originals. Non-priority sources load first in alphabetical
# --- order; priority codes load last, in list order; codes 5e.tools no longer ships
# --- are skipped, so a future rename cannot break the load.

@pytest.mark.parametrize('filename,code', [
    ('spells-phb.json', 'phb'),
    ('spells-xphb.json', 'xphb'),
    ('spells.json', 'spells.json'),    # no source code to extract: the name itself
    ('spells-.json', ''),               # degenerate: the code is empty
    ('notes.txt', 'notes.txt'),         # not a spell file shape at all: the name itself
])
def test_source_code_extracts_the_code_from_the_filename(filename, code):
    assert spells._source_code(filename) == code


def test_priority_sources_load_last_and_in_list_order(spell_db):
    #phb (2014) and xphb (2024) share spell names: xphb must win the plain key because
    #REPRINT_PRIORITY puts it last - NOT alphabetical luck. zzz sorts after xphb by
    #name, so an ignored or emptied priority list would hand the plain key to zzz
    _write_sources(spell_db,
                   aaa=[{'name': 'Fire Bolt', 'tag': 'AAA'}],
                   phb=[{'name': 'Fire Bolt', 'tag': 'PHB'}],
                   xphb=[{'name': 'Fire Bolt', 'tag': 'XPHB'}],
                   zzz=[{'name': 'Fire Bolt', 'tag': 'ZZZ'}])
    db = spells.load_spells()
    assert db['Fire Bolt']['tag'] == 'XPHB'          # the 2024 reprint wins
    assert db['Fire Bolt (Legacy)']['tag'] == 'ZZZ'  # the last displaced before it
    assert db['Fire Bolt (Legacy 2)']['tag'] == 'PHB'
    assert db['Fire Bolt (Legacy 3)']['tag'] == 'AAA'


def test_reversed_priority_list_flips_the_winner(spell_db, monkeypatch):
    #the same two files with REPRINT_PRIORITY reversed: phb now loads last and wins.
    #Alphabetical sorting would still pick xphb, so this proves the list order rules
    monkeypatch.setattr(spells, 'REPRINT_PRIORITY', ['xphb', 'phb'])
    _write_sources(spell_db,
                   phb=[{'name': 'Fire Bolt', 'tag': 'PHB'}],
                   xphb=[{'name': 'Fire Bolt', 'tag': 'XPHB'}])
    db = spells.load_spells()
    assert db['Fire Bolt']['tag'] == 'PHB'
    assert db['Fire Bolt (Legacy)']['tag'] == 'XPHB'


def test_a_priority_code_that_is_no_longer_shipped_is_skipped(spell_db, monkeypatch):
    #the docstring's promise: codes 5e.tools no longer ships are simply skipped, so an
    #upstream rename cannot break the load
    monkeypatch.setattr(spells, 'REPRINT_PRIORITY', ['zzz'])
    _write_sources(spell_db, phb=[{'name': 'Fire Bolt', 'tag': 'PHB'}])
    db = spells.load_spells()
    assert db['Fire Bolt']['tag'] == 'PHB'
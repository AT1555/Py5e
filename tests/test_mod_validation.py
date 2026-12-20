"""Tests for MODS validation: a malformed entry shape raises a named error
instead of crashing with a bare IndexError, and a MODS key that is not a real
stat is rejected instead of crashing sheet load with KeyError in
enable()/disable(). The edit dialogs validate through parse_mod_entry - the
single shape definition - so a dialog-accepted entry can never crash the model
layer."""
from unittest import mock

import pytest

from character import Character
from equipment import Equipment, EquipDialog
from features import Feature, FeatureDialog
from utilities import parse_mod_entry, parse_mods, format_mods


def test_feature_drops_unknown_mods_keys(character):
    feat = Feature({'name': 'Broken Feature', 'mods': ['STM:+2','STR:+1'], 'text': ''}, character)
    # the typo'd key is dropped, the valid one kept and applied
    assert feat.mods == [['STR', 1]]
    assert character.cstats['STR'] == 11


def test_equipment_drops_unknown_mods_keys(character):
    equip = Equipment({'name': 'Typo Gear', 'mods': ['STM:+2','AC:+1'], 'text': ''}, character)
    assert equip.mods == [['AC', 1]]
    character.equiplist.append(equip)  #AC is derived from the equiplist: the item must be registered to count
    equip.enable()
    assert character.cstats['AC'] == 11
    equip.disable()
    assert character.cstats['AC'] == 10


def test_mods_targeting_skill_names_are_valid(character):
    feat = Feature({'name': 'Skill Feature', 'mods': ['Perception:+1'], 'text': ''}, character)
    assert feat.mods == [['Perception', 1]]
    assert character.cstats['Perception'] == 1


def test_empty_mods_string_is_not_an_error(character):
    feat = Feature({'name': 'No Mods', 'mods': [], 'text': ''}, character)
    assert feat.mods == []
    equip = Equipment({'name': 'No Mods Gear', 'mods': [], 'text': ''}, character)
    assert equip.mods == []


def test_sheet_with_bad_mods_keys_loads_without_crash(qapp, tmp_path):
    sheet = tmp_path / 'badmods.5e'
    sheet.write_text(
        '%%CHARACTER\nNAME=Bad Mods\nSTR=10\n\n%%ATTRIBUTES\n'
        '%FEATURE\nNAME=Broken Feature\nMODS=STM:+2, STR:+1\nTEXT=\n\n'
        '%EQUIP\nNAME=Typo Armor\nMODS=SMT:+1\nTEXT=\n\n'
        '%%NOTES\n.\n',
        encoding='utf-8')
    c = Character('TEST')
    with mock.patch('utilities.write_crash') as crash:
        c.load(str(sheet))
    qapp.processEvents()
    assert len(c.featurelist) == 1
    assert c.featurelist[0].mods == [['STR', 1]]
    assert c.cstats['STR'] == 11
    assert len(c.equiplist) == 1
    assert c.equiplist[0].mods == []  # the only mod it had was invalid
    contexts = [call[0][0] for call in crash.call_args_list]
    assert any('STM' in ctx for ctx in contexts)
    assert any('SMT' in ctx for ctx in contexts)
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


def test_equip_dialog_rejects_unknown_mod_key(character):
    dialog = EquipDialog(character)
    dialog.name.setText('Test Gear')
    dialog.bonuses.setText('STM:+2')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_called_once()
    accept.assert_not_called()
    assert 'STM' in warn.call_args[0][2]  # the warning names the unknown key


def test_feature_dialog_rejects_unknown_mod_key(character):
    dialog = FeatureDialog(character)
    dialog.name.setText('Test Feature')
    dialog.bonuses.setText('STM:+2')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_called_once()
    accept.assert_not_called()
    assert 'STM' in warn.call_args[0][2]  # the warning names the unknown key


def test_equip_dialog_accepts_valid_mod_keys(character):
    dialog = EquipDialog(character)
    dialog.name.setText('Test Gear')
    dialog.bonuses.setText('STR:+2, AC:+1, Perception:+1')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()
    # and the accepted data is exactly what was typed, entry for entry
    assert dialog.get_data()['mods'] == ['STR:+2', 'AC:+1', 'Perception:+1']


# --- entry shape: 'KEY:VAL' with an integer value ---

def test_parse_mod_entry_accepts_the_forms_the_editors_produce():
    assert parse_mod_entry('AC:+3') == ['AC', 3]
    assert parse_mod_entry('STR:-2') == ['STR', -2]
    assert parse_mod_entry('Perception:1') == ['Perception', 1]
    assert parse_mod_entry('MAXHP:+10') == ['MAXHP', 10]


@pytest.mark.parametrize('entry', ['AC', 'AC:', 'AC:two', 'AC:3:4', 'STR::2', ''])
def test_parse_mod_entry_rejects_malformed_shapes(entry):
    # the shapes that used to crash or mis-parse: no colon (bare IndexError), empty or
    # non-integer value, extra colons (the old code silently applied only the first
    # segment). The error names the offending entry.
    with pytest.raises(ValueError) as excinfo:
        parse_mod_entry(entry)
    assert repr(entry) in str(excinfo.value)


def test_parse_mods_reports_the_offending_entry_by_name():
    with pytest.raises(ValueError) as excinfo:
        parse_mods(['STR:+1', 'AC'], frozenset({'STR', 'AC'}), 'test source')
    assert repr('AC') in str(excinfo.value)


def test_format_mods_round_trips_through_parse_mods():
    #the write side feeds the read side: what save() emits (format_mods), load()
    #reads back exactly - the explicit sign included. The validkeys set just keeps
    #parse_mods from dropping anything; the round trip is the assertion
    valid = frozenset({'STR', 'CON', 'AC', 'MAXHP'})
    mods = [['STR', 2], ['CON', -1], ['AC', 0], ['MAXHP', 10]]
    assert parse_mods(format_mods(mods), valid, 'roundtrip') == mods


def test_equipment_load_with_a_malformed_mod_entry_raises_a_named_error(character):
    # the full model path used to surface a bare IndexError from parse_mods; it now
    # names the entry (sheetfile rejects it at the file boundary before this point
    # when loading a sheet - see tests/test_sheetfile.py)
    with pytest.raises(ValueError) as excinfo:
        Equipment({'name': 'Broken Gear', 'mods': ['AC'], 'text': ''}, character)
    assert repr('AC') in str(excinfo.value)


# --- dialog/model shape agreement: the edit dialogs validate through parse_mod_entry,
# --- the single definition the file layer and parse_mods use, so a dialog-accepted
# --- entry can never crash Equipment.load/Feature.load. Multi-colon entries like
# --- 'AC:3:+1' used to pass the dialogs' ad-hoc check and then raise there - after
# --- EquipWidget.edit/FeatureWidget.edit had already stripped the entity's mods.

MALFORMED_ENTRIES=['AC', 'AC:', 'AC:two', 'AC:3:4', 'STR::2', 'AC:3:+1']
# the list mirrors test_parse_mod_entry_rejects_malformed_shapes plus 'AC:3:+1' (the
# reproduced case); the multi-colon shapes are the ones the old ad-hoc check accepted

def _verify_data_with_mocks(dialog):
    # run verify_data with accept and the warning intercepted; returns (warn, accept)
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    return warn, accept

@pytest.mark.parametrize('entry', MALFORMED_ENTRIES)
def test_equip_dialog_rejects_every_shape_parse_mod_entry_rejects(character, entry):
    dialog = EquipDialog(character)
    dialog.name.setText('Test Gear')
    dialog.bonuses.setText(entry)
    warn, accept = _verify_data_with_mocks(dialog)
    warn.assert_called_once()
    accept.assert_not_called()
    assert repr(entry) in warn.call_args[0][2]  # the warning names the offending entry

@pytest.mark.parametrize('entry', MALFORMED_ENTRIES)
def test_feature_dialog_rejects_every_shape_parse_mod_entry_rejects(character, entry):
    dialog = FeatureDialog(character)
    dialog.name.setText('Test Feature')
    dialog.bonuses.setText(entry)
    warn, accept = _verify_data_with_mocks(dialog)
    warn.assert_called_once()
    accept.assert_not_called()
    assert repr(entry) in warn.call_args[0][2]  # the warning names the offending entry

def test_dialog_warning_names_the_offending_entry(character):
    # the warning carries parse_mod_entry's message, so the user learns which entry is bad
    dialog = EquipDialog(character)
    dialog.name.setText('Test Gear')
    dialog.bonuses.setText('AC:3:+1')
    warn, _ = _verify_data_with_mocks(dialog)
    assert repr('AC:3:+1') in warn.call_args[0][2]

def test_dialogs_reject_an_empty_entry_inside_a_list(character):
    # a doubled or trailing comma leaves an empty entry in the list: parse_mod_entry
    # names it (the old ad-hoc check surfaced a bare IndexError from the same path)
    for dialog_type, name in ((EquipDialog, 'Test Gear'), (FeatureDialog, 'Test Feature')):
        dialog = dialog_type(character)
        dialog.name.setText(name)
        dialog.bonuses.setText('STR:+1,,AC:+1')
        warn, accept = _verify_data_with_mocks(dialog)
        warn.assert_called_once()
        accept.assert_not_called()
        assert repr('') in warn.call_args[0][2]  # the empty entry is named (the old ad-hoc check surfaced a bare IndexError)

def test_accepted_equip_dialog_mods_load_into_the_model(character):
    # the invariant the fix guarantees: a dialog-accepted dict constructs the model cleanly
    dialog = EquipDialog(character)
    dialog.name.setText('Test Gear')
    dialog.bonuses.setText('STR:+2, AC:+1, Perception:+1')
    warn, accept = _verify_data_with_mocks(dialog)
    warn.assert_not_called()
    accept.assert_called_once()
    equip = Equipment(dialog.get_data(), character)
    assert equip.mods == [['STR', 2], ['AC', 1], ['Perception', 1]]

def test_accepted_feature_dialog_mods_load_into_the_model(character):
    dialog = FeatureDialog(character)
    dialog.name.setText('Test Feature')
    dialog.bonuses.setText('STR:+2, CON:+1')
    warn, accept = _verify_data_with_mocks(dialog)
    warn.assert_not_called()
    accept.assert_called_once()
    feat = Feature(dialog.get_data(), character)
    assert feat.mods == [['STR', 2], ['CON', 1]]


# --- the retired and wired MODS targets -------------------------------------------
# HP and TEMPHP were never read from cstats (a MODS targeting them was a silent no-op),
# and CAST was retired with the casting-stat split; DC, SAB and SDMB are now wired into
# the spells header, so they stay valid. The dialogs and parse_mods enforce all of this
# through Character.modKeys.

def test_retired_keys_are_not_mods_targets(character):
    for key in ('HP', 'TEMPHP', 'CAST'):
        assert key not in character.modKeys


def test_dc_sab_and_sdmb_remain_mods_targets(character):
    assert 'DC' in character.modKeys and 'SAB' in character.modKeys and 'SDMB' in character.modKeys


@pytest.mark.parametrize('key', ['HP', 'TEMPHP', 'CAST'])
def test_dialogs_reject_the_retired_mods_targets(character, key):
    for dialog_type, name in ((EquipDialog, 'Test Gear'), (FeatureDialog, 'Test Feature')):
        dialog = dialog_type(character)
        dialog.name.setText(name)
        dialog.bonuses.setText(f'{key}:+5')
        warn, accept = _verify_data_with_mocks(dialog)
        warn.assert_called_once()
        accept.assert_not_called()
        assert key in warn.call_args[0][2]  # the warning names the retired key


@pytest.mark.parametrize('key', ['DC', 'SAB', 'SDMB'])
def test_dialogs_accept_dc_sab_and_sdmb_mods(character, key):
    for dialog_type, name in ((EquipDialog, 'Test Gear'), (FeatureDialog, 'Test Feature')):
        dialog = dialog_type(character)
        dialog.name.setText(name)
        dialog.bonuses.setText(f'{key}:+2')
        warn, accept = _verify_data_with_mocks(dialog)
        warn.assert_not_called()
        accept.assert_called_once()
        assert dialog.get_data()['mods'] == [f'{key}:+2']  # the accepted data is exactly what was typed


def test_a_hand_written_hp_mods_entry_is_dropped_not_silently_applied(character):
    # HP is no longer a valid target, so parse_mods drops it (crashlogged) instead of
    # writing it into an unread cstats slot where it would do nothing
    feat = Feature({'name': 'Old Buff', 'mods': ['HP:+5', 'STR:+1'], 'text': ''}, character)
    assert feat.mods == [['STR', 1]]
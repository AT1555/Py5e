"""Tests for MODS validation: a malformed entry shape raises a named error
instead of crashing with a bare IndexError, and a MODS key that is not a real
stat is rejected instead of crashing sheet load with KeyError in
enable()/disable()."""
from unittest import mock

import pytest

from character import Character
from equipment import Equipment, EquipDialog
from features import Feature, FeatureDialog
from utilities import parse_mod_entry, parse_mods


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
    c.gui.quitAllowed = True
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


def test_feature_dialog_rejects_unknown_mod_key(character):
    dialog = FeatureDialog(character)
    dialog.name.setText('Test Feature')
    dialog.bonuses.setText('STM:+2')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_called_once()
    accept.assert_not_called()


def test_equip_dialog_accepts_valid_mod_keys(character):
    dialog = EquipDialog(character)
    dialog.name.setText('Test Gear')
    dialog.bonuses.setText('STR:+2, AC:+1, Perception:+1')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()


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


def test_equipment_load_with_a_malformed_mod_entry_raises_a_named_error(character):
    # the full model path used to surface a bare IndexError from parse_mods; it now
    # names the entry (sheetfile rejects it at the file boundary before this point
    # when loading a sheet - see tests/test_sheetfile.py)
    with pytest.raises(ValueError) as excinfo:
        Equipment({'name': 'Broken Gear', 'mods': ['AC'], 'text': ''}, character)
    assert repr('AC') in str(excinfo.value)
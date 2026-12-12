"""Tests for MODS validation: a MODS key that is not a real stat is rejected
instead of crashing sheet load with KeyError in enable()/disable()."""
from unittest import mock

from character import Character
from equipment import Equipment, EquipDialog
from features import Feature, FeatureDialog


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
"""Tests for the shared dialog helpers (validate_name / validate_bonus_keys /
add_button_box) and the entity-dialog constructors (EquipDialog/FeatureDialog
now take the character first, matching AbilityDialog).
"""
from unittest import mock

import pytest
from PySide6.QtWidgets import QDialogButtonBox

from abilities import AbilityDialog
from equipment import EquipDialog
from features import Feature, FeatureDialog
from items import ItemDialog
from spells import Spell, SpellDialog, load_spells


def test_validate_name_nonempty_returns_true(character, qapp):
    dialog = FeatureDialog(character)
    dialog.name.setText('Test Feature')
    assert dialog.validate_name() is True


def test_validate_name_empty_returns_false_and_warns(character, qapp):
    dialog = FeatureDialog(character)  # name field empty
    with mock.patch('gui.common.QMessageBox.warning') as mock_warn:
        assert dialog.validate_name() is False
    mock_warn.assert_called_once()


def test_validate_name_custom_message(qapp):
    dialog = SpellDialog(load_spells())
    with mock.patch('gui.common.QMessageBox.warning') as mock_warn:
        assert dialog.validate_name('No display name provided.') is False
    # the custom message must be passed through
    assert mock_warn.call_args[0][2] == 'No display name provided.'


def test_feature_dialog_populates_from_object(character, qapp):
    feat = Feature({'name': 'Test Feature', 'mods': ['AC:3'], 'text': 'Some description'}, character)
    dialog = FeatureDialog(character, feat)
    assert dialog.name.text() == 'Test Feature'
    # bonuses are reconstructed from the mods list in the AC:+N format the field expects
    assert dialog.bonuses.text() == 'AC:+3'
    assert dialog.description.toPlainText() == feat.description


def test_feature_dialog_new_is_empty(character, qapp):
    dialog = FeatureDialog(character)
    assert dialog.name.text() == ''
    assert dialog.bonuses.text() == ''


def test_feature_dialog_roundtrip(character, qapp):
    feat = Feature({'name': 'Roundtrip', 'mods': ['STR:2','CON:1'], 'text': 'desc here'}, character)
    dialog = FeatureDialog(character, feat)
    data = dialog.get_data()
    assert data['name'] == 'Roundtrip'
    assert data['mods'] == ['STR:+2', 'CON:+1']
    assert data['text'] == 'desc here'


def test_each_dialog_has_button_box(character, qapp):
    dialogs = [
        AbilityDialog(character),
        EquipDialog(character),
        ItemDialog(),
        SpellDialog(load_spells()),
        FeatureDialog(character),
    ]
    for d in dialogs:
        assert d.findChild(QDialogButtonBox) is not None, f'{type(d).__name__} is missing its button box'


def test_ability_dialog_rejects_a_negative_maximum(character, qapp):
    # uses floor at zero: a negative maximum is meaningless - the dialog refuses
    # it at the source (a file-loaded negative is clamped by Ability.load)
    dialog = AbilityDialog(character)
    dialog.name.setText('Trial')
    dialog.maxuse.setText('-3')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_called_once()
    accept.assert_not_called()


def test_ability_dialog_accepts_zero_a_plain_count_and_a_named_maximum(character, qapp):
    dialog = AbilityDialog(character)
    dialog.name.setText('Trial')
    for value in ('0', '3', 'CHA'):
        dialog.maxuse.setText(value)
        with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
            dialog.verify_data()
        warn.assert_not_called()
        accept.assert_called_once()


# --- spell lookup pre-fill (regression: a lookup renamed/removed upstream used to
# --- be silently cleared when an edit dialog was accepted, dropping the spell's
# --- description link on the next save)

def test_spell_dialog_preserves_orphaned_lookup(character, qapp):
    spell = Spell({'name': 'Custom', 'lookup': 'A Spell That No Longer Exists', 'level': 3}, character)
    dialog = SpellDialog({}, spell)  # empty database: the lookup is orphaned
    assert dialog.lookup.currentText() == 'A Spell That No Longer Exists'
    assert dialog.get_data()['lookup'] == 'A Spell That No Longer Exists'

def test_spell_dialog_empty_lookup_unaffected(character, qapp):
    #the truly-empty lookup case is the legacy LOOKUP=0 marker: a dict with no
    #LOOKUP key defaults the lookup to NAME (spells.py), which is not empty
    spell = Spell({'name': 'Custom', 'lookup': '0', 'level': 3}, character)
    dialog = SpellDialog({}, spell)
    assert dialog.lookup.currentText() == ''
    assert dialog.get_data()['lookup'] == ''

def test_spell_dialog_resolvable_lookup_still_selected(character, qapp):
    #guard against the fix breaking the normal path; skips on a checkout with no spell data
    spells = load_spells()
    if not spells: pytest.skip('no 5etools spell data available')
    name = sorted(spells)[0]
    spell = Spell({'name': name, 'lookup': name}, character)
    dialog = SpellDialog(spells, spell)
    assert dialog.lookup.currentText() == name
    assert dialog.get_data()['lookup'] == name

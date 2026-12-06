"""Tests for the shared dialog helpers (validateName / validateBonusKeys /
addButtonBox) and the entity-dialog constructors (EquipDialog/FeatureDialog
now take the character first, matching AbilityDialog).
"""
from unittest import mock
from PySide6.QtWidgets import QDialogButtonBox

from abilities import AbilityDialog
from equipment import EquipDialog
from features import Feature, FeatureDialog
from items import ItemDialog
from spells import SpellDialog, load_spells


def test_validate_name_nonempty_returns_true(character, qapp):
    dialog = FeatureDialog(character)
    dialog.name.setText('Test Feature')
    assert dialog.validateName() is True


def test_validate_name_empty_returns_false_and_warns(character, qapp):
    dialog = FeatureDialog(character)  # name field empty
    with mock.patch('gui.common.QMessageBox.warning') as mock_warn:
        assert dialog.validateName() is False
    mock_warn.assert_called_once()


def test_validate_name_custom_message(qapp):
    dialog = SpellDialog(load_spells())
    with mock.patch('gui.common.QMessageBox.warning') as mock_warn:
        assert dialog.validateName('No display name provided.') is False
    # the custom message must be passed through
    assert mock_warn.call_args[0][2] == 'No display name provided.'


def test_feature_dialog_populates_from_object(character, qapp):
    feat = Feature({'NAME': 'Test Feature', 'MODS': 'AC:3', 'TEXT': 'Some description'}, character)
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
    feat = Feature({'NAME': 'Roundtrip', 'MODS': 'STR:2,CON:1', 'TEXT': 'desc here'}, character)
    dialog = FeatureDialog(character, feat)
    data = dialog.getData()
    assert data['NAME'] == 'Roundtrip'
    assert data['MODS'] == 'STR:+2, CON:+1'
    assert data['TEXT'] == 'desc here'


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

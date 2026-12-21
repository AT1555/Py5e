"""Tests for the shared dialog helpers (validate_name / validate_bonus_keys /
add_button_box), the entity-dialog constructors (EquipDialog/FeatureDialog
now take the character first, matching AbilityDialog), and the Edit Character
dialog's expertise/proficiency pairing.
"""
from unittest import mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QScrollArea

from abilities import Ability, AbilityDialog, FORMULA_HELP_TITLE, FORMULA_HELP_TEXT, FORMULA_HELP_EXAMPLES
from equipment import EquipDialog, Equipment
from features import Feature, FeatureDialog
from formula import parse_formula
from gui.common import PopupDialog, WIDTH_HEIGHT_FACTOR
from gui.stats_dialog import StatsDialog
from items import Item, ItemDialog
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


def test_validate_name_whitespace_only_returns_false(character, qapp):
    # a name of only spaces must not pass: get_data strips every name, so a
    # whitespace-only name would save as '' - an entity with no name at all
    dialog = FeatureDialog(character)
    dialog.name.setText('   ')
    with mock.patch('gui.common.QMessageBox.warning') as mock_warn:
        assert dialog.validate_name() is False
    mock_warn.assert_called_once()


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
    assert 'cannot be negative' in warn.call_args[0][2]  # the warning explains the floor rule


def test_ability_dialog_accepts_zero_a_plain_count_and_a_named_maximum(character, qapp):
    dialog = AbilityDialog(character)
    dialog.name.setText('Trial')
    for value in ('0', '3', 'CHA'):
        dialog.maxuse.setText(value)
        with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
            dialog.verify_data()
        warn.assert_not_called()
        accept.assert_called_once()
        assert dialog.get_data()['max'] == value  # every form round-trips exactly as typed


def test_ability_dialog_accepts_a_formula_maximum(character, qapp):
    # a formula is a first-class maximum form, validated with the parser itself:
    # anything parseable is accepted and round-trips exactly as typed
    dialog = AbilityDialog(character)
    dialog.name.setText('Trial')
    for value in ('min(MOD(STR),MOD(CHA))', 'STR+DEX/2+max(CON+5,PRO+2)', 'PRO/2', 'MOD(STR)+PRO'):
        dialog.maxuse.setText(value)
        with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
            dialog.verify_data()
        warn.assert_not_called()
        accept.assert_called_once()
        assert dialog.get_data()['max'] == value


def test_ability_dialog_rejects_a_malformed_formula(character, qapp):
    # a typo'd formula is flagged at the source with the parser's own message -
    # never accepted, never silently becoming 0 uses
    dialog = AbilityDialog(character)
    dialog.name.setText('Trial')
    for value in ('min(STR,CHA', 'STR+', 'min()', 'FOO+1', 'mod(1,2)'):
        dialog.maxuse.setText(value)
        with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
            dialog.verify_data()
        warn.assert_called_once()
        accept.assert_not_called()
        assert 'Invalid formula' in warn.call_args[0][2]


def test_ability_dialog_rejects_garbage_that_is_not_a_formula(character, qapp):
    # no formula characters: the string is never read as a formula, and the
    # generic invalid-input warning lists the valid forms (formula included)
    dialog = AbilityDialog(character)
    dialog.name.setText('Trial')
    dialog.maxuse.setText('abc!')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_called_once()
    accept.assert_not_called()
    assert 'Valid inputs' in warn.call_args[0][2]


def test_ability_dialog_has_a_formula_help_button(character, qapp):
    dialog = AbilityDialog(character)
    assert dialog.formulaHelp.text() == '?'
    assert dialog.formulaHelp.isEnabled()
    assert 'formula' in dialog.formulaHelp.toolTip()
    assert dialog.formulaHelp.property(WIDTH_HEIGHT_FACTOR) == 1  # square like the other icon buttons: stays square across font-size changes


def test_ability_dialog_label_points_at_the_help_button(character, qapp):
    # the long '(optional: an integer, ...)' explainer is gone: the label is a
    # bare 'Maximum Uses:' and the '?' button carries the guidance
    dialog = AbilityDialog(character)
    labels = [label.text() for label in dialog.findChildren(QLabel)]
    assert 'Maximum Uses:' in labels
    assert not any('optional: an integer' in label for label in labels)


def test_formula_help_button_opens_the_help_popup(character, qapp):
    dialog = AbilityDialog(character)
    with mock.patch('abilities.PopupDialog') as popup_cls:
        dialog.formulaHelp.click()
    popup_cls.assert_called_once()
    title, text, parent = popup_cls.call_args[0]
    assert title == FORMULA_HELP_TITLE
    assert text == FORMULA_HELP_TEXT
    assert parent is dialog  # parented to the dialog: it belongs to the window it was opened from
    popup_cls.return_value.exec.assert_called_once()  # a nested modal loop, like QMessageBox inside verify_data


def test_every_formula_help_example_parses():
    # the popup can never advertise a formula the parser rejects
    for formula, _description in FORMULA_HELP_EXAMPLES:
        parse_formula(formula)


def test_formula_help_text_covers_the_language():
    text = FORMULA_HELP_TEXT
    for token in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA', 'PRO', 'min', 'max', 'MOD', '+ - * /'):
        assert token in text, token
    assert 'never goes below zero' in text  # the floor
    assert 'exactly a skill or ability score name' in text  # the precedence rule
    for _formula, description in FORMULA_HELP_EXAMPLES:
        assert description in text  # every example's description rides along


def test_formula_help_text_carries_no_source_branding():
    # the Eclipse-derived examples are described by mechanic, never named as
    # coming from Eclipse - pinned against future edits
    lowered = FORMULA_HELP_TEXT.lower()
    for word in ('eclipse', 'grit', 'vitality', 'inspiration', 'heroic'):
        assert word not in lowered, word


def test_spell_slot_name_check_looks_at_the_stripped_name(character, qapp):
    # the saved name is the stripped one (get_data), so the first-character check
    # must look at the stripped text too: ' 3 Fire Bolt' saves as '3 Fire Bolt',
    # a valid spell-slot name - the raw-text check rejected it
    dialog = AbilityDialog(character)
    dialog.name.setText(' 3 Fire Bolt')
    dialog.spellslot.setChecked(True)
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()
    assert dialog.get_data()['name'] == '3 Fire Bolt'


def test_whitespace_only_spell_slot_name_is_rejected(character, qapp):
    # validate_name refuses a whitespace-only name before the digit check runs
    dialog = AbilityDialog(character)
    dialog.name.setText('   ')
    dialog.spellslot.setChecked(True)
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    accept.assert_not_called()
    warn.assert_called_once()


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
    #guard against the fix breaking the normal path; skips on a checkout with no spell
    #data (CI hard-fails the run when the data is missing instead, so the skip only
    #ever fires on a local machine)
    spells = load_spells()
    if not spells: pytest.skip('no 5etools spell data available')
    name = sorted(spells)[0]
    spell = Spell({'name': name, 'lookup': name}, character)
    dialog = SpellDialog(spells, spell)
    assert dialog.lookup.currentText() == name
    assert dialog.get_data()['lookup'] == name

# --- searchable lookup (the combo is editable with a contains-matching completer;
# --- free typing is validated at accept so the closed set Spell.load resolves
# --- against never widens)

def test_spell_dialog_lookup_is_editable_and_searchable(character, qapp):
    # among 1,000+ entries, prefix-jump alone is hopeless: the completer matches
    # anywhere in the name, case-insensitively (Qt's MatchContains semantics).
    # PySide6 does not bind the string overload of complete(), so the wiring is
    # pinned instead: editable, a completer in MatchContains/CaseInsensitive mode,
    # and reading the combo's OWN model - so the orphaned-lookup insertItem above
    # the dialog's construction is searchable too
    dialog = SpellDialog({'Fire Bolt': {'level': 1}, 'Magic Missile': {'level': 1}}, None)
    assert dialog.lookup.isEditable()
    completer = dialog.lookup.completer()
    assert completer is not None
    assert completer.filterMode() == Qt.MatchContains
    assert completer.caseSensitivity() == Qt.CaseInsensitive
    assert completer.model() is dialog.lookup.model()

def test_spell_dialog_accepts_a_typed_database_lookup(character, qapp):
    dialog = SpellDialog({'Fire Bolt': {'level': 1}}, None)
    dialog.name.setText('Custom')
    dialog.lookup.setCurrentText('Fire Bolt')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()
    assert dialog.get_data()['lookup'] == 'Fire Bolt'

def test_spell_dialog_refuses_a_typed_lookup_that_is_not_a_spell(character, qapp):
    # a typo'd lookup would save a broken description link (Spell.load falls back
    # to 'description unavailable' on every open), so the dialog refuses it
    dialog = SpellDialog({'Fire Bolt': {'level': 1}}, None)
    dialog.name.setText('Custom')
    dialog.lookup.setCurrentText('Fire Bol')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    accept.assert_not_called()
    warn.assert_called_once()

def test_spell_dialog_typed_empty_lookup_is_allowed(character, qapp):
    # '' is the no-lookup choice the list's first entry offers: never refused
    dialog = SpellDialog({'Fire Bolt': {'level': 1}}, None)
    dialog.name.setText('Custom')
    dialog.lookup.setCurrentText('')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()
    assert dialog.get_data()['lookup'] == ''

def test_spell_dialog_preserved_orphan_passes_validation(character, qapp):
    # the orphaned lookup preserved for an unrelated edit stays a valid value:
    # refusing it would make the spell uneditable without dropping its link
    spell = Spell({'name': 'Custom', 'lookup': 'A Spell That No Longer Exists', 'level': 3}, character)
    dialog = SpellDialog({}, spell)
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()
    assert dialog.get_data()['lookup'] == 'A Spell That No Longer Exists'

# --- regression: a hand-written REST value the combo does not offer (Ability.load
# --- keeps unknown rest types exactly as written; the file layer types REST as str)
# --- used to prefill as "nothing selected" (findData -> -1), so get_data returned
# --- rest: None: the next rest crashed on None.upper() and the save handed None to
# --- tomli_w (TOML has no null). The value is now inserted and kept selected -
# --- the treatment EquipDialog gives an unknown scaling.

def test_ability_dialog_preserves_unknown_rest_type(character):
    ability = Ability({'name': 'Luck', 'max': 3, 'rest': 'Perennial'}, character)
    assert ability.resttype == 'Perennial'  # load keeps the raw value: the bug's precondition
    dialog = AbilityDialog(character, ability)
    assert dialog.resttype.currentText() == 'Perennial'  # listed AND selected
    assert dialog.get_data()['rest'] == 'Perennial'

def test_ability_dialog_known_rest_types_round_trip(character):
    #characterization: the four offered values prefill to themselves
    for value in ('', 'SR', 'LR', 'Day'):
        ability = Ability({'name': 'Luck', 'max': 3, 'rest': value}, character)
        dialog = AbilityDialog(character, ability)
        assert dialog.get_data()['rest'] == value

# --- regression: the '(No Description)' placeholder leaked into saved data ---
# every edit dialog prefilled its Description field from the entity's .description,
# the popup's display field, which falls back to the placeholder when the saved text
# is empty; get_data() writes the field back as the saved text, so accepting ANY edit
# (even a name-only edit) persisted the placeholder as real description text. The
# field must be prefilled from .text, the saved field itself.

def test_ability_dialog_prefills_the_saved_text_not_the_placeholder(character):
    empty = Ability({'name': 'Luck', 'max': 3}, character)
    assert empty.description == '(No Description)'  # the popup's fallback itself is untouched
    dialog = AbilityDialog(character, empty)
    assert dialog.description.toPlainText() == ''
    assert dialog.get_data()['text'] == ''
    full = Ability({'name': 'Fortune', 'max': 3, 'text': 'reroll a d20'}, character)
    dialog = AbilityDialog(character, full)
    assert dialog.description.toPlainText() == 'reroll a d20'
    assert dialog.get_data()['text'] == 'reroll a d20'

def test_equip_dialog_prefills_the_saved_text_not_the_placeholder(character):
    empty = Equipment({'name': 'Axe'}, character)
    assert empty.description == '(No Description)'
    dialog = EquipDialog(character, empty)
    assert dialog.description.toPlainText() == ''
    assert 'text' not in dialog.get_data()  # the dialog omits empty text: the load flow clears it
    full = Equipment({'name': 'Axe', 'text': 'a common axe'}, character)
    dialog = EquipDialog(character, full)
    assert dialog.description.toPlainText() == 'a common axe'
    assert dialog.get_data()['text'] == 'a common axe'

# --- the To Hit/Damage field: exactly one ToHit/damage pair, nothing more ---

@pytest.mark.parametrize('entry', ['d6', '1/', '0/', 'abc/1d6', '5/1d8/fire', '1/2/3', '1//2'])
def test_equip_dialog_rejects_malformed_to_hit_damage(character, entry):
    # a missing slash, an empty damage portion, a non-integer to-hit, and - the
    # case this guard adds - any entry with more than two slash components: the
    # third one used to be silently dropped ('5/1d8/fire' saved as '1d8', the
    # rest of the input vanished without a word). The damage notation itself
    # never contains a slash ("1d6+1", "1d8+1 fire"), so every extra part is a
    # mistake worth rejecting.
    dialog = EquipDialog(character)
    dialog.name.setText('Test Weapon')
    dialog.tohit.setText(entry)
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_called_once()
    accept.assert_not_called()
    assert dialog.tohitparts is None  # nothing was taken from the field


def test_equip_dialog_accepts_the_standard_to_hit_damage_format(character):
    dialog = EquipDialog(character)
    dialog.name.setText('Test Weapon')
    dialog.tohit.setText('1/1d6+1')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()
    assert dialog.get_data()['hitdamage'] == [1, '1d6+1']


def test_equip_dialog_edit_roundtrip_keeps_an_untouched_weapon_valid(character):
    # the prefill writes 'ToHit/Damage' in the slash format the field validates,
    # so accepting an edit with the weapon's hit/damage untouched still validates
    weapon = Equipment({'name': 'Longsword', 'type': 'weapon', 'hitdamage': [1, '1d8+3'], 'tohit_scaling': 'STR', 'damage_scaling': 'STR', 'prof': True}, character)
    dialog = EquipDialog(character, weapon)
    assert dialog.tohit.text() == '1/1d8+3'
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()
    assert dialog.get_data()['hitdamage'] == [1, '1d8+3']

# --- the Type selector: rows show/hide per category, get_data emits type-appropriate
# --- keys only, and armor refuses AC bonuses (its AC comes from the Base AC field)

def test_equip_dialog_defaults_to_a_weapon(character):
    dialog = EquipDialog(character)
    assert dialog.type.currentText() == 'Weapon'

def test_equip_dialog_shows_only_the_selected_types_rows(character):
    #isHidden() reflects the widget's own visibility state (the never-shown dialog's
    #ancestors make plain isVisible() False for everything)
    dialog = EquipDialog(character)
    weapon_rows = [dialog.tohit, dialog.tohit_scaling, dialog.damage_scaling, dialog.prof]
    armor_rows = [dialog.baseac, dialog.maxdexcheck, dialog.maxdex]
    assert not any(w.isHidden() for w in weapon_rows)
    assert all(w.isHidden() for w in armor_rows)
    dialog.type.setCurrentText('Armor')
    assert all(w.isHidden() for w in weapon_rows)
    assert not any(w.isHidden() for w in armor_rows)
    dialog.type.setCurrentText('Other')
    assert all(w.isHidden() for w in weapon_rows + armor_rows)
    # the shared rows stay for every type
    assert not dialog.name.isHidden() and not dialog.bonuses.isHidden() and not dialog.description.isHidden()

def test_equip_dialog_get_data_is_type_scoped(character):
    dialog = EquipDialog(character)
    dialog.name.setText('Blade')
    dialog.tohit.setText('1/1d8')
    dialog.prof.setChecked(True)
    with mock.patch.object(dialog, 'accept'):
        dialog.verify_data()
    data = dialog.get_data()
    assert data['type'] == 'weapon'
    assert data['hitdamage'] == [1, '1d8']
    assert data['prof'] is True
    assert 'baseac' not in data and 'maxdex' not in data  # a weapon carries no armor keys
    dialog.type.setCurrentText('Armor')
    dialog.baseac.setValue(16)
    dialog.maxdexcheck.setChecked(True)
    dialog.maxdex.setValue(2)
    with mock.patch.object(dialog, 'accept'):
        dialog.verify_data()
    data = dialog.get_data()
    assert data['type'] == 'armor'
    assert data['baseac'] == 16
    assert data['maxdex'] == 2
    # re-categorizing drops the keys the new type does not apply to: the next load
    # resets them to their defaults (the edit flow's self-heal)
    assert 'hitdamage' not in data and 'prof' not in data
    dialog.type.setCurrentText('Other')
    with mock.patch.object(dialog, 'accept'):
        dialog.verify_data()
    assert dialog.get_data() == {'name': 'Blade', 'type': 'other'}  # the bare other: nothing else

def test_equip_dialog_refuses_an_ac_bonus_on_armor(character):
    # armor AC comes from the Base AC field: an AC bonus would be silently folded
    # into it on the next load (Equipment.load), so the dialog refuses it instead
    dialog = EquipDialog(character)
    dialog.name.setText('Odd Armor')
    dialog.type.setCurrentText('Armor')
    dialog.bonuses.setText('AC:+2')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    accept.assert_not_called()
    warn.assert_called_once()
    assert 'Base AC' in warn.call_args[0][2]  # the warning points at the Base AC field
    # the same bonus is fine on a weapon or other item (flat AC mods remain)
    dialog.type.setCurrentText('Other')
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_not_called()
    accept.assert_called_once()
    assert dialog.get_data()['mods'] == ['AC:+2']

def test_equip_dialog_prefills_per_type(character):
    armor = Equipment({'name': 'Plate', 'type': 'armor', 'baseac': 18, 'maxdex': 0, 'mods': ['STR:+2'], 'text': 'heavy'}, character)
    dialog = EquipDialog(character, armor)
    assert dialog.type.currentText() == 'Armor'
    assert dialog.baseac.value() == 18
    assert dialog.maxdexcheck.isChecked() and dialog.maxdex.value() == 0
    assert dialog.tohit.text() == ''  # weapon fields stay empty for an armor
    assert not dialog.prof.isChecked()
    weapon = Equipment({'name': 'Longsword', 'type': 'weapon', 'hitdamage': [1, '1d8+3'], 'tohit_scaling': 'STR', 'damage_scaling': 'DEX', 'prof': True}, character)
    dialog = EquipDialog(character, weapon)
    assert dialog.type.currentText() == 'Weapon'
    assert dialog.tohit.text() == '1/1d8+3'
    assert dialog.tohit_scaling.currentText() == 'STR'
    assert dialog.damage_scaling.currentText() == 'DEX'  # the two scalings are independent
    assert dialog.prof.isChecked()
    assert dialog.baseac.value() == 10  # armor fields at their defaults for a weapon
    assert not dialog.maxdexcheck.isChecked()

def test_equip_dialog_prefills_a_legacy_armor_as_armor(character):
    #a legacy row with no type key: the dialog shows the inferred category's fields,
    #with the folded Base AC (the old '10 + AC mods' total)
    legacy_plate = Equipment({'name': 'Plate', 'mods': ['AC:+8'], 'maxdex': 0}, character)
    dialog = EquipDialog(character, legacy_plate)
    assert dialog.type.currentText() == 'Armor'
    assert dialog.baseac.value() == 18
    assert dialog.maxdexcheck.isChecked() and dialog.maxdex.value() == 0
    assert dialog.bonuses.text() == ''  # the AC mod folded away: no bonuses left to show

def test_feature_dialog_prefills_the_saved_text_not_the_placeholder(character):
    empty = Feature({'name': 'Lucky'}, character)
    assert empty.description == '(No Description)'
    dialog = FeatureDialog(character, empty)
    assert dialog.description.toPlainText() == ''
    assert dialog.get_data()['text'] == ''
    full = Feature({'name': 'Lucky', 'text': 'reroll ones'}, character)
    dialog = FeatureDialog(character, full)
    assert dialog.description.toPlainText() == 'reroll ones'
    assert dialog.get_data()['text'] == 'reroll ones'

def test_item_dialog_prefills_the_saved_text_not_the_placeholder(character):
    empty = Item({'name': 'Rope', 'quantity': 10}, character)
    assert empty.description == '(No Description)'
    dialog = ItemDialog(empty)
    assert dialog.text.toPlainText() == ''
    assert dialog.get_data()['text'] == ''
    full = Item({'name': 'Rope', 'quantity': 10, 'text': '50 feet'}, character)
    dialog = ItemDialog(full)
    assert dialog.text.toPlainText() == '50 feet'
    assert dialog.get_data()['text'] == '50 feet'

# --- regression: HTML-like markup in a description was reinterpreted by the dialogs'
# --- setText() prefills (tags stripped, &lt;/&gt; decoded), so accepting ANY edit -
# --- even one that never touches the field - wrote the reinterpreted text back through
# --- get_data() and corrupted the saved description. The prefills are now setPlainText:
# --- descriptions round-trip literally, exactly as the file layer stores them.

def test_ability_dialog_prefill_preserves_markup_text(character):
    ability = Ability({'name': 'Luck', 'max': 3, 'text': '<b>lucky</b> &lt;reroll&gt;'}, character)
    dialog = AbilityDialog(character, ability)
    assert dialog.description.toPlainText() == '<b>lucky</b> &lt;reroll&gt;'
    assert dialog.get_data()['text'] == '<b>lucky</b> &lt;reroll&gt;'

def test_equip_dialog_prefill_preserves_markup_text(character):
    equip = Equipment({'name': 'Axe', 'text': '<b>heavy</b> &lt;swing&gt;'}, character)
    dialog = EquipDialog(character, equip)
    assert dialog.description.toPlainText() == '<b>heavy</b> &lt;swing&gt;'
    assert dialog.get_data()['text'] == '<b>heavy</b> &lt;swing&gt;'

def test_feature_dialog_prefill_preserves_markup_text(character):
    feat = Feature({'name': 'Lucky', 'text': '<b>fortune</b> &lt;favor&gt;'}, character)
    dialog = FeatureDialog(character, feat)
    assert dialog.description.toPlainText() == '<b>fortune</b> &lt;favor&gt;'
    assert dialog.get_data()['text'] == '<b>fortune</b> &lt;favor&gt;'

def test_item_dialog_prefill_preserves_markup_text(character):
    item = Item({'name': 'Rope', 'quantity': 10, 'text': '<b>hemp</b> &lt;coil&gt;'}, character)
    dialog = ItemDialog(item)
    assert dialog.text.toPlainText() == '<b>hemp</b> &lt;coil&gt;'
    assert dialog.get_data()['text'] == '<b>hemp</b> &lt;coil&gt;'

def test_spell_dialog_prefill_preserves_markup_text(character):
    spell = Spell({'name': 'Custom', 'lookup': '0', 'level': 3, 'text': '<b>fire</b> &lt;bolt&gt;'}, character)
    dialog = SpellDialog({}, spell) #empty database, no lookup: the saved text is the whole description
    assert dialog.description.toPlainText() == '<b>fire</b> &lt;bolt&gt;'
    assert dialog.get_data()['text'] == '<b>fire</b> &lt;bolt&gt;'

# --- the Edit Character dialog: expertise requires proficiency (5e). Checking
# --- Expert also checks Proficient, and unchecking Proficient clears Expert, so
# --- the dialog cannot produce the pairing the model rule refuses to reward.

def test_stats_dialog_expert_check_also_checks_proficiency(character, qapp):
    dialog = StatsDialog(character)
    dialog.experts['Athletics'].setChecked(True)
    assert dialog.skills['Athletics'].isChecked()  # expertise implies proficiency
    dialog.get_data()
    assert 'Athletics' in character.skills
    assert 'Athletics' in character.experts

def test_stats_dialog_unchecking_proficiency_clears_expertise(character, qapp):
    character.skills = ['Athletics']
    character.experts = ['Athletics']
    dialog = StatsDialog(character)  # both pre-filled from the sheet
    assert dialog.skills['Athletics'].isChecked()
    assert dialog.experts['Athletics'].isChecked()
    dialog.skills['Athletics'].setChecked(False)
    assert not dialog.experts['Athletics'].isChecked()  # losing proficiency loses the expert mark
    dialog.get_data()
    assert 'Athletics' not in character.skills
    assert 'Athletics' not in character.experts

# --- the Edit Character dialog: Save DC, Spell Attack and Spell Damage Bonus each pick
# --- their own set of ability scores (zero or more), replacing the single 'Casting Stat'
# --- combo.

def test_stats_dialog_dc_sab_checkboxes_prefill_from_the_sheet(character, qapp):
    character.dc_stats = ['INT', 'WIS']
    character.sab_stats = ['CHA']
    dialog = StatsDialog(character)
    for stat in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'):
        assert dialog.dc_checks[stat].isChecked() == (stat in ('INT', 'WIS'))
        assert dialog.sab_checks[stat].isChecked() == (stat == 'CHA')

def test_stats_dialog_get_data_returns_checked_scores_in_ability_order(character, qapp):
    # get_data reads the checked boxes in ABILITY_SCORES order regardless of check order
    character.dc_stats = []
    character.sab_stats = []
    dialog = StatsDialog(character)
    dialog.dc_checks['WIS'].setChecked(True)
    dialog.dc_checks['INT'].setChecked(True)
    dialog.sab_checks['CHA'].setChecked(True)
    dialog.get_data()
    assert character.dc_stats == ['INT', 'WIS']
    assert character.sab_stats == ['CHA']

def test_stats_dialog_unchecking_every_score_clears_the_sets(character, qapp):
    character.dc_stats = ['INT']
    character.sab_stats = ['CHA']
    character.sdmb_stats = ['CHA']
    dialog = StatsDialog(character)
    dialog.dc_checks['INT'].setChecked(False)
    dialog.sab_checks['CHA'].setChecked(False)
    dialog.sdmb_checks['CHA'].setChecked(False)
    dialog.get_data()
    assert character.dc_stats == []
    assert character.sab_stats == []
    assert character.sdmb_stats == []

def test_stats_dialog_sdmb_checkboxes_prefill_and_round_trip(character, qapp):
    # the Spell Damage Bonus set gets its own checkbox row: pre-filled from the sheet,
    # and get_data reads the checked boxes back in ABILITY_SCORES order (INT before CHA)
    character.sdmb_stats = ['CHA']
    dialog = StatsDialog(character)
    assert dialog.sdmb_checks['CHA'].isChecked()
    assert not dialog.sdmb_checks['INT'].isChecked()
    dialog.sdmb_checks['INT'].setChecked(True)
    dialog.get_data()
    assert character.sdmb_stats == ['INT', 'CHA']

# --- the Edit Character dialog: the spinboxes carry every value a hand-edited sheet can
# --- hold (the 7e1f7c3 bug class, the stats-dialog instance). The file layer accepts any
# --- integer for the stat keys and the model gives out-of-range values real meaning, but
# --- the spinboxes kept a 0-999999 range: a hand-edited sheet opened fine and then got the
# --- value silently rewritten the moment ANY field was edited and accepted (get_data's
# --- delta math applies the clamped spinbox value). Both ends of the range are pinned.

def test_stats_dialog_displays_and_carries_out_of_range_stats(character, qapp):
    # regression pin: MAXHP 2000000 and SPEED 9999999 are values the file layer accepts and
    # the model carries (HP clamps to MAXHP, a Long Rest restores to it); the old 999999 cap
    # displayed them as 999999 and rewrote them on any edit
    character.stats['MAXHP'] = 2000000
    character.cstats['MAXHP'] = 2000000
    character.stats['SPEED'] = 9999999
    character.cstats['SPEED'] = 9999999
    dialog = StatsDialog(character)
    assert dialog.maxhp.value() == 2000000  # displayed, not clamped
    assert dialog.speed.value() == 9999999
    dialog.get_data()  # the edit flow's apply
    assert character.stats['MAXHP'] == 2000000 and character.cstats['MAXHP'] == 2000000
    assert character.stats['SPEED'] == 9999999 and character.cstats['SPEED'] == 9999999

def test_stats_dialog_displays_and_carries_negative_stats(character, qapp):
    # the minimum side of the same pin: a negative score is not meaningful 5e, but the file
    # layer accepts it, the model carries and displays it (statmod computes it,
    # refresh_displays paints 'STR: -5 (-8)'), and the old minimum=0 silently rewrote it to
    # 0 on any edit - the same silent-clamp shape as the top end
    character.stats['STR'] = -5
    character.cstats['STR'] = -5
    character.stats['SPEED'] = -5
    character.cstats['SPEED'] = -5
    dialog = StatsDialog(character)
    assert dialog.abscores['STR'].value() == -5
    assert dialog.speed.value() == -5
    dialog.get_data()
    assert character.stats['STR'] == -5 and character.cstats['STR'] == -5
    assert character.stats['SPEED'] == -5 and character.cstats['SPEED'] == -5

# --- the info popup: bounded and scrollable for very long descriptions ---

def test_popup_spawn_bounds_a_very_long_description(qapp):
    # the longest 5e.tools spell description is ~3900 characters: a long popup
    # spawns at the cap - 85% of the screen for a parentless popup -
    # with the scrollbar engaging there, while the maximum stays unbounded so
    # the reader can drag the popup taller to read the rest
    tall = 'A reasonably long line of spell description text here.\n' * 200
    dialog = PopupDialog('Long Description', tall)
    screen = QApplication.primaryScreen().availableGeometry()
    cap = int(0.85 * screen.height())
    dialog.show()
    for _ in range(5):
        qapp.processEvents()
    assert dialog.height() == cap
    assert dialog.width() == min(dialog.sizeHint().width(), min(700, max(320, screen.width()-80)))
    scroll = dialog.findChildren(QScrollArea)[0]
    assert scroll.verticalScrollBar().isVisible()  # long text scrolls at the cap
    assert dialog.maximumSize().height() > 100000  # growth is unbounded
    assert scroll.widget().text() == tall


def test_popup_medium_description_opens_tall_enough_to_show_it_all(qapp):
    # medium text must not scroll: the spawn is the measured content height, and
    # the size hint wins over the floor when it is the larger of the two
    medium = 'A reasonably long line of spell description text here.\n' * 8
    dialog = PopupDialog('Medium Description', medium)
    screen = QApplication.primaryScreen().availableGeometry()
    dialog.show()
    for _ in range(5):
        qapp.processEvents()
    assert dialog.height() < int(0.85 * screen.height())
    scroll = dialog.findChildren(QScrollArea)[0]
    assert not scroll.verticalScrollBar().isVisible()


def test_popup_dialog_stays_compact_for_short_text(qapp):
    # the caps must not inflate short popups: the dialog opens at its size hint
    dialog = PopupDialog('Short Description', 'A short description.')
    assert dialog.width() == dialog.sizeHint().width()
    assert dialog.height() == dialog.sizeHint().height()


def test_popup_spawn_height_tracks_the_sheet_window(loaded_character, qapp):
    # the spawn height follows 85% of the sheet window's current
    # height - evaluated when the popup opens
    c = loaded_character
    c.gui.resize(800, 800)
    tall = 'A reasonably long line of spell description text here.\n' * 200
    dialog = PopupDialog('Long Description', tall, parent=c.gui)
    dialog.show()
    for _ in range(5):
        qapp.processEvents()
    assert dialog.height() == int(0.85 * 800)
    c.gui.resize(600, 600)
    for _ in range(5):
        qapp.processEvents()
    dialog2 = PopupDialog('Long Description', tall, parent=c.gui)
    dialog2.show()
    for _ in range(5):
        qapp.processEvents()
    assert dialog2.height() == int(0.85 * 600)
    dialog.close()
    dialog2.close()


def test_popup_dialog_alignment_default_center_and_override(qapp):
    # the align parameter is additive: the default keeps every sheet-derived popup
    # centered (the pre-parameter behavior, pinned here), while a caller showing a
    # reference document (the formula help) passes AlignLeft
    centered = PopupDialog('Test', 'x')
    lefted = PopupDialog('Test', 'x', align=Qt.AlignmentFlag.AlignLeft)
    try:
        assert centered.findChildren(QLabel)[0].alignment() == Qt.AlignmentFlag.AlignCenter
        assert lefted.findChildren(QLabel)[0].alignment() == Qt.AlignmentFlag.AlignLeft
    finally:
        centered.close()
        lefted.close()

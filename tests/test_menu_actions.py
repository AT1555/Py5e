"""Tests for MainWindow's menu bar and the Ctrl+S shortcut: every action triggered
the way a user triggers it. The handlers themselves are covered by the widget and
dialog tests; these pin the wiring - the menu entry point nothing else exercises.
"""
from pathlib import Path
from unittest import mock

import pytest

from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QDialog

from character import Character


def _action(window, text):
    # find a menu action by its label across the menu bar
    for menu_action in window.menuBar().actions():
        menu = menu_action.menu()
        if menu is None:
            continue
        for action in menu.actions():
            if action.text() == text:
                return action
    raise AssertionError(f'no menu action labelled {text!r}')


@pytest.fixture
def menu_character(qapp, tmp_path):
    # a fresh sheet with a real (tmp) filepath: save/quit wiring tests must never
    # touch the bundled fixture sheets
    sheet = tmp_path / 'menu.5e'
    sheet.write_text('%%CHARACTER\nNAME=Menuy\n\n%%ATTRIBUTES\n\n%%NOTES\n.\n', encoding='utf-8')
    c = Character('TEST')
    try:
        c.load(str(sheet))
        qapp.processEvents()
        yield c
    finally:
        if c.gui is not None:
            c.gui.is_clean = True
            c.gui.close()
        qapp.processEvents()


@pytest.fixture
def shown_character(qapp):
    # a blank Character WITH its MainWindow built: the bare character fixture has
    # gui=None (the window is built by show()/load()), and menu tests need it
    c = Character('TEST')
    try:
        c.show()
        qapp.processEvents()
        yield c
    finally:
        if c.gui is not None:
            c.gui.is_clean = True
            c.gui.close()
        qapp.processEvents()


# --- File ---

def test_file_save_action_writes_the_sheet(menu_character, qapp):
    c = menu_character
    c.notes = 'saved from the menu'
    _action(c.gui, 'Save').trigger()
    assert 'saved from the menu' in Path(c.filepath).read_text(encoding='utf-8')
    assert c.gui.is_clean  # Character.save cleans on a successful write


def test_file_quit_action_closes_a_clean_sheet(menu_character, qapp):
    c = menu_character
    assert c.gui.is_clean  # a freshly loaded sheet is unmodified
    _action(c.gui, 'Quit').trigger()
    assert c.gui.isHidden()


def test_save_and_quit_action_writes_then_closes(menu_character, qapp):
    c = menu_character
    c.notes = 'quitted after saving'
    _action(c.gui, 'Save and Quit').trigger()
    assert 'quitted after saving' in Path(c.filepath).read_text(encoding='utf-8')
    assert c.gui.isHidden()


def test_save_as_action_writes_the_chosen_path(menu_character, tmp_path, qapp):
    c = menu_character
    target = tmp_path / 'copy.5e'
    with mock.patch('gui.main_window.QFileDialog.getSaveFileName', return_value=(str(target), '')):
        _action(c.gui, 'Save As...').trigger()
    assert target.exists()
    assert 'Menuy' in target.read_text(encoding='utf-8')  # the sheet's name, in the current TOML format


def test_ctrl_s_shortcut_is_wired_to_save(menu_character, qapp):
    # the shortcut the README promises: exactly one Ctrl+S on the window, and
    # activating it runs the same save path as File > Save
    c = menu_character
    shortcuts = [s for s in c.gui.findChildren(QShortcut) if s.key().toString() == 'Ctrl+S']
    assert len(shortcuts) == 1, 'the window must carry exactly one Ctrl+S shortcut'
    c.notes = 'saved by the keyboard'
    shortcuts[0].activated.emit()
    qapp.processEvents()
    assert 'saved by the keyboard' in Path(c.filepath).read_text(encoding='utf-8')
    assert c.gui.is_clean


# --- Rest ---

def test_rest_menu_actions_route_to_the_model(menu_character, qapp):
    # the wiring: each menu entry hands its rest type to Character.rest (the rest
    # rules themselves are pinned by the model-layer tests)
    c = menu_character
    calls = []
    with mock.patch.object(c, 'rest', side_effect=lambda t: calls.append(t)):
        _action(c.gui, 'Short Rest').trigger()
        _action(c.gui, 'Long Rest').trigger()
        _action(c.gui, 'Next Day').trigger()
    assert calls == ['SR', 'LR', 'DAY']


def test_long_rest_menu_action_restores_hit_points(loaded_character, qapp):
    # end to end: the menu action drives the model's rest rules - HP back to the
    # current (modified) max, temp HP cleared
    c = loaded_character
    c.stats['HP'] = 10
    c.stats['TEMPHP'] = 3
    _action(c.gui, 'Long Rest').trigger()
    assert c.stats['HP'] == c.cstats['MAXHP']
    assert c.stats['TEMPHP'] == 0


# --- Add ---

def _stub_dialog_class(data):
    # stands in for an entity dialog: exec() accepts, get_data() returns the canned
    # result the real dialog would produce
    class _Stub:
        def __init__(self, *args, **kwargs):
            pass
        def exec(self):
            return QDialog.DialogCode.Accepted
        def get_data(self):
            return dict(data)
    return _Stub


_ADD_CASES = [
    # (menu label, dialog patch target, canned get_data, list attribute, expected name)
    ('Ability...', 'gui.main_window.AbilityDialog',
     {'name': 'Heroic Fortune', 'max': '3', 'rest': 'LR', 'spellslot': False, 'text': ''},
     'abilitylist', 'Heroic Fortune'),
    ('Equipment...', 'gui.main_window.EquipDialog',
     {'name': 'Longsword', 'type': 'weapon', 'mods': ['STR:+1'], 'text': ''},
     'equiplist', 'Longsword'),
    ('Feature...', 'gui.main_window.FeatureDialog',
     {'name': 'Lucky', 'mods': [], 'text': ''},
     'featurelist', 'Lucky'),
    ('Item...', 'gui.main_window.ItemDialog',
     {'name': 'Rope', 'quantity': 1, 'text': ''},
     'inventorylist', 'Rope'),
    ('Spell...', 'gui.main_window.SpellDialog',
     {'name': 'Magic Missile', 'lookup': '0', 'level': 1, 'text': ''},
     None, 'Magic Missile'),  # spells live in spellbookdict by level, not a list
]

@pytest.mark.parametrize('label,target,data,attr,expected', _ADD_CASES)
def test_add_menu_actions_create_the_entities(shown_character, label, target, data, attr, expected, qapp):
    c = shown_character
    with mock.patch(target, new=_stub_dialog_class(data)):
        _action(c.gui, label).trigger()
    qapp.processEvents()
    if attr is None:
        added = c.spellbookdict['1']  # level 1 from the canned data
    else:
        added = getattr(c, attr)
    assert [e.name for e in added] == [expected]
    assert added[-1].gui is not None  # the handler shows the new widget ([-1].show())
    assert not c.gui.is_clean  # an addition is saved data: dirty-marked


def test_new_feature_cascades_while_the_other_adds_dirty_mark(shown_character, qapp):
    # the handlers' endings differ, and the difference is deliberate: Feature ends in
    # update() (its mods change derived state), the other four end in mark_dirty()
    # (saved data only). A feature that ends dirty-marked, or an ability that ends in
    # a cascade, would both be caught here.
    c = shown_character
    with mock.patch('gui.main_window.FeatureDialog',
                    new=_stub_dialog_class({'name': 'Tough', 'mods': ['MAXHP:+5'], 'text': ''})), \
         mock.patch.object(c, 'update', wraps=c.update) as upd, \
         mock.patch.object(c, 'mark_dirty', wraps=c.mark_dirty) as dirty:
        _action(c.gui, 'Feature...').trigger()
    upd.assert_called_once()
    dirty.assert_not_called()
    with mock.patch('gui.main_window.AbilityDialog',
                    new=_stub_dialog_class({'name': 'Heroic Fortune', 'max': '3', 'rest': 'LR', 'spellslot': False, 'text': ''})), \
         mock.patch.object(c, 'update', wraps=c.update) as upd2, \
         mock.patch.object(c, 'mark_dirty', wraps=c.mark_dirty) as dirty2:
        _action(c.gui, 'Ability...').trigger()
    dirty2.assert_called_once()
    upd2.assert_not_called()


# --- Edit ---

def test_edit_character_action_applies_the_dialog(shown_character, qapp):
    c = shown_character
    class _Stub:
        def __init__(self, c):
            self.c = c
        def exec(self):
            return QDialog.DialogCode.Accepted
        def get_data(self):  # the real dialog applies the edits to the model itself
            self.c.name = 'Renamed by the menu'
    with mock.patch('gui.main_window.StatsDialog', new=_Stub):
        _action(c.gui, 'Character...').trigger()
    assert c.name == 'Renamed by the menu'


def test_edit_custom_skills_action_applies_the_dialog(shown_character, qapp):
    c = shown_character
    class _Stub:
        def __init__(self, c):
            self.c = c
        def exec(self):
            return QDialog.DialogCode.Accepted
        def get_data(self):  # the real dialog rebuilds the skill namespace and cascades
            self.c.custom_skills = [['Spellcraft', 'INT']]
            self.c.rebuild_skill_list()
            self.c.gui.mainPage.rebuild_stats_display()
            self.c.update()
    with mock.patch('gui.main_window.CustomSkillsDialog', new=_Stub):
        _action(c.gui, 'Custom Skills...').trigger()
    assert c.custom_skills == [['Spellcraft', 'INT']]
    assert 'Spellcraft' in [skill[0] for skill in c.allskills]
    assert 'Spellcraft' in c.gui.mainPage.displayStats  # the column grew a row for it
    assert not c.gui.is_clean  # the cascade dirty-marked the sheet


def test_edit_colors_action_applies_the_dialog(shown_character, qapp):
    c = shown_character
    class _Stub:
        def __init__(self, c):
            self.c = c
        def exec(self):
            return QDialog.DialogCode.Accepted
        def get_data(self):  # the real dialog applies the picks and marks dirty
            self.c.color = [10, 20, 30]
            self.c.fontcolor = [200, 100, 50]
            self.c.mark_dirty()
    with mock.patch('gui.main_window.ColorDialog', new=_Stub):
        _action(c.gui, 'Colors...').trigger()
    assert c.color == [10, 20, 30]
    assert c.fontcolor == [200, 100, 50]
    assert not c.gui.is_clean


def test_edit_remove_action_shows_the_reminder(shown_character, qapp):
    c = shown_character
    _action(c.gui, 'Remove...').trigger()
    first = c.gui.removedialog
    assert first is not None
    assert first.isVisible()
    _action(c.gui, 'Remove...').trigger()
    assert c.gui.removedialog is first  # reused, not stacked: one popup ever
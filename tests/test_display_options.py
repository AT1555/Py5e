"""Tests for the Display menu and the ability/skills display options.

Covers the menu reorganization (Font.../Colors... moved out of Edit into the new
Display menu), the two display modes - 'flat' (every skill in one list, each
line naming the ability score that drives it) and 'grouped' (each skill filed
under its ability score's own line) - the Display Options dialog that switches
between them, and the per-sheet persistence of the choice.
"""
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame

from character import Character
from gui.main_window import DisplayDialog
from utilities import ABILITY_SCORES


def _action(window, text):
    # find a menu action by its label across the menu bar (the same helper
    # test_menu_actions.py uses: the wiring is what matters, not the menu object)
    for menu_action in window.menuBar().actions():
        menu = menu_action.menu()
        if menu is None:
            continue
        for action in menu.actions():
            if action.text() == text:
                return action
    raise AssertionError(f'no menu action labelled {text!r}')


# --- menu organization --------------------------------------------------------

def test_font_and_colors_live_in_the_display_menu(character, qapp):
    # the move: Font... and Colors... left the Edit menu for the new Display
    # menu; Edit keeps only the character-level entries
    c = character
    c.show()
    qapp.processEvents()
    menus = {a.menu().title(): [x.text() for x in a.menu().actions()]
             for a in c.gui.menuBar().actions()}
    assert menus['Display'] == ['Font...', 'Colors...', 'Display Options...']
    assert menus['Edit'] == ['Character...', 'Remove...']


def test_display_options_action_opens_the_dialog(character, qapp):
    c = character
    c.show()
    class _Stub:
        def __init__(self, c):
            self.c = c
        def exec(self):
            return QDialog.DialogCode.Accepted
        def get_data(self):  # the real dialog applies the mode and marks dirty itself
            self.c.skill_display = 'grouped'
            self.c.mark_dirty()
    with mock.patch('gui.main_window.DisplayDialog', new=_Stub):
        _action(c.gui, 'Display Options...').trigger()
    qapp.processEvents()
    assert c.skill_display == 'grouped'
    assert not c.gui.is_clean


# --- flat view: every skill names the ability that drives it -------------------

def test_flat_skills_name_their_ability(character, qapp):
    c = character
    c.show()
    c.cstats['STR'] += 6  # STR 16: the bonus (and its source) track the modified score
    c.update()
    stats = c.gui.mainPage.displayStats
    assert stats['Athletics'].text() == 'Athletics: +3 (STR)'
    assert stats['Stealth'].text() == 'Stealth: +0 (DEX)'
    assert stats['Perception (P)'].text() == 'Perception (P): 10 (WIS)'


def test_flat_annotations_survive_proficiency_and_expertise(character, qapp):
    c = character
    c.show()
    c.cstats['PRO'] = 2
    c.skills = ['Athletics']
    c.update()
    assert c.gui.mainPage.displayStats['Athletics'].text() == '*Athletics: +2 (STR)'
    c.experts = ['Athletics']
    c.update()
    assert c.gui.mainPage.displayStats['Athletics'].text() == '**Athletics: +4 (STR)'


# --- grouped view: skills filed under their ability ---------------------------

def test_grouped_view_files_skills_under_their_ability(character, qapp):
    c = character
    c.show()
    c.cstats['STR'] += 6
    c.skills = ['Athletics']
    c.skill_display = 'grouped'
    c.gui.mainPage.rebuild_stats_display()
    c.update()
    stats = c.gui.mainPage.displayStats
    assert stats['STR'].text() == 'STR: 16 (+3) (+3)'  # the header keeps its own line
    assert stats['Athletics'].text() == '*Athletics: +3'  # plain: the header names the ability
    # the column order: proficiency, then each ability with its skills nested beneath
    layout = c.gui.mainPage.cStatsLayout
    by_key = {id(w): k for k, w in stats.items()}
    current = None
    seen = {}
    for i in range(layout.count()):
        widget = layout.itemAt(i).widget()
        key = by_key.get(id(widget)) if widget is not None else None
        if key is None:
            continue  # a separator line or the trailing stretch
        if key in ABILITY_SCORES:
            current = key
            seen[current] = []
        elif current is not None:
            seen[current].append(key)  # a skill under the ability seen above (Proficiency precedes any ability)
    assert seen == {stat: [s[0] for s in c.allskills if s[1] == stat] for stat in ABILITY_SCORES}
    # the skill lines are right-aligned, exactly like the flat view's
    assert stats['Athletics'].alignment() == Qt.AlignmentFlag.AlignRight


def test_grouped_separators_follow_the_bottom_rule(character, qapp):
    # the universal rule: an ability with dependent skills gets a bottom
    # separator beneath its header (the skills hang beneath it); an ability
    # with none gets none - the next header's top line is the one sitting
    # below it, so separators never sit adjacent
    c = character
    c.show()
    c.skill_display = 'grouped'
    c.gui.mainPage.rebuild_stats_display()
    layout = c.gui.mainPage.cStatsLayout
    widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
    stats = c.gui.mainPage.displayStats
    def is_line(widget):
        return isinstance(widget, QFrame) and widget.frameShape() == QFrame.HLine
    by_key = {id(w): k for k, w in stats.items()}
    for stat in ABILITY_SCORES:
        i = widgets.index(stats[stat])
        drives_skills = any(skill[1] == stat for skill in c.allskills)
        assert is_line(widgets[i - 1]), f'{stat} has no separator above it'
        assert is_line(widgets[i + 1]), f'{stat} has no separator below it'
        below = by_key.get(id(widgets[i + 2]))
        if drives_skills:
            # the bottom separator hugs the header: a skill label follows it
            assert below is not None and below not in ABILITY_SCORES, \
                f'{stat}: a skill must follow its bottom separator'
        else:
            # no bottom separator of its own: the line below the header is the
            # next group's top, and the next header follows it
            assert below in ABILITY_SCORES, \
                f"{stat}: the line below a skill-less header must be the next header's top"
    for before, after in zip(widgets, widgets[1:], strict=False):
        assert not (is_line(before) and is_line(after)), 'two separator lines sit adjacent'


def test_toggling_back_to_flat_restores_the_annotations(character, qapp):
    c = character
    c.show()
    c.cstats['STR'] += 6
    c.skill_display = 'grouped'
    c.gui.mainPage.rebuild_stats_display()
    c.update()
    assert c.gui.mainPage.displayStats['Athletics'].text() == 'Athletics: +3'
    c.skill_display = 'flat'
    c.gui.mainPage.rebuild_stats_display()
    c.update()
    assert c.gui.mainPage.displayStats['Athletics'].text() == 'Athletics: +3 (STR)'


# --- the Display Options dialog ------------------------------------------------

def test_display_dialog_prefills_the_current_mode(loaded_character, qapp):
    c = loaded_character
    assert DisplayDialog(c).mode.currentData() == 'flat'
    c.skill_display = 'grouped'
    assert DisplayDialog(c).mode.currentData() == 'grouped'


def test_display_dialog_apply_rebuilds_and_dirty_marks(loaded_character, qapp):
    c = loaded_character
    dialog = DisplayDialog(c)
    dialog.mode.setCurrentIndex(dialog.mode.findData('grouped'))
    with mock.patch.object(c.gui.mainPage, 'rebuild_stats_display') as rebuild, \
            mock.patch.object(c, 'update') as cascade:
        dialog.get_data()
    assert c.skill_display == 'grouped'
    rebuild.assert_called_once()  # the column repaints in the new mode at once
    cascade.assert_not_called()  # saved data only: the font-size ending, not a cascade
    assert not c.gui.is_clean  # the mode is saved data: the sheet must be saved to keep it


def test_display_dialog_ok_without_a_change_is_a_noop(loaded_character, qapp):
    c = loaded_character
    dialog = DisplayDialog(c)  # prefilled flat, the sheet's current mode
    dialog.get_data()
    assert c.skill_display == 'flat'
    assert c.gui.is_clean  # nothing changed: no rebuild, no dirty mark


def test_switching_modes_paints_the_column_immediately(loaded_character, qapp):
    # regression: the rebuild builds fresh labels holding '?' placeholders, and
    # nothing repainted them, so after a mode switch the whole column read as
    # question marks until some unrelated cascade (an ability score change, a
    # rest) happened to refresh the displays
    c = loaded_character
    dialog = DisplayDialog(c)
    dialog.mode.setCurrentIndex(dialog.mode.findData('grouped'))
    dialog.get_data()
    qapp.processEvents()
    for key, widget in c.gui.mainPage.displayStats.items():
        assert '?' not in widget.text(), f'{key} was left unpainted'


# --- persistence: the choice travels with the sheet ---------------------------

def test_a_fresh_sheet_defaults_to_the_flat_view(character):
    assert character.skill_display == 'flat'


def test_a_legacy_sheet_defaults_to_the_flat_view(loaded_character, qapp):
    # the legacy format never carries the key: the consumer's default applies
    assert loaded_character.skill_display == 'flat'


def test_the_display_mode_survives_save_and_load(loaded_character, tmp_path, qapp):
    c = loaded_character
    c.skill_display = 'grouped'
    out = tmp_path / 'grouped.5e'
    c.save(str(out))
    assert 'skill_display' in out.read_text(encoding='utf-8')  # always written
    fresh = Character('TEST')
    try:
        fresh.load(str(out))
        qapp.processEvents()
        assert fresh.skill_display == 'grouped'
        # the loaded sheet opens in the grouped layout: the column's flat-mode
        # 'Skills:' header is gone (displayStats holds only the column's labels;
        # the separator frames are not in it)
        texts = [w.text() for w in fresh.gui.mainPage.displayStats.values()]
        assert 'Skills:' not in texts
        # every ability score heads its own group (and nothing else starts like one)
        assert sum(1 for text in texts if any(text.startswith(stat + ': ') for stat in ABILITY_SCORES)) == len(ABILITY_SCORES)
    finally:
        fresh.gui.close()
        qapp.processEvents()

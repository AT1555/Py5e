"""Tests for the Display menu and the Display Options dialog.

Covers the menu reorganization (Colors... moved out of Edit into the new Display
menu), the two skill display modes - 'flat' (every skill in one list, each line
naming the ability score that drives it) and 'grouped' (each skill filed under
its ability score's own line) - the font size the dialog also carries, and the
per-sheet persistence of both choices.
"""
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QFrame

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
    # the move: Colors... left the Edit menu for the new Display menu (the font
    # size moved further still, into the Display Options dialog); Edit keeps
    # only the character-level entries
    c = character
    c.show()
    qapp.processEvents()
    menus = {a.menu().title(): [x.text() for x in a.menu().actions()]
             for a in c.gui.menuBar().actions()}
    assert menus['Display'] == ['Colors...', 'Display Options...']
    assert menus['Edit'] == ['Character...', 'Custom Skills...', 'Remove...']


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


# --- the font size in the dialog ------------------------------------------------

def test_display_dialog_prefills_the_font_size(loaded_character, qapp):
    c = loaded_character
    dialog = DisplayDialog(c)
    assert dialog.fontsize.value() == c.fontsize


def test_display_dialog_font_change_applies_and_dirty_marks(loaded_character, qapp):
    c = loaded_character
    old_font = QApplication.font()  # app-wide mutation: restore it so later tests see the default metrics
    try:
        dialog = DisplayDialog(c)
        dialog.fontsize.setValue(18)
        dialog.get_data()
        assert QApplication.font().pointSize() == 18  # the app-wide font followed the sheet
        assert c.fontsize == 18
        assert not c.gui.is_clean  # fontsize is saved data: the sheet is dirty now
    finally:
        QApplication.setFont(old_font)


def test_display_dialog_font_only_change_leaves_the_mode_alone(loaded_character, qapp):
    # the two fields apply independently: a font-only change must not touch the
    # display mode (or rebuild the column)
    c = loaded_character
    c.skill_display = 'grouped'
    old_font = QApplication.font()
    try:
        dialog = DisplayDialog(c)  # prefills grouped
        dialog.fontsize.setValue(18)
        with mock.patch.object(c.gui.mainPage, 'rebuild_stats_display') as rebuild:
            dialog.get_data()
        assert c.skill_display == 'grouped'
        rebuild.assert_not_called()
    finally:
        QApplication.setFont(old_font)


# --- the top bar and the square buttons follow a font change -------------------

def test_set_font_leaves_the_top_bar_at_the_new_font(loaded_character, qapp):
    # regression: the themed stylesheet pins an explicit font on every widget it
    # polishes - the menu bar, its dropdowns, and the tab bar included - so
    # QApplication.setFont does not reach them: they keep rendering the previous
    # size until some later full re-polish happens. set_font now sets them
    # explicitly; this pins the contract with no theme re-application to mask
    # the gap (the font-change dialog applies the theme afterwards, but the top
    # bar must not depend on that)
    c = loaded_character
    old_font = QApplication.font()
    try:
        c.gui.set_font(18)
        assert c.gui.menuBar().font().pointSize() == 18
        for action in c.gui.menuBar().actions():
            menu = action.menu()
            if menu is not None:
                assert menu.font().pointSize() == 18, 'a dropdown kept the old font'
        assert c.gui.tabs.tabBar().font().pointSize() == 18
    finally:
        QApplication.setFont(old_font)


def test_dialog_font_change_leaves_the_menu_bar_at_the_new_font(loaded_character, qapp):
    # regression: set_font applies the new font to the menu bar, but the dialog
    # then re-applies the theme, and that re-polish resets the menu bar's font
    # to its construction-time size - QStyleSheetStyle re-resolves the menu bar
    # from the style while the dropdowns and the tab bar keep the explicit font.
    # The titles would stay at the old size (the dropdowns, opened fresh, would
    # not). The dialog must re-apply the top-bar font after the rescale
    c = loaded_character
    old_font = QApplication.font()
    try:
        dialog = DisplayDialog(c)
        dialog.fontsize.setValue(18)
        dialog.get_data()
        assert c.gui.menuBar().font().pointSize() == 18, 'the theme rescale reset the menu bar font'
        for action in c.gui.menuBar().actions():
            menu = action.menu()
            if menu is not None:
                assert menu.font().pointSize() == 18, 'a dropdown kept the old font'
        assert c.gui.tabs.tabBar().font().pointSize() == 18
    finally:
        QApplication.setFont(old_font)


def test_menu_bar_keeps_a_fusion_base_style(loaded_character, qapp):
    # the Windows default style paints menu bar titles frozen at the font the
    # app started with - a fresh bar with the app font at 20pt still paints 10pt
    # titles (probe-verified on real hardware) - and only the base style's text
    # path fixes it, so the bar carries a Fusion style: it draws the titles from
    # the live font while the themed palette keeps the colors. setStyle takes no
    # ownership of what it is given, so the window must hold the style instance:
    # a collected style leaves the bar painting through a freed style
    c = loaded_character
    assert c.gui.menuBar().testAttribute(Qt.WidgetAttribute.WA_SetStyle), \
        'the menu bar has no style of its own'
    assert c.gui._menu_bar_style.objectName() == 'fusion'


def test_font_change_keeps_the_icon_buttons_square(loaded_character, qapp):
    # the square icon buttons carry a fixed pixel width - their height at
    # creation - so a font-size change that grows their height leaves them
    # un-square unless the widths are recomputed against the final heights
    # (after the theme rescale: the stylesheet's scaled paddings are part of
    # the height they are measured against). The backpack's quantity field is
    # width-pinned the same way, at five times the height
    c = loaded_character
    old_font = QApplication.font()
    try:
        dialog = DisplayDialog(c)
        dialog.fontsize.setValue(20)
        dialog.get_data()
        qapp.processEvents()
        squares = [e.gui.toggleButton for e in c.equiplist]
        squares += [a.gui.unuseButton for a in c.abilitylist]
        squares += [a.gui.useButton for a in c.abilitylist if not a.spellslot]
        squares += [s.gui.toggleButton for level in c.spellbookdict for s in c.spellbookdict[level]]
        assert squares  # the fixture sheet must actually carry the buttons
        for button in squares:
            assert button.width() == button.sizeHint().height(), 'an icon button went un-square'
        for item in c.inventorylist:
            assert item.gui.quantity.width() == item.gui.quantity.sizeHint().height() * 5, \
                'the quantity field lost its width proportion'
    finally:
        QApplication.setFont(old_font)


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

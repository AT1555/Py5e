"""The unsaved-changes lifecycle: dirtying, cleaning, and closing.

Any action that changes saved data must mark the sheet modified ('*' in the
title bar and a prompt on close), including the quick actions that change state
without opening a dialog: spell prepared toggles, item quantity edits, and
typing in Notes. These used to change state silently, so closing the window
discarded them without a prompt.

The rest of this file covers the other half of the lifecycle: a successful save
must mark the sheet clean at the model layer (so every save path can close
without a prompt, and a failed save stays dirty), a failed write must be reported
on every save path (Save Failed dialog + crashlog, never an unhandled exception),
and closing a modified sheet offers Save / Discard / Cancel instead of a bare
confirmation.
"""
import pytest


def test_loaded_sheet_starts_clean(loaded_character):
    assert loaded_character.gui.is_clean is True
    assert not loaded_character.gui.windowTitle().startswith('*')


def test_spell_prep_toggle_marks_dirty(loaded_character):
    c = loaded_character
    spell = c.spellbookdict['0'][0]
    spell.toggle()
    assert c.gui.is_clean is False
    assert c.gui.windowTitle().startswith('*')


def test_item_quantity_change_marks_dirty(loaded_character):
    c = loaded_character
    item = c.inventorylist[1]
    item.gui.quantity.setValue(item.quantity + 1)  # fires valueChanged -> change_value
    assert c.gui.is_clean is False
    assert item.quantity == c.inventorylist[1].quantity


def test_notes_edit_marks_dirty(loaded_character):
    c = loaded_character
    c.gui.notesPage.notes.setText('typed something')
    assert c.gui.is_clean is False
    assert c.gui.windowTitle().startswith('*')


def test_notes_edit_syncs_the_model(loaded_character):
    #the model is the source of truth for save(): typing must update c.notes, not just the widget
    c = loaded_character
    c.gui.notesPage.notes.setText('typed something')
    assert c.notes == 'typed something'


def test_save_marks_the_sheet_clean_at_the_model_layer(loaded_character, tmp_path):
    # a change dirties the sheet...
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    assert c.gui.is_clean is False
    # ...and any successful save cleans it - including a model-level save that
    # bypasses the window's save handlers (which used to have to re-clean the flag)
    c.save(str(tmp_path / 'cleaned.5e'))
    assert c.gui.is_clean is True
    assert not c.gui.windowTitle().startswith('*')
    # a clean sheet closes without asking for confirmation
    prompts = []
    c.gui.ask_to_quit = lambda: prompts.append(True)
    c.gui.close()
    assert prompts == []


def test_mark_clean_flips_the_flag_and_leaves_the_title_to_callers(loaded_character):
    #the API the save and load paths clean through: the flag is mark_clean's, the
    #title is the callers' (both production call sites retitle on the line before)
    c = loaded_character
    c.spellbookdict['0'][0].toggle()  #dirty: '*' in the title
    assert c.gui.is_clean is False and c.gui.windowTitle().startswith('*')
    c.gui.mark_clean()
    assert c.gui.is_clean is True  #the flag flips...
    assert c.gui.windowTitle().startswith('*')  #...the title stays the caller's business


def test_failed_save_leaves_the_sheet_dirty(loaded_character, tmp_path):
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    assert c.gui.is_clean is False
    with pytest.raises(OSError):
        c.save(str(tmp_path / 'no_such_dir' / 'out.5e'))
    # the write failed: the sheet must still be marked modified, with its old path and title intact
    assert c.gui.is_clean is False
    assert c.gui.windowTitle().startswith('*')
    assert c.filepath.endswith('TestCharacter_legacy.5e')


# ---------------- Save / Discard / Cancel quit dialog ----------------

def test_quit_dialog_offers_save_discard_cancel(loaded_character, tmp_path, monkeypatch):
    import gui.main_window as main_window_module
    from PySide6.QtWidgets import QMessageBox
    c = loaded_character
    c.spellbookdict['0'][0].toggle()  # dirty the sheet
    assert c.gui.is_clean is False

    # Cancel: nothing happens; the sheet stays open and modified
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Cancel)
    assert c.gui.ask_to_quit() is False
    assert c.gui.is_clean is False

    # Discard Changes: closing proceeds
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Discard)
    assert c.gui.ask_to_quit() is True

    # Save: the sheet is written (redirected to tmp) and cleaned, so closing proceeds
    c.filepath = str(tmp_path / 'saved_on_exit.5e')
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Save)
    assert c.gui.ask_to_quit() is True
    assert c.gui.is_clean is True


def test_quit_dialog_cancelled_save_as_keeps_sheet_open(loaded_character, monkeypatch):
    import gui.main_window as main_window_module
    from PySide6.QtWidgets import QMessageBox
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    c.filepath = None  # a never-saved sheet: Save routes through the Save As dialog
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Save)
    monkeypatch.setattr(main_window_module.QFileDialog, 'getSaveFileName', lambda *a, **k: ('', ''))  # user cancels
    assert c.gui.ask_to_quit() is False
    assert c.gui.is_clean is False  # still dirty: the window must stay open


def test_quit_dialog_failed_save_keeps_sheet_open(loaded_character, monkeypatch):
    # the failed write is handled inside the window's save path (_save); ask_to_quit
    # only has to honor the result (the sheet stays dirty, the window open)
    import gui.main_window as main_window_module
    from PySide6.QtWidgets import QMessageBox
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Save)
    critical=[]
    monkeypatch.setattr(main_window_module.QMessageBox, 'critical', lambda *a, **k: critical.append(a))  # no modal in headless tests
    monkeypatch.setattr(main_window_module, 'write_crash', lambda *a, **k: None)
    def boom(*args):
        raise OSError('disk full')
    monkeypatch.setattr(c, 'save', boom)
    assert c.gui.ask_to_quit() is False
    assert c.gui.is_clean is False  # the sheet stays open and modified
    assert len(critical)==1 and critical[0][1]=='Save Failed'  # the failure is reported, not raised

# ---------------- a failed write is reported on every save path ----------------
#
# File > Save, Ctrl+S, Save As..., and Save and Quit all route through _save, which
# catches the write failure (disk full, locked file, bad path), records it in the
# crashlog, and shows the Save Failed dialog - the handling ask_to_quit used to carry
# alone. The sheet stays marked modified in every case, so closing still confirms.

def test_save_reports_a_failed_write_and_keeps_the_sheet_dirty(loaded_character, monkeypatch):
    import gui.main_window as main_window_module
    c = loaded_character
    c.spellbookdict['0'][0].toggle()  # dirty the sheet
    critical=[]
    monkeypatch.setattr(main_window_module.QMessageBox, 'critical', lambda *a: critical.append(a))
    crashes=[]
    monkeypatch.setattr(main_window_module, 'write_crash', lambda *a: crashes.append(a))
    def boom(*args):
        raise OSError('disk full')
    monkeypatch.setattr(c, 'save', boom)
    c.gui.save()  # must not raise: the failure is reported, not thrown into Qt's slot machinery
    assert len(critical)==1 and critical[0][1]=='Save Failed'
    assert len(crashes)==1 and crashes[0][0]=='save failed'
    assert c.gui.is_clean is False  # the sheet stays open and modified
    assert c.gui.windowTitle().startswith('*')
    assert c.filepath.endswith('TestCharacter_legacy.5e')  # the old path is intact

def test_save_as_reports_a_failed_write(loaded_character, monkeypatch):
    import gui.main_window as main_window_module
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    c.filepath=None  # a never-saved sheet: Save routes through the Save As dialog
    monkeypatch.setattr(main_window_module.QFileDialog, 'getSaveFileName', lambda *a, **k: ('out.5e', ''))
    critical=[]
    monkeypatch.setattr(main_window_module.QMessageBox, 'critical', lambda *a: critical.append(a))
    monkeypatch.setattr(main_window_module, 'write_crash', lambda *a: None)
    def boom(*args):
        raise OSError('disk full')
    monkeypatch.setattr(c, 'save', boom)
    c.gui.save()
    assert len(critical)==1 and critical[0][1]=='Save Failed'
    assert c.gui.is_clean is False

def test_save_and_quit_does_not_close_on_a_failed_save(loaded_character, monkeypatch):
    import gui.main_window as main_window_module
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    prompts=[]
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a: prompts.append(a))  # the close prompt must not fire
    monkeypatch.setattr(main_window_module.QMessageBox, 'critical', lambda *a: None)
    monkeypatch.setattr(main_window_module, 'write_crash', lambda *a: None)
    def boom(*args):
        raise OSError('disk full')
    monkeypatch.setattr(c, 'save', boom)
    c.gui.save_and_quit()  # must not raise, must not close
    assert prompts==[]  # no close happened, so no close prompt either
    assert c.gui.is_clean is False  # the sheet stays open and modified

def test_save_and_quit_closes_on_a_successful_save(loaded_character, tmp_path, monkeypatch):
    import gui.main_window as main_window_module
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    c.filepath=str(tmp_path / 'saved_on_quit.5e')
    prompts=[]
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a: prompts.append(a))
    c.gui.save_and_quit()
    assert (tmp_path / 'saved_on_quit.5e').exists()  # the sheet was written
    assert prompts==[]  # a clean sheet closes without a prompt
    assert c.gui.is_clean is True

# ---------------- the Save As dialog's proposed folder ----------------
#
# Save As... proposes the folder the sheet already lives in, so re-saving in place
# (or saving a copy beside it) never requires hunting through the dialog. A
# never-saved sheet (no filepath yet) defaults to Py5e's own folder.

def test_save_as_proposes_the_sheets_own_folder(loaded_character, monkeypatch):
    from pathlib import Path
    import gui.main_window as main_window_module
    c = loaded_character
    proposed=[]
    def fake_get_save(*args, **kwargs):
        proposed.append(args[2])  # the directory argument of getSaveFileName
        return ('', '')  # cancel: nothing is written
    monkeypatch.setattr(main_window_module.QFileDialog, 'getSaveFileName', fake_get_save)
    c.gui.save_as()
    assert proposed == [str(Path(c.filepath).parent)]  # the tests/ folder the sheet lives in
    assert c.filepath.endswith('TestCharacter_legacy.5e')  # canceling changes nothing

def test_save_as_proposes_the_app_dir_for_a_never_saved_sheet(loaded_character, monkeypatch, tmp_path):
    import gui.main_window as main_window_module
    c = loaded_character
    c.filepath = None  # a never-saved sheet
    monkeypatch.setattr(main_window_module, 'app_dir', lambda: tmp_path)
    proposed=[]
    def fake_get_save(*args, **kwargs):
        proposed.append(args[2])
        return ('', '')  # cancel: nothing is written
    monkeypatch.setattr(main_window_module.QFileDialog, 'getSaveFileName', fake_get_save)
    c.gui.save_as()
    assert proposed == [str(tmp_path)]  # Py5e's own folder


# ---------------- deletion marks the sheet modified ----------------
#
# Deleting an entity changes saved data, so the sheet must be marked modified or
# closing silently discards the deletion. Equipped equipment, features, and spells
# used to get dirty-marked only as a side effect of the c.update() cascade inside
# their delete paths; unequipped equipment, abilities, and backpack items had no
# cascade at all and lost the deletion without a prompt. Every delete now marks
# dirty explicitly.

def test_delete_unequipped_equipment_marks_dirty(loaded_character):
    c = loaded_character
    item = next(e for e in c.equiplist if not e.equipped)
    item.gui.delete()
    assert item not in c.equiplist
    assert c.gui.is_clean is False
    assert c.gui.windowTitle().startswith('*')


def test_delete_equipped_equipment_marks_dirty(loaded_character):
    c = loaded_character
    item = next(e for e in c.equiplist if e.equipped)
    item.gui.delete()
    assert item not in c.equiplist
    assert c.gui.is_clean is False


def test_delete_ability_marks_dirty(loaded_character):
    c = loaded_character
    ability = c.abilitylist[0]
    ability.gui.delete()
    assert ability not in c.abilitylist
    assert c.gui.is_clean is False
    assert c.gui.windowTitle().startswith('*')


def test_delete_backpack_item_marks_dirty(loaded_character):
    c = loaded_character
    item = c.inventorylist[1]  # skip the Gold entry
    item.gui.delete()
    assert item not in c.inventorylist
    assert c.gui.is_clean is False
    assert c.gui.windowTitle().startswith('*')


def test_delete_feature_and_spell_marks_dirty(loaded_character):
    # both dirty-mark on delete; these tests pin the contract regardless of
    # mechanism (the feature's via its update cascade, the spell's via an explicit
    # mark_dirty), so a future refactor cannot drop it silently
    c = loaded_character
    feature = c.featurelist[0]
    feature.gui.delete()
    spell = c.spellbookdict['0'][0]
    spell.gui.delete()
    assert feature not in c.featurelist
    assert spell not in c.spellbookdict['0']
    assert c.gui.is_clean is False

def test_delete_feature_cascades_once(loaded_character, monkeypatch):
    # Feature.delete used to run TWO full cascades: disable() ends with c.update(),
    # and delete() called c.update() again. The second was provably redundant - the
    # feature was already out of featurelist and its mods already stripped before the
    # first cascade ran, so AC, Jack of All Trades, skills, ability maximums, and
    # every display were already recomputed - and it doubled the deletion's refresh
    # work for nothing. One cascade is the complete post-delete refresh (the shape
    # Equipment.delete already has); this pins the count so the duplicate cannot
    # creep back.
    c = loaded_character
    feature = next(f for f in c.featurelist if len(f.mods) > 0)
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)
    feature.gui.delete()
    assert feature not in c.featurelist
    assert c.gui.is_clean is False  # the single cascade still marks the sheet modified
    assert len(calls) == 1

def test_delete_spell_marks_dirty_without_cascading(loaded_character, monkeypatch):
    # a spell contributes nothing derived from cstats, and its widget is already
    # torn down before the model delete runs (ContextWidget.delete), so the delete
    # ends with a dirty mark instead of a cascade - matching the Ability/Item/
    # unequipped-equipment delete shape. (Features and equipped equipment keep
    # their one cascade: their mods really are in cstats.)
    c = loaded_character
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)
    spell = c.spellbookdict['0'][0]
    c.gui.is_clean = True
    spell.gui.delete()
    assert spell not in c.spellbookdict['0']
    assert len(calls) == 0  # no cascade: nothing derived changed
    assert c.gui.is_clean is False  # the deletion is saved data: dirty


# ---------------- the no-op OK contract on the hold-and-apply dialogs ----------------
#
# The dialogs that hold pending values and apply them on accept (Edit Character,
# Colors) must not dirty the sheet when the OK changes nothing - the DisplayDialog
# and CustomSkillsDialog precedent. They used to cascade/dirty unconditionally: an
# accept with nothing touched put '*' in the title and made closing prompt to save.
# The comparison treats the mark lists as sets and the text lists as sorted
# contents: the dialogs rebuild them in their own canonical order (savethrows in
# ABILITY_SCORES order, skills/experts in allskills order, languages/proficiencies
# sorted), so a pure reordering is not a change the user made - but any membership
# difference is (an entry the dialog cannot display would be dropped by the apply).

def test_noop_edit_character_ok_leaves_the_sheet_clean(loaded_character):
    from gui.stats_dialog import StatsDialog
    c = loaded_character
    dialog = StatsDialog(c)
    dialog.get_data()  # an accept with nothing touched: what MainWindow runs on Accepted
    assert c.gui.is_clean is True
    assert not c.gui.windowTitle().startswith('*')
    # and nothing was normalized either: the no-op apply never runs
    assert c.savethrows == ['STR', 'CON', 'DEX']  # the file's order, not the dialog's

def test_edit_character_change_still_applies_and_marks_dirty(loaded_character):
    # the other half of the contract: a real change still applies (the spinbox
    # delta math and the cascade) and still marks the sheet modified
    from gui.stats_dialog import StatsDialog
    c = loaded_character
    maxhp_before = c.stats['MAXHP']
    cstats_before = c.cstats['MAXHP']
    dialog = StatsDialog(c)
    dialog.maxhp.setValue(maxhp_before + 5)
    dialog.get_data()
    assert c.stats['MAXHP'] == maxhp_before + 5
    assert c.cstats['MAXHP'] == cstats_before + 5  # the delta math still applies
    assert c.gui.is_clean is False

def test_edit_character_sdmb_change_applies_and_marks_dirty(loaded_character):
    # the Spell Damage Bonus set is part of the no-op comparison: checking a score
    # there is a real change - it applies and dirties. Dropping sdmb_stats from the
    # comparison would turn this accept into a silent no-op (the Finding 1 contract
    # extended to the third set)
    from gui.stats_dialog import StatsDialog
    c = loaded_character
    assert c.sdmb_stats == []  # the bundled sheet carries no configured set
    dialog = StatsDialog(c)
    dialog.sdmb_checks['CHA'].setChecked(True)
    dialog.get_data()
    assert c.sdmb_stats == ['CHA']
    assert c.gui.is_clean is False

def test_noop_colors_ok_leaves_the_sheet_clean(loaded_character):
    # the change half is pinned by test_theme's
    # test_color_dialog_commits_picks_and_marks_dirty; this pins the no-op side
    from gui.main_window import ColorDialog
    c = loaded_character
    dialog = ColorDialog(c)
    dialog.get_data()  # an accept with no picks
    assert c.gui.is_clean is True
    assert not c.gui.windowTitle().startswith('*')

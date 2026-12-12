"""The unsaved-changes lifecycle: dirtying, cleaning, and closing.

Any action that changes saved data must mark the sheet modified ('*' in the
title bar and a prompt on close), including the quick actions that change state
without opening a dialog: spell prepared toggles, item quantity edits, and
typing in Notes. These used to change state silently, so closing the window
discarded them without a prompt.

The rest of this file covers the other half of the lifecycle: a successful save
must mark the sheet clean at the model layer (so every save path can close
without a prompt, and a failed save stays dirty), and closing a modified sheet
offers Save / Discard / Cancel instead of a bare confirmation.
"""
import pytest


def test_loaded_sheet_starts_clean(loaded_character):
    assert loaded_character.gui.quitAllowed is True
    assert not loaded_character.gui.windowTitle().startswith('*')


def test_spell_prep_toggle_marks_dirty(loaded_character):
    c = loaded_character
    spell = c.spellbookdict['0'][0]
    spell.toggle()
    assert c.gui.quitAllowed is False
    assert c.gui.windowTitle().startswith('*')


def test_item_quantity_change_marks_dirty(loaded_character):
    c = loaded_character
    item = c.backpacklist[1]
    item.gui.quantity.setValue(item.quantity + 1)  # fires valueChanged -> change_value
    assert c.gui.quitAllowed is False
    assert item.quantity == c.backpacklist[1].quantity


def test_notes_edit_marks_dirty(loaded_character):
    c = loaded_character
    c.gui.notesPage.notes.setText('typed something')
    assert c.gui.quitAllowed is False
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
    assert c.gui.quitAllowed is False
    # ...and any successful save cleans it - including a model-level save that
    # bypasses the window's save handlers (which used to have to re-clean the flag)
    c.save(str(tmp_path / 'cleaned.5e'))
    assert c.gui.quitAllowed is True
    assert not c.gui.windowTitle().startswith('*')
    # a clean sheet closes without asking for confirmation
    prompts = []
    c.gui.ask_to_quit = lambda: prompts.append(True)
    c.gui.close()
    assert prompts == []


def test_failed_save_leaves_the_sheet_dirty(loaded_character, tmp_path):
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    assert c.gui.quitAllowed is False
    with pytest.raises(OSError):
        c.save(str(tmp_path / 'no_such_dir' / 'out.5e'))
    # the write failed: the sheet must still be marked modified, with its old path and title intact
    assert c.gui.quitAllowed is False
    assert c.gui.windowTitle().startswith('*')
    assert c.filepath.endswith('TestCharacter_legacy.5e')


# ---------------- Save / Discard / Cancel quit dialog ----------------

def test_quit_dialog_offers_save_discard_cancel(loaded_character, tmp_path, monkeypatch):
    import gui.main_window as main_window_module
    from PySide6.QtWidgets import QMessageBox
    c = loaded_character
    c.spellbookdict['0'][0].toggle()  # dirty the sheet
    assert c.gui.quitAllowed is False

    # Cancel: nothing happens; the sheet stays open and modified
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Cancel)
    assert c.gui.ask_to_quit() is False
    assert c.gui.quitAllowed is False

    # Discard Changes: closing proceeds
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Discard)
    assert c.gui.ask_to_quit() is True

    # Save: the sheet is written (redirected to tmp) and cleaned, so closing proceeds
    c.filepath = str(tmp_path / 'saved_on_exit.5e')
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Save)
    assert c.gui.ask_to_quit() is True
    assert c.gui.quitAllowed is True


def test_quit_dialog_cancelled_save_as_keeps_sheet_open(loaded_character, monkeypatch):
    import gui.main_window as main_window_module
    from PySide6.QtWidgets import QMessageBox, QFileDialog
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    c.filepath = None  # a never-saved sheet: Save routes through the Save As dialog
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Save)
    monkeypatch.setattr(main_window_module.QFileDialog, 'getSaveFileName', lambda *a, **k: ('', ''))  # user cancels
    assert c.gui.ask_to_quit() is False
    assert c.gui.quitAllowed is False  # still dirty: the window must stay open


def test_quit_dialog_failed_save_keeps_sheet_open(loaded_character, monkeypatch):
    import gui.main_window as main_window_module
    from PySide6.QtWidgets import QMessageBox
    c = loaded_character
    c.spellbookdict['0'][0].toggle()
    monkeypatch.setattr(main_window_module.QMessageBox, 'question', lambda *a, **k: QMessageBox.Save)
    monkeypatch.setattr(main_window_module.QMessageBox, 'critical', lambda *a, **k: None)  # no modal in headless tests
    monkeypatch.setattr(main_window_module, 'write_crash', lambda *a, **k: None)
    def boom():
        raise OSError('disk full')
    monkeypatch.setattr(c.gui, 'save', boom)
    assert c.gui.ask_to_quit() is False
    assert c.gui.quitAllowed is False  # the sheet stays open and modified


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
    assert c.gui.quitAllowed is False
    assert c.gui.windowTitle().startswith('*')


def test_delete_equipped_equipment_marks_dirty(loaded_character):
    c = loaded_character
    item = next(e for e in c.equiplist if e.equipped)
    item.gui.delete()
    assert item not in c.equiplist
    assert c.gui.quitAllowed is False


def test_delete_ability_marks_dirty(loaded_character):
    c = loaded_character
    ability = c.abilitylist[0]
    ability.gui.delete()
    assert ability not in c.abilitylist
    assert c.gui.quitAllowed is False
    assert c.gui.windowTitle().startswith('*')


def test_delete_backpack_item_marks_dirty(loaded_character):
    c = loaded_character
    item = c.backpacklist[1]  # skip the Gold entry
    item.gui.delete()
    assert item not in c.backpacklist
    assert c.gui.quitAllowed is False
    assert c.gui.windowTitle().startswith('*')


def test_delete_feature_and_spell_marks_dirty(loaded_character):
    # these get dirty-marked via their update cascades; these tests pin the contract
    # regardless of mechanism, so a future refactor cannot drop it silently
    c = loaded_character
    feature = c.featurelist[0]
    feature.gui.delete()
    spell = c.spellbookdict['0'][0]
    spell.gui.delete()
    assert feature not in c.featurelist
    assert spell not in c.spellbookdict['0']
    assert c.gui.quitAllowed is False
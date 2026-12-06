"""Unsaved-state tracking for quick actions.

Any action that changes saved data must mark the sheet modified ('*' in the
title bar and the unsaved-changes confirmation on close), including the quick
actions that change state without opening a dialog: spell prepared toggles,
item quantity edits, and typing in Notes. These used to change state silently,
so closing the window discarded them without a prompt.
"""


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
    item.gui.quantity.setValue(item.quantity + 1)  # fires valueChanged -> changeValue
    assert c.gui.quitAllowed is False
    assert item.quantity == c.backpacklist[1].quantity


def test_notes_edit_marks_dirty(loaded_character):
    c = loaded_character
    c.gui.notesPage.notes.setText('typed something')
    assert c.gui.quitAllowed is False
    assert c.gui.windowTitle().startswith('*')
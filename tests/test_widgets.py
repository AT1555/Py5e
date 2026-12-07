"""Widget-level tests: move, delete, and show_info across all five entity types.

These are the safety net for the scaffolding refactor (ContextWidget / entity
widgets / dialogs). They assert behavior that must be preserved.
"""
from PySide6.QtWidgets import QDialog, QLabel
from abilities import AbilityWidget
from spells import SpellWidget
from equipment import EquipWidget
from features import FeatureWidget
from items import ItemWidget


def widget_order(layout, cls):
    """Layout widgets of a given class, in layout order."""
    return [layout.itemAt(i).widget() for i in range(layout.count())
            if isinstance(layout.itemAt(i).widget(), cls)]


# ---------------- move ----------------

def test_move_ability(loaded_character):
    c = loaded_character
    layout = c.gui.mainPage.cAbilityLayout
    assert widget_order(layout, AbilityWidget) == [a.gui for a in c.abilitylist]
    c.abilitylist[1].gui.move_up()
    # the item that was at index 1 is now at index 0; layout must match the model
    assert widget_order(layout, AbilityWidget) == [a.gui for a in c.abilitylist]


def test_move_ability_up_then_down_restores(loaded_character):
    c = loaded_character
    layout = c.gui.mainPage.cAbilityLayout
    before = [a.gui for a in c.abilitylist]
    first = c.abilitylist[0]
    first.gui.move_down()
    assert widget_order(layout, AbilityWidget) == [a.gui for a in c.abilitylist]
    assert c.abilitylist[1] is first
    first.gui.move_up()
    assert [a.gui for a in c.abilitylist] == before
    assert widget_order(layout, AbilityWidget) == before


def test_move_equipment(loaded_character):
    c = loaded_character
    layout = c.gui.mainPage.cEquipLayout
    assert widget_order(layout, EquipWidget) == [e.gui for e in c.equiplist]
    c.equiplist[1].gui.move_up()
    assert widget_order(layout, EquipWidget) == [e.gui for e in c.equiplist]


def test_move_feature(loaded_character):
    c = loaded_character
    layout = c.gui.mainPage.featureLayout
    assert widget_order(layout, FeatureWidget) == [f.gui for f in c.featurelist]
    c.featurelist[1].gui.move_up()
    assert widget_order(layout, FeatureWidget) == [f.gui for f in c.featurelist]


def test_move_item(loaded_character):
    c = loaded_character
    layout = c.gui.bpPage.itemLayout
    assert widget_order(layout, ItemWidget) == [i.gui for i in c.backpacklist]
    c.backpacklist[1].gui.move_up()
    assert widget_order(layout, ItemWidget) == [i.gui for i in c.backpacklist]


def test_move_spell_cantrip(loaded_character):
    c = loaded_character
    layout = c.gui.spellsPage.spellLVLLayouts['0']
    spells = c.spellbookdict['0']
    assert len(spells) >= 2
    assert widget_order(layout, SpellWidget) == [s.gui for s in spells]
    spells[1].gui.move_up()
    assert widget_order(layout, SpellWidget) == [s.gui for s in c.spellbookdict['0']]


def test_move_spell_leveled_with_slot(loaded_character):
    # level 1 layout also holds the "1st Level Spells" slot widget at index 0;
    # moving a spell must preserve it and reorder only the spells
    c = loaded_character
    layout = c.gui.spellsPage.spellLVLLayouts['1']
    spells = c.spellbookdict['1']
    assert len(spells) >= 2
    assert widget_order(layout, SpellWidget) == [s.gui for s in spells]
    slot_widgets_before = widget_order(layout, AbilityWidget)
    spells[1].gui.move_up()
    assert widget_order(layout, SpellWidget) == [s.gui for s in c.spellbookdict['1']]
    assert widget_order(layout, AbilityWidget) == slot_widgets_before


def test_move_up_at_top_is_noop(loaded_character):
    c = loaded_character
    layout = c.gui.mainPage.cAbilityLayout
    before = [a.gui for a in c.abilitylist]
    c.abilitylist[0].gui.move_up()  # already at top
    assert [a.gui for a in c.abilitylist] == before
    assert widget_order(layout, AbilityWidget) == before


# ---------------- delete ----------------

def test_delete_ability(loaded_character):
    c = loaded_character
    layout = c.gui.mainPage.cAbilityLayout
    ability = c.abilitylist[0]
    assert ability.gui in widget_order(layout, AbilityWidget)
    ability.gui.delete()
    assert ability not in c.abilitylist
    assert ability.gui not in widget_order(layout, AbilityWidget)


def test_delete_equipment(loaded_character):
    c = loaded_character
    layout = c.gui.mainPage.cEquipLayout
    equip = c.equiplist[0]
    equip.gui.delete()
    assert equip not in c.equiplist
    assert equip.gui not in widget_order(layout, EquipWidget)


def test_delete_feature(loaded_character):
    c = loaded_character
    layout = c.gui.mainPage.featureLayout
    feat = c.featurelist[0]
    feat.gui.delete()
    assert feat not in c.featurelist
    assert feat.gui not in widget_order(layout, FeatureWidget)


def test_delete_item(loaded_character):
    c = loaded_character
    layout = c.gui.bpPage.itemLayout
    item = c.backpacklist[0]
    item.gui.delete()
    assert item not in c.backpacklist
    assert item.gui not in widget_order(layout, ItemWidget)


def test_delete_spell(loaded_character):
    c = loaded_character
    layout = c.gui.spellsPage.spellLVLLayouts['0']
    spell = c.spellbookdict['0'][0]
    spell.gui.delete()
    assert spell not in c.spellbookdict['0']
    assert spell.gui not in widget_order(layout, SpellWidget)


# ---------------- show_info ----------------

def test_showinfo_ability(loaded_character):
    ability = loaded_character.abilitylist[0]
    ability.gui.show_info()
    assert ability.gui.dialog is not None
    assert ability.gui.dialog.windowTitle() == ability.name
    ability.gui.dialog.close()


def test_showinfo_equipment(loaded_character):
    equip = loaded_character.equiplist[0]
    equip.gui.show_info()
    assert equip.gui.dialog is not None
    assert equip.gui.dialog.windowTitle() == equip.name
    equip.gui.dialog.close()


def test_showinfo_feature(loaded_character):
    feat = loaded_character.featurelist[0]
    feat.gui.show_info()
    assert feat.gui.dialog is not None
    assert feat.gui.dialog.windowTitle() == feat.name
    feat.gui.dialog.close()


def test_showinfo_item(loaded_character):
    item = loaded_character.backpacklist[0]
    item.gui.show_info()
    assert item.gui.dialog is not None
    assert item.gui.dialog.windowTitle() == item.name
    item.gui.dialog.close()


def test_showinfo_spell(loaded_character):
    spell = loaded_character.spellbookdict['0'][0]
    spell.gui.show_info()
    assert spell.gui.dialog is not None
    assert spell.gui.dialog.windowTitle() == spell.name
    spell.gui.dialog.close()


# ---------------- move() with non-itemlist widgets in the layout ----------------

def test_move_cantrip_with_zero_level_slot(loaded_character):
    from abilities import Ability
    c = loaded_character
    layout = c.gui.spellsPage.spellLVLLayouts['0']
    # A "0th Level" spell slot inserts its widget at index 0, displacing the
    # Cantrips label off index 0.
    slot = Ability({'NAME': '0th Level Spells', 'MAX': 0, 'REST': 'LR', 'SPELLSLOT': 'YES', 'TEXT': ''}, c)
    c.abilitylist.append(slot)
    slot.show()
    assert isinstance(layout.itemAt(0).widget(), AbilityWidget)  # slot now at index 0
    spells = c.spellbookdict['0']
    assert len(spells) >= 2
    spells[0].gui.move_down()
    # The Cantrips label must survive exactly once
    cantrip_labels = [layout.itemAt(i).widget() for i in range(layout.count())
                      if isinstance(layout.itemAt(i).widget(), QLabel) and layout.itemAt(i).widget().text() == 'Cantrips']
    assert len(cantrip_labels) == 1
    # No duplicated spell widgets, and every spell still present
    spell_widgets = [layout.itemAt(i).widget() for i in range(layout.count())
                     if isinstance(layout.itemAt(i).widget(), SpellWidget)]
    assert len(spell_widgets) == len(spells)
    assert len({id(w) for w in spell_widgets}) == len(spell_widgets)


# ---------------- spell edit: level preservation and bucket/widget moves ----------------

def _stub_spell_dialog(monkeypatch, result, data):
    """Replace spells.SpellDialog with a stub so SpellWidget.edit() can be
    exercised without a modal event loop."""
    import spells as spells_module
    class StubSpellDialog:
        def __init__(self, masterspellsdict, oldSpell=None): pass
        def exec(self): return result
        def get_data(self): return data
    monkeypatch.setattr(spells_module, 'SpellDialog', StubSpellDialog)


def test_spell_dialog_prefills_level(loaded_character):
    # the edit dialog must show the spell's current level; a 0 value here is
    # what saved custom spells as cantrips on every edit
    from spells import SpellDialog
    c = loaded_character
    spell = c.spellbookdict['1'][0]
    dialog = SpellDialog(c.masterspellsdict, spell)
    assert dialog.level.value() == spell.level


def test_spell_edit_level_change_moves_spell_and_widget(loaded_character, monkeypatch):
    c = loaded_character
    spell = c.spellbookdict['0'][0]  # a cantrip
    widget = spell.gui
    old_layout = c.gui.spellsPage.spellLVLLayouts['0']
    _stub_spell_dialog(monkeypatch, QDialog.Accepted,
                       {'NAME': spell.name, 'LEVEL': 2, 'LOOKUP': '0', 'TEXT': ''})
    widget.edit()
    assert spell.level == 2
    assert spell in c.spellbookdict['2']
    assert spell not in c.spellbookdict['0']
    new_layout = c.gui.spellsPage.spellLVLLayouts['2']
    # the widget left the old column and joined the new one, matching model order
    assert widget not in widget_order(old_layout, SpellWidget)
    assert widget_order(new_layout, SpellWidget) == [s.gui for s in c.spellbookdict['2']]
    # delete after a level change must remove from the level the spell is actually in
    widget.delete()
    assert spell not in c.spellbookdict['2']
    assert widget not in widget_order(new_layout, SpellWidget)


def test_spell_edit_same_level_leaves_spell_in_place(loaded_character, monkeypatch):
    c = loaded_character
    spell = c.spellbookdict['1'][0]
    widget = spell.gui
    layout = c.gui.spellsPage.spellLVLLayouts['1']
    _stub_spell_dialog(monkeypatch, QDialog.Accepted,
                       {'NAME': 'Renamed Spell', 'LEVEL': 1, 'LOOKUP': '0', 'TEXT': ''})
    widget.edit()
    assert spell.name == 'Renamed Spell'
    assert spell.level == 1
    assert spell in c.spellbookdict['1']
    assert widget_order(layout, SpellWidget) == [s.gui for s in c.spellbookdict['1']]


def test_spell_edit_cancel_does_not_mark_dirty(loaded_character, monkeypatch):
    # canceling the edit dialog changes nothing, so the sheet must stay "clean"
    # (quitAllowed True: no unsaved-changes prompt on close)
    c = loaded_character
    c.gui.quitAllowed = True
    _stub_spell_dialog(monkeypatch, QDialog.Rejected, None)
    c.spellbookdict['0'][0].gui.edit()
    assert c.gui.quitAllowed is True
    assert not c.gui.windowTitle().startswith('*')


# ---------------- refresh: boundary moves and the spells header ----------------

def test_boundary_moves_do_not_refresh_or_dirty(loaded_character):
    # a move at a list boundary is a no-op: it must not run a full character cascade
    # (which also dirty-marks the sheet). Real moves still do.
    c = loaded_character
    c.gui.quitAllowed = True
    c.abilitylist[0].gui.move_up()  # already at the top
    assert c.gui.quitAllowed is True
    c.abilitylist[-1].gui.move_down()  # already at the bottom
    assert c.gui.quitAllowed is True
    c.equiplist[0].gui.move_up()
    assert c.gui.quitAllowed is True
    c.equiplist[-1].gui.move_down()
    assert c.gui.quitAllowed is True
    c.featurelist[0].gui.move_up()
    assert c.gui.quitAllowed is True
    c.featurelist[-1].gui.move_down()
    assert c.gui.quitAllowed is True
    c.backpacklist[0].gui.move_up()
    assert c.gui.quitAllowed is True
    c.backpacklist[-1].gui.move_down()
    assert c.gui.quitAllowed is True
    cantrips = c.spellbookdict['0']
    cantrips[0].gui.move_up()
    assert c.gui.quitAllowed is True
    cantrips[-1].gui.move_down()
    assert c.gui.quitAllowed is True
    # a real move still marks the sheet modified
    c.gui.quitAllowed = True
    c.abilitylist[0].gui.move_down()
    assert c.gui.quitAllowed is False


def test_cleared_casting_stat_resets_spells_header(character):
    # the spells header had no else-branch: clearing the casting stat left the old
    # modifier standing instead of resetting to the placeholder
    c = character
    c.show()
    c.caststat = 'STR'
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Casting ability: +0, Save DC: +8, Spell Attack Bonus: +0'
    c.caststat = ''
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Casting ability: ?, Save DC: ?, Spell Attack Bonus: ?'


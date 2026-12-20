"""Widget-level tests: move, delete, and show_info across all five entity types,
the main-window displays, the HP/temp-HP buttons, and window lifecycle.

These are the safety net for the scaffolding refactor (ContextWidget / entity
widgets / dialogs). They assert behavior that must be preserved.
"""
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMenu
from abilities import AbilityWidget
from gui.common import PopupDialog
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
    layout = c.gui.inventoryPage.itemLayout
    assert widget_order(layout, ItemWidget) == [i.gui for i in c.inventorylist]
    c.inventorylist[1].gui.move_up()
    assert widget_order(layout, ItemWidget) == [i.gui for i in c.inventorylist]


def test_inventory_page_has_no_title_label(loaded_character):
    # the tab is already called 'Inventory': a second 'Inventory' label inside the
    # page was redundant space at the top of the scroll content
    c = loaded_character
    assert widget_order(c.gui.inventoryPage.itemLayout, QLabel) == []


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
    layout = c.gui.inventoryPage.itemLayout
    item = c.inventorylist[0]
    item.gui.delete()
    assert item not in c.inventorylist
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
    item = loaded_character.inventorylist[0]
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

def test_showinfo_replaces_the_previous_popup(loaded_character):
    # one popup per widget: clicking the info button again replaces the open
    # popup instead of stacking a copy (the old window used to stay open,
    # parentless, until the user closed every copy by hand)
    ability = loaded_character.abilitylist[0]
    ability.gui.show_info()
    first = ability.gui.dialog
    ability.gui.show_info()
    assert ability.gui.dialog is not first
    assert not first.isVisible()  # the replaced popup is closed
    assert ability.gui.dialog.isVisible()
    ability.gui.dialog.close()

def test_edit_remove_reuses_one_popup(loaded_character):
    # the Remove... explainer has static text: one popup is created on the first
    # click and re-shown thereafter, instead of a new copy per click
    c = loaded_character
    c.gui.edit_remove()
    first = c.gui.removedialog
    assert first.isVisible()
    c.gui.edit_remove()
    assert c.gui.removedialog is first
    first.close()

def test_info_popup_is_owned_by_its_widget(loaded_character):
    # the info popup is parented to the widget it describes: deleting the entity
    # takes its popup with it (the parentless popup used to linger as a
    # top-level orphan), and the popup is a window descendant, so closing the
    # sheet can find it
    ability = loaded_character.abilitylist[0]
    ability.gui.show_info()
    assert ability.gui.dialog.parent() is ability.gui
    ability.gui.dialog.close()

def test_closing_the_sheet_closes_its_popups(loaded_character):
    # popups are window-owned: closing a clean sheet closes the info popup and
    # the Remove popup with it. The parentless popups used to survive as visible
    # top-level windows, and quitOnLastWindowClosed kept the process alive on
    # them; parenting alone does not fix it either - a child dialog stays
    # visible after its parent closes (verified), so closeEvent closes them
    c = loaded_character
    ability = c.abilitylist[0]
    ability.gui.show_info()
    c.gui.edit_remove()
    info = ability.gui.dialog
    remove = c.gui.removedialog
    assert info.isVisible() and remove.isVisible()
    assert c.gui.is_clean  # a clean sheet closes without a prompt
    c.gui.close()
    assert info.isHidden()
    assert remove.isHidden()


# ---------------- plain-text display: sheet text never renders as markup ----------------

def test_plain_label_factory():
    #the one factory for labels showing file- or user-derived sheet text: QLabel
    #defaults to AutoText, which renders markup-like text as rich text (<b>x</b>
    #would display as bold 'x' instead of the literal text). plain_label pins the
    #PlainText format at construction; the format survives setText, so widgets
    #updated later stay plain.
    from gui.common import plain_label
    label = plain_label('<b>x</b>', alignment=Qt.AlignmentFlag.AlignCenter)
    assert label.text() == '<b>x</b>'
    assert label.textFormat() == Qt.TextFormat.PlainText

def test_sheet_text_labels_never_interpret_markup(loaded_character):
    #every label showing sheet text is built by plain_label: the name/class
    #display, the languages and proficiencies labels, and the info popup's text
    #(entity descriptions and spell TEXT are user-typed and can contain markup).
    #QPushButton renders its text literally and needs no such handling.
    c = loaded_character
    assert c.gui.mainPage.displayNameClass.textFormat() == Qt.TextFormat.PlainText
    for layout, values in ((c.gui.mainPage.langLayout, c.langs), (c.gui.mainPage.profLayout, c.profs)):
        assert values #the fixture carries data labels: the pin must not be vacuous
        for value in values:
            matches = [w for w in widget_order(layout, QLabel) if w.text() == value]
            assert len(matches) == 1
            assert matches[0].textFormat() == Qt.TextFormat.PlainText
    popup = PopupDialog('Test', '<b>x</b>')
    label = popup.findChild(QLabel)
    assert label.textFormat() == Qt.TextFormat.PlainText
    assert label.text() == '<b>x</b>'

# ---------------- move() with non-itemlist widgets in the layout ----------------

def test_move_cantrip_with_zero_level_slot(loaded_character):
    from abilities import Ability
    c = loaded_character
    layout = c.gui.spellsPage.spellLVLLayouts['0']
    # A "0th Level" spell slot inserts its widget at index 0, displacing the
    # Cantrips label off index 0.
    slot = Ability({'name': '0th Level Spells', 'max': 0, 'rest': 'LR', 'spellslot': True, 'text': ''}, c)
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
                       {'name': spell.name, 'level': 2, 'lookup': '0', 'text': ''})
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


def test_spell_move_after_level_change_uses_the_new_list(loaded_character, monkeypatch):
    # after an edit changes the spell's level, moves must act on the level the spell
    # is actually in: the list is resolved at call time, never cached from
    # construction. A move bound to the old (cantrip) list would crash (the spell is
    # no longer in it) or reorder the wrong bucket.
    c = loaded_character
    c.gui.is_clean = True
    spell = c.spellbookdict['0'][0]
    widget = spell.gui
    _stub_spell_dialog(monkeypatch, QDialog.Accepted,
                       {'name': spell.name, 'level': 1, 'lookup': '0', 'text': ''})
    widget.edit()
    new_list = c.spellbookdict['1']
    assert len(new_list) >= 2 and new_list[-1] is spell  # appended above a non-empty bucket
    layout = c.gui.spellsPage.spellLVLLayouts['1']
    previous = new_list[-2]
    widget.move_up()
    assert new_list[-2] is spell and new_list[-1] is previous
    assert widget_order(layout, SpellWidget) == [s.gui for s in new_list]
    assert c.gui.is_clean is False  # a real move reorders saved data: dirty-marked


def test_spell_edit_same_level_leaves_spell_in_place(loaded_character, monkeypatch):
    c = loaded_character
    spell = c.spellbookdict['1'][0]
    widget = spell.gui
    layout = c.gui.spellsPage.spellLVLLayouts['1']
    _stub_spell_dialog(monkeypatch, QDialog.Accepted,
                       {'name': 'Renamed Spell', 'level': 1, 'lookup': '0', 'text': ''})
    widget.edit()
    assert spell.name == 'Renamed Spell'
    assert spell.level == 1
    assert spell in c.spellbookdict['1']
    assert widget_order(layout, SpellWidget) == [s.gui for s in c.spellbookdict['1']]


def test_spell_edit_cancel_does_not_mark_dirty(loaded_character, monkeypatch):
    # canceling the edit dialog changes nothing, so the sheet must stay "clean"
    # (is_clean True: no unsaved-changes prompt on close)
    c = loaded_character
    c.gui.is_clean = True
    _stub_spell_dialog(monkeypatch, QDialog.Rejected, None)
    c.spellbookdict['0'][0].gui.edit()
    assert c.gui.is_clean is True
    assert not c.gui.windowTitle().startswith('*')


def test_spell_edit_marks_dirty_without_cascading(loaded_character, monkeypatch):
    # a spell edit changes only saved data (name/level/lookup/text) - nothing
    # derived from cstats - and the widget paints itself (name text, column move
    # on a level change), so the edit ends with a dirty mark instead of the full
    # cascade it used to run just to set the flag
    c = loaded_character
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)
    c.gui.is_clean = True
    spell = c.spellbookdict['0'][0]
    _stub_spell_dialog(monkeypatch, QDialog.Accepted,
                       {'name': 'Renamed Cantrip', 'level': 0, 'lookup': '', 'text': ''})
    spell.gui.edit()
    assert spell.name == 'Renamed Cantrip'
    assert len(calls) == 0  # no cascade: nothing derived changed
    assert c.gui.is_clean is False  # the edit changes saved data: dirty


# ---------------- ability edit: the spell-slot level column follows the name ----------------

def _stub_ability_dialog(monkeypatch, result, data):
    """Replace abilities.AbilityDialog with a stub so AbilityWidget.edit() can be
    exercised without a modal event loop."""
    import abilities as abilities_module
    class StubAbilityDialog:
        def __init__(self, c, oldAbility=None): pass
        def exec(self): return result
        def get_data(self): return data
    monkeypatch.setattr(abilities_module, 'AbilityDialog', StubAbilityDialog)


def test_ability_edit_level_change_moves_the_spell_slot_widget(loaded_character, monkeypatch):
    # a spell-slot ability's column is picked by the first character of its name
    # (AbilityWidget.__init__), so an edit that changes that character must move
    # the Spells-page widget too - otherwise it stays under the old level's
    # heading until the sheet is reloaded (the saved name itself was always right)
    c = loaded_character
    slot = next(a for a in c.abilitylist if a.name == '1st Level Spells')
    widget = slot.spellgui
    old_layout = c.gui.spellsPage.spellLVLLayouts['1']
    _stub_ability_dialog(monkeypatch, QDialog.Accepted,
                         {'name': '2nd Level Renamed', 'max': '4', 'rest': 'LR', 'spellslot': True, 'text': ''})
    slot.gui.edit()
    assert slot.name == '2nd Level Renamed'
    new_layout = c.gui.spellsPage.spellLVLLayouts['2']
    assert widget not in widget_order(old_layout, AbilityWidget)
    assert widget_order(new_layout, AbilityWidget)[0] is widget  # slots sit at the top of their column
    assert widget.guiLocation is new_layout
    # the main-page widget never moves: every ability owns exactly one slot there
    assert slot.gui in widget_order(c.gui.mainPage.cAbilityLayout, AbilityWidget)
    # delete after the move removes the widget from the column it actually sits in
    widget.delete()
    assert slot not in c.abilitylist
    assert widget not in widget_order(new_layout, AbilityWidget)


def test_ability_edit_same_level_leaves_the_widget_in_place(loaded_character, monkeypatch):
    c = loaded_character
    slot = next(a for a in c.abilitylist if a.name == '1st Level Spells')
    widget = slot.spellgui
    layout = c.gui.spellsPage.spellLVLLayouts['1']
    before = widget_order(layout, AbilityWidget)
    _stub_ability_dialog(monkeypatch, QDialog.Accepted,
                         {'name': '1st Level Renamed', 'max': '4', 'rest': 'LR', 'spellslot': True, 'text': ''})
    slot.gui.edit()
    assert slot.name == '1st Level Renamed'
    assert widget_order(layout, AbilityWidget) == before  # same digit: no move
    assert widget.guiLocation is layout


# ---------------- refresh: boundary moves and the spells header ----------------

def test_boundary_moves_do_not_refresh_or_dirty(loaded_character):
    # a move at a list boundary is a no-op: it must not run a full character cascade
    # (which also dirty-marks the sheet). Real moves still do.
    c = loaded_character
    c.gui.is_clean = True
    c.abilitylist[0].gui.move_up()  # already at the top
    assert c.gui.is_clean is True
    c.abilitylist[-1].gui.move_down()  # already at the bottom
    assert c.gui.is_clean is True
    c.equiplist[0].gui.move_up()
    assert c.gui.is_clean is True
    c.equiplist[-1].gui.move_down()
    assert c.gui.is_clean is True
    c.featurelist[0].gui.move_up()
    assert c.gui.is_clean is True
    c.featurelist[-1].gui.move_down()
    assert c.gui.is_clean is True
    c.inventorylist[0].gui.move_up()
    assert c.gui.is_clean is True
    c.inventorylist[-1].gui.move_down()
    assert c.gui.is_clean is True
    cantrips = c.spellbookdict['0']
    cantrips[0].gui.move_up()
    assert c.gui.is_clean is True
    cantrips[-1].gui.move_down()
    assert c.gui.is_clean is True
    # a real move still marks the sheet modified
    c.gui.is_clean = True
    c.abilitylist[0].gui.move_down()
    assert c.gui.is_clean is False


def test_successful_moves_dirty_without_cascading(loaded_character, monkeypatch):
    # a successful move reorders saved data (the order is what gets saved) and its
    # widget is re-laid-out by ContextWidget.move_item itself - nothing derived from
    # cstats changes - yet every move used to end with a full cascade just to set
    # the dirty flag. Moves now end with the dirty mark: zero cascades, sheet
    # modified, for all five entity types.
    c = loaded_character
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)
    moves = [
        c.abilitylist[1].gui.move_up,
        c.equiplist[1].gui.move_up,
        c.featurelist[1].gui.move_up,
        c.inventorylist[1].gui.move_up,
        c.spellbookdict['0'][1].gui.move_up,
    ]
    for move in moves:
        c.gui.is_clean = True
        calls.clear()
        move()
        assert len(calls) == 0  # no cascade: nothing derived changed
        assert c.gui.is_clean is False  # the new order is saved data: dirty


# ---------------- new-entity flows ----------------

def test_new_entity_flows_cascade_only_for_features(loaded_character, monkeypatch):
    # rule: a new entity cascades only when it changes something derived from
    # cstats. A new FEATURE applies stat mods, so its flow ends with the one
    # cascade that settles them; a new ability, item, unequipped equipment, or
    # spell changes nothing derived - their widgets paint themselves in show() -
    # so those flows end with a dirty mark instead. The four used to run a full
    # cascade just to set the flag.
    c = loaded_character
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)

    def stub_dialog(target, data):
        class Stub:
            def __init__(self, *args): pass
            def exec(self): return QDialog.Accepted
            def get_data(self): return data
        monkeypatch.setattr(target, Stub)

    stub_dialog('gui.main_window.AbilityDialog', {'name': 'NewAbil', 'max': '3', 'rest': 'LR', 'spellslot': False, 'text': ''})
    stub_dialog('gui.main_window.ItemDialog', {'name': 'NewItem', 'quantity': 1, 'text': ''})
    stub_dialog('gui.main_window.EquipDialog', {'name': 'NewEquip', 'type': 'other', 'mods': [], 'text': ''})
    stub_dialog('gui.main_window.SpellDialog', {'name': 'NewSpell', 'level': 0, 'lookup': '', 'text': ''})
    stub_dialog('gui.main_window.FeatureDialog', {'name': 'NewFeat', 'mods': ['STR:+1'], 'text': ''})

    # ability: nothing derived -> dirty only, widget inserted
    n_abilities = len(c.abilitylist)
    c.gui.is_clean = True
    calls.clear()
    c.gui.new_ability()
    assert len(c.abilitylist) == n_abilities + 1
    assert c.abilitylist[-1].gui in widget_order(c.gui.mainPage.cAbilityLayout, AbilityWidget)
    assert len(calls) == 0
    assert c.gui.is_clean is False

    # item: nothing derived -> dirty only, widget inserted
    n_items = len(c.inventorylist)
    c.gui.is_clean = True
    calls.clear()
    c.gui.new_item()
    assert len(c.inventorylist) == n_items + 1
    assert len(calls) == 0
    assert c.gui.is_clean is False

    # equipment (unequipped): nothing derived -> dirty only, widget inserted
    n_equips = len(c.equiplist)
    c.gui.is_clean = True
    calls.clear()
    c.gui.new_equip()
    assert len(c.equiplist) == n_equips + 1
    assert c.equiplist[-1].gui in widget_order(c.gui.mainPage.cEquipLayout, EquipWidget)
    assert len(calls) == 0
    assert c.gui.is_clean is False

    # spell: nothing derived -> dirty only, widget inserted
    n_spells = len(c.spellbookdict['0'])
    c.gui.is_clean = True
    calls.clear()
    c.gui.new_spell()
    assert len(c.spellbookdict['0']) == n_spells + 1
    assert len(calls) == 0
    assert c.gui.is_clean is False

    # feature: applies stat mods -> exactly one cascade settles them
    n_features = len(c.featurelist)
    str_before = c.cstats['STR']
    c.gui.is_clean = True
    calls.clear()
    c.gui.new_feature()
    assert len(c.featurelist) == n_features + 1
    assert c.cstats['STR'] == str_before + 1  # the mod applied
    assert len(calls) == 1  # the flow's single settling cascade
    assert c.gui.is_clean is False


def test_cleared_casting_stats_reset_spells_header(character):
    # the spells header had no else-branch: clearing a casting-stat set left the old
    # values standing instead of resetting to the placeholder. Both halves reset.
    c = character
    c.show()
    c.dc_stats = ['STR']
    c.sab_stats = ['STR']
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: +0 (STR) · Save DC: 8 (STR)'  # 8 + statmod(10) + PRO 0 + DC 0
    c.dc_stats = []
    c.sab_stats = []
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: ? · Save DC: ?'

# --- the spells header: separate, multi-valued DC and SAB sets on one line ---------

def test_spells_header_renders_each_casting_stat(character):
    # every ability score in use gets its own labeled entry; DC is an unsigned target
    # number, Spell Attack a signed modifier (blank character: all scores 10, PRO 0)
    c = character
    c.show()
    c.dc_stats = ['INT', 'WIS']
    c.sab_stats = ['CHA']
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: +0 (CHA) · Save DC: 8 (INT), 8 (WIS)'

def test_spells_header_folds_in_flat_dc_sab_bonuses(character):
    # the flat DC/SAB bonuses equipment and features grant stack into every entry
    c = character
    c.show()
    c.dc_stats = ['INT']
    c.sab_stats = ['CHA']
    c.cstats['DC'] = 2
    c.cstats['SAB'] = -1
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: -1 (CHA) · Save DC: 10 (INT)'  # 0+0-1 / 8+0+0+2

def test_spells_header_tracks_stat_changes(character):
    # editing the underlying ability score updates the matching entry on the next cascade
    c = character
    c.show()
    c.dc_stats = ['INT']
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: ? · Save DC: 8 (INT)'
    c.stats['INT'] = 12
    c.cstats['INT'] = 12  # statmod(12) = +1
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: ? · Save DC: 9 (INT)'

def test_spells_header_halves_are_independent(character):
    # each half renders or shows its placeholder on its own, sharing the one line
    c = character
    c.show()
    c.dc_stats = ['STR']
    c.sab_stats = []
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: ? · Save DC: 8 (STR)'
    c.dc_stats = []
    c.sab_stats = ['DEX']
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: +0 (DEX) · Save DC: ?'

def test_spells_header_omits_an_empty_sdmb_segment(character):
    # 5e safety: an unconfigured Spell Damage Bonus set renders NO segment at all (unlike
    # DC/SAB, whose empty sets show the '?') - a 5e sheet has no universal value there, so
    # its header keeps the two-segment form even with both casting sets configured
    c = character
    c.show()
    c.dc_stats = ['INT']
    c.sab_stats = ['WIS']
    c.update()
    text = c.gui.spellsPage.spellsHeader.text()
    assert text == 'Spell Attack: +0 (WIS) · Save DC: 8 (INT)'
    assert 'Spell Damage' not in text
    c.sdmb_stats = []  # an explicit empty set behaves identically to the default
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == text

def test_spells_header_renders_sdmb_without_proficiency(character):
    # Eclipse's Spell Damage Bonus is the ability modifier plus flat bonuses - and nothing
    # else: unlike DC and Spell Attack, proficiency is NOT folded in. The pin: PRO raised
    # to +2, the entry does not move (the same CHA 16 renders +3 for SAB it renders +3 here)
    c = character
    c.show()
    c.sdmb_stats = ['CHA']
    c.sab_stats = ['CHA']
    c.stats['CHA'] = 16
    c.cstats['CHA'] = 16  # statmod(16) = +3
    c.cstats['PRO'] = 2
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: +5 (CHA) · Save DC: ? · Spell Damage Bonus: +3 (CHA)'  # 3+2+0 vs 3+0+0

def test_spells_header_folds_in_flat_sdmb_bonus(character):
    # the flat SDMB bonus equipment and features grant stacks into every entry, exactly
    # like the DC/SAB flat bonuses
    c = character
    c.show()
    c.sdmb_stats = ['CHA', 'WIS']
    c.cstats['SDMB'] = 2
    c.update()
    assert c.gui.spellsPage.spellsHeader.text() == 'Spell Attack: ? · Save DC: ? · Spell Damage Bonus: +2 (CHA), +2 (WIS)'

def test_bundled_legacy_sheet_drives_the_spells_header(loaded_character):
    # end to end: the legacy sheet's CASTINGSTAT=INT seeds both casting-stat sets on
    # read-in, so the header renders an INT entry for Spell Attack and Save DC (not '?')
    c = loaded_character
    assert c.dc_stats == ['INT'] and c.sab_stats == ['INT']
    text = c.gui.spellsPage.spellsHeader.text()
    assert text.startswith('Spell Attack:') and text.count('(INT)') == 2
    assert 'Spell Damage' not in text  # and never a damage-bonus segment: the legacy sheet has no such stat

# ---------------- passive skills render their score, not the modifier ----------------

def test_passive_skills_display_their_score(character):
    # a '(P)' entry renders the passive SCORE used at the table (10 + modifiers),
    # while ordinary skills keep the '+d' modifier format; the training marker is
    # retained on both, and an untrained passive still shows its base-10 score.
    # The flat view names the ability driving each skill in a trailing parenthesis.
    c = character
    c.show()
    c.cstats['PRO'] = 2
    c.update()
    assert c.gui.mainPage.displayStats['Perception'].text() == 'Perception: +0 (WIS)'
    assert c.gui.mainPage.displayStats['Perception (P)'].text() == 'Perception (P): 10 (WIS)'  # untrained
    c.skills = ['Perception']
    c.update()
    assert c.gui.mainPage.displayStats['Perception'].text() == '*Perception: +2 (WIS)'
    assert c.gui.mainPage.displayStats['Perception (P)'].text() == '*Perception (P): 12 (WIS)'
    c.experts = ['Perception']
    c.update()
    assert c.gui.mainPage.displayStats['Perception'].text() == '**Perception: +4 (WIS)'
    assert c.gui.mainPage.displayStats['Perception (P)'].text() == '**Perception (P): 14 (WIS)'

# ---------------- the HP buttons: damage() and add_temp_hp() ----------------
# These two MainPage handlers are the only HP mutations outside editing and
# resting, and until now the suite never exercised them: the absorb/spill
# arithmetic, the heal clamp and HP floor via the cascade, the cancel guards,
# and the temp-HP label reset were all unpinned. These tests characterize the
# current behavior; the one deliberate exception is the temp-HP grant rule,
# pinned by its own regression test alongside the max() fix.

def _set_hp(c, hp, maxhp, temphp):
    # set the HP trio; only MAXHP is mirrored into cstats (HP/TEMPHP live in
    # stats alone), and update() clamps HP against cstats['MAXHP'], so the
    # mirror must be current for the clamp/floor assertions to mean anything
    c.stats['HP'] = hp
    c.stats['MAXHP'] = maxhp
    c.stats['TEMPHP'] = temphp
    c.cstats['MAXHP'] = maxhp

def test_damage_smaller_than_temp_hp_is_absorbed(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 5)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (-3, True))
    c.gui.mainPage.damage()
    assert c.stats['TEMPHP'] == 2  # the pool soaks it all
    assert c.stats['HP'] == 20  # untouched
    assert c.gui.mainPage.displayTempHP.text() == '+2'  # the label tracks the remaining pool

def test_damage_exactly_temp_hp_consumes_the_pool_without_touching_hp(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 5)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (-5, True))
    c.gui.mainPage.damage()
    assert c.stats['TEMPHP'] == 0  # fully consumed
    assert c.stats['HP'] == 20  # fully absorbed: no net HP change
    assert c.gui.mainPage.displayTempHP.text() == ''  # an empty pool clears the label

def test_damage_over_temp_hp_spills_into_hp(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 5)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (-7, True))
    c.gui.mainPage.damage()
    assert c.stats['TEMPHP'] == 0  # the pool is consumed...
    assert c.stats['HP'] == 18  # ...and the excess 2 spills through

def test_damage_with_no_temp_hp_hits_hp_directly(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 0)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (-4, True))
    c.gui.mainPage.damage()
    assert c.stats['HP'] == 16
    assert c.stats['TEMPHP'] == 0

def test_damage_floors_hp_at_zero(character, monkeypatch):
    # the cascade floors HP rather than letting it go negative
    c = character
    c.show()
    _set_hp(c, 2, 25, 0)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (-10, True))
    c.gui.mainPage.damage()
    assert c.stats['HP'] == 0

def test_heal_raises_hp(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 0)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (3, True))
    c.gui.mainPage.damage()
    assert c.stats['HP'] == 23

def test_heal_clamps_to_the_current_max(character, monkeypatch):
    # healing runs through the cascade, whose update() clamps HP to cstats['MAXHP']
    c = character
    c.show()
    _set_hp(c, 24, 25, 0)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (5, True))
    c.gui.mainPage.damage()
    assert c.stats['HP'] == 25

def test_damage_cancel_changes_nothing(character, monkeypatch):
    # the guard must return before the comparisons: a canceled dialog's value
    # (None per the handler's contract) would crash the arithmetic
    c = character
    c.show()
    _set_hp(c, 20, 25, 5)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (None, False))
    c.gui.mainPage.damage()
    assert (c.stats['HP'], c.stats['TEMPHP']) == (20, 5)

def test_damage_zero_entry_changes_nothing(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 5)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (0, True))
    c.gui.mainPage.damage()
    assert (c.stats['HP'], c.stats['TEMPHP']) == (20, 5)

def test_add_temp_hp_sets_the_pool(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 0)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (5, True))
    c.gui.mainPage.add_temp_hp()
    assert c.stats['TEMPHP'] == 5
    assert c.gui.mainPage.displayTempHP.text() == '+5'

def test_add_temp_hp_keeps_the_higher_pool(character, monkeypatch):
    # 5e: temporary hit points don't stack - you keep the old pool or the new
    # grant, never the worse of the two. Granting 3 while holding 5 must not
    # shrink the pool (regression: the handler overwrote unconditionally, so a
    # smaller grant silently lost temp HP - real loss, since damage consumes
    # the pool first)
    c = character
    c.show()
    _set_hp(c, 20, 25, 5)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (3, True))
    c.gui.mainPage.add_temp_hp()
    assert c.stats['TEMPHP'] == 5

def test_add_temp_hp_higher_grant_raises_the_pool(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 2)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (5, True))
    c.gui.mainPage.add_temp_hp()
    assert c.stats['TEMPHP'] == 5

def test_add_temp_hp_cancel_changes_nothing(character, monkeypatch):
    c = character
    c.show()
    _set_hp(c, 20, 25, 5)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (None, False))
    c.gui.mainPage.add_temp_hp()
    assert c.stats['TEMPHP'] == 5

def test_add_temp_hp_zero_is_ignored(character, monkeypatch):
    # the dialog floors at 0 and the handler ignores non-positive entries
    c = character
    c.show()
    _set_hp(c, 20, 25, 5)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', lambda *args, **kwargs: (0, True))
    c.gui.mainPage.add_temp_hp()
    assert c.stats['TEMPHP'] == 5

# --- the input dialogs' bounds: QInputDialog.getInt's defaults are min=-99/max=99,
# --- which silently clamped entries like an 18d6 breath weapon hit (up to 108).
# --- Every test above monkeypatches getInt away, so the kwargs the handlers pass
# --- are the only observable of the fix - they are pinned here.

def test_damage_dialog_asks_for_the_full_int32_range(character, monkeypatch):
    seen = {}
    def fake_get_int(*args, **kwargs):
        seen.update(kwargs)
        return (0, True)  # a zero entry changes nothing: the call is all we're pinning
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', fake_get_int)
    c = character
    c.show()
    c.gui.mainPage.damage()
    assert seen['minValue'] == -2147483648
    assert seen['maxValue'] == 2147483647

def test_temp_hp_dialog_asks_for_the_full_int32_range(character, monkeypatch):
    seen = {}
    def fake_get_int(*args, **kwargs):
        seen.update(kwargs)
        return (0, True)
    monkeypatch.setattr('gui.main_page.QInputDialog.getInt', fake_get_int)
    c = character
    c.show()
    c.gui.mainPage.add_temp_hp()
    assert seen['minValue'] == 0  # no negative temp HP: a grant is never a debt
    assert seen['maxValue'] == 2147483647

# ---------------- window lifecycle: closing a sheet destroys it ----------------

def test_closing_a_sheet_window_destroys_its_widgets(qapp):
    # conftest contract: a closed sheet window is destroyed, not hidden. A plain
    # close would leave the window and the 5 context menus built with it alive
    # (the Character<->MainWindow reference cycle defeats the collector), and
    # every stray taxes all later tests' window builds - closing must return
    # the live-widget count to its pre-load baseline.
    from character import Character
    sheet = str(Path(__file__).resolve().parent / 'TestCharacter_legacy.5e')
    before = len(QApplication.topLevelWidgets())
    c = Character('TEST')
    c.load(sheet)
    assert len(QApplication.topLevelWidgets()) > before  # the sheet's window(s) are live
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()
    assert len(QApplication.topLevelWidgets()) == before  # destroyed, not hidden


# ---------------- context menu: the right-click entry point ----------------
# show_context_menu ends in a modal QMenu.exec, and PySide6 resolves instance
# methods on the C++ side: patching QMenu.exec does not intercept it (verified),
# and the real exec blocks a headless test forever. Instead, close the menu from
# a timer that fires inside its own event loop, then capture it through the
# widget's children. The wiring (action -> handler) is what was previously
# untested - the handlers themselves are covered above and below.

def _capture_menu(widget):
    def close_menus():
        for m in widget.findChildren(QMenu):
            m.close()
    QTimer.singleShot(0, close_menus)
    widget.show_context_menu(QPoint(10, 10))
    menus = widget.findChildren(QMenu)
    assert len(menus) == 1, f'expected one context menu, got {len(menus)}'
    return menus[0]


def test_context_menu_of_a_plain_widget_shows_edit_and_delete(qapp):
    # the non-movable branch: no move actions
    from gui.common import ContextWidget
    widget = ContextWidget(movable=False)
    menu = _capture_menu(widget)
    assert [a.text() for a in menu.actions()] == ['Edit', 'Delete']
    assert menu.parent() is widget  # parented to the widget: dies with it, no leak


def test_context_menu_of_an_entity_widget_shows_the_move_actions(loaded_character, qapp):
    # the movable branch every entity widget takes; the move methods live on the
    # entity widgets, so a bare ContextWidget cannot stand in for it
    c = loaded_character
    menu = _capture_menu(c.equiplist[0].gui)
    assert [a.text() for a in menu.actions()] == ['Edit', 'Delete', 'Move Up', 'Move Down']


def test_context_menu_move_action_moves_the_entity(loaded_character, qapp):
    # the real entry point: right-click an equipment widget and take Move Down
    # from the menu - the same reorder the widget's own move_down performs
    c = loaded_character
    first, second = c.equiplist[0], c.equiplist[1]
    rest = c.equiplist[2:]
    menu = _capture_menu(first.gui)
    next(a for a in menu.actions() if a.text() == 'Move Down').trigger()
    assert c.equiplist == [second, first] + rest
    assert not c.gui.is_clean  # a real move reorders saved data: dirty-marked


def test_context_menu_delete_action_deletes_the_entity(loaded_character, qapp):
    c = loaded_character
    victim = c.equiplist[0]
    menu = _capture_menu(victim.gui)
    next(a for a in menu.actions() if a.text() == 'Delete').trigger()
    assert victim not in c.equiplist
    assert not c.gui.is_clean  # the deletion is saved data



# ---------------- column gaps and insertion order ----------------

def test_no_hole_under_the_last_feature(bundled_toml_character):
    # regression: the features sub-layout ended with an expanding stretch while the
    # Languages separator follows it in the column, so a window taller than the
    # content opened a hole between the last feature and the separator (75px on the
    # bundled sheet) - the surplus space belongs at the column's end, not mid-column
    c = bundled_toml_character
    page = c.gui.mainPage
    last = widget_order(page.featureLayout, FeatureWidget)[-1]
    separator = page.featurecolumnLayout.itemAt(1).widget()
    gap = separator.geometry().top() - last.geometry().bottom() - 1
    assert gap <= 8, f'{gap}px of empty space under the last feature'


def test_features_append_in_sheet_order(bundled_toml_character):
    # the widgets append to the layout now that its trailing stretch is gone: the
    # insertion order must still follow the sheet's
    c = bundled_toml_character
    page = c.gui.mainPage
    assert widget_order(page.featureLayout, FeatureWidget) == [f.gui for f in c.featurelist]

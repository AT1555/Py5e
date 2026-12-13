"""Tests for the description contract: every entity load derives its info-popup
display text from the saved text field under one shared rule - the stripped text,
or the '(No Description)' placeholder when empty (utilities.NO_DESCRIPTION) - so
the popup never comes up empty and the placeholder is never saved text. The
assertions pin the literal: the user-visible string must not drift silently."""
from PySide6.QtWidgets import QLabel

from abilities import Ability
from equipment import Equipment
from features import Feature
from items import Item


def test_ability_description_derives_from_the_saved_text(character):
    # the saved-sheet shape: the writer always emits the text key, so the old
    # key-absent-only fallback left an empty display description on any saved
    # entity with an empty text - the info popup came up empty
    assert Ability({'name': 'Luck', 'text': ''}, character).description == '(No Description)'
    assert Ability({'name': 'Luck', 'text': '   '}, character).description == '(No Description)'
    assert Ability({'name': 'Luck', 'text': ' desc '}, character).description == 'desc'
    assert Ability({'name': 'Luck'}, character).description == '(No Description)'  # absent key: legacy/minimal sheets

def test_equip_description_derives_from_the_saved_text(character):
    # Equipment's absent-means-cleared branch feeds the same rule
    assert Equipment({'name': 'Axe', 'text': ''}, character).description == '(No Description)'
    assert Equipment({'name': 'Axe', 'text': '   '}, character).description == '(No Description)'
    assert Equipment({'name': 'Axe', 'text': ' desc '}, character).description == 'desc'
    assert Equipment({'name': 'Axe'}, character).description == '(No Description)'

def test_feature_description_derives_from_the_saved_text(character):
    assert Feature({'name': 'Lucky', 'text': ''}, character).description == '(No Description)'
    assert Feature({'name': 'Lucky', 'text': '   '}, character).description == '(No Description)'
    assert Feature({'name': 'Lucky', 'text': ' desc '}, character).description == 'desc'
    assert Feature({'name': 'Lucky'}, character).description == '(No Description)'

def test_item_description_derives_from_the_saved_text(character):
    # characterization: Item already applied this rule - the pin that lets its
    # derivation collapse to the shared one-liner with no behavior change
    assert Item({'name': 'Rope', 'text': ''}, character).description == '(No Description)'
    assert Item({'name': 'Rope', 'text': '   '}, character).description == '(No Description)'
    assert Item({'name': 'Rope', 'text': ' desc '}, character).description == 'desc'
    assert Item({'name': 'Rope'}, character).description == '(No Description)'

def test_the_info_popup_shows_the_placeholder_for_an_empty_description(character):
    # the user-visible contract, end to end: the label the popup actually shows
    character.show()
    ability = Ability({'name': 'Luck', 'text': ''}, character)
    character.abilitylist.append(ability)
    ability.show()
    widget = ability.gui
    widget.show_info()
    assert widget.dialog is not None
    assert widget.dialog.findChild(QLabel).text() == '(No Description)'

"""Smoke test: verify the offscreen harness can load a real sheet."""


def test_loads_test_character(loaded_character):
    c = loaded_character
    assert c.name == 'Test Character'
    assert c.class_name == 'Demo 1, Test 3'
    assert c.stats['MAXHP'] == 25
    assert len(c.abilitylist) > 0
    assert len(c.equiplist) > 0
    assert len(c.featurelist) > 0
    assert len(c.inventorylist) > 0
    # GUI was built
    assert c.gui is not None


def test_blank_character_blank(character):
    c = character
    assert c.name == 'NAME'
    assert c.abilitylist == []
    assert c.equiplist == []

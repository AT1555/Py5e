"""Smoke test: verify the offscreen harness can load a real sheet."""


def test_loads_autumn(loaded_character):
    c = loaded_character
    assert c.name == 'Autumn'
    assert c.classes == 'Bard 11'
    assert c.stats['MAXHP'] == 88
    assert len(c.abilitylist) > 0
    assert len(c.equiplist) > 0
    assert len(c.featurelist) > 0
    assert len(c.backpacklist) > 0
    # GUI was built
    assert c.gui is not None


def test_blank_character_blank(character):
    c = character
    assert c.name == 'NAME'
    assert c.abilitylist == []
    assert c.equiplist == []

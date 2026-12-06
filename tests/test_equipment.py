"""Tests for Equipment stat/AC mutation (enable/disable/maxdex)."""
from equipment import Equipment
from utilities import statmod


def test_enable_disable_ac(character):
    c = character
    base = c.cstats['AC']
    e = Equipment({'NAME': 'Test Armor', 'MODS': 'AC:+3'}, c)
    # unequipped on creation: AC unchanged
    assert c.cstats['AC'] == base
    e.enable()
    assert c.cstats['AC'] == base + 3
    e.disable()
    assert c.cstats['AC'] == base


def test_heavy_armor_maxdex_zero_ignores_dex(character):
    # maxdex==0 (heavy armor): displayed AC must not scale with DEX
    c = character
    c.cstats['DEX'] = 18  # statmod +4
    e = Equipment({'NAME': 'Chain Mail', 'MODS': 'AC:+6', 'MAXDEX': '0'}, c)
    assert e.maxdex == 0
    e.enable()
    displayed = c.cstats['AC'] + statmod(c.cstats['DEX'])
    # base AC 10 + 6, with DEX contribution neutralized
    assert displayed == 16
    e.disable()
    assert c.cstats['AC'] == 10


def test_maxdex_caps_dex_bonus(character):
    # maxdex==2 with DEX mod +4: effective DEX contribution capped at +2
    c = character
    c.cstats['DEX'] = 18  # statmod +4
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    e.enable()
    displayed = c.cstats['AC'] + statmod(c.cstats['DEX'])
    # base 10 + 4 (armor) + 2 (capped dex), not +4
    assert displayed == 16
    e.disable()


def test_non_ac_mod_applies_to_stat(character):
    c = character
    base_str = c.cstats['STR']
    e = Equipment({'NAME': 'Gauntlets of Ogre Power', 'MODS': 'STR:+2'}, c)
    e.enable()
    assert c.cstats['STR'] == base_str + 2
    e.disable()
    assert c.cstats['STR'] == base_str

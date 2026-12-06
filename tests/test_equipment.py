"""Tests for Equipment stat/AC mutation (enable/disable/maxdex)."""
from character import Character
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


# --- MAXDEX cap staleness (regression: enable() snapshots ACadded at equip time;
# --- editing DEX afterwards used to leak AC past the cap. recomputeAC, called from
# --- Character.update(), re-derives the contribution from the current DEX.)

def test_maxdex_cap_holds_after_dex_increase(character):
    c = character
    c.cstats['DEX'] = 16  # mod +3
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)  #Equipment doesn't self-register; Character.update() iterates equiplist
    e.enable()
    assert c.cstats['AC'] + statmod(c.cstats['DEX']) == 16  # 10 + 4 + 2 (capped)
    #simulate the Edit Character dialog's stat edit (delta applied to cstats)
    c.cstats['DEX'] += 18 - 16; c.stats['DEX'] = 18
    c.update()
    assert c.cstats['AC'] + statmod(c.cstats['DEX']) == 16  # cap still holds
    e.disable()
    assert c.cstats['AC'] == 10

def test_maxdex_cap_releases_when_dex_drops(character):
    c = character
    c.cstats['DEX'] = 18  # mod +4, cap +2 binding
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] + statmod(c.cstats['DEX']) == 16
    c.cstats['DEX'] = 12  # mod +1: now under the cap
    c.update()
    assert c.cstats['AC'] + statmod(c.cstats['DEX']) == 15  # 10 + 4 + 1, uncapped

def test_heavy_armor_cap_holds_after_dex_increase(character):
    c = character
    c.cstats['DEX'] = 8   # mod -1
    e = Equipment({'NAME': 'Chain Mail', 'MODS': 'AC:+6', 'MAXDEX': '0'}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] + statmod(c.cstats['DEX']) == 16
    c.cstats['DEX'] = 18
    c.update()
    assert c.cstats['AC'] + statmod(c.cstats['DEX']) == 16  # heavy: DEX never counts

def test_recompute_ac_is_idempotent(character):
    c = character
    c.cstats['DEX'] = 16
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)
    e.enable()
    for _ in range(3): c.update()  # repeated updates must not drift AC
    assert c.cstats['AC'] + statmod(c.cstats['DEX']) == 16

def test_load_keeps_cap_with_equipped_capped_armor_and_dex_item(qapp, tmp_path):
    #load-ordering lock: the ring's enable() fires while equiplist is still empty
    #(character.py builds it in one comprehension); the cap is only correct after
    #Character.load()'s final update() runs recomputeAC
    sheet = tmp_path / 'capped.5e'
    sheet.write_text(
        '%%CHARACTER\nNAME=Capped\nSTR=10\nDEX=16\n\n%%ATTRIBUTES\n'
        '%EQUIP\nNAME=Scale Maille\nMODS=AC:+6\nMAXDEX=2\nEQUIPPED=YES\nTEXT=\n\n'
        '%EQUIP\nNAME=Ring of Dexterity\nMODS=DEX:+4\nEQUIPPED=YES\nTEXT=\n\n'
        '%%NOTES\n.\n',
        encoding='utf-8')
    c = Character('TEST')
    c.load(str(sheet))
    qapp.processEvents()
    #DEX 16 + ring +4 = mod +5, capped at +2: displayed AC = 10 + 6 + 2 = 18
    assert c.cstats['AC'] + statmod(c.cstats['DEX']) == 18
    c.gui.quitAllowed = True
    c.gui.close()
    qapp.processEvents()

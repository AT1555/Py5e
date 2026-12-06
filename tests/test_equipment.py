"""Tests for Equipment stat/AC mutation (enable/disable/maxdex, and the derived-AC model:
Character.recompute_ac() with Equipment.ac_contribution()) and the reset semantics of
load(): absent data keys mean "cleared", so editing an item can actually remove its
mods, cap, weapon stats, proficiency, and description."""
from character import Character
from equipment import Equipment
from features import Feature


def test_enable_disable_ac(character):
    c = character
    base = c.cstats['AC']
    e = Equipment({'NAME': 'Test Armor', 'MODS': 'AC:+3'}, c)
    c.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    # unequipped on creation: AC unchanged
    assert c.cstats['AC'] == base
    e.enable()
    assert c.cstats['AC'] == base + 3
    e.disable()
    assert c.cstats['AC'] == base


def test_heavy_armor_maxdex_zero_ignores_dex(character):
    # maxdex==0 (heavy armor): AC must not scale with DEX
    c = character
    c.cstats['DEX'] = 18  # statmod +4
    e = Equipment({'NAME': 'Chain Mail', 'MODS': 'AC:+6', 'MAXDEX': '0'}, c)
    assert e.maxdex == 0
    c.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    e.enable()
    # base AC 10 + 6, with DEX contribution neutralized (cstats['AC'] is now the full AC)
    assert c.cstats['AC'] == 16
    e.disable()
    assert c.cstats['AC'] == 14  # 10 + 4: unequipping restores the DEX modifier, nothing else


def test_maxdex_caps_dex_bonus(character):
    # maxdex==2 with DEX mod +4: effective DEX contribution capped at +2
    c = character
    c.cstats['DEX'] = 18  # statmod +4
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    e.enable()
    # base 10 + 4 (armor) + 2 (capped dex), not +4
    assert c.cstats['AC'] == 16
    e.disable()


def test_non_ac_mod_applies_to_stat(character):
    c = character
    base_str = c.cstats['STR']
    e = Equipment({'NAME': 'Gauntlets of Ogre Power', 'MODS': 'STR:+2'}, c)
    e.enable()
    assert c.cstats['STR'] == base_str + 2
    e.disable()
    assert c.cstats['STR'] == base_str


# --- MAXDEX cap staleness (regression: enable() used to snapshot ACadded at equip time;
# --- editing DEX afterwards used to leak AC past the cap. AC is now fully derived on
# --- every Character.update() via recompute_ac(), so there is no snapshot to go stale.)

def test_maxdex_cap_holds_after_dex_increase(character):
    c = character
    c.cstats['DEX'] = 16  # mod +3
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)  #Equipment doesn't self-register; Character.update() iterates equiplist
    e.enable()
    assert c.cstats['AC'] == 16  # 10 + 4 + 2 (capped)
    #simulate the Edit Character dialog's stat edit (delta applied to cstats)
    c.cstats['DEX'] += 18 - 16; c.stats['DEX'] = 18
    c.update()
    assert c.cstats['AC'] == 16  # cap still holds
    e.disable()
    assert c.cstats['AC'] == 14  # 10 + 4: unequipping restores the DEX modifier

def test_maxdex_cap_releases_when_dex_drops(character):
    c = character
    c.cstats['DEX'] = 18  # mod +4, cap +2 binding
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 16
    c.cstats['DEX'] = 12  # mod +1: now under the cap
    c.update()
    assert c.cstats['AC'] == 15  # 10 + 4 + 1, uncapped

def test_heavy_armor_cap_holds_after_dex_increase(character):
    c = character
    c.cstats['DEX'] = 8   # mod -1
    e = Equipment({'NAME': 'Chain Mail', 'MODS': 'AC:+6', 'MAXDEX': '0'}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 16
    c.cstats['DEX'] = 18
    c.update()
    assert c.cstats['AC'] == 16  # heavy: DEX never counts

def test_recompute_ac_is_idempotent(character):
    c = character
    c.cstats['DEX'] = 16
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)
    e.enable()
    for _ in range(3): c.update()  # repeated updates must not drift AC
    assert c.cstats['AC'] == 16

def test_load_keeps_cap_with_equipped_capped_armor_and_dex_item(qapp, tmp_path):
    #load-ordering lock: the ring's enable() fires while equiplist is still empty
    #(character.py builds it in one comprehension); AC is only correct after
    #Character.load()'s final update() runs recompute_ac()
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
    #DEX 16 + ring +4 = mod +5, capped at +2: AC = 10 + 6 + 2 = 18
    assert c.cstats['AC'] == 18
    c.gui.quitAllowed = True
    c.gui.close()
    qapp.processEvents()


# --- derived AC: exactness and pathological combinations
# --- (regression: the single ACadded snapshot was overwritten per AC mod and subtracted
# --- once per mod on disable, so a capped item with two AC mods corrupted AC on every
# --- toggle. AC is now a pure function of the current state, recomputed on every update.)

def test_multiple_ac_mods_on_one_capped_item_apply_and_remove_exactly(character):
    c = character
    c.cstats['DEX'] = 16  # statmod +3
    e = Equipment({'NAME': 'Double AC Armor', 'MODS': 'AC:+1, AC:+2', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    e.enable()
    assert c.cstats['AC'] == 15  # 10 + 3 (dex) + (1 + 2) - 1 (cap reclaims the excess over +2)
    e.disable()
    assert c.cstats['AC'] == 13  # 10 + 3: nothing to reclaim
    e.enable(); e.disable(); e.enable(); e.disable()
    assert c.cstats['AC'] == 13  # repeated toggles never drift
    e.enable()
    assert c.cstats['AC'] == 15  # and it comes back exactly


def test_multiple_capped_armors_equipped_stay_defined_and_stable(character):
    #two capped armors equipped at once is pathological (5e assumes one armor), but it
    #must be well-defined and stable: the sheet counts DEX once, and each armor reclaims
    #the part of it its own cap doesn't allow.
    c = character
    c.cstats['DEX'] = 16  # statmod +3
    plate = Equipment({'NAME': 'Plate', 'MODS': 'AC:+8', 'MAXDEX': '0'}, c)
    scale = Equipment({'NAME': 'Scale', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist += [plate, scale]
    plate.enable()
    scale.enable()
    assert c.cstats['AC'] == 21  # 10 + 3 + 8 + 4 - 3 (plate reclaims all) - 1 (scale reclaims the excess)
    for _ in range(3): c.update()
    assert c.cstats['AC'] == 21  # stable across updates
    plate.disable()
    assert c.cstats['AC'] == 16  # 10 + 3 + 4 - 1 (plate's flat bonus and reclaim both gone)
    scale.disable()
    assert c.cstats['AC'] == 13


def test_feature_ac_mod_stacks_with_equipped_capped_armor(character):
    c = character
    c.cstats['DEX'] = 18  # statmod +4
    feat = Feature({'NAME': 'Armor Bonus', 'MODS': 'AC:+5'}, c)
    c.featurelist.append(feat)
    e = Equipment({'NAME': 'Breastplate', 'MODS': 'AC:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 21  # 10 + 4 (dex) + 5 (feature) + 4 (armor) - 2 (cap reclaims the excess)
    e.disable()
    assert c.cstats['AC'] == 19  # 10 + 4 + 5


# --- load() reset semantics: the edit dialog omits fields the user emptied, and
# --- load() used to treat every absent key as "keep the old value", so unchecking
# --- Max DEX, clearing the bonuses field, etc. could never take effect.

def test_load_without_maxdex_clears_the_cap(character):
    e=Equipment({'NAME':'Breastplate','MODS':'AC:+4','MAXDEX':'2'},character)
    character.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    e.load({'NAME':'Breastplate','MODS':'AC:+4'}) #dialog output with "Limits Max DEX Mod?" unchecked
    assert e.maxdex is None
    e.enable()
    assert character.cstats['AC']==14 #10 + 4, no cap math (DEX 10 -> no DEX contribution)
    e.disable()
    assert character.cstats['AC']==10

def test_load_without_mods_clears_them(character):
    e=Equipment({'NAME':'Cursed Blade','MODS':'STR:+2'},character)
    assert e.mods==[['STR',2]]
    e.load({'NAME':'Cursed Blade'}) #bonuses field cleared in the dialog
    assert e.mods==[]
    e.enable()
    assert character.cstats['STR']==10 #nothing left to apply
    e.disable()
    assert character.cstats['STR']==10

def test_load_resets_hitdamage_scaling_and_text_when_absent(character):
    e=Equipment({'NAME':'Axe','HITDAMAGE':'1 1d6','SCALING':'STR','TEXT':'sharp'},character)
    assert e.hitdamage==[1,'1d6']
    assert e.scaling=='STR'
    assert e.text=='sharp'
    e.load({'NAME':'Axe'}) #to-hit/scaling/description fields cleared
    assert e.hitdamage==[0,0]
    assert e.scaling=='no'
    assert e.text==''
    assert e.description=='(No Description)'

def test_load_with_prof_no_clears_proficiency(character):
    #regression: load() had no else-branch, so PROF=NO left a previously-set flag standing
    e=Equipment({'NAME':'Longsword','PROF':'YES'},character)
    assert e.prof is True
    e.load({'NAME':'Longsword','PROF':'NO'})
    assert e.prof is False

def test_load_without_equipped_key_keeps_equipped_state(character):
    #the edit flow disables before load() and re-enables after; EQUIPPED is flow state,
    #not dialog data, so an absent EQUIPPED key must not touch it
    e=Equipment({'NAME':'Shield','MODS':'AC:+2','EQUIPPED':'YES'},character)
    character.equiplist.append(e)  #AC is derived from the equiplist: register the item...
    character.update()             #...and refresh, since construction ran before registration
    assert e.equipped is True
    assert character.cstats['AC']==12
    e.disable()
    assert e.equipped is False
    assert character.cstats['AC']==10
    e.load({'NAME':'Shield','MODS':'AC:+2'}) #dialog output: no EQUIPPED key
    assert e.equipped is False #state preserved through load...
    e.enable() #...and the flow re-enables
    assert e.equipped is True
    assert character.cstats['AC']==12
    e.disable()
    assert character.cstats['AC']==10

def _parse_equip_block(text):
    #mimic the .5e attributes parser for an %EQUIP block: 'KEY=VALUE' lines, first '=' splits
    d={}
    for line in text.strip().split('\n')[1:]:
        if '=' in line:
            key,value=line.split('=',1)
            d[key]=value
    return d

def test_full_field_item_roundtrips_unchanged(character):
    #file-load behavior must be unchanged: every field present survives save -> parse -> load
    d={'NAME':'Full Gear','MODS':'AC:+3, STR:+2','HITDAMAGE':'1 1d6+1','SCALING':'STR','PROF':'YES','MAXDEX':'2','EQUIPPED':'YES','TEXT':'desc'}
    e=Equipment(d,character)
    saved=_parse_equip_block(e.save())
    e.disable() #revert the mods before reloading so cstats isn't double-applied
    r=Equipment(saved,character)
    assert r.name=='Full Gear'
    assert r.mods==[['AC',3],['STR',2]]
    assert r.hitdamage==[1,'1d6+1']
    assert r.scaling=='STR'
    assert r.prof is True
    assert r.maxdex==2
    assert r.equipped is True
    assert r.text=='desc'
    assert r.description=='desc'
    r.disable()

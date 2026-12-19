"""Tests for Equipment stat/AC mutation (enable/disable, the equipment categories and
the derived-AC model: Character.recompute_ac() with armor Base AC + DEX caps), the reset
semantics of load(): absent data keys mean "cleared", so editing an item can actually
remove its mods, cap, weapon stats, proficiency, and description. Also the canonical
scaling storage: a valid ability score is stored uppercase at load, so a hand-edited
mixed-case value survives an edit round-trip instead of being erased by it."""
import pytest

from character import Character
from equipment import Equipment, EquipDialog
from features import Feature


def test_enable_disable_ac(character):
    c = character
    base = c.cstats['AC']
    e = Equipment({'name': 'Test Armor', 'mods': ['AC:+3']}, c)
    c.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    # unequipped on creation: AC unchanged
    assert c.cstats['AC'] == base
    e.enable()
    assert c.cstats['AC'] == base + 3
    e.disable()
    assert c.cstats['AC'] == base


# --- the rows below carry no type key (legacy/hand-edited shape): they exercise the
# --- inference (a maxdex row becomes armor) and the AC-mod fold (AC:+6 -> Base AC 16)
# --- that make them behave exactly as the old additive model did

def test_heavy_armor_maxdex_zero_ignores_dex(character):
    # maxdex==0 (heavy armor): AC must not scale with DEX
    c = character
    c.cstats['DEX'] = 18  # statmod +4
    e = Equipment({'name': 'Chain Mail', 'mods': ['AC:+6'], 'maxdex': 0}, c)
    assert e.maxdex == 0
    c.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    e.enable()
    # inferred armor: the AC:+6 folded into Base AC 16, and heavy (maxdex 0): DEX never counts
    assert c.cstats['AC'] == 16
    e.disable()
    assert c.cstats['AC'] == 14  # 10 + 4: unequipping restores the base + DEX, nothing else


def test_maxdex_caps_dex_bonus(character):
    # maxdex==2 with DEX mod +4: effective DEX contribution capped at +2
    c = character
    c.cstats['DEX'] = 18  # statmod +4
    e = Equipment({'name': 'Breastplate', 'mods': ['AC:+4'], 'maxdex': 2}, c)
    c.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    e.enable()
    # inferred armor: Base AC 14 (the fold) + 2 (capped dex), not +4
    assert c.cstats['AC'] == 16
    e.disable()


def test_non_ac_mod_applies_to_stat(character):
    c = character
    base_str = c.cstats['STR']
    e = Equipment({'name': 'Gauntlets of Ogre Power', 'mods': ['STR:+2']}, c)
    e.enable()
    assert c.cstats['STR'] == base_str + 2
    e.disable()
    assert c.cstats['STR'] == base_str


def test_enable_without_refresh_never_applies_ac_mods(character):
    # the AC-skip rule, pinned at the strip/apply site itself: enable(refresh=False)
    # (the edit flow's silent pass) applies non-AC mods straight to cstats and must
    # leave AC to recompute_ac() - applying an AC mod here too would double-count it
    # once the cascade recomputes AC from scratch
    c = character
    base_ac = c.cstats['AC']
    base_str = c.cstats['STR']
    e = Equipment({'name': 'Gauntlets', 'mods': ['AC:+3', 'STR:+2']}, c)
    e.enable(refresh=False)
    assert c.cstats['STR'] == base_str + 2  # non-AC: applied directly
    assert c.cstats['AC'] == base_ac  # AC: skipped, recompute_ac owns it
    e.disable(refresh=False)
    assert c.cstats['STR'] == base_str
    assert c.cstats['AC'] == base_ac


def test_feature_mods_skip_ac_at_construction_and_silently(character):
    # Feature's constructor applies its mods silently (the caller settles): the same
    # AC-skip rule as Equipment - AC mods wait for recompute_ac(), everything else
    # lands in cstats right away, and the silent disable/enable pair of the edit
    # flow round-trips exactly
    c = character
    base_ac = c.cstats['AC']
    base_str = c.cstats['STR']
    feat = Feature({'name': 'Belt of Giant Strength', 'mods': ['AC:+3', 'STR:+2'], 'text': ''}, c)
    assert c.cstats['STR'] == base_str + 2  # construction applied the non-AC mod
    assert c.cstats['AC'] == base_ac  # the AC mod is recompute_ac's business
    feat.disable(refresh=False)
    assert c.cstats['STR'] == base_str
    feat.enable(refresh=False)
    assert c.cstats['STR'] == base_str + 2
    assert c.cstats['AC'] == base_ac


# --- MAXDEX cap staleness (regression: enable() used to snapshot ACadded at equip time;
# --- editing DEX afterwards used to leak AC past the cap. AC is now fully derived on
# --- every Character.update() via recompute_ac(), so there is no snapshot to go stale.)

def test_maxdex_cap_holds_after_dex_increase(character):
    c = character
    c.cstats['DEX'] = 16  # mod +3
    e = Equipment({'name': 'Breastplate', 'mods': ['AC:+4'], 'maxdex': 2}, c)
    c.equiplist.append(e)  #Equipment doesn't self-register; Character.update() iterates equiplist
    e.enable()
    assert c.cstats['AC'] == 16  # Base AC 14 (the fold) + 2 (capped)
    #simulate the Edit Character dialog's stat edit (delta applied to cstats)
    c.cstats['DEX'] += 18 - 16; c.stats['DEX'] = 18
    c.update()
    assert c.cstats['AC'] == 16  # cap still holds
    e.disable()
    assert c.cstats['AC'] == 14  # 10 + 4: unequipping restores the base + DEX

def test_maxdex_cap_releases_when_dex_drops(character):
    c = character
    c.cstats['DEX'] = 18  # mod +4, cap +2 binding
    e = Equipment({'name': 'Breastplate', 'mods': ['AC:+4'], 'maxdex': 2}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 16
    c.cstats['DEX'] = 12  # mod +1: now under the cap
    c.update()
    assert c.cstats['AC'] == 15  # Base AC 14 (the fold) + 1, under the cap

def test_heavy_armor_cap_holds_after_dex_increase(character):
    c = character
    c.cstats['DEX'] = 8   # mod -1
    e = Equipment({'name': 'Chain Mail', 'mods': ['AC:+6'], 'maxdex': 0}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 16
    c.cstats['DEX'] = 18
    c.update()
    assert c.cstats['AC'] == 16  # heavy: DEX never counts

def test_recompute_ac_is_idempotent(character):
    c = character
    c.cstats['DEX'] = 16
    e = Equipment({'name': 'Breastplate', 'mods': ['AC:+4'], 'maxdex': 2}, c)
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
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


# --- derived AC: exactness and pathological combinations
# --- (regression: the single ACadded snapshot was overwritten per AC mod and subtracted
# --- once per mod on disable, so a capped item with two AC mods corrupted AC on every
# --- toggle. AC is now a pure function of the current state, recomputed on every update.)

def test_multiple_ac_mods_on_one_capped_item_apply_and_remove_exactly(character):
    c = character
    c.cstats['DEX'] = 16  # statmod +3
    e = Equipment({'name': 'Double AC Armor', 'mods': ['AC:+1','AC:+2'], 'maxdex': 2}, c)
    c.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    e.enable()
    assert c.cstats['AC'] == 15  # Base AC 13 (the fold: 10 + 1 + 2) + min(3, 2) capped
    e.disable()
    assert c.cstats['AC'] == 13  # 10 + 3: no armor, the base returns
    e.enable(); e.disable(); e.enable(); e.disable()
    assert c.cstats['AC'] == 13  # repeated toggles never drift
    e.enable()
    assert c.cstats['AC'] == 15  # and it comes back exactly


def test_equipping_a_second_armor_unequips_the_first(character):
    #only one armor may be worn: equipping a second silently unequips the first.
    #The strip is silent and the single cascade settles everything (the cascade
    #economy): the first armor's glyph flips and its mods come off in the same pass.
    c = character
    c.show()
    c.cstats['DEX'] = 16  # statmod +3
    plate = Equipment({'name': 'Plate', 'type': 'armor', 'baseac': 18, 'maxdex': 0}, c)
    scale = Equipment({'name': 'Scale', 'type': 'armor', 'baseac': 14, 'maxdex': 2}, c)
    c.equiplist += [plate, scale]
    plate.show()
    scale.show()
    plate.enable()
    assert c.cstats['AC'] == 18  # heavy: no DEX at all
    assert plate.equipped and not scale.equipped
    scale.enable()
    assert scale.equipped and not plate.equipped  # the first was auto-unequipped
    assert c.cstats['AC'] == 16  # 14 + min(3, 2): the new armor's own numbers
    assert plate.gui.toggleButton.text() == '\u2610'  # its glyph flipped in the same cascade
    scale.disable()
    assert c.cstats['AC'] == 13  # 10 + 3: no armor, the base returns


def test_edit_converting_to_armor_unequips_the_worn_one(character, monkeypatch):
    #the edit flow re-enables through enable(): an item edited INTO armor while
    #another armor is worn obeys the one-armor rule too (the worn one is replaced)
    from PySide6.QtWidgets import QDialog
    c = character
    c.show()
    scale = Equipment({'name': 'Scale', 'type': 'armor', 'baseac': 14, 'maxdex': 2}, c)
    c.equiplist.append(scale)
    scale.show()
    scale.enable()  # AC = 14 + 0 (DEX 10) = 14
    plate = Equipment({'name': 'Plate', 'type': 'weapon', 'hitdamage': [1, '1d8']}, c)
    c.equiplist.append(plate)
    plate.show()
    plate.enable()  # a weapon: no armor interaction, AC still 14
    assert c.cstats['AC'] == 14
    _stub_equip_dialog(monkeypatch, QDialog.Accepted,
                       {'name': 'Plate', 'type': 'armor', 'baseac': 18, 'maxdex': 0, 'prof': False, 'text': ''})
    plate.gui.edit()
    assert plate.equipped is True
    assert scale.equipped is False  # the one-armor rule fired in the edit flow
    assert c.cstats['AC'] == 18  # the new armor's Base AC, heavy: no DEX


def test_two_equipped_armors_on_load_the_first_wins(tmp_path, qapp):
    #the one-armor invariant on a hand-edited or legacy sheet that stacks two
    #equipped armors (the old model allowed it): the first in list order stays,
    #the second is silently unequipped - its mods off cstats too - and the AC
    #counts the first armor alone
    sheet = tmp_path / 'double.5e'
    sheet.write_text(
        '%%CHARACTER\nNAME=Double\nSTR=10\nDEX=16\n\n%%ATTRIBUTES\n'
        '%EQUIP\nNAME=Plate\nMODS=AC:+8\nMAXDEX=0\nEQUIPPED=YES\nTEXT=\n\n'
        '%EQUIP\nNAME=Scale\nMODS=AC:+4,STR:+2\nMAXDEX=2\nEQUIPPED=YES\nTEXT=\n\n'
        '%%NOTES\n.\n',
        encoding='utf-8')
    c = Character('TEST')
    c.load(str(sheet))
    qapp.processEvents()
    plate, scale = c.equiplist
    assert plate.equipped is True
    assert scale.equipped is False  # auto-unequipped at load
    assert c.cstats['STR'] == 10  # the second armor's mods came off with it
    assert c.cstats['AC'] == 18  # plate alone: heavy, no DEX (the stacked model said 21)
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


def test_feature_ac_mod_stacks_with_equipped_capped_armor(character):
    c = character
    c.cstats['DEX'] = 18  # statmod +4
    feat = Feature({'name': 'Armor Bonus', 'mods': ['AC:+5']}, c)
    c.featurelist.append(feat)
    e = Equipment({'name': 'Breastplate', 'mods': ['AC:+4'], 'maxdex': 2}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 21  # Base AC 14 (the fold) + 2 (capped dex) + 5 (feature)
    e.disable()
    assert c.cstats['AC'] == 19  # 10 + 4 (dex) + 5 (feature)


def test_capped_rows_without_ac_mods_become_base_ac_10_armors(character):
    #edge case pinned during the derivation rewrite, re-expressed in the category
    #model: a row whose only armor signal is its cap (no AC mods) is inferred as an
    #armor whose Base AC is the fold's floor (10 + nothing), and its cap still binds
    #the DEX contribution exactly as before. Reachable through the old equip dialog:
    #check "Limits Max DEX Mod?" with an empty bonuses field.
    c = character
    c.cstats['DEX'] = 20  # statmod +5
    cap = Equipment({'name': 'Capped Buckler', 'maxdex': 2}, c)  # no MODS: Base AC stays 10
    c.equiplist.append(cap)
    cap.enable()
    assert cap.type == 'armor'
    assert cap.baseac == 10
    assert c.cstats['AC'] == 12  # 10 + min(5, 2): the cap binds
    cap.disable()
    assert c.cstats['AC'] == 15  # 10 + 5: no armor, the base returns
    #the cap binds the same way for an armor carrying only a stat bonus: the ring
    #raises DEX, which raises what the cap holds back
    ring = Equipment({'name': 'Ring of the Cap', 'mods': ['DEX:+4'], 'maxdex': 2}, c)
    c.equiplist.append(ring)
    ring.enable()
    assert c.cstats['AC'] == 12  # DEX 24: 10 + min(7, 2)
    ring.disable()
    assert c.cstats['AC'] == 15

def test_maxdex_on_a_non_armor_row_is_ignored(character):
    #the flagged behavior change: DEX reclaim via maxdex is gone for non-armors -
    #an explicit 'other' row's maxdex key is not read at all (and a save drops it)
    e = Equipment({'name': 'Cursed Buckler', 'type': 'other', 'maxdex': 2, 'mods': ['AC:+2']}, character)
    assert e.maxdex is None  # not read: maxdex is armor-only
    saved = e.save()
    assert 'maxdex' not in saved and 'baseac' not in saved  # an 'other' row emits neither


# --- equipment categories: inference for type-less rows, the AC-mod fold, and the
# --- armor AC model (Base AC replaces 10 + DEX; the cap binds the DEX portion)

def test_type_inference_maxdex_becomes_armor_with_ac_mods_folded(character):
    #legacy rows predate the type key: a maxdex row is armor, and its AC mods fold
    #into Base AC (the old '10 + AC mods' total, preserved exactly)
    e = Equipment({'name': 'Plate', 'mods': ['AC:+8'], 'maxdex': 0}, character)
    assert e.type == 'armor'
    assert e.baseac == 18  # 10 + 8: the fold
    assert e.mods == []  # the AC mod is gone from the item
    assert e.maxdex == 0

def test_type_inference_hitdamage_becomes_weapon(character):
    e = Equipment({'name': 'Dagger', 'hitdamage': [1, '1d4']}, character)
    assert e.type == 'weapon'

def test_type_inference_plain_gear_is_other(character):
    assert Equipment({'name': 'Rope', 'mods': ['STR:+2']}, character).type == 'other'
    #an +AC ring is indistinguishable from generic gear in legacy data - and as
    #'other' it computes the same AC it always did (flat mod, no cap interaction)
    assert Equipment({'name': 'Ring of Protection', 'mods': ['AC:+1']}, character).type == 'other'

def test_explicit_type_wins_over_inference_signals(character):
    #a hitdamage-carrying row explicitly typed 'other' stays other: its hitdamage
    #is ignored (weapon-only), and so are any maxdex/baseac (armor-only)
    e = Equipment({'name': 'Oddity', 'type': 'other', 'hitdamage': [1, '1d4'], 'maxdex': 2, 'baseac': 99}, character)
    assert e.type == 'other'
    assert e.hitdamage == [0, '0']
    assert e.maxdex is None
    assert e.baseac == 10  # not read: baseac is armor-only

def test_invalid_explicit_type_is_refused(character):
    #the file boundary rejects typo'd types loudly (SheetError); Equipment.load is
    #the second line of defense for direct construction
    with pytest.raises(ValueError):
        Equipment({'name': 'Oddity', 'type': 'armour'}, character)

def test_armor_ac_mods_fold_into_an_explicit_baseac(character):
    #a hand-edited armor carrying both: the fold is lossless (the total is preserved)
    e = Equipment({'name': 'Odd Armor', 'type': 'armor', 'baseac': 16, 'mods': ['AC:+2']}, character)
    assert e.baseac == 18
    assert e.mods == []

def test_armor_replaces_the_base_ac(character):
    #the worn armor's Base AC replaces the 10 + DEX base entirely (5e: armor IS your AC)
    c = character
    c.cstats['DEX'] = 16  # statmod +3
    e = Equipment({'name': 'Studded Leather', 'type': 'armor', 'baseac': 12}, character)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 15  # 12 + 3: the full DEX modifier (uncapped)
    e.disable()
    assert c.cstats['AC'] == 13  # 10 + 3: the base returns

def test_heavy_armor_excludes_negative_dex_too(character):
    #maxdex 0: DEX never counts, bonus OR penalty (the old reclaim model's behavior)
    c = character
    c.cstats['DEX'] = 8  # statmod -1
    e = Equipment({'name': 'Plate', 'type': 'armor', 'baseac': 18, 'maxdex': 0}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 18  # no penalty
    c.cstats['DEX'] = 18
    c.update()
    assert c.cstats['AC'] == 18  # and no bonus

def test_capped_armor_still_penalizes_negative_dex(character):
    #a capped armor applies min(dexmod, cap): a negative DEX mod is not capped away
    c = character
    c.cstats['DEX'] = 8  # statmod -1
    e = Equipment({'name': 'Breastplate', 'type': 'armor', 'baseac': 14, 'maxdex': 2}, c)
    c.equiplist.append(e)
    e.enable()
    assert c.cstats['AC'] == 13  # 14 - 1

def test_armor_info_button_shows_base_ac_and_cap(character):
    c = character
    c.show()
    capped = Equipment({'name': 'Breastplate', 'type': 'armor', 'baseac': 14, 'maxdex': 2, 'mods': ['CON:+1']}, c)
    c.equiplist.append(capped)
    capped.show()
    c.update()
    assert capped.gui.infoButton.text() == 'Breastplate, +1 CON, Base AC 14, Max DEX +2'
    uncapped = Equipment({'name': 'Leather', 'type': 'armor', 'baseac': 11}, c)
    c.equiplist.append(uncapped)
    uncapped.show()
    c.update()
    assert uncapped.gui.infoButton.text() == 'Leather, Base AC 11'  # uncapped: no cap to show


# --- load() reset semantics: the edit dialog omits fields the user emptied, and
# --- load() used to treat every absent key as "keep the old value", so unchecking
# --- Max DEX, clearing the bonuses field, etc. could never take effect.

def test_load_without_maxdex_clears_the_cap(character):
    #the edit dialog emits armor as baseac + maxdex only when capped: loading the
    #output with the cap unchecked drops the cap - the armor becomes uncapped (light)
    e=Equipment({'name':'Breastplate','type':'armor','baseac':14,'maxdex': 2},character)
    character.equiplist.append(e)  #AC is derived from the equiplist: the item must be registered to count
    e.load({'name':'Breastplate','type':'armor','baseac':14}) #dialog output with "Limits Max DEX Mod?" unchecked
    assert e.maxdex is None
    e.enable()
    assert character.cstats['AC']==14 #Base AC 14, uncapped (DEX 10 -> no DEX contribution)
    e.disable()
    assert character.cstats['AC']==10

def test_load_without_mods_clears_them(character):
    e=Equipment({'name':'Cursed Blade','mods': ['STR:+2']},character)
    assert e.mods==[['STR',2]]
    e.load({'name':'Cursed Blade'}) #bonuses field cleared in the dialog
    assert e.mods==[]
    e.enable()
    assert character.cstats['STR']==10 #nothing left to apply
    e.disable()
    assert character.cstats['STR']==10

def test_load_resets_hitdamage_scaling_and_text_when_absent(character):
    e=Equipment({'name':'Axe','hitdamage': [1, '1d6'],'tohit_scaling':'STR','damage_scaling':'STR','text':'sharp'},character)
    assert e.hitdamage==[1,'1d6']
    assert e.tohit_scaling=='STR'
    assert e.damage_scaling=='STR'
    assert e.text=='sharp'
    e.load({'name':'Axe','type':'weapon'}) #to-hit/scaling/description fields cleared
    assert e.hitdamage==[0,'0']
    assert e.tohit_scaling=='no'
    assert e.damage_scaling=='no'
    assert e.text==''
    assert e.description=='(No Description)'

def test_load_with_prof_no_clears_proficiency(character):
    #regression: load() had no else-branch, so PROF=NO left a previously-set flag standing
    e=Equipment({'name':'Longsword','type':'weapon','prof': True},character)
    assert e.prof is True
    e.load({'name':'Longsword','type':'weapon','prof': False})
    assert e.prof is False

def test_load_without_equipped_key_keeps_equipped_state(character):
    #the edit flow disables before load() and re-enables after; EQUIPPED is flow state,
    #not dialog data, so an absent EQUIPPED key must not touch it
    e=Equipment({'name':'Shield','mods': ['AC:+2'],'equipped': True},character)
    character.equiplist.append(e)  #AC is derived from the equiplist: register the item...
    character.update()             #...and refresh, since construction ran before registration
    assert e.equipped is True
    assert character.cstats['AC']==12
    e.disable()
    assert e.equipped is False
    assert character.cstats['AC']==10
    e.load({'name':'Shield','mods': ['AC:+2']}) #dialog output: no EQUIPPED key
    assert e.equipped is False #state preserved through load...
    e.enable() #...and the flow re-enables
    assert e.equipped is True
    assert character.cstats['AC']==12
    e.disable()
    assert character.cstats['AC']==10

def test_full_field_weapon_loads_every_field(character):
    #the canonical document carries every field typed: all of them survive load
    #(the save -> file -> load round trip is covered by the TOML round-trip tests)
    d={'name':'Full Blade','type':'weapon','mods':['STR:+2'],'hitdamage':[1,'1d6+1'],'tohit_scaling':'STR','damage_scaling':'DEX','prof':True,'equipped':True,'text':'desc'}
    e=Equipment(d,character)
    assert e.name=='Full Blade'
    assert e.type=='weapon'
    assert e.mods==[['STR',2]]
    assert e.hitdamage==[1,'1d6+1']
    assert e.tohit_scaling=='STR'
    assert e.damage_scaling=='DEX'
    assert e.prof is True
    assert e.equipped is True
    assert e.text=='desc'
    assert e.description=='desc'
    e.disable() #revert the mods so the character's cstats stay clean

def test_full_field_armor_loads_every_field(character):
    #the armor counterpart: Base AC, cap, mods, and description all survive load;
    #weapon-only keys are not read (and vice versa - see the weapon test above)
    d={'name':'Full Armor','type':'armor','mods':['CON:+1'],'baseac':16,'maxdex':2,'equipped':True,'text':'desc'}
    e=Equipment(d,character)
    assert e.name=='Full Armor'
    assert e.type=='armor'
    assert e.mods==[['CON',1]]
    assert e.baseac==16
    assert e.maxdex==2
    assert e.equipped is True
    assert e.text=='desc'
    assert e.description=='desc'
    e.disable()


def test_equipment_construction_applies_mods_without_cascading(character, monkeypatch):
    #the same rule on the equipment side: an item constructed already equipped (the
    #file-load path) applies its mods silently. Equipment.load cascaded through
    #enable(), running one full cascade per equipped item during load - the caller's
    #final update() settled everything anyway.
    calls = []
    real_update = character.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(character, 'update', counting_update)
    base = character.cstats['STR']
    e = Equipment({'name': 'Gauntlets', 'mods': ['STR:+2'], 'equipped': True}, character)
    character.equiplist.append(e)
    assert e.equipped is True
    assert character.cstats['STR'] == base + 2  # the mods applied at construction...
    assert len(calls) == 0  # ...silently: the caller settles


# --- derived display refresh: Character.update() refreshes every equipment item's
# --- info button (to-hit/damage derive from cstats: the scaling stat and PRO), so a
# --- stat change from anywhere - character edit, feature add/edit, equip toggle -
# --- can never leave a weapon's to-hit stale. Previously only equipment's own
# --- enable/disable/edit refreshed the displays (the upc/upe flags), and nothing in
# --- Character.update() or MainWindow.refresh_displays() touched them at all.

def _stub_equip_dialog(monkeypatch, result, data):
    """Replace equipment.EquipDialog with a stub so EquipWidget.edit() can be
    exercised without a modal event loop (same pattern as test_widgets._stub_spell_dialog)."""
    import equipment as equipment_module
    class StubEquipDialog:
        def __init__(self, c, oldEquip=None): pass
        def exec(self): return result
        def get_data(self): return data
    monkeypatch.setattr(equipment_module, 'EquipDialog', StubEquipDialog)


def _make_weapon(c):
    """A STR-scaling, proficient longsword on a shown (gui-built) character."""
    weapon = Equipment({'name': 'Longsword', 'type': 'weapon', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'STR', 'damage_scaling': 'STR', 'prof': True}, c)
    c.equiplist.append(weapon)
    weapon.show()
    c.update()
    return weapon


def test_stat_edit_refreshes_weapon_display(character):
    #regression (H2): editing STR/PRO through the Edit Character dialog used to leave
    #every weapon's to-hit/damage text stale - MainWindow.refresh_displays() never touched the
    #equipment widgets - and the wrong numbers persisted until the next equip toggle.
    c = character
    c.show()
    weapon = _make_weapon(c)
    assert weapon.gui.infoButton.text() == 'Longsword, To Hit:+1, 1d8+0'  # STR 10: statmod +0, PRO 0
    #simulate StatsDialog.get_data: STR 10 -> 16 (delta applied), PRO 0 -> 3, then one c.update()
    c.cstats['STR'] += 16 - c.stats['STR']
    c.stats['STR'] = 16
    c.cstats['PRO'] += 3 - c.stats['PRO']
    c.stats['PRO'] = 3
    c.update()
    assert weapon.gui.infoButton.text() == 'Longsword, To Hit:+7, 1d8+3'  # 1 + statmod(16) + PRO 3


def test_feature_stat_bonus_refreshes_weapon_display(character):
    #regression (H3): adding a feature with a stat bonus used to leave weapon displays
    #stale the same way - Feature.enable/disable call c.update(), but nothing in that
    #path refreshed the equipment widgets.
    c = character
    c.show()
    weapon = _make_weapon(c)
    assert weapon.gui.infoButton.text() == 'Longsword, To Hit:+1, 1d8+0'
    #MainWindow.new_feature's order: construct (enable() applies the mods + cascades) -> append -> show -> update
    belt = Feature({'name': 'Belt of Giant Strength', 'mods': ['STR:+2']}, c)
    c.featurelist.append(belt)
    belt.show()
    c.update()
    assert c.cstats['STR'] == 12
    assert weapon.gui.infoButton.text() == 'Longsword, To Hit:+2, 1d8+1'  # statmod(12) = +1


def test_feature_edit_refreshes_weapon_display(character, monkeypatch):
    #the same staleness applied to editing a feature's bonuses (disable -> load -> enable)
    import features as features_module
    from PySide6.QtWidgets import QDialog
    c = character
    c.show()
    weapon = _make_weapon(c)
    belt = Feature({'name': 'Belt of Giant Strength', 'mods': ['STR:+2']}, c)
    c.featurelist.append(belt)
    belt.show()
    c.update()
    assert weapon.gui.infoButton.text() == 'Longsword, To Hit:+2, 1d8+1'
    class StubFeatureDialog:
        def __init__(self, c, oldFeature=None): pass
        def exec(self): return QDialog.Accepted
        def get_data(self): return {'name': 'Belt of Giant Strength', 'mods': ['STR:+4'], 'text': ''}
    monkeypatch.setattr(features_module, 'FeatureDialog', StubFeatureDialog)
    belt.gui.edit()
    assert c.cstats['STR'] == 14
    assert weapon.gui.infoButton.text() == 'Longsword, To Hit:+3, 1d8+2'  # statmod(14) = +2


def test_edit_cancel_leaves_equipped_item_equipped(loaded_character, monkeypatch):
    #canceling an edit must be a clean no-op. The old code disabled the item BEFORE
    #opening the dialog and never re-enabled it on Rejected, so canceling silently
    #unequipped the item (AC dropped, glyph flipped, sheet marked modified).
    #FeatureWidget.edit already handled cancel correctly; equipment now matches.
    from PySide6.QtWidgets import QDialog
    c = loaded_character
    item = next(e for e in c.equiplist if e.equipped)
    ac_before = c.cstats['AC']
    c.gui.is_clean = True
    _stub_equip_dialog(monkeypatch, QDialog.Rejected, None)
    item.gui.edit()
    assert item.equipped is True
    assert c.cstats['AC'] == ac_before
    assert c.gui.is_clean is True  # nothing changed: the sheet stays clean
    assert not c.gui.windowTitle().startswith('*')


def test_edit_unequipped_item_refreshes_display_and_marks_dirty(loaded_character, monkeypatch):
    #an unequipped item's mods are not in cstats, so its edit only needs a display
    #refresh and a dirty mark - no full cascade (the ItemWidget.edit pattern).
    from PySide6.QtWidgets import QDialog
    c = loaded_character
    item = next(e for e in c.equiplist if not e.equipped)
    c.gui.is_clean = True
    _stub_equip_dialog(monkeypatch, QDialog.Accepted,
                       {'name': item.name, 'mods': [], 'prof': False, 'text': ''})
    item.gui.edit()
    assert c.gui.is_clean is False  # the edit changes saved data
    assert item.gui.infoButton.text() == item.name  # repainted with the new (empty) stats


# --- edit-path cascade economy and the stripped-MAXHP HP clamp ---
# FeatureWidget.edit and EquipWidget.edit (equipped branch) used to run disable() ->
# load() -> enable(), and since both primitives end with c.update(), TWO full cascades
# per edit. The middle one was wasted (nothing observed the stripped state), and worse,
# it clamped HP against the TRANSIENTLY STRIPPED MAXHP: any edit of a MAXHP-granting
# feature or equipped item silently lost HP whenever the character was above
# (max - granted), even a name-only edit. A reducing edit over-clamped to the stripped
# max instead of the final one. The fix gives enable/disable a refresh keyword: the
# edit flows strip/apply silently and run ONE final cascade against the final state.

def _stub_feature_dialog(monkeypatch, data):
    """Replace features.FeatureDialog with an accepting stub (same pattern as
    _stub_equip_dialog) so FeatureWidget.edit() can be exercised headlessly."""
    import features as features_module
    from PySide6.QtWidgets import QDialog
    class StubFeatureDialog:
        def __init__(self, c, oldFeature=None): pass
        def exec(self): return QDialog.Accepted
        def get_data(self): return data
    monkeypatch.setattr(features_module, 'FeatureDialog', StubFeatureDialog)


def test_feature_edit_preserves_hp_when_bonus_unchanged(character, monkeypatch):
    #regression: a name-only edit of a MAXHP-granting feature used to lose HP down to
    #the stripped max (the middle cascade clamped HP against the transiently reduced
    #MAXHP). Strip/apply now runs silently, so an unchanged bonus leaves HP untouched.
    c = character
    c.show()
    feat = Feature({'name': 'Tough', 'mods': ['MAXHP:+5'], 'text': ''}, c)
    c.featurelist.append(feat)
    feat.show()
    c.stats['HP'] = c.cstats['MAXHP']  # top off to the modified max
    c.update()
    hp_before = c.stats['HP']
    _stub_feature_dialog(monkeypatch, {'name': 'Tougher', 'mods': ['MAXHP:+5'], 'text': ''})
    feat.gui.edit()
    assert c.cstats['MAXHP'] == hp_before  # the bonus is unchanged: the max holds
    assert c.stats['HP'] == hp_before  # and HP is untouched


def test_feature_edit_clamps_hp_to_final_max_when_bonus_reduced(character, monkeypatch):
    #regression: reducing MAXHP +5 -> +2 used to clamp HP to the STRIPPED max (base,
    #losing 5) because the middle cascade ran while the whole bonus was off. The
    #single final cascade must clamp to the FINAL max (base + 2): lose exactly 3.
    c = character
    c.show()
    feat = Feature({'name': 'Tough', 'mods': ['MAXHP:+5'], 'text': ''}, c)
    c.featurelist.append(feat)
    feat.show()
    c.stats['HP'] = c.cstats['MAXHP']  # top off to the modified max
    c.update()
    hp_before = c.stats['HP']
    _stub_feature_dialog(monkeypatch, {'name': 'Tough', 'mods': ['MAXHP:+2'], 'text': ''})
    feat.gui.edit()
    assert c.cstats['MAXHP'] == hp_before - 3  # the max dropped by exactly the bonus cut
    assert c.stats['HP'] == c.cstats['MAXHP']  # HP clamps to the FINAL max, not below it


def test_feature_edit_cascades_once_and_marks_dirty(character, monkeypatch):
    #the edit must refresh exactly once (the old disable->load->enable ran two full
    #cascades, the middle one wasted) and still dirty the sheet - the final cascade
    #is the refresh and the dirty-marking mechanism.
    c = character
    c.show()
    feat = Feature({'name': 'Tough', 'mods': ['MAXHP:+5'], 'text': ''}, c)
    c.featurelist.append(feat)
    feat.show()
    c.update()
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)
    c.gui.is_clean = True
    _stub_feature_dialog(monkeypatch, {'name': 'Tougher', 'mods': ['MAXHP:+5'], 'text': ''})
    feat.gui.edit()
    assert len(calls) == 1  # one complete post-edit refresh, not two
    assert c.gui.is_clean is False  # the edit changes saved data: sheet marked modified


def test_equipped_item_edit_preserves_hp_when_bonus_unchanged(character, monkeypatch):
    #regression: same stripped-MAXHP clamp on the equipment edit path - even a
    #name-only edit of an equipped MAXHP item silently lost HP.
    from PySide6.QtWidgets import QDialog
    c = character
    c.show()
    armor = Equipment({'name': 'Plate', 'mods': ['MAXHP:+5']}, c)
    c.equiplist.append(armor)
    armor.show()
    armor.enable()  # equip: applies the mods and cascades
    c.stats['HP'] = c.cstats['MAXHP']  # top off to the modified max
    c.update()
    hp_before = c.stats['HP']
    _stub_equip_dialog(monkeypatch, QDialog.Accepted,
                       {'name': 'Plate+', 'mods': ['MAXHP:+5'], 'prof': False, 'text': ''})
    armor.gui.edit()
    assert armor.equipped is True  # the edit never touches the equip state
    assert c.cstats['MAXHP'] == hp_before
    assert c.stats['HP'] == hp_before  # unchanged bonus: HP untouched


def test_equipped_item_edit_clamps_hp_to_final_max_when_bonus_reduced(character, monkeypatch):
    #the equipment counterpart: +5 -> +2 must clamp HP to the final max (lose 3),
    #not to the stripped one (lose 5).
    from PySide6.QtWidgets import QDialog
    c = character
    c.show()
    armor = Equipment({'name': 'Plate', 'mods': ['MAXHP:+5']}, c)
    c.equiplist.append(armor)
    armor.show()
    armor.enable()
    c.stats['HP'] = c.cstats['MAXHP']
    c.update()
    hp_before = c.stats['HP']
    _stub_equip_dialog(monkeypatch, QDialog.Accepted,
                       {'name': 'Plate', 'mods': ['MAXHP:+2'], 'prof': False, 'text': ''})
    armor.gui.edit()
    assert c.cstats['MAXHP'] == hp_before - 3
    assert c.stats['HP'] == c.cstats['MAXHP']  # clamps to the FINAL max, not below it


def test_equipped_item_edit_cascades_once_and_marks_dirty(character, monkeypatch):
    #same cascade-economy pin on the equipment path: exactly one c.update() per
    #equipped-item edit, and the sheet is still marked modified.
    from PySide6.QtWidgets import QDialog
    c = character
    c.show()
    armor = Equipment({'name': 'Plate', 'mods': ['MAXHP:+5']}, c)
    c.equiplist.append(armor)
    armor.show()
    armor.enable()
    c.update()
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)
    c.gui.is_clean = True
    _stub_equip_dialog(monkeypatch, QDialog.Accepted,
                       {'name': 'Plate', 'mods': ['MAXHP:+5'], 'prof': False, 'text': ''})
    armor.gui.edit()
    assert len(calls) == 1
    assert c.gui.is_clean is False


def test_info_button_text_and_toggle_glyph_format(character):
    #format lock: nothing asserted the info-button string or the equip glyph before,
    #so a refresh refactor could silently change the to-hit/damage format. These pin
    #every branch of the display string: mods listed, zero-mods skipped, proficient
    #to-hit includes PRO, the damage suffix is the scaling modifier, items without
    #damage show no to-hit section, and the glyph tracks the equip state.
    c = character
    c.show()
    c.cstats['STR'] = 16  # statmod +3
    e = Equipment({'name': 'Flame Tongue', 'mods': ['STR:+2'], 'hitdamage': [1, '1d8+1'], 'tohit_scaling': 'STR', 'damage_scaling': 'STR', 'prof': True}, c)
    c.equiplist.append(e)
    e.show()
    c.update()
    assert e.gui.toggleButton.text() == '\u2610'  # unequipped: empty box
    assert e.gui.infoButton.text() == 'Flame Tongue, +2 STR, To Hit:+4, 1d8+1+3'
    e.enable()
    assert e.gui.toggleButton.text() == '\u2611'  # equipped: checked box
    assert e.gui.infoButton.text() == 'Flame Tongue, +2 STR, To Hit:+5, 1d8+1+4'  # STR now 18: statmod +4
    e.disable()
    assert e.gui.toggleButton.text() == '\u2610'
    assert e.gui.infoButton.text() == 'Flame Tongue, +2 STR, To Hit:+4, 1d8+1+3'
    plain = Equipment({'name': 'Rope', 'mods': ['STR:+0']}, c)  # a zero mod is skipped, not printed
    c.equiplist.append(plain)
    plain.show()
    c.update()
    assert plain.gui.infoButton.text() == 'Rope'


def test_refresh_display_covers_every_branch(character):
    #characterization lock for the to-hit/damage construction: refresh_display builds
    #the string from independent contributions - PROF and the TO-HIT scaling add to the
    #to-hit, the DAMAGE scaling alone appends {statmod:+d} to the damage - and the two
    #scalings are independent of each other (each names one ability or none). This
    #pins the exact info-button string for every branch, so collapsing them is
    #provably behavior-changing.
    #STR 16 -> statmod +3; DEX 14 -> statmod +2 (a different ability, so mixed
    #scaling is distinguishable); PRO set to 2 so the proficient branch is
    #distinguishable from the non-proficient one (with PRO 0 the two would coincide).
    c = character
    c.show()
    c.cstats['STR'] = 16  # statmod +3
    c.cstats['DEX'] = 14  # statmod +2
    c.cstats['PRO'] = 2
    cases = [
        #proficient + both scalings: to-hit = base + PRO + statmod; damage suffix = statmod
        (Equipment({'name': 'ProfBoth', 'type': 'weapon', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'STR', 'damage_scaling': 'STR', 'prof': True}, c),
         'ProfBoth, To Hit:+6, 1d8+3'),
        #proficient + to-hit scaling only: the damage gets no suffix
        (Equipment({'name': 'ProfToHitOnly', 'type': 'weapon', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'STR', 'damage_scaling': 'no', 'prof': True}, c),
         'ProfToHitOnly, To Hit:+6, 1d8'),
        #proficient + damage scaling only: to-hit gets no modifier, the damage does
        (Equipment({'name': 'ProfDamageOnly', 'type': 'weapon', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'no', 'damage_scaling': 'STR', 'prof': True}, c),
         'ProfDamageOnly, To Hit:+3, 1d8+3'),
        #non-proficient + both: to-hit = base + statmod; damage suffix = statmod
        (Equipment({'name': 'NoProfBoth', 'type': 'weapon', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'STR', 'damage_scaling': 'STR', 'prof': False}, c),
         'NoProfBoth, To Hit:+4, 1d8+3'),
        #mixed abilities: to-hit scales STR (+3), damage scales DEX (+2)
        (Equipment({'name': 'MixedScaling', 'type': 'weapon', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'STR', 'damage_scaling': 'DEX', 'prof': True}, c),
         'MixedScaling, To Hit:+6, 1d8+2'),
        #non-proficient + no scaling: to-hit = base; no damage suffix
        (Equipment({'name': 'NoProfNoScaling', 'type': 'weapon', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'no', 'damage_scaling': 'no', 'prof': False}, c),
         'NoProfNoScaling, To Hit:+1, 1d8'),
        #no damage (hitdamage defaults to [0,'0']): no to-hit section at all
        (Equipment({'name': 'NoDamage', 'type': 'weapon', 'tohit_scaling': 'STR', 'damage_scaling': 'STR', 'prof': True}, c),
         'NoDamage'),
    ]
    for e, _ in cases:
        c.equiplist.append(e)
        e.show()
    c.update()
    for e, expected in cases:
        assert e.gui.infoButton.text() == expected


def test_mixed_case_scaling_displays_without_crash(character):
    #regression: refresh_display's scaling guard was case-insensitive
    #(scaling.lower()) but the cstats lookup was case-sensitive (cstats[scaling]),
    #so a hand-edited sheet storing mixed-case scaling (e.g. 'Str') passed the
    #guard and then raised KeyError on the lookup. The lookup now normalizes to
    #upper so guard and lookup agree. (The EquipDialog only offers uppercase, so
    #only a hand-edited file can reach this.)
    c = character
    c.show()
    c.cstats['STR'] = 16  # statmod +3
    c.cstats['PRO'] = 2
    e = Equipment({'name': 'Odd Case', 'type': 'weapon', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'Str', 'damage_scaling': 'sTR', 'prof': True}, c)
    c.equiplist.append(e)
    e.show()
    c.update()
    #prof + scaling: to-hit = base + PRO + statmod = 1 + 2 + 3 = 6; damage suffix = +3
    assert e.gui.infoButton.text() == 'Odd Case, To Hit:+6, 1d8+3'


# --- regression: mixed-case scaling was stored as written, so the first edit
# --- erased it. The combo offers only the uppercase scores: setCurrentText('dex')
# --- matched nothing, get_data omitted the key, and load's default reset the item
# --- to 'no' scaling. A valid score is now stored canonical at load (see
# --- Equipment.load); these pins cover the normalization, the round-trip, and the
# --- canonical save. A later pin covers the value the combo does not offer at all:
# --- an unknown hand-written scaling is kept listed and selected, so an edit
# --- preserves it instead of erasing it.

def test_load_canonicalizes_mixed_case_scaling(character):
    # a valid ability score is stored uppercase, whatever case the file carries
    assert Equipment({'name': 'Longbow', 'type': 'weapon', 'tohit_scaling': 'dex'}, character).tohit_scaling == 'DEX'
    assert Equipment({'name': 'Longbow', 'type': 'weapon', 'damage_scaling': 'Str'}, character).damage_scaling == 'STR'
    assert Equipment({'name': 'Longbow', 'type': 'weapon', 'tohit_scaling': 'DEX', 'damage_scaling': 'CON'}, character).tohit_scaling == 'DEX'  # canonical: a no-op
    # anything that is not a valid score stays exactly as written: 'no' is the
    # canonical none-value, '' and typos are untouched (a typo does nothing at
    # runtime, and erasing hand-written text is worse than keeping it)
    assert Equipment({'name': 'Longbow', 'type': 'weapon', 'tohit_scaling': 'no'}, character).tohit_scaling == 'no'
    assert Equipment({'name': 'Longbow', 'type': 'weapon', 'damage_scaling': ''}, character).damage_scaling == ''
    assert Equipment({'name': 'Longbow', 'type': 'weapon', 'tohit_scaling': 'strnegth'}, character).tohit_scaling == 'strnegth'

def test_legacy_scaling_seeds_both_keys(character):
    # the migration: a row with the single legacy 'scaling' key and neither new key
    # seeds BOTH from it, so an old weapon scales exactly as before
    e = Equipment({'name': 'Longbow', 'hitdamage': [1, '1d8'], 'scaling': 'dex'}, character)
    assert e.tohit_scaling == 'DEX'
    assert e.damage_scaling == 'DEX'

def test_new_keys_win_over_legacy_scaling(character):
    # a row carrying either new key postdates the split: the legacy key is ignored,
    # and an absent new key means 'no' - the dialog omits a cleared combo, and that
    # must not resurrect the legacy key's value
    e = Equipment({'name': 'Longbow', 'type': 'weapon', 'scaling': 'STR', 'tohit_scaling': 'DEX', 'damage_scaling': 'no'}, character)
    assert e.tohit_scaling == 'DEX'
    assert e.damage_scaling == 'no'
    half = Equipment({'name': 'Longbow', 'type': 'weapon', 'scaling': 'STR', 'tohit_scaling': 'DEX'}, character)
    assert half.tohit_scaling == 'DEX'
    assert half.damage_scaling == 'no'  # absent, post-split: 'no', not the legacy value

def test_edit_roundtrip_preserves_mixed_case_scaling(character):
    # the regression pin: the real dialog must display, carry, and reload both stats
    e = Equipment({'name': 'Longbow', 'hitdamage': [1, '1d8'], 'tohit_scaling': 'dex', 'damage_scaling': 'con'}, character)
    dialog = EquipDialog(character, e)
    assert dialog.tohit_scaling.currentText() == 'DEX'  # the combos can display the canonical form
    assert dialog.damage_scaling.currentText() == 'CON'
    assert dialog.get_data()['tohit_scaling'] == 'DEX'
    assert dialog.get_data()['damage_scaling'] == 'CON'
    e.load(dialog.get_data())  # the edit flow's reload: both stats survive
    assert e.tohit_scaling == 'DEX'
    assert e.damage_scaling == 'CON'

def test_save_writes_canonical_scaling(character):
    # the self-heal: the next save writes the canonical form under the new keys, so
    # a hand-edited 'dex' is gone from the file after one save - and the legacy
    # 'scaling' key is never written again
    e = Equipment({'name': 'Longbow', 'type': 'weapon', 'tohit_scaling': 'dex'}, character)
    saved = e.save()
    assert saved['tohit_scaling'] == 'DEX'
    assert 'scaling' not in saved

def test_edit_roundtrip_preserves_unknown_scaling(character):
    # regression pin: a hand-written scaling the combos do not offer survives an
    # accepted edit. Equipment.load keeps unknown values exactly as written ('a typo
    # does nothing at runtime, and erasing hand-written text is worse than keeping
    # it'), but the dialog could not display them: setCurrentText matched nothing,
    # get_data omitted the key, and load's default reset the item to 'no' scaling
    # on any edit - even a name-only one. The dialog now keeps the value listed and
    # selected (the treatment SpellDialog gives a lookup missing from the spell
    # database), so the edit round-trip honors the same rule the loader does.
    e = Equipment({'name': 'Odd Blade', 'type': 'weapon', 'tohit_scaling': 'weird-stat', 'damage_scaling': 'odd-damage'}, character)
    dialog = EquipDialog(character, e)
    assert dialog.tohit_scaling.currentText() == 'weird-stat'  # listed and selected, not dropped
    assert dialog.damage_scaling.currentText() == 'odd-damage'
    assert dialog.get_data()['tohit_scaling'] == 'weird-stat'  # carried through the edit
    assert dialog.get_data()['damage_scaling'] == 'odd-damage'
    e.load(dialog.get_data())
    assert e.tohit_scaling == 'weird-stat'  # and restored by the edit flow's reload
    assert e.damage_scaling == 'odd-damage'

def test_edit_roundtrip_of_the_none_scalings_is_unchanged(character):
    # the two none-values keep today's behavior: 'no' is the canonical none-value
    # (the combos start empty and the keys are omitted), and '' still normalizes to
    # 'no' through an edit - both mean 'no scaling', and neither is hand-written
    # text worth preserving
    no = Equipment({'name': 'A', 'type': 'weapon', 'tohit_scaling': 'no', 'damage_scaling': 'no'}, character)
    d_no = EquipDialog(character, no)
    assert d_no.tohit_scaling.currentText() == ''
    assert d_no.damage_scaling.currentText() == ''
    assert 'tohit_scaling' not in d_no.get_data() and 'damage_scaling' not in d_no.get_data()
    empty = Equipment({'name': 'B', 'type': 'weapon', 'tohit_scaling': '', 'damage_scaling': ''}, character)
    d_empty = EquipDialog(character, empty)
    assert d_empty.tohit_scaling.currentText() == ''
    assert d_empty.damage_scaling.currentText() == ''
    reloaded = Equipment({'name': 'B', 'type': 'weapon', 'tohit_scaling': '', 'damage_scaling': ''}, character)
    reloaded.load(d_empty.get_data())
    assert reloaded.tohit_scaling == 'no'
    assert reloaded.damage_scaling == 'no'

def test_edit_roundtrip_preserves_out_of_range_armor_values(character):
    # regression pin: the file layer accepts any integer for baseac/maxdex, and the model
    # gives out-of-default values real meaning (recompute_ac reads a negative maxdex as a
    # penalizing cap), but the dialog's spinboxes kept Qt's default 0-99 range, so a
    # hand-edited value (baseac 250, maxdex 150) opened fine and then silently clamped to
    # 99 on any edit - the same bug class as the HP dialogs' uncap (d7309d4). The dialog
    # must display and carry every value a hand-edited sheet can hold.
    e = Equipment({'name': 'Weird Plate', 'type': 'armor', 'baseac': 250, 'maxdex': 150}, character)
    dialog = EquipDialog(character, e)
    assert dialog.baseac.value() == 250  # displayed, not clamped
    assert dialog.maxdexcheck.isChecked() and dialog.maxdex.value() == 150
    data = dialog.get_data()
    assert data['baseac'] == 250 and data['maxdex'] == 150  # carried through the edit
    e.load(data)  # the edit flow's reload: both survive
    assert e.baseac == 250
    assert e.maxdex == 150

def test_edit_roundtrip_preserves_a_negative_maxdex(character):
    # a negative cap is a real model value (recompute_ac: a capped armor's negative DEX
    # mod still penalizes), and the spinbox's old minimum=0 clamped it to 0 - heavy-armor
    # behavior, a different AC - on any edit
    e = Equipment({'name': 'Cursed Mail', 'type': 'armor', 'baseac': 13, 'maxdex': -1}, character)
    dialog = EquipDialog(character, e)
    assert dialog.maxdex.value() == -1
    data = dialog.get_data()
    assert data['maxdex'] == -1
    e.load(data)
    assert e.maxdex == -1

def test_save_formats_mods_with_explicit_signs(character):
    # the write side of the MODS contract: save() emits 'KEY:+VAL' strings with the
    # explicit sign whatever the source entry looked like - the same shape the edit
    # dialogs produce and parse_mods reads back (the round trip is pinned in
    # tests/test_mod_validation.py)
    e = Equipment({'name': 'Gauntlets', 'mods': ['STR:+2', 'CON:-1', 'AC:+0']}, character)
    assert e.save()['mods'] == ['STR:+2', 'CON:-1', 'AC:+0']

def test_feature_save_formats_mods_with_explicit_signs(character):
    feat = Feature({'name': 'Tough', 'mods': ['MAXHP:+5', 'STR:-2'], 'text': ''}, character)
    assert feat.save()['mods'] == ['MAXHP:+5', 'STR:-2']

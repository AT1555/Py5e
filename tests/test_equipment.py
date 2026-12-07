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


def test_capped_item_without_ac_mods_reclaims_dex_excess(character):
    #edge case pinned during pre-push review of the derivation rewrite: ac_contribution()
    #keys the DEX reclaim on the item's MAXDEX cap alone, with no requirement that the item
    #also carry an AC mod - so equipping a capped item with no AC bonus reclaims the DEX
    #excess its cap doesn't allow. The pre-rewrite code only touched AC when the item had
    #an AC mod, so this case did nothing there; the derivation model applies its one rule
    #consistently instead (the cap is a property of the item; the pure function has no
    #AC-mod precondition and no branch logic beyond the cap itself). Reachable through the
    #equip dialog: check "Limits Max DEX Mod?" with an empty bonuses field.
    c = character
    c.cstats['DEX'] = 20  # statmod +5
    cap = Equipment({'NAME': 'Capped Buckler', 'MAXDEX': '2'}, c)  # no MODS: no AC bonus of its own
    c.equiplist.append(cap)
    cap.enable()
    assert c.cstats['AC'] == 12  # 10 + 5 (dex) - 3 (excess over the cap of 2)
    cap.disable()
    assert c.cstats['AC'] == 15  # 10 + 5: nothing reclaimed once the cap is gone
    #the same rule compounds for a stat-bonus item carrying a cap: the ring raises DEX,
    #which raises the excess it reclaims
    ring = Equipment({'NAME': 'Ring of the Cap', 'MODS': 'DEX:+4', 'MAXDEX': '2'}, c)
    c.equiplist.append(ring)
    ring.enable()
    assert c.cstats['AC'] == 12  # DEX 24: 10 + 7 (dex) - 5 (excess over the cap of 2)
    ring.disable()
    assert c.cstats['AC'] == 15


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


# --- derived display refresh: Character.update() refreshes every equipment item's
# --- info button (to-hit/damage derive from cstats: the scaling stat and PRO), so a
# --- stat change from anywhere - character edit, feature add/edit, equip toggle -
# --- can never leave a weapon's to-hit stale. Previously only equipment's own
# --- enable/disable/edit refreshed the displays (the upc/upe flags), and nothing in
# --- Character.update() or MainWindow.update() touched them at all.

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
    weapon = Equipment({'NAME': 'Longsword', 'HITDAMAGE': '1 1d8', 'SCALING': 'STR', 'PROF': 'YES'}, c)
    c.equiplist.append(weapon)
    weapon.show()
    c.update()
    return weapon


def test_stat_edit_refreshes_weapon_display(character):
    #regression (H2): editing STR/PRO through the Edit Character dialog used to leave
    #every weapon's to-hit/damage text stale - MainWindow.update() never touched the
    #equipment widgets - and the wrong numbers persisted until the next equip toggle.
    from PySide6.QtWidgets import QDialog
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
    belt = Feature({'NAME': 'Belt of Giant Strength', 'MODS': 'STR:+2'}, c)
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
    belt = Feature({'NAME': 'Belt of Giant Strength', 'MODS': 'STR:+2'}, c)
    c.featurelist.append(belt)
    belt.show()
    c.update()
    assert weapon.gui.infoButton.text() == 'Longsword, To Hit:+2, 1d8+1'
    class StubFeatureDialog:
        def __init__(self, c, oldFeature=None): pass
        def exec(self): return QDialog.Accepted
        def get_data(self): return {'NAME': 'Belt of Giant Strength', 'MODS': 'STR:+4', 'TEXT': ''}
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
    c.gui.quitAllowed = True
    _stub_equip_dialog(monkeypatch, QDialog.Rejected, None)
    item.gui.edit()
    assert item.equipped is True
    assert c.cstats['AC'] == ac_before
    assert c.gui.quitAllowed is True  # nothing changed: the sheet stays clean
    assert not c.gui.windowTitle().startswith('*')


def test_edit_unequipped_item_refreshes_display_and_marks_dirty(loaded_character, monkeypatch):
    #an unequipped item's mods are not in cstats, so its edit only needs a display
    #refresh and a dirty mark - no full cascade (the ItemWidget.edit pattern).
    from PySide6.QtWidgets import QDialog
    c = loaded_character
    item = next(e for e in c.equiplist if not e.equipped)
    c.gui.quitAllowed = True
    _stub_equip_dialog(monkeypatch, QDialog.Accepted,
                       {'NAME': item.name, 'MODS': '', 'HITDAMAGE': '', 'PROF': 'NO', 'TEXT': ''})
    item.gui.edit()
    assert c.gui.quitAllowed is False  # the edit changes saved data
    assert item.gui.infoButton.text() == item.name  # repainted with the new (empty) stats


def test_info_button_text_and_toggle_glyph_format(character):
    #format lock: nothing asserted the info-button string or the equip glyph before,
    #so a refresh refactor could silently change the to-hit/damage format. These pin
    #every branch of the display string: mods listed, zero-mods skipped, proficient
    #to-hit includes PRO, the damage suffix is the scaling modifier, items without
    #damage show no to-hit section, and the glyph tracks the equip state.
    c = character
    c.show()
    c.cstats['STR'] = 16  # statmod +3
    e = Equipment({'NAME': 'Flame Tongue', 'MODS': 'STR:+2', 'HITDAMAGE': '1 1d8+1', 'SCALING': 'STR', 'PROF': 'YES'}, c)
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
    plain = Equipment({'NAME': 'Rope', 'MODS': 'STR:+0'}, c)  # a zero mod is skipped, not printed
    c.equiplist.append(plain)
    plain.show()
    c.update()
    assert plain.gui.infoButton.text() == 'Rope'

"""Tests for the character sheet's game-rule computations: rest semantics,
dynamic (skill/score/formula-based) ability maximums, Jack of All Trades,
expertise-requires-proficiency, and the stats/cstats split (HP/TEMPHP are
stats-only)."""
from abilities import Ability
from features import Feature
from utilities import statmod


def _make_ability(c, name, maxuses, resttype):
    ability = Ability({'name': name, 'max': maxuses, 'rest': resttype, 'text': ''}, c)
    c.abilitylist.append(ability)
    ability.show()
    return ability


# ---------------- rest ----------------

def test_long_rest_restores_sr_and_lr_abilities_but_not_day(character):
    c = character
    c.show()
    sr = _make_ability(c, 'Second Wind', 2, 'SR')
    lr = _make_ability(c, 'Lucky', 3, 'LR')
    day = _make_ability(c, 'Thunderstone', 1, 'Day')
    for ability in (sr, lr, day): ability.numleft = 0
    c.rest('LR')
    assert sr.numleft == 2  # a Long Rest also triggers the Short Rest effects
    assert lr.numleft == 3
    assert day.numleft == 0


def test_short_rest_restores_only_short_rest_abilities(character):
    c = character
    c.show()
    sr = _make_ability(c, 'Second Wind', 2, 'SR')
    lr = _make_ability(c, 'Lucky', 3, 'LR')
    day = _make_ability(c, 'Thunderstone', 1, 'Day')
    for ability in (sr, lr, day): ability.numleft = 0
    c.rest('SR')
    assert sr.numleft == 2
    assert lr.numleft == 0
    assert day.numleft == 0


def test_day_rest_restores_only_day_abilities(character):
    c = character
    c.show()
    sr = _make_ability(c, 'Second Wind', 2, 'SR')
    lr = _make_ability(c, 'Lucky', 3, 'LR')
    day = _make_ability(c, 'Thunderstone', 1, 'Day')
    for ability in (sr, lr, day): ability.numleft = 0
    c.rest('DAY')
    assert sr.numleft == 0
    assert lr.numleft == 0
    assert day.numleft == 1


def test_long_rest_sets_hp_to_current_max_and_clears_temp_hp(character):
    c = character
    c.show()
    c.stats['MAXHP'] = 20
    c.cstats['MAXHP'] = 20
    aid = Feature({'name': 'Aid', 'mods': ['MAXHP:+5']}, c)  # raises the current max to 25
    c.featurelist.append(aid)
    assert c.cstats['MAXHP'] == 25
    c.stats['HP'] = 10
    c.stats['TEMPHP'] = 5
    c.rest('LR')
    assert c.stats['HP'] == 25  # restored to the modified max, not the base 20
    assert c.stats['TEMPHP'] == 0


def test_short_rest_does_not_heal_or_clear_temp_hp(character):
    c = character
    c.stats['MAXHP'] = 20
    c.cstats['MAXHP'] = 20
    c.stats['HP'] = 10
    c.stats['TEMPHP'] = 5
    c.rest('SR')
    assert c.stats['HP'] == 10
    assert c.stats['TEMPHP'] == 5


def test_long_rest_cascades_once_however_many_abilities_refill(character, monkeypatch):
    # Ability.rest used to run a full Character.update cascade for every refilled
    # ability (the old-old code ran one for EVERY ability on every pass; the
    # December cleanup halved that, but a Long Rest still ran one per refill: a
    # 15-ability sheet paid ~12). Character.rest() ends with one update() that
    # refreshes everything, so the per-ability cascades were redundant: the only
    # thing they uniquely provided was repainting the refilled ability's own
    # buttons (the cascade's ability loop repaints only when the MAX changed).
    # Ability.update() now repaints itself and marks dirty WITHOUT cascading, so a
    # rest - however many abilities it refills - runs exactly one cascade.
    c = character
    c.show()
    sr = _make_ability(c, 'Second Wind', 2, 'SR')
    lr = _make_ability(c, 'Lucky', 3, 'LR')
    full = _make_ability(c, 'Full Well', 2, 'SR')
    full.numleft = 2  # already full: an SR rest changes nothing for it
    sr.numleft = 0
    lr.numleft = 0
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)
    c.rest('LR')
    assert sr.numleft == 2  # refilled on the SR pass of the Long Rest
    assert lr.numleft == 3
    assert full.numleft == 2
    assert len(calls) == 1  # the final update only: the refills repaint themselves
    assert sr.gui.infoButton.text() == '2/2: Second Wind'  # the refill is painted, not just stored


# ---------------- abilities maintain themselves without cascading ----------------

def test_ability_use_unuse_repaint_and_dirty_without_cascading(character, monkeypatch):
    #use/unuse change only the ability's own saved count - nothing derived from
    #cstats - so they repaint their buttons and mark the sheet dirty. The full
    #cascade they used to run rebuilt every label on the sheet for a number only
    #this ability displays.
    character.show()
    calls = []
    real_update = character.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(character, 'update', counting_update)
    ability = _make_ability(character, 'Lucky', 3, 'SR')
    ability.numleft = 3
    ability.refresh_display()
    calls.clear()
    character.gui.is_clean = True
    ability.use()
    assert ability.numleft == 2
    assert len(calls) == 0  # no cascade: nothing derived changed
    assert character.gui.is_clean is False  # the count is saved data: the sheet is dirty
    assert ability.gui.infoButton.text() == '2/3: Lucky'  # repainted
    ability.unuse()
    assert ability.numleft == 3
    assert len(calls) == 0
    assert character.gui.is_clean is False
    assert ability.gui.infoButton.text() == '3/3: Lucky'


def test_ability_edit_repaint_and_dirty_without_cascading(character, monkeypatch):
    #editing an ability changes only its own saved data (name/max/rest type):
    #recompute its maximum, repaint, mark dirty - no full cascade. (Nothing
    #elsewhere on the sheet derives from an ability's existence.)
    import abilities as abilities_module
    from PySide6.QtWidgets import QDialog
    character.show()
    calls = []
    real_update = character.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(character, 'update', counting_update)
    ability = _make_ability(character, 'Lucky', 3, 'SR')
    ability.numleft = 1
    ability.refresh_display()
    calls.clear()
    character.gui.is_clean = True
    class StubAbilityDialog:
        def __init__(self, c, oldAbility=None): pass
        def exec(self): return QDialog.Accepted
        def get_data(self): return {'name': 'Fortune', 'max': '5', 'rest': 'LR', 'spellslot': False, 'text': ''}
    monkeypatch.setattr(abilities_module, 'AbilityDialog', StubAbilityDialog)
    ability.gui.edit()
    assert ability.name == 'Fortune'
    assert ability.maxnum == 5
    assert len(calls) == 0  # no cascade: nothing derived changed
    assert character.gui.is_clean is False  # the edit changes saved data
    assert ability.gui.infoButton.text() == '1/5: Fortune'  # repainted with the new max/name


# ---------------- dynamic maximums ----------------

def test_dynamic_max_from_ability_score_refreshes_on_score_change(character):
    c = character
    ability = Ability({'name': 'Channel Divinity', 'max': 'WIS', 'text': ''}, c)
    c.abilitylist.append(ability)
    assert ability.maxnum == 0  # WIS 10 -> statmod 0 -> floored at 0 (the historical minimum-of-1 is retired: every resolution path floors at 0)
    c.cstats['WIS'] = 18
    c.update()
    assert ability.maxnum == 4


def test_dynamic_max_from_skill_uses_the_skill_bonus(character):
    c = character
    ability = Ability({'name': 'Keen Mind', 'max': 'Perception', 'text': ''}, c)
    c.abilitylist.append(ability)
    assert ability.maxnum == 0  # untrained (bonus 0) floors at 0: the historical minimum-of-1 is retired
    c.cstats['Perception'] = 3  # an item-style bonus to the skill
    c.update()
    assert ability.maxnum == 3


def test_dynamic_max_survives_save_reload(loaded_character, qapp, tmp_path):
    # the raw skill/score name (not the resolved number) is what gets saved, so
    # the maximum stays dynamic across save/reload
    from character import Character
    c = loaded_character
    out = str(tmp_path / 'dynmax.5e')
    c.save(out)
    c2 = Character('TEST')
    c2.load(out)
    qapp.processEvents()
    bardic = next(a for a in c2.abilitylist if a.name == 'Bardic Inspiration (d10)')
    assert bardic.maxnumraw == 'CHA'
    assert bardic.maxnum == max(0, statmod(c2.cstats['CHA']))  # maximums floor at 0 (the test sheet's CHA is low; the historical minimum-of-1 is retired)
    c2.gui.is_clean = True
    c2.gui.close()
    qapp.processEvents()


# ---------------- formula maximums ----------------

def test_formula_maximum_is_dynamic_and_tracks_stat_changes(character):
    # the Grit scenario: min(MOD(STR),MOD(CHA)) evaluates against the live
    # cstats on every cascade, so an ability edit or a stat change from anywhere
    # refreshes it without touching the ability
    c = character
    grit = Ability({'name': 'Grit', 'max': 'min(MOD(STR),MOD(CHA))', 'rest': 'LR', 'text': ''}, c)
    c.abilitylist.append(grit)
    assert grit.maxnumraw == 'min(MOD(STR),MOD(CHA))'  # the raw string is what saves, so the formula stays dynamic
    c.cstats['STR'] = 16  # mod +3
    c.cstats['CHA'] = 12  # mod +1 -> min(+3, +1) = +1
    c.update()
    assert grit.maxnum == 1
    c.cstats['CHA'] = 7  # mod -2 -> min(+3, -2) = -2 -> floored at 0
    c.update()
    assert grit.maxnum == 0  # floor at 0: uses never go below zero (Eclipse Grit's "minimum 0")


def test_formula_maximum_floors_fractional_and_negative_results(character):
    c = character
    # the worked example: STR 16 + DEX 8/2 + max(CON 12+5, PRO 5+2) = 16 + 4 + 17 = 37
    c.cstats['STR'] = 16
    c.cstats['DEX'] = 8
    c.cstats['CON'] = 12
    c.cstats['PRO'] = 5
    pool = Ability({'name': 'Pool', 'max': 'STR+DEX/2+max(CON+5,PRO+2)', 'rest': 'LR', 'text': ''}, c)
    c.abilitylist.append(pool)
    assert pool.maxnum == 37
    # true division mid-expression, the FINAL result floored: PRO 5 -> 2.5 -> 2
    c.cstats['PRO'] = 5
    half = Ability({'name': 'Half', 'max': 'PRO/2', 'rest': 'LR', 'text': ''}, c)
    c.abilitylist.append(half)
    assert half.maxnum == 2


def test_formula_division_by_zero_lands_at_zero(character):
    c = character
    broken = Ability({'name': 'Broken', 'max': '5/(PRO-PRO)', 'rest': 'LR', 'text': ''}, c)
    c.abilitylist.append(broken)
    assert broken.maxnum == 0  # a value-dependent failure lands at the typo's landing, not a crash
    c.update()  # ...and stays there through the cascade
    assert broken.maxnum == 0


def test_malformed_formula_lands_at_zero_instead_of_crashing(character):
    # the TOML boundary and the dialog refuse malformed formulas before a sheet
    # gets here, so this path is hand-edited files and direct construction only:
    # lenient 0 uses, the sheet still opens
    c = character
    typo = Ability({'name': 'Typo', 'max': 'min(STR,CHA', 'rest': '', 'text': ''}, c)
    c.abilitylist.append(typo)
    assert typo.maxnum == 0


def test_skill_name_takes_precedence_over_formula_reading(character):
    # a custom skill name that is ALSO a valid formula ('STR+1' parses fine);
    # the exact skill-name match always resolves as the skill, never as a
    # formula: the skill's bonus, not STR+1 in score space
    c = character
    c.custom_skills = [['STR+1', 'INT']]
    c.rebuild_skill_list()
    c.cstats['STR+1'] = 2  # an item-style flat bonus to that skill
    c.update()  # the cascade computes the skill's derived bonus (2 + INT mod 0)
    odd = Ability({'name': 'Odd', 'max': 'STR+1', 'rest': '', 'text': ''}, c)
    c.abilitylist.append(odd)
    assert odd.maxnum == 2  # the skill's bonus - as a formula, 'STR+1' would be 10+1 = 11


def test_passive_skill_maximum_resolves_from_the_passive(character):
    # the passive skills' names carry parentheses (formula characters), but a max
    # that is exactly a skill name always resolves as the skill: the passive's
    # computed value (10 + modifier), never a formula - the runtime half of the
    # same precedence the file boundary and the dialog apply
    c = character
    assert 'Investigation (P)' in [skill[0] for skill in c.allskills]  # the fixture sheet carries the builtin passive
    keen = Ability({'name': 'Keen Mind', 'max': 'Investigation (P)', 'rest': '', 'text': ''}, c)
    c.abilitylist.append(keen)
    assert keen.maxnum == max(0, c.cstats['Investigation (P)bonus'])


# ---------------- Jack of All Trades ----------------

def test_jack_of_all_trades_grants_half_proficiency(character):
    c = character
    c.cstats['PRO'] = 4
    c.update()
    assert c.cstats['Athleticsbonus'] == 0  # no feature yet: an untrained skill gets nothing
    jack = Feature({'name': 'Jack of All Trades', 'text': ''}, c)
    c.featurelist.append(jack)
    c.update()
    assert c.cstats['Athleticsbonus'] == 2  # half proficiency, rounded down


def test_jack_of_all_trades_does_not_affect_trained_skills(character):
    c = character
    c.cstats['PRO'] = 4
    c.skills = ['Athletics']
    c.update()
    assert c.cstats['Athleticsbonus'] == 4  # full proficiency
    jack = Feature({'name': 'Jack of All Trades', 'text': ''}, c)
    c.featurelist.append(jack)
    c.update()
    assert c.cstats['Athleticsbonus'] == 4  # does not stack with proficiency
    c.experts = ['Athletics']
    c.update()
    assert c.cstats['Athleticsbonus'] == 8  # expertise: double proficiency


def test_jack_matching_requires_all_four_words(character):
    #the rule is substring-based: the name must contain "jack", "of", "all", and
    #"trades" (case-insensitive). A name missing any one word does not trigger the
    #feature - including names that merely start with "Jack" ("Jackal Ambusher",
    #"Jackson's Aid") and near-misses like "Jack of All".
    c = character
    c.cstats['PRO'] = 4
    for name in ('Jackal Ambusher', "Jackson's Aid", 'Jack', 'Jack of All', 'Master of All Trades'):
        c.featurelist.append(Feature({'name': name, 'text': ''}, c))
        c.update()
        assert c.cstats['Athleticsbonus'] == 0, f'{name!r} must not trigger Jack of All Trades'


def test_jack_matching_accepts_hyphenated_and_case_variants(character):
    #the substring rule accepts the hyphenated "Jack-of-All-Trades" and any
    #capitalization; each variant triggers, and removing it takes the effect away
    c = character
    c.cstats['PRO'] = 4
    for name in ('Jack-of-All-Trades', 'jack of all trades', 'JACK OF ALL TRADES'):
        jack = Feature({'name': name, 'text': ''}, c)
        c.featurelist.append(jack)
        c.update()
        assert c.cstats['Athleticsbonus'] == 2, f'{name!r} should trigger Jack of All Trades'
        c.featurelist.remove(jack)
        c.update()
        assert c.cstats['Athleticsbonus'] == 0

# ---------------- expertise requires proficiency ----------------

def test_expertise_requires_proficiency(character):
    #5e: expertise doubles a proficiency the character actually holds. An expert
    #mark without proficiency earns nothing - it falls through to the Jack of All
    #Trades branch like any other untrained skill, and no ** marker is shown. The
    #passive entries follow the same rule through their base skill's name.
    c = character
    c.cstats['PRO'] = 4
    c.experts = ['Athletics', 'Perception']  #expert marks with no proficiency
    c.update()
    assert c.cstats['Athleticsbonus'] == 0
    assert c.cstats['Athleticsmark'] == ''
    assert c.cstats['Perception (P)bonus'] == 0  #the passive follows the base skill
    #proficiency earned: expertise applies, base skill and passive alike
    c.skills = ['Athletics', 'Perception']
    c.update()
    assert c.cstats['Athleticsbonus'] == 8
    assert c.cstats['Athleticsmark'] == '**'
    assert c.cstats['Perception (P)bonus'] == 8
    #proficiency lost again: the expert mark alone earns nothing; Jack of All
    #Trades then grants its half, exactly as for an untrained skill
    c.skills = []
    c.featurelist.append(Feature({'name': 'Jack of All Trades', 'text': ''}, c))
    c.update()
    assert c.cstats['Athleticsbonus'] == 2
    assert c.cstats['Athleticsmark'] == ''


# ---------------- construction applies silently ----------------

def test_feature_construction_applies_mods_without_cascading(character, monkeypatch):
    #rule: constructors apply their mods silently; the caller settles. Feature's
    #constructor cascaded through enable(), so every feature construction - every
    #feature on a sheet load, every new feature - ran a full cascade the caller's
    #own update() was about to repeat anyway.
    calls = []
    real_update = character.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(character, 'update', counting_update)
    base = character.cstats['MAXHP']
    feat = Feature({'name': 'Tough', 'mods': ['MAXHP:+5'], 'text': ''}, character)
    character.featurelist.append(feat)
    assert character.cstats['MAXHP'] == base + 5  # the mods applied at construction...
    assert len(calls) == 0  # ...silently: the caller settles with its own cascade


# ---------------- stats-only values stay out of cstats ----------------

def test_hp_and_temphp_are_not_mirrored_into_cstats(character, loaded_character):
    #HP and TEMPHP live in stats alone - the displays and the damage/rest paths
    #read stats, so a cstats mirror would be a dead stale snapshot nobody reads.
    #MAXHP stays mirrored: update() clamps HP against cstats['MAXHP'], the HP
    #display uses it as the denominator, and MAXHP MODS (Tough & friends) modify
    #it there. Checked on both construction paths: a blank character and a
    #loaded one.
    for c in (character, loaded_character):
        assert 'HP' not in c.cstats
        assert 'TEMPHP' not in c.cstats
        assert 'MAXHP' in c.cstats
"""Tests for the character sheet's game-rule computations: rest semantics,
dynamic (skill/score-based) ability maximums, Jack of All Trades, and
expertise-requires-proficiency."""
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


def test_rest_cascades_only_for_abilities_that_refill(character, monkeypatch):
    # Ability.rest used to run a full Character.update cascade for EVERY ability on
    # every rest pass, even ones already full or of a different rest type (a Long
    # Rest on a 15-ability sheet ran ~31 cascades). Only a refill needs to cascade;
    # Character.rest() ends with one update() that refreshes everything.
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
    assert len(calls) == 3  # two refills + the final update; the old code ran 7 (3 abilities x 2 passes + 1)


# ---------------- dynamic maximums ----------------

def test_dynamic_max_from_ability_score_refreshes_on_score_change(character):
    c = character
    ability = Ability({'name': 'Channel Divinity', 'max': 'WIS', 'text': ''}, c)
    c.abilitylist.append(ability)
    assert ability.maxnum == 1  # WIS 10 -> statmod 0 -> minimum of 1 use
    c.cstats['WIS'] = 18
    c.update()
    assert ability.maxnum == 4


def test_dynamic_max_from_skill_uses_the_skill_bonus(character):
    c = character
    ability = Ability({'name': 'Keen Mind', 'max': 'Perception', 'text': ''}, c)
    c.abilitylist.append(ability)
    assert ability.maxnum == 1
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
    assert bardic.maxnum == max(1, statmod(c2.cstats['CHA']))  # maximums floor at 1 use (the test sheet's CHA is low)
    c2.gui.is_clean = True
    c2.gui.close()
    qapp.processEvents()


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
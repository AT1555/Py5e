"""Tests for spelltext: the port of 5e.tools' plain-text spell display.

Every fixture string here is taken from (or shaped exactly like) real data in
the downloaded 5etools spell database, so the tests pin the rendering rules
against the notation 5e.tools actually ships.
"""
import pytest

import spelltext
from spelltext import (
    split_by_tags, split_tag_by_pipe, split_first_space, join_conjunct,
    strip_tags, render_entries, attack_tag_to_full,
    level_school_to_full, time_to_full, range_to_full, components_to_full,
    duration_to_full, singleton_unit,
)
from spells import build_spell_description

# --- string splitting (Renderer.splitByTags / splitTagByPipe / splitFirstSpace) ---

def test_split_first_space():
    assert split_first_space('@damage 8d6') == ('@damage', '8d6')
    assert split_first_space('tagonly') == ('tagonly', '')
    assert split_first_space('') == ('', '')

def test_split_by_tags_plain_text_is_untouched():
    assert split_by_tags('no tags here') == ['no tags here']

def test_split_by_tags_literal_brace_is_text():
    assert split_by_tags('a {b} c') == ['a {b} c']

def test_split_by_tags_extracts_tag_segments():
    assert split_by_tags('takes {@damage 8d6} fire.') == ['takes ', '{@damage 8d6}', ' fire.']

def test_split_by_tags_nested_tag_stays_inside_outer():
    assert split_by_tags('{@b {@i bold-italic}}') == ['{@b {@i bold-italic}}']

def test_split_by_tags_property_injection_is_a_tag_segment():
    assert split_by_tags('{=someProp} value') == ['{=someProp}', ' value']

def test_split_by_tags_unclosed_tail_is_kept():
    assert split_by_tags('damage {@damage 8d6') == ['damage ', '{@damage 8d6']

def test_split_tag_by_pipe_splits_top_level():
    assert split_tag_by_pipe('name|source|display') == ['name', 'source', 'display']

def test_split_tag_by_pipe_keeps_empty_segments():
    assert split_tag_by_pipe('difficult terrain||3') == ['difficult terrain', '', '3']

def test_split_tag_by_pipe_ignores_nested_tag_pipes():
    assert split_tag_by_pipe('{@damage 8d6}|phb') == ['{@damage 8d6}', 'phb']

def test_split_tag_by_pipe_escaped_pipe_is_literal():
    #upstream keeps the backslash in the segment; it only prevents the split
    assert split_tag_by_pipe('a\\|b|c') == ['a\\|b', 'c']

def test_join_conjunct():
    assert join_conjunct([], ', ', ' or ') == ''
    assert join_conjunct(['a'], ', ', ' or ') == 'a'
    assert join_conjunct(['a', 'b'], ', ', ' or ') == 'a or b'
    assert join_conjunct(['a', 'b', 'c'], ', ', ' or ') == 'a, b, or c'
    assert join_conjunct(['a', 'b', 'c'], ', ', ' or ', non_oxford=True) == 'a, b or c'
    assert join_conjunct(['a', 'b', 'c'], '; ', ' or ') == 'a; b; or c'

# --- tag stripping (Renderer.stripTags + the TAGS getStripped table) ---

def test_strip_damage_dice():
    #real Fireball text
    assert strip_tags('A target takes {@damage 8d6} fire damage.') == 'A target takes 8d6 fire damage.'
    assert strip_tags('{@damage 6d12;3d12} psychic') == '6d12/3d12 psychic'
    assert strip_tags('{@dice 3d6|3d6 cold}') == '3d6 cold'

def test_strip_scaled_damage():
    #real Fireball at-higher-levels text
    assert strip_tags('the damage increases by {@scaledamage 8d6|3-9|1d6} for each slot level above 3rd.') == \
        'the damage increases by 1d6 for each slot level above 3rd.'

def test_strip_variantrule_two_and_three_part():
    #the 2024 PHB area-of-effect pattern, and the older two-part form
    assert strip_tags('a 5-foot-radius {@variantrule Sphere [Area of Effect]|XPHB|Sphere}') == 'a 5-foot-radius Sphere'
    assert strip_tags('the {@variantrule Speed|XPHB} increases by 20 feet') == 'the Speed increases by 20 feet'

def test_strip_condition_one_and_two_part():
    assert strip_tags('it is {@condition stunned} until the end of the turn') == 'it is stunned until the end of the turn'
    assert strip_tags('end the {@condition Frightened|XPHB} condition') == 'end the Frightened condition'

def test_strip_content_tags_reduce_to_display_text():
    assert strip_tags('{@filter Warlock Spells|spells|class=Warlock}') == 'Warlock Spells'
    assert strip_tags("the creature's {@book jump distance|phb|8|Jumping} is tripled") == "the creature's jump distance is tripled"
    assert strip_tags('the {@quickref difficult terrain||3} is difficult') == 'the difficult terrain is difficult'
    assert strip_tags('the {@hazard burning|XPHB} condition') == 'the burning condition'
    assert strip_tags('a {@sense darkvision} creature') == 'a darkvision creature'
    assert strip_tags('a {@creature dragonnel|ftd}') == 'a dragonnel'
    assert strip_tags('a {@skill Perception} check') == 'a Perception check'
    assert strip_tags('take a {@action Magic|XPHB} action') == 'take a Magic action'
    assert strip_tags('a {@item Candle|phb}') == 'a Candle'

def test_strip_quickref_display_text_slot():
    #quickref uid: name|source|ixChapter|ixHeader|displayText
    assert strip_tags('{@quickref Some Header|phb|0|0|Custom Display}') == 'Custom Display'
    assert strip_tags('{@quickref difficult terrain||3}') == 'difficult terrain'

def test_strip_style_tags():
    assert strip_tags('{@b Vision of the Far Realm.} The target') == 'Vision of the Far Realm. The target'
    assert strip_tags('see {@i Xanathar\'s Guide to Everything}') == "see Xanathar's Guide to Everything"
    assert strip_tags('{@note a note here}') == 'a note here'

def test_strip_dice_family_extras():
    assert strip_tags('{@chance 50}') == '50 percent'
    assert strip_tags('{@dc 13}') == 'DC 13'
    assert strip_tags('{@dc 13|your spell save DC}') == 'DC your spell save DC'
    assert strip_tags('make a {@hit +7} attack') == 'make a +7 attack'
    assert strip_tags('{@recharge 6}') == '(Recharge 6)'
    assert strip_tags('{@recharge 4}') == '(Recharge 4\u20136)'
    assert strip_tags('{@ability str 16}') == '16 (3)'
    assert strip_tags('{@unit 2|foot|feet}') == 'feet'
    assert strip_tags('{@unit 1|foot|feet}') == 'foot'

def test_strip_fixed_action_text():
    assert strip_tags('{@actSave dex}') == 'Dexterity Saving Throw:'
    assert strip_tags('{@actSaveSuccess}') == 'Success:'
    assert strip_tags('{@actSaveFail}') == 'Failure:'
    assert strip_tags('{@actSaveFail 4}') == 'Fourth Failure:'
    assert strip_tags('{@actSaveFailBy 5}') == 'Failure by 5 or More:'
    assert strip_tags('{@h}') == 'Hit: '
    assert strip_tags('{@m}') == 'Miss: '

def test_strip_nested_and_mixed():
    assert strip_tags('{@b {@i bold-italic}}') == 'bold-italic'
    assert strip_tags('takes {@damage 2d10} Psychic damage and is {@condition stunned}') == \
        'takes 2d10 Psychic damage and is stunned'

def test_strip_unknown_tag_degrades_instead_of_raising():
    #deviation from upstream (which throws): downloaded data must never break a sheet
    assert strip_tags('a {@totallynewtag Some Text|phb} thing') == 'a Some Text thing'

def test_strip_property_injection_passes_through():
    assert strip_tags('value: {=someProp} end') == 'value: {=someProp} end'

def test_strip_unclosed_trailing_tag():
    #5e.tools' slice(1, -1) would drop the final character; we keep the text
    assert strip_tags('damage {@damage 8d6') == 'damage 8d6'

def test_strip_non_string_is_safe():
    assert strip_tags(None) == ''
    assert strip_tags('') == ''

def test_attack_tag_to_full():
    assert attack_tag_to_full('mw') == 'Melee Weapon Attack:'
    assert attack_tag_to_full('rs') == 'Ranged Spell Attack:'
    assert attack_tag_to_full('mw', is_roll=True) == 'Melee Weapon Attack Roll:'
    #comma-separated groups: each renders separately, joined with ' or ' (upstream's exact shape)
    assert attack_tag_to_full('mw,rs') == 'Melee Weapon  or Ranged Spell Attack:'

# --- entry flattening (recursiveRender in plain text) ---

def test_render_plain_strings_are_paragraphs():
    assert render_entries(['First.', 'Second.']) == 'First.\n\nSecond.'

def test_render_named_entries_get_a_header():
    #real At Higher Levels shape
    entries = [{'type': 'entries', 'name': 'At Higher Levels',
                'entries': ['When you cast this spell using a spell slot of 4th level or higher, the damage increases by {@scaledamage 8d6|3-9|1d6} for each slot level above 3rd.']}]
    assert render_entries(entries) == \
        'At Higher Levels:\nWhen you cast this spell using a spell slot of 4th level or higher, the damage increases by 1d6 for each slot level above 3rd.'

def test_render_nested_entries():
    entries = [{'type': 'entries', 'name': 'Outer', 'entries': [
        'First inner.',
        {'type': 'entries', 'name': 'Inner', 'entries': ['Deep text.']},
    ]}]
    assert render_entries(entries) == 'Outer:\nFirst inner.\n\nInner:\nDeep text.'

def test_render_hanging_list_of_items():
    #real shape from Distorted Distance / Alustriel's Mooncloak
    entries = [{'type': 'list', 'style': 'list-hang-notitle', 'items': [
        {'type': 'item', 'name': 'Liberation', 'entries': ['When you fail a saving throw to avoid or end the {@condition Frightened|XPHB} condition.']},
        {'type': 'item', 'name': 'Other', 'entries': ['Second effect.']},
    ]}]
    assert render_entries(entries) == 'Liberation: When you fail a saving throw to avoid or end the Frightened condition.\nOther: Second effect.'

def test_render_plain_list_gets_bullets():
    entries = [{'type': 'list', 'items': ['alpha', 'beta']}]
    assert render_entries(entries) == '- alpha\n- beta'

def test_render_table_with_col_labels():
    #real shape from Reality Break; rows render as 'Label: value' pairs, as before the port
    entries = [{'type': 'table', 'caption': 'Reality Break Effects', 'colLabels': ['d10', 'Effect'],
                'rows': [['1-2', '{@b Vision.} The target takes {@damage 6d12} psychic damage.'],
                         ['3-5', 'Rending Rift.']]}]
    assert render_entries(entries) == \
        'Reality Break Effects\nd10: 1-2, Effect: Vision. The target takes 6d12 psychic damage.\nd10: 3-5, Effect: Rending Rift.'

def test_render_table_roll_cells():
    entries = [{'type': 'table', 'colLabels': ['d10', 'Effect'], 'rows': [
        [{'type': 'cell', 'roll': {'exact': 1, 'pad': True}}, 'Text'],
        [{'type': 'cell', 'roll': {'min': 2, 'max': 5}}, 'More'],
        [{'type': 'cell', 'roll': {'min': 6}}, 'Endless'],
    ]}]
    assert render_entries(entries) == 'd10: 01, Effect: Text\nd10: 2-5, Effect: More\nd10: 6+, Effect: Endless'

def test_render_table_tagged_column_label():
    #real shape from Confusion: the colLabels themselves carry tags
    entries = [{'type': 'table', 'caption': 'Confusion Behavior', 'colLabels': ['{@dice d10}', 'Behavior'],
                'rows': [[{'type': 'cell', 'roll': {'exact': 1}}, 'The creature uses all its movement.'],
                         [{'type': 'cell', 'roll': {'min': 9, 'max': 10}}, 'The creature can act and move normally.']]}]
    assert render_entries(entries) == 'Confusion Behavior\nd10: 1, Behavior: The creature uses all its movement.\nd10: 9-10, Behavior: The creature can act and move normally.'

def test_render_named_entry_with_tagged_name():
    #entry names are rendered through the full renderer upstream, so they can carry tags
    entries = [{'type': 'entries', 'name': '{@i Italicized} Option', 'entries': ['Some text.']}]
    assert render_entries(entries) == 'Italicized Option:\nSome text.'

def test_render_quote_with_attribution():
    #real shape from Gift of Gab
    entries = [{'type': 'quote', 'entries': ['When I met Jim Darkmagic, I wondered how he got anything done.'], 'by': 'M\u00f4rg\u00e6n'}]
    assert render_entries(entries) == '\u201cWhen I met Jim Darkmagic, I wondered how he got anything done.\u201d\n\u2014 M\u00f4rg\u00e6n'

def test_render_inset():
    #real shape from Find Greater Steed
    entries = [{'type': 'inset', 'name': 'Dragonnel Steeds', 'source': 'FTD', 'page': 190,
                'entries': ["With the DM's permission, a paladin can summon a spirit."]}]
    assert render_entries(entries) == "Dragonnel Steeds:\nWith the DM's permission, a paladin can summon a spirit."

def test_render_area_of_effect_marker_is_cleaned():
    assert render_entries(['[Area of Effect] Some description.']) == 'Some description.'

def test_render_none_and_empty():
    assert render_entries(None) == ''
    assert render_entries([]) == ''

# --- header formatters (parser.js, classic style) ---

def test_level_school():
    assert level_school_to_full(3, 'V') == '3rd-level evocation'
    assert level_school_to_full(1, 'C') == '1st-level conjuration'
    assert level_school_to_full(9, 'I') == '9th-level illusion'

def test_level_school_cantrip():
    assert level_school_to_full(0, 'V') == 'Evocation cantrip'

def test_level_school_ritual_and_meta():
    assert level_school_to_full(1, 'C', meta={'ritual': True}) == '1st-level conjuration (ritual)'
    assert level_school_to_full(0, 'C', meta={'ritual': True}) == 'Conjuration cantrip (ritual)'
    assert level_school_to_full(2, 'T', meta={'ritual': False}) == '2nd-level transmutation'

def test_level_school_subschools():
    assert level_school_to_full(3, 'V', subschools=['P']) == '3rd-level evocation (psionic)'

def test_unknown_school_raises():
    #Spell.load relies on this KeyError for its crashlogged fallback
    with pytest.raises(KeyError):
        level_school_to_full(1, 'ZZ')

def test_time_to_full():
    assert time_to_full([{'number': 1, 'unit': 'action'}]) == '1 action'
    assert time_to_full([{'number': 1, 'unit': 'bonus'}]) == '1 bonus action'
    assert time_to_full([{'number': 1, 'unit': 'reaction'}]) == '1 reaction'
    assert time_to_full([{'number': 10, 'unit': 'minute'}]) == '10 minutes'
    assert time_to_full([{'number': 1, 'unit': 'hour'}]) == '1 hour'
    assert time_to_full([{'number': 1, 'unit': 'action', 'condition': 'when you take damage'}]) == '1 action, when you take damage'

def test_singleton_unit():
    assert singleton_unit('feet') == 'foot'
    assert singleton_unit('miles') == 'mile'
    assert singleton_unit('inches') == 'inch'
    assert singleton_unit('yards') == 'yard'
    assert singleton_unit('parsecs') == 'parsec'

def test_range_point():
    assert range_to_full({'type': 'point', 'distance': {'type': 'feet', 'amount': 150}}) == '150 feet'
    assert range_to_full({'type': 'point', 'distance': {'type': 'feet', 'amount': 1}}) == '1 foot'
    assert range_to_full({'type': 'point', 'distance': {'type': 'miles', 'amount': 1}}) == '1 mile'
    assert range_to_full({'type': 'point', 'distance': {'type': 'self'}}) == 'Self'
    assert range_to_full({'type': 'point', 'distance': {'type': 'touch'}}) == 'Touch'
    assert range_to_full({'type': 'point', 'distance': {'type': 'sight'}}) == 'Sight'
    assert range_to_full({'type': 'point', 'distance': {'type': 'unlimited'}}) == 'Unlimited'
    assert range_to_full({'type': 'point', 'distance': {'type': 'plane'}}) == 'Unlimited on the same plane'

def test_range_special():
    assert range_to_full({'type': 'special'}) == 'Special'

def test_range_areas():
    #the old code rendered every area spell as 'Range: <unit>', losing the shape
    assert range_to_full({'type': 'cone', 'distance': {'type': 'feet', 'amount': 60}}) == 'Self (60-foot cone)'
    assert range_to_full({'type': 'sphere', 'distance': {'type': 'feet', 'amount': 20}}) == 'Self (20-foot radius)'
    assert range_to_full({'type': 'radius', 'distance': {'type': 'feet', 'amount': 20}}) == 'Self (20-foot radius)'
    assert range_to_full({'type': 'line', 'distance': {'type': 'feet', 'amount': 100}}) == 'Self (100-foot line)'
    assert range_to_full({'type': 'cube', 'distance': {'type': 'feet', 'amount': 30}}) == 'Self (30-foot cube)'
    assert range_to_full({'type': 'emanation', 'distance': {'type': 'feet', 'amount': 10}}) == 'Self (10-foot emanation)'
    assert range_to_full({'type': 'hemisphere', 'distance': {'type': 'feet', 'amount': 30}}) == 'Self (30-foot-radius hemisphere)'
    assert range_to_full({'type': 'cylinder', 'distance': {'type': 'feet', 'amount': 10, 'amountSecondary': 20, 'typeSecondary': 'feet'}}) == \
        'Self (10-foot-radius, 20-foot-high cylinder)'

def test_components():
    assert components_to_full({'v': True, 's': True, 'm': 'a tiny ball of bat guano and sulfur'}, 3) == \
        'V, S, M (a tiny ball of bat guano and sulfur)'
    assert components_to_full({'v': True, 's': True}, 1) == 'V, S'
    assert components_to_full({'m': {'text': 'a coin'}}, 2) == 'M (a coin)'
    assert components_to_full({'m': True}, 2) == 'M'
    assert components_to_full(None, 1) == 'None'
    assert components_to_full({}, 1) == 'None'

def test_components_gold_cost():
    #Gift of Gab shape: the 'r' component renders with the spell's level, as upstream does
    assert components_to_full({'v': True, 's': True, 'r': True}, 0) == 'V, S, R (0 gp)'

def test_components_material_tags_stripped():
    assert components_to_full({'v': True, 'm': 'a {@item Candle|phb}'}, 1) == 'V, M (a Candle)'

def test_duration():
    assert duration_to_full([{'type': 'instant'}]) == 'Instantaneous'
    assert duration_to_full([{'type': 'timed', 'duration': {'amount': 1, 'type': 'minute'}}]) == '1 minute'
    assert duration_to_full([{'type': 'timed', 'duration': {'amount': 10, 'type': 'minute'}}]) == '10 minutes'
    assert duration_to_full([{'type': 'timed', 'concentration': True, 'duration': {'amount': 1, 'type': 'hour'}}]) == 'Concentration, up to 1 hour'
    assert duration_to_full([{'type': 'timed', 'duration': {'amount': 1, 'type': 'round', 'upTo': True}}]) == 'Up to 1 round'
    assert duration_to_full([{'type': 'permanent'}]) == 'Permanent'
    assert duration_to_full([{'type': 'permanent', 'ends': ['trigger']}]) == 'Until triggered'
    assert duration_to_full([{'type': 'special'}]) == 'Special'
    assert duration_to_full([{'type': 'special', 'concentration': True}]) == 'Concentration'
    assert duration_to_full([{'type': 'instant', 'condition': 'only while on the Ethereal Plane'}]) == 'Instantaneous (only while on the Ethereal Plane)'

# --- end-to-end: build_spell_description on real database shapes ---

FIREBALL = {  # the exact entry 5etools ships for Fireball (spells-phb.json), trimmed to display-relevant fields
    'level': 3, 'school': 'V',
    'time': [{'number': 1, 'unit': 'action'}],
    'range': {'type': 'point', 'distance': {'type': 'feet', 'amount': 150}},
    'components': {'v': True, 's': True, 'm': 'a tiny ball of bat guano and sulfur'},
    'duration': [{'type': 'instant'}],
    'entries': [
        "A bright streak flashes from your pointing finger to a point you choose within range and then blossoms with a low roar into an explosion of flame. Each creature in a 20-foot-radius sphere centered on that point must make a Dexterity saving throw. A target takes {@damage 8d6} fire damage on a failed save, or half as much damage on a successful one.",
        "The fire spreads around corners. It ignites flammable objects in the area that aren't being worn or carried.",
    ],
    'entriesHigherLevel': [
        {'type': 'entries', 'name': 'At Higher Levels', 'entries': [
            'When you cast this spell using a spell slot of 4th level or higher, the damage increases by {@scaledamage 8d6|3-9|1d6} for each slot level above 3rd.',
        ]},
    ],
}

def test_fireball_renders_exactly():
    assert build_spell_description(FIREBALL) == (
        '3rd-level evocation\n'
        'Casting Time: 1 action\n'
        'Range: 150 feet\n'
        'Components: V, S, M (a tiny ball of bat guano and sulfur)\n'
        'Duration: Instantaneous\n'
        '\n'
        "A bright streak flashes from your pointing finger to a point you choose within range and then blossoms with a low roar into an explosion of flame. Each creature in a 20-foot-radius sphere centered on that point must make a Dexterity saving throw. A target takes 8d6 fire damage on a failed save, or half as much damage on a successful one.\n"
        '\n'
        "The fire spreads around corners. It ignites flammable objects in the area that aren't being worn or carried.\n"
        '\n'
        'At Higher Levels:\n'
        'When you cast this spell using a spell slot of 4th level or higher, the damage increases by 1d6 for each slot level above 3rd.'
    )

def test_xphb_cantrip_ritual_shape():
    #2024 PHB shapes: cantrip level line, ritual meta, area-of-effect variantrule tags
    spell = {
        'level': 0, 'school': 'C', 'meta': {'ritual': True},
        'time': [{'number': 1, 'unit': 'action'}],
        'range': {'type': 'point', 'distance': {'type': 'self'}},
        'components': {'v': True, 's': True},
        'duration': [{'type': 'timed', 'concentration': True, 'duration': {'amount': 1, 'type': 'minute'}}],
        'entries': ['You create an acidic bubble at a point within range, where it explodes in a 5-foot-radius {@variantrule Sphere [Area of Effect]|XPHB|Sphere}. Each creature in that {@variantrule Sphere [Area of Effect]|XPHB|Sphere} must succeed on a Dexterity saving throw or take {@damage 1d6} Acid damage.'],
    }
    description = build_spell_description(spell)
    assert description.startswith('Conjuration cantrip (ritual)\nCasting Time: 1 action\nRange: Self\nComponents: V, S\nDuration: Concentration, up to 1 minute')
    assert 'explodes in a 5-foot-radius Sphere. Each creature in that Sphere must succeed on a Dexterity saving throw or take 1d6 Acid damage.' in description
    assert '@' not in description and '{' not in description

def test_area_range_shows_shape():
    spell = {
        'level': 5, 'school': 'E',
        'time': [{'number': 1, 'unit': 'action'}],
        'range': {'type': 'cone', 'distance': {'type': 'feet', 'amount': 60}},
        'components': {'v': True, 's': True},
        'duration': [{'type': 'instant'}],
        'entries': ['A cold wave washes out from you.'],
    }
    assert 'Range: Self (60-foot cone)' in build_spell_description(spell)

def test_malformed_spell_still_raises_into_the_fallback():
    #Spell.load catches this and substitutes the crashlogged placeholder
    with pytest.raises(KeyError):
        build_spell_description({'school': 'V'})
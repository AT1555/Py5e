"""Tests for custom skills: the per-character skill extensions that back
Eclipse-style homebrew (Engineering, Warfare, Spellcraft, ...).

The first section is a characterization pin written BEFORE the feature's
refactor: it captures what the builtin skill list and the skill bonus math do
today, so the move of the builtin table into utilities (and every change
around custom skills) is provably behavior-preserving for builtin-only
sheets. It must pass against the pre-refactor code and against the finished
feature; a deliberate mutation (breaking the sort or the bonus math) must
make it fail.

The remaining sections cover the feature itself: the model (bonus math,
MODS targets, key reconciliation, reference finding), the file boundary
(normalization, rejections, round trips), the manage dialog (working-copy
semantics, per-action validation, the reference block), and the integration
points (ability maximums, save/reload, both display layouts)."""
from unittest import mock

import pytest

import sheetfile
from sheetfile import SheetError
from abilities import Ability
from equipment import Equipment
from features import Feature
from gui.custom_skills_dialog import CustomSkillsDialog
from utilities import normalize_custom_skill

# the builtin skill list exactly as character.py defined it before custom skills:
# 18 skills + Initiative + the three passive senses, in sorted order
PINNED_BUILTIN_SKILLS = [
    ('Acrobatics', 'DEX'),
    ('Animal Handling', 'WIS'),
    ('Arcana', 'INT'),
    ('Athletics', 'STR'),
    ('Deception', 'CHA'),
    ('History', 'INT'),
    ('Initiative', 'DEX'),
    ('Insight', 'WIS'),
    ('Insight (P)', 'WIS'),
    ('Intimidation', 'CHA'),
    ('Investigation', 'INT'),
    ('Investigation (P)', 'INT'),
    ('Medicine', 'WIS'),
    ('Nature', 'INT'),
    ('Perception', 'WIS'),
    ('Perception (P)', 'WIS'),
    ('Performance', 'CHA'),
    ('Persuasion', 'CHA'),
    ('Religion', 'INT'),
    ('Sleight of Hand', 'DEX'),
    ('Stealth', 'DEX'),
    ('Survival', 'WIS'),
]


# ---------------- characterization pin (builtin behavior, must not change) ----------------

def test_builtin_skill_list_is_pinned(character):
    c = character
    assert [tuple(skill) for skill in c.allskills] == PINNED_BUILTIN_SKILLS


def test_builtin_skill_bonus_math_is_pinned(character):
    c = character
    c.cstats['STR'] = 16  # +3
    c.cstats['PRO'] = 3
    c.update()
    assert c.cstats['Athleticsbonus'] == 3  # untrained: the ability modifier alone
    c.skills = ['Athletics']
    c.update()
    assert c.cstats['Athleticsbonus'] == 6  # + proficiency
    c.experts = ['Athletics']
    c.update()
    assert c.cstats['Athleticsbonus'] == 9  # + double proficiency (expertise)
    c.cstats['Athletics'] = 2  # an item-style flat bonus
    c.update()
    assert c.cstats['Athleticsbonus'] == 11  # flat bonuses stack on top


def test_builtin_jack_of_all_trades_math_is_pinned(character):
    c = character
    c.cstats['PRO'] = 5
    c.update()
    assert c.cstats['Athleticsbonus'] == 0  # STR 10, untrained, no Jack: nothing
    jack = Feature({'name': 'Jack of All Trades', 'text': ''}, c)
    c.featurelist.append(jack)
    c.update()
    assert c.cstats['Athleticsbonus'] == 2  # half proficiency, rounded down


def test_builtin_passive_inherits_base_skill_and_proficiency(character):
    c = character
    c.cstats['WIS'] = 14  # +2
    c.cstats['Perception'] = 1  # a flat bonus on the base skill
    c.cstats['PRO'] = 3
    c.update()
    assert c.cstats['Perception (P)bonus'] == 3  # base flat + WIS mod, untrained
    c.skills = ['Perception']  # the passive follows the base skill's proficiency
    c.update()
    assert c.cstats['Perception (P)bonus'] == 6  # + proficiency
    assert c.cstats['Perceptionbonus'] == 6  # the base skill itself, identically


# ---------------- model ----------------

def test_custom_skills_join_allskills_interleaved_sorted(character):
    c = character
    c.custom_skills = [['Spellcraft', 'INT'], ['Engineering', 'INT']]
    c.rebuild_skill_list()
    names = [skill[0] for skill in c.allskills]
    # customs interleave alphabetically with the builtins whatever their case,
    # at pinned positions: Engineering between Deception and History,
    # Spellcraft between Sleight of Hand and Stealth
    i = names.index('Engineering')
    assert names[i - 1] == 'Deception' and names[i + 1] == 'History'
    j = names.index('Spellcraft')
    assert names[j - 1] == 'Sleight of Hand' and names[j + 1] == 'Stealth'
    assert ['Spellcraft', 'INT'] in c.allskills and ['Engineering', 'INT'] in c.allskills
    # lowercase custom names interleave case-insensitively, not after the builtins
    c.custom_skills = [['arcana', 'INT']]
    c.rebuild_skill_list()
    names = [skill[0] for skill in c.allskills]
    assert names.index('arcana') == names.index('Arcana') + 1  # right after the builtin


def test_custom_skill_bonus_math(character):
    c = character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    c.cstats['INT'] = 16  # +3
    c.cstats['PRO'] = 3
    c.update()
    assert c.cstats['Spellcraftbonus'] == 3  # untrained: the ability modifier alone
    c.skills = ['Spellcraft']
    c.update()
    assert c.cstats['Spellcraftbonus'] == 6  # + proficiency
    assert c.cstats['Spellcraftmark'] == '*'
    c.experts = ['Spellcraft']
    c.update()
    assert c.cstats['Spellcraftbonus'] == 9  # + double proficiency (expertise)
    assert c.cstats['Spellcraftmark'] == '**'
    c.cstats['Spellcraft'] = 2  # an item-style flat bonus
    c.update()
    assert c.cstats['Spellcraftbonus'] == 11  # flat bonuses stack on top


def test_custom_skill_jack_of_all_trades(character):
    c = character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    c.cstats['PRO'] = 5
    c.update()
    assert c.cstats['Spellcraftbonus'] == 0  # INT 10, untrained, no Jack: nothing
    jack = Feature({'name': 'Jack of All Trades', 'text': ''}, c)
    c.featurelist.append(jack)
    c.update()
    assert c.cstats['Spellcraftbonus'] == 2  # half proficiency, rounded down


def test_custom_skill_is_a_valid_mods_target(character):
    c = character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    assert 'Spellcraft' in c.modKeys  # the closed MODS set includes customs
    feat = Feature({'name': 'Skill Feature', 'mods': ['Spellcraft:+2'], 'text': ''}, c)
    c.featurelist.append(feat)
    assert c.cstats['Spellcraft'] == 2  # applied at construction, silently
    c.update()
    assert c.cstats['Spellcraftbonus'] == 2  # INT 10 -> mod 0: the flat bonus only
    equip = Equipment({'name': 'Goggles', 'mods': ['Spellcraft:+1'], 'text': ''}, c)
    c.equiplist.append(equip)
    equip.enable()
    assert c.cstats['Spellcraft'] == 3
    equip.disable()
    assert c.cstats['Spellcraft'] == 2


def test_rebuild_skill_list_reconciles_keys(character):
    c = character
    # add: the custom cstats keys appear
    c.custom_skills = [['Engineering', 'INT']]
    c.rebuild_skill_list()
    assert 'Engineering' in c.cstats and 'Engineeringbonus' in c.cstats and 'Engineeringmark' in c.cstats
    # rename: the old name's keys are removed, the new name's appear
    c.custom_skills = [['Warfare', 'INT']]
    c.rebuild_skill_list()
    assert 'Engineering' not in c.cstats and 'Engineeringbonus' not in c.cstats and 'Engineeringmark' not in c.cstats
    assert 'Warfare' in c.cstats and 'Warfarebonus' in c.cstats and 'Warfaremark' in c.cstats
    # an ability-only change keeps the keys and updates the allskills entry
    c.custom_skills = [['Warfare', 'WIS']]
    c.rebuild_skill_list()
    assert 'Warfare' in c.cstats and ['Warfare', 'WIS'] in c.allskills
    # remove: every custom key is gone and the list is back to the builtins
    c.custom_skills = []
    c.rebuild_skill_list()
    assert 'Warfare' not in c.cstats
    assert [tuple(skill) for skill in c.allskills] == PINNED_BUILTIN_SKILLS
    # idempotent: a second rebuild changes no cstats key (the builtin keys are
    # never touched here - a rebuild must not wipe an item's flat modifier)
    c.cstats['Athletics'] = 2
    snapshot = dict(c.cstats)
    c.rebuild_skill_list()
    c.rebuild_skill_list()
    assert dict(c.cstats) == snapshot


def test_find_skill_references_lists_every_source(character):
    c = character
    c.custom_skills = [['Spellcraft', 'INT'], ['Engineering', 'INT']]
    c.rebuild_skill_list()
    c.skills = ['Spellcraft']
    c.experts = ['Spellcraft']
    c.abilitylist.append(Ability({'name': 'Occult Dedication', 'max': 'Spellcraft', 'rest': 'LR', 'text': ''}, c))
    c.equiplist.append(Equipment({'name': 'Goggles', 'mods': ['Spellcraft:+1'], 'text': ''}, c))
    c.featurelist.append(Feature({'name': 'Spellcraft Training', 'mods': ['Spellcraft:+2'], 'text': ''}, c))
    refs = c.find_skill_references('Spellcraft')
    assert 'the proficient mark (Edit > Character...)' in refs
    assert 'the expert mark (Edit > Character...)' in refs
    assert 'ability "Occult Dedication" (maximum uses)' in refs
    assert 'equipment "Goggles" (bonus)' in refs
    assert 'feature "Spellcraft Training" (bonus)' in refs
    assert len(refs) == 5
    # an unreferenced custom skill has no sources at all
    assert c.find_skill_references('Engineering') == []


# ---------------- file boundary ----------------

def test_custom_skills_round_trip(character, qapp, tmp_path):
    from character import Character
    c = character
    c.custom_skills = [['Spellcraft', 'INT'], ['Engineering', 'INT']]
    c.rebuild_skill_list()
    out = str(tmp_path / 'customs.5e')
    c.save(out)
    doc = sheetfile.load(out)
    assert doc['custom_skills'] == [{'name': 'Spellcraft', 'ability': 'INT'}, {'name': 'Engineering', 'ability': 'INT'}]
    c2 = Character('TEST')
    c2.load(out)
    qapp.processEvents()
    assert c2.custom_skills == [['Spellcraft', 'INT'], ['Engineering', 'INT']]
    assert ['Spellcraft', 'INT'] in c2.allskills
    assert 'Spellcraft' in c2.cstats and 'Spellcraftbonus' in c2.cstats
    c2.gui.is_clean = True
    c2.gui.close()
    qapp.processEvents()


def test_custom_skill_rows_are_normalized_at_the_boundary(tmp_path):
    # the same in-place normalization dc_stats/sab_stats get: stripped name,
    # uppercased ability, so every consumer downstream sees the canonical form
    p = tmp_path / 'lower.5e'
    p.write_text('[character]\nname = "x"\n\n[[custom_skill]]\nname = " Spellcraft "\nability = "int"\n', encoding='utf-8')
    loaded = sheetfile.load(str(p))
    assert loaded['custom_skills'] == [{'name': 'Spellcraft', 'ability': 'INT'}]


@pytest.mark.parametrize('body', [
    '[character]\nname = "x"\n\n[[custom_skill]]\nability = "INT"\n',  # no name
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "Spellcraft"\n',  # no ability
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "  "\nability = "INT"\n',  # empty name
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "Spellcraft (P)"\nability = "INT"\n',  # the passive marker
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "Athletics"\nability = "STR"\n',  # builtin collision
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "STR"\nability = "INT"\n',  # reserved stat key
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "AC"\nability = "INT"\n',  # reserved derived key
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "SDMB"\nability = "INT"\n',  # reserved derived key (spell damage bonus)
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "Perceptionbonus"\nability = "INT"\n',  # the derived-key namespace
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "engineering"\nability = "INT"\n\n[[custom_skill]]\nname = "Engineering"\nability = "INT"\n',  # case-insensitive duplicate
    '[character]\nname = "x"\n\n[[custom_skill]]\nname = "Spellcraft"\nability = "STM"\n',  # not an ability score
])
def test_bad_custom_skill_rows_are_rejected(tmp_path, body):
    # each rejection names the section and the row, like every other value rule
    p = tmp_path / 'bad.5e'
    p.write_text(body, encoding='utf-8')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(str(p))
    message = str(excinfo.value)
    assert 'custom_skill' in message
    assert '#' in message


def test_sheets_without_the_section_default_to_empty(tmp_path):
    # old-format TOML and legacy sheets carry no custom skills: the section is
    # simply absent, and both readers hand back the empty list
    old = tmp_path / 'old.5e'
    old.write_text('[character]\nname = "x"\n', encoding='utf-8')
    assert sheetfile.load(str(old))['custom_skills'] == []
    legacy = tmp_path / 'legacy.5e'
    legacy.write_text('%%CHARACTER\nNAME=Old\n\n%%ATTRIBUTES\n\n%%NOTES\n.\n', encoding='utf-8')
    assert sheetfile.load(str(legacy))['custom_skills'] == []


def test_custom_skill_section_is_written_at_the_root(tmp_path):
    import tomllib
    # the empty section is always written, like every other section
    out = tmp_path / 'empty.5e'
    sheetfile.save(str(out), {'app_version': None, 'notes': '', 'character': {'name': 'Test'},
                              'abilities': [], 'equips': [], 'spells': [], 'features': [],
                              'items': [], 'custom_skills': []})
    doc = tomllib.loads(out.read_text(encoding='utf-8'))
    assert doc['custom_skill'] == []  # a root-level key, never nested inside a preceding table
    # entries round-trip through both representations tomli_w may choose:
    # a short entry renders as an inline array, a long one as [[custom_skill]]
    # blocks (the 100-character heuristic) - both parse to the same document
    long_name = 'X' * 120
    out2 = tmp_path / 'entries.5e'
    sheetfile.save(str(out2), {'app_version': None, 'notes': '', 'character': {'name': 'Test'},
                               'abilities': [], 'equips': [], 'spells': [], 'features': [],
                               'items': [], 'custom_skills': [{'name': 'Spellcraft', 'ability': 'INT'}, {'name': long_name, 'ability': 'WIS'}]})
    text = out2.read_text(encoding='utf-8')
    doc2 = tomllib.loads(text)
    assert doc2['custom_skill'] == [{'name': 'Spellcraft', 'ability': 'INT'}, {'name': long_name, 'ability': 'WIS'}]
    assert '[[custom_skill]]' in text  # the long entry forced the block representation


def test_normalize_custom_skill_canonicalizes():
    assert normalize_custom_skill('  Spellcraft  ', 'int', [], 'test') == ['Spellcraft', 'INT']
    with pytest.raises(ValueError):
        normalize_custom_skill('', 'INT', [], 'test')
    with pytest.raises(ValueError):
        normalize_custom_skill('Athletics', 'INT', [], 'test')
    with pytest.raises(ValueError):
        normalize_custom_skill('Engineering', 'INT', ['engineering'], 'test')


# ---------------- the manage dialog ----------------

@pytest.fixture
def shown_character(qapp):
    # a blank Character WITH its MainWindow built: get_data() repaints through
    # c.gui.mainPage, so the apply-path tests need a real window
    from character import Character
    c = Character('TEST')
    try:
        c.show()
        qapp.processEvents()
        yield c
    finally:
        if c.gui is not None:
            c.gui.is_clean = True
            c.gui.close()
        qapp.processEvents()


def test_dialog_works_on_a_copy_until_ok(shown_character, qapp):
    c = shown_character
    dialog = CustomSkillsDialog(c)
    dialog.name.setText('Spellcraft')
    dialog.ability.setCurrentText('INT')
    dialog.add_skill()
    assert dialog.skills == [['Spellcraft', 'INT']]
    assert c.custom_skills == []  # nothing reaches the model until get_data
    dialog.get_data()
    assert c.custom_skills == [['Spellcraft', 'INT']]
    assert ['Spellcraft', 'INT'] in c.allskills
    assert 'Spellcraft' in c.cstats and 'Spellcraftbonus' in c.cstats
    assert 'Spellcraft' in c.gui.mainPage.displayStats  # the column has a row for it
    assert not c.gui.is_clean  # the cascade dirty-marked the sheet


def test_dialog_cancel_changes_nothing(shown_character, qapp):
    c = shown_character
    dialog = CustomSkillsDialog(c)
    dialog.name.setText('Spellcraft')
    dialog.ability.setCurrentText('INT')
    dialog.add_skill()
    # the user cancels: get_data never runs, the character keeps the old list
    assert c.custom_skills == []
    assert 'Spellcraft' not in [skill[0] for skill in c.allskills]


def test_dialog_edit_and_delete_work_on_the_copy(shown_character, qapp):
    c = shown_character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    dialog = CustomSkillsDialog(c)
    dialog.on_selected(0)
    assert dialog.name.text() == 'Spellcraft'  # selecting a row loads the form
    dialog.name.setText('Warfare')
    dialog.ability.setCurrentText('WIS')
    dialog.edit_skill()
    assert dialog.skills == [['Warfare', 'WIS']]
    assert c.custom_skills == [['Spellcraft', 'INT']]  # the model is untouched
    dialog.delete_skill()
    assert dialog.skills == []
    assert not dialog.editButton.isEnabled() and not dialog.deleteButton.isEnabled()  # nothing selected
    dialog.get_data()
    assert c.custom_skills == []
    assert 'Spellcraft' not in c.cstats  # the keys went with the skill
    assert [tuple(skill) for skill in c.allskills] == PINNED_BUILTIN_SKILLS


def test_dialog_rejects_bad_names_per_action(character, qapp):
    c = character
    dialog = CustomSkillsDialog(c)
    with mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.name.setText('Athletics')  # a builtin skill name
        dialog.ability.setCurrentText('INT')
        dialog.add_skill()
        assert dialog.skills == []
        dialog.name.setText('Spellcraft')
        dialog.add_skill()
        assert dialog.skills == [['Spellcraft', 'INT']]
        dialog.name.setText('spellcraft')  # a case-insensitive duplicate
        dialog.add_skill()
        assert len(dialog.skills) == 1
        dialog.name.setText('Stealth (P)')  # the passive marker
        dialog.add_skill()
        assert len(dialog.skills) == 1
        assert warn.call_count == 3
    assert 'Athletics' in warn.call_args_list[0][0][2]  # the warning names the offender


def _make_reference(c, kind):
    # plant one exact-match reference to the custom skill 'Spellcraft' on the sheet
    if kind == 'proficient':
        c.skills = ['Spellcraft']
    elif kind == 'expert':
        c.skills = ['Spellcraft']
        c.experts = ['Spellcraft']
    elif kind == 'ability':
        c.abilitylist.append(Ability({'name': 'Occult Dedication', 'max': 'Spellcraft', 'rest': 'LR', 'text': ''}, c))
    elif kind == 'equipment':
        c.equiplist.append(Equipment({'name': 'Goggles', 'mods': ['Spellcraft:+1'], 'text': ''}, c))
    elif kind == 'feature':
        c.featurelist.append(Feature({'name': 'Spellcraft Training', 'mods': ['Spellcraft:+2'], 'text': ''}, c))


@pytest.mark.parametrize('kind,expected', [
    ('proficient', 'the proficient mark'),
    ('expert', 'the expert mark'),
    ('ability', 'ability "Occult Dedication"'),
    ('equipment', 'equipment "Goggles"'),
    ('feature', 'feature "Spellcraft Training"'),
])
def test_referenced_skill_removal_is_blocked(character, qapp, kind, expected):
    c = character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    _make_reference(c, kind)
    dialog = CustomSkillsDialog(c)
    dialog.on_selected(0)
    dialog.delete_skill()
    assert dialog.skills == []  # the working copy proposes the removal
    blocked = dialog.blocked_references()
    assert list(blocked) == ['Spellcraft']
    assert any(expected in ref for ref in blocked['Spellcraft'])
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_called_once()
    accept.assert_not_called()  # the dialog stays open
    assert c.custom_skills == [['Spellcraft', 'INT']]  # and the model is untouched


def test_referenced_skill_rename_is_blocked_too(character, qapp):
    c = character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    c.skills = ['Spellcraft']
    dialog = CustomSkillsDialog(c)
    dialog.on_selected(0)
    dialog.name.setText('Spellcraft Mastery')
    dialog.edit_skill()
    # the old name left the working copy: it counts as a removal, and it is referenced
    assert list(dialog.blocked_references()) == ['Spellcraft']
    with mock.patch.object(dialog, 'accept') as accept, mock.patch('gui.common.QMessageBox.warning') as warn:
        dialog.verify_data()
    warn.assert_called_once()
    accept.assert_not_called()
    assert c.custom_skills == [['Spellcraft', 'INT']]


def test_ability_only_edit_of_a_referenced_skill_is_allowed(character, qapp):
    # nothing on the sheet references a skill's ability, so re-binding the ability
    # is always allowed - even while the skill itself is referenced
    c = character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    c.skills = ['Spellcraft']
    dialog = CustomSkillsDialog(c)
    dialog.on_selected(0)
    dialog.ability.setCurrentText('WIS')
    dialog.edit_skill()
    assert dialog.blocked_references() == {}
    with mock.patch.object(dialog, 'accept') as accept:
        dialog.verify_data()
    accept.assert_called_once()


def test_unreferenced_removal_is_allowed(character, qapp):
    c = character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    dialog = CustomSkillsDialog(c)
    dialog.on_selected(0)
    dialog.delete_skill()
    with mock.patch.object(dialog, 'accept') as accept:
        dialog.verify_data()
    accept.assert_called_once()


def test_ok_with_no_changes_is_a_noop(shown_character, qapp):
    # the DisplayDialog precedent: an OK the sheet already had rebuilds nothing,
    # cascades nothing, and dirty-marks nothing
    c = shown_character
    c.custom_skills = [['Spellcraft', 'INT']]
    c.rebuild_skill_list()
    dialog = CustomSkillsDialog(c)
    with mock.patch.object(c, 'rebuild_skill_list') as rebuild, mock.patch.object(c, 'update') as upd:
        dialog.get_data()
    rebuild.assert_not_called()
    upd.assert_not_called()
    assert c.custom_skills == [['Spellcraft', 'INT']]


def test_new_skill_appears_in_both_display_layouts(shown_character, qapp):
    c = shown_character
    dialog = CustomSkillsDialog(c)
    dialog.name.setText('Spellcraft')
    dialog.ability.setCurrentText('INT')
    dialog.add_skill()
    dialog.get_data()
    assert 'Spellcraft' in c.gui.mainPage.displayStats  # the flat layout (default)
    c.skill_display = 'grouped'
    c.gui.mainPage.rebuild_stats_display()
    c.gui.refresh_displays()
    # the grouped layout nests it under its ability, still with a row of its own
    assert 'Spellcraft' in c.gui.mainPage.displayStats
    assert 'Spellcraft' in c.gui.mainPage.displayStats['Spellcraft'].text()


def test_custom_skill_persists_through_the_stats_dialog_cycle(shown_character, qapp, tmp_path):
    # the full-skill-citizen claim, end to end through the real widgets: the
    # custom skill's proficiency checkbox is built from allskills, its mark
    # survives get_data -> save -> reload with the same computed bonus
    from character import Character
    from gui.stats_dialog import StatsDialog
    c = shown_character
    _add_customs(c, [['Spellcraft', 'INT']])
    # stats persist across save/reload; cstats are what the math reads - set both
    # in tandem (the StatsDialog.get_data sync pattern), so the post-reload bonus
    # check is non-trivial
    c.stats['INT'] = c.cstats['INT'] = 16  # +3
    c.update()
    dialog = StatsDialog(c)
    assert 'Spellcraft' in dialog.skills and 'Spellcraft' in dialog.experts  # the checkbox set is built from allskills
    dialog.skills['Spellcraft'].setChecked(True)
    with mock.patch.object(dialog, 'accept'):
        dialog.verify_data()
    dialog.get_data()
    assert c.skills == ['Spellcraft']
    assert c.cstats['Spellcraftbonus'] == 3  # +3 INT, PRO 0: the mark adds nothing yet
    out = str(tmp_path / 'cycle.5e')
    c.save(out)
    c2 = Character('TEST')
    c2.load(out)
    qapp.processEvents()
    assert c2.custom_skills == [['Spellcraft', 'INT']]
    assert c2.skills == ['Spellcraft']  # the mark persists through the cycle
    assert c2.cstats['Spellcraftbonus'] == c.cstats['Spellcraftbonus']
    c2.gui.is_clean = True
    c2.gui.close()
    qapp.processEvents()


# ---------------- integration ----------------

def _add_customs(c, skills):
    # the sanctioned mutation sequence for a shown character: the model rebuild,
    # then the display rebuild, then the cascade - exactly what the dialog's
    # get_data does. The two are coupled: refresh_displays paints one label per
    # allskills entry, so a custom skill without a rebuilt column KeyErrors the
    # cascade. (The model itself stays GUI-free; load() is safe because it
    # rebuilds before show(), and MainPage's constructor rebuilds the column.)
    c.custom_skills = skills
    c.rebuild_skill_list()
    if c.gui is not None: c.gui.mainPage.rebuild_stats_display()
    c.update()


def test_ability_maximum_resolves_from_a_custom_skill(shown_character, qapp):
    c = shown_character
    _add_customs(c, [['Spellcraft', 'INT']])
    c.cstats['INT'] = 16  # +3
    c.update()
    ability = Ability({'name': 'Occult Dedication', 'max': 'Spellcraft', 'rest': 'LR', 'text': ''}, c)
    c.abilitylist.append(ability)
    c.update()
    assert ability.maxnum == 3  # the custom skill's bonus drives the maximum
    c.skills = ['Spellcraft']
    c.cstats['PRO'] = 3
    c.update()
    assert ability.maxnum == 6  # ...and follows the training mark


def test_custom_skills_survive_save_reload(shown_character, qapp, tmp_path):
    from character import Character
    c = shown_character
    _add_customs(c, [['Spellcraft', 'INT'], ['Engineering', 'INT']])
    c.skills = ['Spellcraft']
    # stats persist across save/reload; cstats are what the math reads - set both
    # in tandem (the StatsDialog.get_data sync pattern), so the post-reload bonus
    # check is non-trivial
    c.stats['INT'] = c.cstats['INT'] = 16  # +3
    c.stats['PRO'] = c.cstats['PRO'] = 5
    c.update()
    assert c.cstats['Spellcraftbonus'] == 8  # +3 INT + 5 proficiency
    out = str(tmp_path / 'customs.5e')
    c.save(out)
    c2 = Character('TEST')
    c2.load(out)
    qapp.processEvents()
    assert c2.custom_skills == [['Spellcraft', 'INT'], ['Engineering', 'INT']]
    assert c2.skills == ['Spellcraft']  # the mark survives, so the bonus matches
    assert c2.cstats['Spellcraftbonus'] == 8
    c2.gui.is_clean = True
    c2.gui.close()
    qapp.processEvents()
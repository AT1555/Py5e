"""Tests for Character save/load fidelity."""
import os

import pytest


def _spell_count(ch):
    return sum(len(v) for v in ch.spellbookdict.values())


def _sheet_state(ch):
    # everything load() populates: a load must end in exactly this state for a
    # given document, whether it is the instance's first load or a later one
    return (
        {level: len(v) for level, v in ch.spellbookdict.items()},
        len(ch.abilitylist), len(ch.equiplist), len(ch.featurelist), len(ch.inventorylist),
        ch.name, ch.class_name, dict(ch.stats), ch.skills, ch.experts, ch.savethrows,
        ch.langs, ch.profs, ch.dc_stats, ch.sab_stats, ch.notes,
        ch.color, ch.fontcolor, ch.fontsize, ch.skill_display,
        [list(cs) for cs in ch.custom_skills],
    )


def test_save_load_roundtrip(loaded_character, tmp_path, qapp):
    from character import Character
    c = loaded_character
    out = str(tmp_path / 'roundtrip.5e')
    c.save(out)

    c2 = Character('TEST')
    c2.load(out)
    qapp.processEvents()

    assert c2.name == c.name
    assert c2.class_name == c.class_name
    assert c2.stats['MAXHP'] == c.stats['MAXHP']
    assert c2.stats['HP'] == c.stats['HP']
    assert c2.stats['TEMPHP'] == c.stats['TEMPHP']
    assert c2.stats['SPEED'] == c.stats['SPEED']
    assert c2.stats['STR'] == c.stats['STR']
    assert c2.stats['DEX'] == c.stats['DEX']
    assert c2.dc_stats == c.dc_stats
    assert c2.sab_stats == c.sab_stats
    assert len(c2.abilitylist) == len(c.abilitylist)
    assert len(c2.equiplist) == len(c.equiplist)
    assert len(c2.featurelist) == len(c.featurelist)
    assert len(c2.inventorylist) == len(c.inventorylist)
    assert c2.savethrows == c.savethrows
    assert c2.skills == c.skills
    assert c2.experts == c.experts
    assert c2.langs == c.langs
    assert c2.profs == c.profs
    assert _spell_count(c2) == _spell_count(c)
    assert c2.notes == c.notes
    assert c2.color == c.color
    assert c2.fontcolor == c.fontcolor

    c2.gui.close()
    qapp.processEvents()


def test_notes_with_markup_survive_the_display_sync(loaded_character, tmp_path, qapp):
    #notes are literal text, but the Notes widget is a QTextEdit and its setText()
    #prefill reinterprets HTML-like markup (tags stripped, &lt;/&gt; decoded) - and
    #the textChanged sync wrote the reinterpreted toPlainText() back into the model,
    #so the next save persisted the damage. The widget must be filled with
    #setPlainText: the display sync is then a true no-op on the model for any
    #content, and the text shows exactly as saved.
    import sheetfile
    c = loaded_character
    notes = '<b>Danger</b> &lt;trap&gt;\nline two\n'
    c.notes = notes
    c.gui.show_content() #the production path: the Notes widget is prefilled from the model
    qapp.processEvents()
    assert c.notes == notes #the model is untouched by the sync
    assert c.gui.notesPage.notes.toPlainText() == notes #shown literally, not rendered
    out = str(tmp_path / 'resaved.5e')
    c.save(out)
    assert sheetfile.load(out)['notes'] == notes #the save persists the original


def test_saved_file_has_version_marker(loaded_character, tmp_path):
    #TOML sheets carry the format marker and the version stamp as first-class keys;
    #the old %%VERSION block's line-positioning hazard cannot occur (notes is one
    #properly escaped string), so the assertions are about the parsed document
    import tomllib
    c = loaded_character
    out = str(tmp_path / 'versioned.5e')
    c.save(out)
    with open(out, 'rb') as f:
        doc = tomllib.load(f)
    assert doc['format'] == 1
    assert doc['app-version'] == c.app_version


def test_bundled_sheet_saves_byte_stably(loaded_character, tmp_path, qapp):
    # open the bundled sheet and save it, reopen that save and save again: the
    # second save must be byte-for-byte identical to the first. The first save
    # may normalize the hand-authored file (e.g. blank lines around notes), but
    # everything after it must be stable, so the sheet never churns unnecessarily.
    from character import Character
    c = loaded_character
    first = tmp_path / 'stable_first.5e'
    second = tmp_path / 'stable_second.5e'
    c.save(str(first))
    c2 = Character('TEST')
    c2.load(str(first))
    qapp.processEvents()
    c2.save(str(second))  # marks c2 clean, so closing below needs no prompt
    c2.gui.close()
    qapp.processEvents()
    assert first.read_bytes() == second.read_bytes()


def test_save_works_without_a_gui(tmp_path):
    #a model-level save has no window: notes and every other field come from the model
    from character import Character
    c = Character('TEST')  # never shown: c.gui is None
    c.notes = 'model-level notes'
    out = tmp_path / 'nogui.5e'
    c.save(str(out))  # used to crash reading the notes widget / retitling the window
    text = out.read_text(encoding='utf-8')
    assert 'model-level notes' in text
    assert 'format = 1' in text


def test_saved_file_uses_lf_line_endings(loaded_character, tmp_path):
    #sheets must be byte-identical regardless of which machine saved them:
    #Windows text mode used to write CRLF
    out = tmp_path / 'lf.5e'
    loaded_character.save(str(out))
    assert b'\r' not in out.read_bytes()


def test_save_failure_during_replace_leaves_previous_file_intact(loaded_character, tmp_path, monkeypatch):
    #atomic save: the sheet is built in a temp file and moved into place with os.replace().
    #If the move fails (or anything else goes wrong before it completes), the previously
    #saved file must be untouched, the temp file cleaned up, and the sheet left dirty.
    c = loaded_character
    out = tmp_path / 'atomic.5e'
    c.save(str(out))
    original = out.read_text(encoding='utf-8')

    c.name = 'Renamed After First Save'
    c.mark_dirty()
    assert c.gui.is_clean is False

    def fail_replace(*args, **kwargs):
        raise OSError('simulated disk failure')
    monkeypatch.setattr(os, 'replace', fail_replace)

    with pytest.raises(OSError):
        c.save(str(out))

    assert out.read_text(encoding='utf-8') == original  # the old sheet survives
    assert not (tmp_path / 'atomic.5e.tmp').exists()    # no temp file left behind
    assert c.gui.is_clean is False                   # still dirty: closing will prompt


def test_successful_save_leaves_no_temp_file(loaded_character, tmp_path):
    #the temp file is an implementation detail of the atomic write: it must never linger
    out = tmp_path / 'clean_save.5e'
    loaded_character.save(str(out))
    assert out.exists()
    assert list(tmp_path.glob('*.tmp')) == []


def test_negative_quantity_is_intentional_and_round_trips(loaded_character, tmp_path, qapp):
    #a negative quantity is a deliberate feature, not an unguarded spinbox: it records a
    #debt or an item owed to the party (see the comment at ItemWidget.quantity). The in-sheet
    #spinner and the add/edit dialog must both accept negative values, and the count must
    #survive save/load like any other.
    from character import Character
    from items import ItemDialog
    c = loaded_character
    item = c.inventorylist[1]  # Beers; index 0 is Gold
    item.gui.quantity.setValue(-2)  # fires valueChanged -> model sync + mark_dirty
    assert item.quantity == -2
    assert item.gui.quantity.minimum() < 0  # the in-sheet spinner is deliberately signed
    dialog = ItemDialog(item)
    assert dialog.number.minimum() < 0  # the add/edit dialog is deliberately signed too
    assert dialog.number.value() == -2  # the edit dialog pre-fills the negative count
    out = tmp_path / 'negative.5e'
    c.save(str(out))
    c2 = Character('TEST')
    c2.load(str(out))
    qapp.processEvents()
    assert c2.inventorylist[1].quantity == -2  # the debt survives the round-trip
    c2.gui.close()
    qapp.processEvents()


def test_malformed_color_lines_fall_back_to_defaults(tmp_path, qapp):
    #a hand-edited or truncated COLOR/FONTCOLOR line must not crash the load: wrong
    #component counts keep the default colors, the same fallback the select screen
    #applies to the same lines
    from character import Character
    sheet = tmp_path / 'badcolors.5e'
    sheet.write_text('%%CHARACTER\nNAME=Bad\nCOLOR=236,230\nFONTCOLOR=0,0\n\n%%ATTRIBUTES\n', encoding='utf-8')
    c = Character('TEST')
    c.load(str(sheet))
    qapp.processEvents()
    assert c.color == [236, 230, 220]
    assert c.fontcolor == [0, 0, 0]
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


def test_out_of_range_color_components_fall_back(tmp_path, qapp):
    #components outside 0-255 used to flow into rgb2hex and emit an invalid hex;
    #they now keep the defaults like any other malformed value
    from character import Character
    sheet = tmp_path / 'range.5e'
    sheet.write_text('%%CHARACTER\nNAME=Range\nCOLOR=300,0,0\nFONTCOLOR=-5,0,0\n\n%%ATTRIBUTES\n', encoding='utf-8')
    c = Character('TEST')
    c.load(str(sheet))
    qapp.processEvents()
    assert c.color == [236, 230, 220]
    assert c.fontcolor == [0, 0, 0]
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


def test_bundled_toml_character_loads_through_the_model(bundled_toml_character):
    #the bundled current-format sheet (the project root's TestCharacter.5e) loads
    #end to end through Character.load: the new-format twin of loaded_character's
    #legacy fixture, so both sheet formats stay exercised by real files
    c = bundled_toml_character
    assert c.name == 'Test Character'
    assert c.stats['HP'] == 24
    assert c.stats['TEMPHP'] == 5
    assert c.color == [210, 215, 220]
    assert c.fontcolor == [50, 0, 100]
    assert c.inventorylist[0].name == 'Gold'
    assert c.inventorylist[0].quantity == 100
    assert c.notes.startswith('Test Character')
    # the bundled sheet carries the formula-demo ability end to end: the raw
    # string is what loads, and it evaluates against the LIVE cstats - the
    # sheet's equipped items move STR, so the maximum is not the base-stats
    # number; the assertion derives it from the same live values the header
    # and the equipment displays read
    battery = next(a for a in c.abilitylist if a.name == 'Arcane Battery')
    assert battery.maxnumraw == 'STR+DEX/2+max(CON+5,PRO+2)'
    expected = c.cstats['STR'] + c.cstats['DEX'] / 2 + max(c.cstats['CON'] + 5, c.cstats['PRO'] + 2)
    assert battery.maxnum == max(0, int(expected))
    assert battery.numleft == battery.maxnum  # the demo pool starts full
    # the Bardic demo is the sheet's other formula: MAX(MOD(CHA),1) - the
    # official 'minimum of once' rule the ability's own text states, as a
    # two-argument max over CHA's modifier
    from utilities import statmod
    bardic = next(a for a in c.abilitylist if a.name == 'Bardic Inspiration (d10)')
    assert bardic.maxnumraw == 'MAX(MOD(CHA),1)'
    assert bardic.maxnum == max(statmod(c.cstats['CHA']), 1)


def test_bundled_toml_sheet_saves_byte_stably(bundled_toml_character, tmp_path):
    #the root TestCharacter.5e is the writer's own output: re-saving it must be
    #byte-identical, so a tomli_w upgrade or hand-edit drift cannot slip through
    #unnoticed. The version stamp is pinned to the file's own app-version, so
    #the test pins the sheet's bytes, not the machine's git state.
    import tomllib
    from pathlib import Path
    sheet = Path(__file__).resolve().parents[1] / 'TestCharacter.5e'
    bundled_toml_character.app_version = tomllib.loads(sheet.read_text(encoding='utf-8'))['app-version']
    out = str(tmp_path / 'resaved.5e')
    bundled_toml_character.save(out)
    with open(out, 'rb') as f: resaved = f.read()
    assert sheet.read_bytes() == resaved


def test_legacy_gold_converts_to_exactly_one_gold_item(tmp_path, qapp):
    #the GOLD stat exists only in the old format: loading converts it to a Gold
    #backpack item once, the TOML writer never emits it, and reloading yields
    #exactly that one item - no duplicate, no lost amount
    import tomllib
    from character import Character
    sheet = tmp_path / 'gold.5e'
    sheet.write_text('%%CHARACTER\nNAME=Goldy\nGOLD=250\n%%ATTRIBUTES\n', encoding='utf-8')
    c = Character('TEST')
    c.load(str(sheet))
    qapp.processEvents()
    assert c.inventorylist[0].name == 'Gold'
    assert c.inventorylist[0].quantity == 250
    out = tmp_path / 'upgraded.5e'
    c.save(str(out))
    with open(out, encoding='utf-8') as f: upgraded = f.read()
    assert 'gold' not in tomllib.loads(upgraded)['character']  # the stat never comes back
    c2 = Character('TEST')
    c2.load(str(out))
    qapp.processEvents()
    assert len(c2.inventorylist) == 1  # no duplicate Gold on the upgraded sheet
    assert c2.inventorylist[0].name == 'Gold'
    assert c2.inventorylist[0].quantity == 250
    for ch in (c, c2):
        ch.gui.is_clean = True
        ch.gui.close()
    qapp.processEvents()


def test_item_without_a_text_key_keeps_the_description_placeholder():
    #a hand-edited or minimal item dict with no text key shows the same
    #placeholder the old format always did - the info popup is never empty
    from items import Item
    item = Item({'name': 'Rope', 'quantity': 1}, None)  # pure load: no character needed
    assert item.description == '(No Description)'


def test_character_colors_are_independent_lists():
    #the default colors live in utilities now: a sheet's color must be its own
    #list, so editing one sheet's colors can never touch the defaults or another
    #sheet's colors (Character.__init__ copies them deliberately)
    import utilities
    from character import Character
    c = Character('TEST')  # no load(): no window is created, nothing to dispose
    c.color[0] = 1
    assert utilities.DEFAULT_COLOR == [236, 230, 220]  # the default is untouched
    c2 = Character('TEST')
    assert c2.color == [236, 230, 220]
    assert c2.color is not c.color


def test_negative_ability_counts_clamp_to_zero(tmp_path, qapp):
    #a hand-edited sheet with negative counts loads without crashing: uses floor
    #at zero, and the corrected values are what the next save writes
    import sheetfile
    from character import Character
    sheet = tmp_path / 'negative.5e'
    sheet.write_text(
        '[character]\nname = "Clamp"\n\n[[ability]]\nname = "Trial"\nmax = -3\nremaining = -5\nrest = ""\ntext = ""\n',
        encoding='utf-8')
    c = Character('TEST')
    c.load(str(sheet))
    qapp.processEvents()
    ability = c.abilitylist[0]
    assert ability.numleft == 0
    assert ability.maxnum == 0
    assert ability.maxnumraw == 0  # the corrected value is what saves
    out = tmp_path / 'saved.5e'
    c.save(str(out))
    doc = sheetfile.load(str(out))
    assert doc['abilities'][0]['max'] == 0
    assert doc['abilities'][0]['remaining'] == 0
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


def test_legacy_stringified_negative_max_floors_at_zero(tmp_path, qapp):
    #legacy sheets store MAX as written (a string), so the clamp in Ability.load
    #cannot reach it: recompute_max floors the resolved value instead, and the
    #sheet opens with a usable (if empty) track
    from character import Character
    sheet = tmp_path / 'neglegacy.5e'
    sheet.write_text(
        '%%CHARACTER\nNAME=Neg\n%%ATTRIBUTES\n%ABILITY\nNAME=Trial\nMAX=-3\nREMAINING=-2\nTEXT=\n\n%%NOTES\n.\n',
        encoding='utf-8')
    c = Character('TEST')
    c.load(str(sheet))
    qapp.processEvents()
    ability = c.abilitylist[0]
    assert ability.maxnum == 0
    assert ability.numleft == 0
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


def test_load_cascades_once(qapp, monkeypatch):
    #rule: construction applies silently; load ends with exactly one cascade.
    #Feature.__init__ and Equipment.load (for equipped items) each cascaded once, so
    #loading the bundled sheet ran a full cascade for every feature and every equipped
    #item on top of the final update() - all of them redundant, since that final
    #cascade recomputes everything anyway. The load must end with exactly one
    #cascade, and that cascade must have settled the whole derived state.
    from character import Character
    from pathlib import Path
    calls = []
    c = Character('TEST')
    real = c.update
    def counting_update():
        calls.append(1)
        real()
    monkeypatch.setattr(c, 'update', counting_update)
    c.load(str(Path(__file__).parent / 'TestCharacter_legacy.5e'))
    qapp.processEvents()
    assert len(calls) == 1  # the final cascade only: construction was silent
    #the one cascade settled everything: an extra update() changes nothing
    before = dict(c.cstats)
    labels = {k: w.text() for k, w in c.gui.mainPage.displayStats.items()}
    hp_label = c.gui.mainPage.displayHP.text()
    ac_label = c.gui.mainPage.displayACSpeed.text()
    real()
    qapp.processEvents()
    assert c.cstats == before
    assert {k: w.text() for k, w in c.gui.mainPage.displayStats.items()} == labels
    assert c.gui.mainPage.displayHP.text() == hp_label
    assert c.gui.mainPage.displayACSpeed.text() == ac_label
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


def test_double_load_ends_in_exactly_the_single_load_state(qapp):
    # a load() replaces the sheet state, it never merges into it: loading the same
    # sheet twice used to append its spells to the first load's (the spellbookdict
    # was never cleared - the reference sheet's spells doubled), so the state after
    # a second load must equal the state after a single load, field for field
    from character import Character
    from pathlib import Path
    sheet = str(Path(__file__).parent / 'TestCharacter_legacy.5e')
    c = Character('TEST')
    c.load(sheet)
    qapp.processEvents()
    single = _sheet_state(c)
    c.load(sheet)
    qapp.processEvents()
    assert _sheet_state(c) == single
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


def test_loading_a_second_sheet_clears_what_the_new_document_lacks(tmp_path, qapp):
    # the writer always emits every key, so a document lacking keys only arises
    # from hand editing: loading one over a full sheet must return every key it
    # lacks to the blank-sheet default instead of keeping the first sheet's value
    # (load() resets the state first - Character.reset)
    from character import Character
    from pathlib import Path
    from utilities import DEFAULT_COLOR, DEFAULT_FONTCOLOR
    minimal = tmp_path / 'minimal.5e'
    minimal.write_text('[character]\nname = "Minimal"\n', encoding='utf-8')
    c = Character('TEST')
    c.load(str(Path(__file__).parent / 'TestCharacter_legacy.5e'))
    qapp.processEvents()
    c.load(str(minimal))
    qapp.processEvents()
    assert c.name == 'Minimal'
    assert c.skills == []  # the full sheet carried six
    assert c.experts == []
    assert c.savethrows == []
    assert c.langs == []
    assert c.profs == []
    assert c.dc_stats == [] and c.sab_stats == []  # CASTINGSTAT=INT seeded both
    assert c.notes == ''
    assert c.color == list(DEFAULT_COLOR)  # the full sheet carried 210,215,220
    assert c.fontcolor == list(DEFAULT_FONTCOLOR)
    assert c.stats['STR'] == 10  # the full sheet carried 16
    assert c.cstats['MAXHP'] == 0  # base 25, boosted to 40 by Tough and the Amulet
    assert _spell_count(c) == 0  # the full sheet's spells are gone, not stacked
    assert (len(c.abilitylist), len(c.equiplist), len(c.featurelist), len(c.inventorylist)) == (0, 0, 0, 0)
    c.gui.is_clean = True
    c.gui.close()
    qapp.processEvents()


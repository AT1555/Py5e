"""Tests for Character save/load fidelity."""


def _spell_count(ch):
    return sum(len(v) for v in ch.spellbookdict.values())


def test_save_load_roundtrip(loaded_character, tmp_path, qapp):
    from character import Character
    c = loaded_character
    out = str(tmp_path / 'roundtrip.5e')
    c.save(out)

    c2 = Character('TEST')
    c2.load(out)
    qapp.processEvents()

    assert c2.name == c.name
    assert c2.classes == c.classes
    assert c2.stats['MAXHP'] == c.stats['MAXHP']
    assert c2.stats['STR'] == c.stats['STR']
    assert c2.stats['DEX'] == c.stats['DEX']
    assert len(c2.abilitylist) == len(c.abilitylist)
    assert len(c2.equiplist) == len(c.equiplist)
    assert len(c2.featurelist) == len(c.featurelist)
    assert len(c2.backpacklist) == len(c.backpacklist)
    assert len(c2.savethrows) == len(c.savethrows)
    assert len(c2.skills) == len(c.skills)
    assert len(c2.experts) == len(c.experts)
    assert len(c2.langs) == len(c.langs)
    assert len(c2.profs) == len(c.profs)
    assert _spell_count(c2) == _spell_count(c)
    assert c2.color == c.color
    assert c2.fontcolor == c.fontcolor

    c2.gui.close()
    qapp.processEvents()


def test_saved_file_has_version_marker(loaded_character, tmp_path):
    c = loaded_character
    out = str(tmp_path / 'versioned.5e')
    c.save(out)
    text = open(out, encoding='utf-8').read()
    assert '%%VERSION' in text
    # the marker must start on its own line even when notes lack a trailing newline
    idx = text.index('%%VERSION')
    assert idx == 0 or text[idx - 1] == '\n'

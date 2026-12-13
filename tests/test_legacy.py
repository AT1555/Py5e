"""Tests for the legacy .5e parser (legacy.py).

The legacy format is read-only forever: every quirk of the old scheme is shimmed
here, at the boundary, so the rest of the codebase only ever sees the canonical
document (sheetfile.load's shape). These tests pin both sides of that contract:
the shims (YES/NO bools, unescaped text, colon backpack lines, gold float,
'none' rest) and the preserved error semantics (KeyError on missing blocks,
raising on malformed numbers - which sheetfile.load wraps into SheetError).
"""
from pathlib import Path

import pytest

import legacy
import sheetfile
from sheetfile import SheetError

PROJECT_ROOT=Path(__file__).resolve().parents[1]
LEGACY_SHEET=str(Path(__file__).resolve().parent/'TestCharacter_legacy.5e') #the bundled legacy sheet: stays old-format forever, the reader fixture

def _legacy_file(tmp_path,body):
    p=tmp_path/'legacy.5e'
    p.write_text(body,encoding='utf-8')
    return str(p)

# --- the bundled sheet ----------------------------------------------------------

def test_bundled_sheet_parses_to_the_canonical_document():
    doc=legacy.parse(LEGACY_SHEET)
    assert doc['format'] is None #legacy sheets carry no format stamp
    ch=doc['character']
    assert ch['name']=='Test Character'
    assert ch['hp']==24 and isinstance(ch['hp'],int) #stats are real ints, not strings
    assert ch['temphp']==5
    assert ch['color']==[210,215,220] and ch['fontcolor']==[50,0,100] #validated [r,g,b] lists
    assert ch['fontsize']==10
    assert isinstance(ch['languages'],list) and 'Common' in ch['languages'] #comma strings became real lists
    assert ch['dc_stats']==['INT'] and ch['sab_stats']==['INT'] #the legacy CASTINGSTAT seeds both new sets
    assert doc['app_version'] #the %%VERSION block is read
    assert doc['notes'].startswith('Test Character') #the notes block is raw text, newlines preserved
    assert all(isinstance(a['spellslot'],bool) for a in doc['abilities']) #YES/NO became bools
    assert all(isinstance(s['prep'],bool) and isinstance(s['level'],int) for s in doc['spells'])
    assert doc['items'][0]=={'name':'Gold','quantity':100,'text':''} #colon lines became item dicts
    assert all('hitdamage' not in e or (isinstance(e['hitdamage'],list) and isinstance(e['hitdamage'][0],int)) for e in doc['equips'])

# --- the shims -------------------------------------------------------------------

def test_text_backslash_encoding_is_unwrapped_at_the_boundary(tmp_path):
    #the legacy TEXT scheme stored each line break as a bare backslash (the
    #encoding's known ambiguity: a literal backslash reads back as a newline);
    #the canonical document carries real newlines, and unescape_text lives here,
    #never inward
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=X\n%%ATTRIBUTES\n%ABILITY\nNAME=Fly\nTEXT=up\\up and away\n')
    doc=legacy.parse(p)
    assert doc['abilities'][0]['text']=='up\nup and away'
    assert legacy.unescape_text('a\\b\\c')=='a\nb\nc'

def test_rest_none_becomes_the_empty_string(tmp_path):
    #'none' was the legacy value for "no rest track"
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=X\n%%ATTRIBUTES\n%ABILITY\nNAME=Luck\nREST=none\n')
    assert legacy.parse(p)['abilities'][0]['rest']==''

# --- the retired CASTINGSTAT stat seeds both new casting-stat sets ----------------

def test_legacy_casting_stat_seeds_both_sets(tmp_path):
    #the single legacy casting stat drives DC and Spell Attack alike on read-in;
    #the first save then writes the two sets out separately
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=Old\nCASTINGSTAT=INT\n\n%%ATTRIBUTES\n')
    doc=legacy.parse(p)
    assert doc['character']['dc_stats']==['INT']
    assert doc['character']['sab_stats']==['INT']

def test_legacy_absent_or_empty_casting_stat_leaves_the_sets_unset(tmp_path):
    for body in ('%%CHARACTER\nNAME=Old\n\n%%ATTRIBUTES\n',
                 '%%CHARACTER\nNAME=Old\nCASTINGSTAT=\n\n%%ATTRIBUTES\n'):
        doc=legacy.parse(_legacy_file(tmp_path,body))
        assert 'dc_stats' not in doc['character'] and 'sab_stats' not in doc['character']

def test_legacy_invalid_casting_stat_raises_a_named_sheet_error(tmp_path):
    #a value that is not an ability score fails at the boundary with a named error -
    #before, it crashed the open with a bare KeyError in the spells header instead
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=Old\nCASTINGSTAT=WIZARD\n\n%%ATTRIBUTES\n')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(p)
    assert 'WIZARD' in str(excinfo.value)

def test_yes_no_and_numeric_strings_become_real_bools(tmp_path):
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=X\n%%ATTRIBUTES\n'
                          '%ABILITY\nNAME=A\nSPELLSLOT=YES\n'
                          '%EQUIP\nNAME=B\nPROF=yes\nEQUIPPED=no\n'
                          '%SPELL\nNAME=C\nPREP=1\n')
    doc=legacy.parse(p)
    assert doc['abilities'][0]['spellslot'] is True
    assert doc['equips'][0]['prof'] is True
    assert doc['equips'][0]['equipped'] is False
    assert doc['spells'][0]['prep'] is True

def test_backpack_colon_lines_become_item_dicts(tmp_path):
    #everything after the second colon is the description, colons and all;
    #lines of two raw characters or fewer are skipped, exactly as the old filter did
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=X\n%%ATTRIBUTES\n%%BACKPACK\nRope:1:hemp\nKey:2:opens: everything\na\n')
    doc=legacy.parse(p)
    assert doc['items']==[{'name':'Rope','quantity':1,'text':'hemp'},
                          {'name':'Key','quantity':2,'text':'opens: everything'}]

def test_gold_is_read_as_a_character_key(tmp_path):
    #the legacy GOLD stat becomes a float key; Character.load turns it into a Gold
    #backpack item and the new writer never writes it back
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=X\nGOLD=250\n%%ATTRIBUTES\n')
    assert legacy.parse(p)['character']['gold']==250.0

def test_cp1252_legacy_sheet_parses(tmp_path):
    #0x93/0x94 are cp1252's curly quotes, invalid utf-8: the utf-8 pass fails on
    #the bytes and the cp1252 pass recovers the sheet, exactly as the old
    #parser's encoding fallback did
    p=tmp_path/'enc.5e'
    p.write_bytes(b'%%CHARACTER\nNAME=\x93Quoted\x94\nHP=7\n%%ATTRIBUTES\n')
    doc=legacy.parse(str(p))
    assert doc['character']['name']=='\u201cQuoted\u201d'
    assert doc['character']['hp']==7

def test_legacy_lookup_markers_pass_through_untouched(tmp_path):
    #the '1'/'0' LOOKUP transition markers stay as written: Spell.load interprets
    #them, because the edit dialogs exercise the same path
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=X\n%%ATTRIBUTES\n%SPELL\nNAME=F\nLOOKUP=1\nLEVEL=0\nPREP=0\n')
    assert legacy.parse(p)['spells'][0]['lookup']=='1'

# --- preserved error semantics ----------------------------------------------------

def test_missing_character_block_raises_keyerror(tmp_path):
    p=_legacy_file(tmp_path,'%%ATTRIBUTES\n')
    with pytest.raises(KeyError):
        legacy.parse(p) #legacy semantics: KeyError, as the inline parser always raised
    with pytest.raises(SheetError): #sheetfile.load wraps it into the unified error
        sheetfile.load(p)

def test_missing_attributes_block_raises_keyerror(tmp_path):
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=X\n')
    with pytest.raises(KeyError):
        legacy.parse(p)
    with pytest.raises(SheetError):
        sheetfile.load(p)

def test_malformed_numbers_raise_and_sheetfile_wraps_them(tmp_path):
    p=_legacy_file(tmp_path,'%%CHARACTER\nNAME=X\nHP=abc\n%%ATTRIBUTES\n')
    with pytest.raises(ValueError):
        legacy.parse(p)
    with pytest.raises(SheetError):
        sheetfile.load(p)
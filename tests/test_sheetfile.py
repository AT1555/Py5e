"""Tests for the sheet file layer: TOML read/write, format detection, and the color scan.

sheetfile owns everything format-specific: the canonical document shape, the
TOML reader/writer, the legacy-vs-TOML detection, and the select window's quick
color scan. Character and the entities never touch the file format directly.
"""
from pathlib import Path

import pytest

import sheetfile
from sheetfile import SheetError, sheet_colors

PROJECT_ROOT=Path(__file__).resolve().parents[1]

def _doc(**overrides):
    #a minimal canonical document - the shape Character.save() produces
    d={'app_version':None,'notes':'',
       'character':{'name':'Test'},
       'abilities':[],'equips':[],'spells':[],'features':[],'items':[],
       'custom_skills':[]}
    d.update(overrides)
    return d

# --- writing ------------------------------------------------------------------

def test_absent_app_version_is_omitted(tmp_path):
    out=str(tmp_path/'nover.5e')
    sheetfile.save(out,_doc())
    with open(out,encoding='utf-8') as f: text=f.read()
    assert 'app-version' not in text
    assert sheetfile.load(out)['app_version'] is None

def test_multiline_text_uses_triple_quoted_blocks(tmp_path):
    #the chosen layout: multi-line text stays readable and hand-editable
    document=_doc(notes='line one\nline two\n')
    out=str(tmp_path/'notes.5e')
    sheetfile.save(out,document)
    with open(out,encoding='utf-8') as f: text=f.read()
    assert '"""' in text
    assert sheetfile.load(out)['notes']=='line one\nline two\n'

def test_saved_sheets_are_byte_stable(tmp_path):
    #the same document always produces the same bytes: fixed key order everywhere,
    #no timestamps, no randomness
    document=_doc(notes='stable',abilities=[{'name':'A','max':3,'remaining':1,'rest':'LR','spellslot':False,'text':'t'}])
    first=str(tmp_path/'first.5e')
    second=str(tmp_path/'second.5e')
    sheetfile.save(first,document)
    sheetfile.save(second,document)
    with open(first,'rb') as f: first_bytes=f.read()
    with open(second,'rb') as f: second_bytes=f.read()
    assert first_bytes==second_bytes

def test_saved_file_uses_lf_line_endings(tmp_path):
    #a sheet is byte-identical no matter which machine saved it
    out=str(tmp_path/'lf.5e')
    sheetfile.save(out,_doc(notes='x\r\ny'))
    with open(out,'rb') as f: data=f.read()
    assert b'\r' not in data

def test_atomic_save_leaves_the_previous_sheet_intact(tmp_path,monkeypatch):
    #a failed write must never half-overwrite the saved sheet, and must clean up
    #its temp file; the exception still propagates so the caller keeps the sheet dirty
    out=str(tmp_path/'atomic.5e')
    sheetfile.save(out,_doc(notes='first'))
    def fail_replace(*args,**kwargs):
        raise OSError('simulated disk failure')
    monkeypatch.setattr(sheetfile.os,'replace',fail_replace)
    with pytest.raises(OSError):
        sheetfile.save(out,_doc(notes='second'))
    assert sheetfile.load(out)['notes']=='first'
    import os
    assert not os.path.exists(out+'.tmp')

def test_each_save_uses_a_unique_temp_name(tmp_path,monkeypatch):
    #the old fixed '.tmp' suffix meant two saves - or two Py5e instances saving
    #the same sheet - shared one temp path and could clobber each other
    #mid-write: the temp name is now unique per save, still in the target's
    #directory (the rename stays atomic on one filesystem)
    import os
    seen=[]
    real_replace=os.replace
    def record_replace(src,dst):
        seen.append(src)
        return real_replace(src,dst)
    monkeypatch.setattr(sheetfile.os,'replace',record_replace)
    out=str(tmp_path/'sheet.5e')
    sheetfile.save(out,_doc(notes='one'))
    sheetfile.save(out,_doc(notes='two'))
    assert len(seen)==2
    assert seen[0]!=seen[1] #unique per save
    for src in seen:
        assert src!=out+'.tmp' #no fixed suffix
        assert os.path.dirname(src)==os.path.dirname(out) #same directory: the rename stays atomic
        assert src.endswith('.tmp')
    assert sheetfile.load(out)['notes']=='two'

# --- reading -------------------------------------------------------------------

def test_toml_roundtrip_preserves_the_canonical_document(tmp_path):
    document=_doc(
        app_version='9.9.9',
        notes='line one\nline two',
        character={'name':'Roundtrip','class':'Fighter 3','hp':24,'maxhp':25,'temphp':5,'speed':30,
                   'str':16,'dex':8,'con':12,'int':10,'wis':8,'cha':7,'pro':5,
                   'languages':['Common'],'profs':['Shortswords'],'skills':['Athletics'],'experts':['Perception'],
                   'savethrows':['STR'],'dc_stats':['INT','WIS'],'sab_stats':['CHA'],'sdmb_stats':['CHA'],'color':[210,215,220],'fontcolor':[50,0,100],'fontsize':10,'skill_display':'grouped'},
        abilities=[{'name':'1st Level Inspiration','max':'CHA','remaining':3,'rest':'SR','spellslot':True,'text':'a d6'}], #the level-digit name rule (see _validate_document) applies to spell-slot abilities: this fixture could never load in the GUI with a name like 'Inspiration'
        equips=[{'name':'Plate','type':'armor','mods':['AC:+3'],'baseac':13,'maxdex':None,'equipped':True,'text':'heavy'}],
        spells=[{'name':'Fire Bolt','lookup':'fire bolt','level':0,'prep':True,'text':'a d10'}],
        features=[{'name':'Tough','mods':['MAXHP:+10'],'text':'hardy'}],
        items=[{'name':'Gold','quantity':100,'text':''}])
    out=str(tmp_path/'sheet.5e')
    sheetfile.save(out,document)
    loaded=sheetfile.load(out)
    assert loaded=={'format':1,'app_version':'9.9.9','notes':'line one\nline two',
                    'character':document['character'],
                    'abilities':document['abilities'],
                    'equips':[{'name':'Plate','type':'armor','mods':['AC:+3'],'baseac':13,'equipped':True,'text':'heavy'}], #maxdex omitted while uncapped: TOML has no null
                    'spells':document['spells'],'features':document['features'],'items':document['items'],
                    'custom_skills':[]}

# --- equipment categories at the file boundary: the closed set is enforced loudly,
# --- type-less rows stay legal forever (inferred by Equipment.load), and the writer
# --- emits type-appropriate keys only

def test_a_typo_in_the_equip_type_is_rejected(tmp_path):
    #the same loud rejection as skill_display: a typo'd category would steer every
    #type-scoped behavior on a value nothing else knows
    p=tmp_path/'badtype.5e'
    p.write_text('[character]\nname = "x"\n\n[[equip]]\nname = "y"\ntype = "armour"\n',encoding='utf-8')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(str(p))
    assert 'armour' in str(excinfo.value)

def test_a_type_less_equip_row_stays_legal(tmp_path):
    #legacy and pre-category sheets carry no type key: they load exactly as before
    #(Equipment.load infers the category); the file layer never demands the key
    p=tmp_path/'notype.5e'
    p.write_text('[character]\nname = "x"\n\n[[equip]]\nname = "y"\nmods = ["AC:+1"]\n',encoding='utf-8')
    assert sheetfile.load(str(p))['equips']==[{'name':'y','mods':['AC:+1']}]

def test_the_writer_emits_type_appropriate_equip_keys(tmp_path):
    #a weapon never carries armor keys, an armor never carries weapon keys: the file
    #shows exactly the fields the category defines. The legacy single 'scaling' key
    #is read for the migration seed but never written: a hand-edited document
    #carrying it loses it on save (the model's own scaling keys replace it)
    out=str(tmp_path/'typed.5e')
    sheetfile.save(out,_doc(equips=[
        {'name':'Longsword','type':'weapon','mods':['STR:+1'],'hitdamage':[1,'1d8'],'scaling':'STR','tohit_scaling':'STR','damage_scaling':'DEX','prof':True,'equipped':False,'text':''},
        {'name':'Plate','type':'armor','mods':[],'baseac':18,'maxdex':None,'equipped':False,'text':''},
        {'name':'Rope','type':'other','mods':[],'equipped':False,'text':''},
    ]))
    loaded=sheetfile.load(out)['equips']
    assert loaded[0]['hitdamage']==[1,'1d8'] and loaded[0]['prof'] is True
    assert loaded[0]['tohit_scaling']=='STR' and loaded[0]['damage_scaling']=='DEX'
    assert 'scaling' not in loaded[0]  # the legacy key is never written
    assert 'baseac' not in loaded[0] and 'maxdex' not in loaded[0]
    assert loaded[1]['baseac']==18
    assert 'hitdamage' not in loaded[1] and 'prof' not in loaded[1] and 'tohit_scaling' not in loaded[1]
    assert 'maxdex' not in loaded[1]  # uncapped: omitted (TOML has no null)
    assert loaded[2]=={'name':'Rope','type':'other','mods':[],'equipped':False,'text':''}  # the bare other

def test_empty_entity_lists_roundtrip(tmp_path):
    out=str(tmp_path/'empty.5e')
    sheetfile.save(out,_doc())
    loaded=sheetfile.load(out)
    assert loaded['abilities']==[] and loaded['equips']==[] and loaded['spells']==[]
    assert loaded['features']==[] and loaded['items']==[]

def test_unknown_keys_are_ignored(tmp_path):
    #hand-editing tolerance, matching the legacy loader: keys the sheet doesn't
    #know about are skipped, not rejected
    p=tmp_path/'extra.5e'
    p.write_text('[character]\nname = "x"\nsurprise = 1\n\n[[ability]]\nname = "y"\nextra = "z"\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert loaded['character']=={'name':'x'}
    assert loaded['abilities']==[{'name':'y'}]

def test_gold_key_in_a_toml_sheet_is_ignored(tmp_path):
    #gold is a legacy-only stat: legacy.py surfaces it, Character.load turns it
    #into a Gold backpack item, and the upgrade path leaves Gold items in the
    #backpack - so a TOML sheet never carries a gold key, and one in a hand-edited
    #sheet is ignored like any other unknown key
    p=tmp_path/'gold.5e'
    p.write_text('[character]\nname = "x"\ngold = 250\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert 'gold' not in loaded['character']

@pytest.mark.parametrize(('body','fragment'),[
    ('[character]\nname = "x"\nhp = "abc"','hp'), #wrong type
    ('[character]\nname = "x"\nlanguages = "Common"','languages'), #a bare string is not a list
    ('[character]\nname = "x"\nfontsize = true','fontsize'), #bools are not integers
    ('[character]\nname = 5','name'),
    ('[character]\nname = "x"\n\n[[ability]]\nname = "y"\nspellslot = 1','spellslot'), #1 is not true
    ('[character]\nname = "x"\n\n[[equip]]\nname = "y"\nhitdamage = [1, 2]','hitdamage'), #the damage part must be a string
    ('[character]\nname = "x"\n\n[[equip]]\nname = "y"\ntype = 5','type'), #the category must be a string
    ('[character]\nname = "x"\n\n[[equip]]\nname = "y"\nbaseac = "16"','baseac'), #Base AC must be an integer
    ('[character]\nname = "x"\n\n[[equip]]\nname = "y"\ntohit_scaling = 5','tohit_scaling'), #the scaling stat must be a string
    ('[character]\nname = "x"\n\n[[spell]]\nname = "y"\nlevel = "first"','level'),
])
def test_bad_typed_values_are_reported_by_key(tmp_path,body,fragment):
    #every structural problem names the offending key, so a hand-edited sheet can be fixed
    p=tmp_path/'bad.5e'
    p.write_text(body+'\n',encoding='utf-8')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(str(p))
    assert fragment in str(excinfo.value)

@pytest.mark.parametrize(('body','fragment'),[
    ('[character]\nname = "x"\n\n[[ability]]\nname = "Fire"\nspellslot = true','level digit'),
    ('[character]\nname = "x"\n\n[[ability]]\nspellslot = true','level digit'), #no name at all
    ('[character]\nname = "x"\n\n[[ability]]\nname = ""\nspellslot = true','level digit'),
    ('[character]\nname = "x"\n\n[[spell]]\nname = "y"\nlevel = 12','level'),
    ('[character]\nname = "x"\n\n[[spell]]\nname = "y"\nlevel = -1','level'),
    ('[character]\nname = "x"\n\n[[spell]]\nlevel = 3','name or a lookup'), #no name and no lookup: nothing to resolve, used to KeyError mid-open
    ('[character]\nname = "x"\n\n[[spell]]\nlookup = "1"','legacy lookup marker'), #LOOKUP='1' means 'the lookup is the name': no name, nothing to resolve
    ('[character]\nname = "x"\n\n[[equip]]\nname = "y"\nmods = ["AC"]','AC'),
    ('[character]\nname = "x"\n\n[[equip]]\nname = "y"\nmods = ["AC:two"]','AC:two'),
    ('[character]\nname = "x"\n\n[[equip]]\nname = "y"\nmods = ["AC:3:4"]','AC:3:4'),
    ('[character]\nname = "x"\n\n[[feature]]\nname = "y"\nmods = ["STR"]','STR'),
])
def test_value_rule_violations_are_rejected(tmp_path,body,fragment):
    #the GUI layer's structural requirements are enforced at the file boundary: each
    #names the section, the row, and the offending value, so a hand-edited sheet
    #can be fixed instead of crashing mid-open
    p=tmp_path/'bad.5e'
    p.write_text(body+'\n',encoding='utf-8')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(str(p))
    message=str(excinfo.value)
    assert fragment in message
    assert '#' in message #the offending row is named

def test_valid_value_rules_still_load(tmp_path):
    #digit-named spell slots, in-range levels, and well-formed MODS pass untouched
    p=tmp_path/'good.5e'
    p.write_text('[character]\nname = "x"\n\n[[ability]]\nname = "1st Level"\nspellslot = true\n\n[[spell]]\nname = "y"\nlevel = 9\n\n[[equip]]\nname = "z"\nmods = ["AC:+3", "STR:-2"]\n\n[[feature]]\nname = "w"\nmods = ["MAXHP:+5"]\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert loaded['abilities'][0]['spellslot'] is True
    assert loaded['spells'][0]['level']==9
    assert loaded['equips'][0]['mods']==['AC:+3', 'STR:-2']
    assert loaded['features'][0]['mods']==['MAXHP:+5']

# --- casting-stat sets (dc_stats / sab_stats / sdmb_stats) ------------------------

def test_casting_stat_sets_round_trip(tmp_path):
    #the new keys survive a save/load cycle intact
    document=_doc(character={'name':'Caster','dc_stats':['INT','WIS'],'sab_stats':['CHA'],'sdmb_stats':['CHA']})
    out=str(tmp_path/'caster.5e')
    sheetfile.save(out,document)
    loaded=sheetfile.load(out)
    assert loaded['character']['dc_stats']==['INT','WIS']
    assert loaded['character']['sab_stats']==['CHA']
    assert loaded['character']['sdmb_stats']==['CHA']

def test_casting_stat_sets_are_normalized_at_the_boundary(tmp_path):
    #case-insensitive, de-duplicated, and returned in ABILITY_SCORES order regardless of input order
    p=tmp_path/'norm.5e'
    p.write_text('[character]\nname = "x"\ndc_stats = ["wis", "INT", "str", "INT"]\nsab_stats = ["cha"]\nsdmb_stats = ["wis", "cha", "wis"]\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert loaded['character']['dc_stats']==['STR','INT','WIS']
    assert loaded['character']['sab_stats']==['CHA']
    assert loaded['character']['sdmb_stats']==['WIS','CHA']

def test_absent_casting_stat_sets_are_omitted(tmp_path):
    #a minimal sheet with neither key loads with all three absent: the consumer defaults them to []
    p=tmp_path/'minimal.5e'
    p.write_text('[character]\nname = "x"\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert 'dc_stats' not in loaded['character'] and 'sab_stats' not in loaded['character']
    assert 'sdmb_stats' not in loaded['character']

def test_casting_stat_sets_are_always_written(tmp_path):
    #the always-write policy emits all three keys even when empty, so a re-save is complete
    document=_doc(character={'name':'No Spells'})
    out=str(tmp_path/'empty.5e')
    sheetfile.save(out,document)
    with open(out,encoding='utf-8') as f: text=f.read()
    assert 'dc_stats' in text and 'sab_stats' in text and 'sdmb_stats' in text
    assert sheetfile.load(out)['character']['dc_stats']==[]
    assert sheetfile.load(out)['character']['sdmb_stats']==[]

@pytest.mark.parametrize('body,fragment',[
    ('[character]\nname = "x"\ndc_stats = ["INTEL","WIS"]','INTEL'),          #unknown name in dc
    ('[character]\nname = "x"\nsab_stats = ["FOO"]','FOO'),                   #unknown name in sab
    ('[character]\nname = "x"\nsdmb_stats = ["FOO"]','FOO'),                  #unknown name in sdmb
    ('[character]\nname = "x"\ndc_stats = 5','dc_stats'),                     #not a list
    ('[character]\nname = "x"\nsdmb_stats = 5','sdmb_stats'),                 #not a list
    ('[character]\nname = "x"\ndc_stats = ["INT", 5]','dc_stats'),            #not a list of strings
])
def test_malformed_casting_stat_sets_are_rejected(tmp_path,body,fragment):
    #the closed-set rule is enforced at the boundary: a value that is not an ability score
    #fails with a SheetError naming the key and the offending value, instead of crashing the
    #spells header with a KeyError later (the sets are closed, and silently dropping a name
    #would just recreate the 'accepted but ignored' trap)
    p=tmp_path/'bad.5e'
    p.write_text(body+'\n',encoding='utf-8')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(str(p))
    assert fragment in str(excinfo.value)

# --- formula maximums at the file boundary ------------------------------------------

def test_a_formula_maximum_round_trips(tmp_path):
    #the raw formula string is what saves (maxnumraw), so a formula stays
    #dynamic across save/reload - written exactly as typed
    document=_doc(abilities=[{'name':'Grit','max':'min(MOD(STR),MOD(CHA))','remaining':1,'rest':'LR','spellslot':False,'text':''}])
    out=str(tmp_path/'formula.5e')
    sheetfile.save(out,document)
    loaded=sheetfile.load(out)
    assert loaded['abilities'][0]['max']=='min(MOD(STR),MOD(CHA))'

@pytest.mark.parametrize('formula',[
    'min(STR,CHA',   #unclosed paren
    'STR+',          #missing operand
    'FOO+1',         #unknown name
    'mod(1,2)',      #wrong arity
])
def test_a_malformed_formula_maximum_is_rejected(tmp_path,formula):
    #the formula rule is enforced at the boundary, naming the row: a typo is
    #visible, not silently resolved to 0 uses deep in a cascade. The validation
    #layer is format-agnostic (both readers satisfy it), so a legacy sheet with
    #the same typo gets the same named error
    p=tmp_path/'badformula.5e'
    p.write_text(f'[character]\nname = "x"\n\n[[ability]]\nname = "Grit"\nmax = "{formula}"\n',encoding='utf-8')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(str(p))
    assert '[[ability]] #1' in str(excinfo.value)

def test_a_non_formula_max_string_is_never_parsed_as_a_formula(tmp_path):
    #a plain name or literal carries no formula characters and keeps the
    #historical resolution untouched - the boundary never demands more of it
    document=_doc(abilities=[{'name':'A','max':'CHA','remaining':0,'rest':'','spellslot':False,'text':''},
                             {'name':'B','max':'Perception','remaining':0,'rest':'','spellslot':False,'text':''},
                             {'name':'C','max':3,'remaining':0,'rest':'','spellslot':False,'text':''}])
    out=str(tmp_path/'names.5e')
    sheetfile.save(out,document)
    loaded=sheetfile.load(out)
    assert [a['max'] for a in loaded['abilities']]==['CHA','Perception',3]

@pytest.mark.parametrize('skill',['Insight (P)','Investigation (P)','Perception (P)'])
def test_a_passive_skill_maximum_is_never_read_as_a_formula(tmp_path,skill):
    #the passive skills' names carry parentheses - formula characters - but a max
    #that is exactly a skill name is a skill reference in every layer: the runtime
    #resolves it first (exact-name match), the dialog accepts it first, and the
    #boundary exempts it, so none of them is ever parsed as a formula
    document=_doc(abilities=[{'name':'Keen Mind','max':skill,'remaining':0,'rest':'','spellslot':False,'text':''}])
    out=str(tmp_path/'passive.5e')
    sheetfile.save(out,document)
    loaded=sheetfile.load(out)
    assert loaded['abilities'][0]['max']==skill

def test_a_custom_skill_name_that_looks_like_a_malformed_formula_is_exempt(tmp_path):
    #a custom skill may be named with formula characters (normalize_custom_skill
    #forbids only '(P)' and collisions); a max that is exactly such a name is a
    #skill reference, never a formula - the same exact-name precedence the runtime
    #and the dialog apply, so the boundary must exempt it too
    document=_doc(abilities=[{'name':'Grit','max':'Grit (min','remaining':0,'rest':'','spellslot':False,'text':''}],
                  custom_skills=[{'name':'Grit (min','ability':'INT'}])
    out=str(tmp_path/'oddskill.5e')
    sheetfile.save(out,document)
    loaded=sheetfile.load(out)
    assert loaded['abilities'][0]['max']=='Grit (min'

# --- display option (skill_display) --------------------------------------------

def test_display_mode_round_trips(tmp_path):
    #the new key survives a save/load cycle intact
    document=_doc(character={'name':'Grouped','skill_display':'grouped'})
    out=str(tmp_path/'grouped.5e')
    sheetfile.save(out,document)
    loaded=sheetfile.load(out)
    assert loaded['character']['skill_display']=='grouped'

def test_display_mode_is_always_written(tmp_path):
    #the always-write policy emits the key even when the document omits it, so a
    #re-save is complete and the loaded sheet carries the default explicitly
    document=_doc(character={'name':'No Mode'})
    out=str(tmp_path/'default.5e')
    sheetfile.save(out,document)
    with open(out,encoding='utf-8') as f: text=f.read()
    assert 'skill_display' in text
    assert sheetfile.load(out)['character']['skill_display']=='flat'

def test_absent_display_mode_is_omitted_by_the_reader(tmp_path):
    #a minimal sheet with neither the key nor a default loads with it absent: the
    #consumer (Character.load) defaults it, exactly as the legacy sheets always did
    p=tmp_path/'minimal.5e'
    p.write_text('[character]\nname = "x"\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert 'skill_display' not in loaded['character']

@pytest.mark.parametrize('body,fragment',[
    ('[character]\nname = "x"\nskill_display = "sideways"','sideways'), #not a mode
    ('[character]\nname = "x"\nskill_display = 5','skill_display'),     #not a string
])
def test_malformed_display_modes_are_rejected(tmp_path,body,fragment):
    #the closed-set rule is enforced at the boundary: a hand-edited sheet fails with
    #a SheetError naming the key and the offending value instead of silently
    #defaulting (the modes are closed, and a silent fallback would hide the typo)
    p=tmp_path/'bad.5e'
    p.write_text(body+'\n',encoding='utf-8')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(str(p))
    assert fragment in str(excinfo.value)

def test_spell_without_a_level_is_legal(tmp_path):
    #an absent level is the consumer's to default (master spell data, else 0):
    #the validation only checks a level that is present
    p=tmp_path/'nolevel.5e'
    p.write_text('[character]\nname = "x"\n\n[[spell]]\nname = "y"\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert 'level' not in loaded['spells'][0]

def test_legacy_value_rule_violations_are_rejected_too(tmp_path):
    #the validation runs after both readers: a legacy sheet with an out-of-range
    #level, a badly named spell-slot ability, or a malformed MODS entry fails with
    #SheetError instead of crashing mid-open (each of those crashed the old open)
    bad_level=tmp_path/'level.5e'
    bad_level.write_text('%%CHARACTER\nNAME=Old\n%%ATTRIBUTES\n%SPELL\nNAME=S\nLEVEL=12\n',encoding='utf-8')
    with pytest.raises(SheetError):
        sheetfile.load(str(bad_level))
    bad_slot=tmp_path/'slot.5e'
    bad_slot.write_text('%%CHARACTER\nNAME=Old\n%%ATTRIBUTES\n%ABILITY\nNAME=Fire\nSPELLSLOT=YES\n',encoding='utf-8')
    with pytest.raises(SheetError):
        sheetfile.load(str(bad_slot))
    bad_mods=tmp_path/'mods.5e'
    bad_mods.write_text('%%CHARACTER\nNAME=Old\n%%ATTRIBUTES\n%EQUIP\nNAME=E\nMODS=AC\n',encoding='utf-8')
    with pytest.raises(SheetError):
        sheetfile.load(str(bad_mods))
    bad_identity=tmp_path/'identity.5e'
    bad_identity.write_text('%%CHARACTER\nNAME=Old\n%%ATTRIBUTES\n%SPELL\nLEVEL=3\n',encoding='utf-8')
    with pytest.raises(SheetError):
        sheetfile.load(str(bad_identity))  #no NAME and no LOOKUP: used to KeyError mid-open
    bad_marker=tmp_path/'marker.5e'
    bad_marker.write_text('%%CHARACTER\nNAME=Old\n%%ATTRIBUTES\n%SPELL\nLOOKUP=1\n',encoding='utf-8')
    with pytest.raises(SheetError):
        sheetfile.load(str(bad_marker))  #LOOKUP=1 means 'the lookup is the name': no NAME, nothing to resolve

def test_spells_with_partial_identity_still_load(tmp_path):
    #nothing that opens successfully is newly rejected: the identity rule rejects
    #only the two shapes that used to KeyError mid-construction (no name AND no
    #lookup; the legacy '1' marker with no name). A name alone, a lookup alone,
    #the explicit '0' no-lookup marker, and a present-but-empty name all still
    #load - Spell.load resolves them today (name defaults the lookup, '0' clears
    #it, an empty name is an empty name)
    p=tmp_path/'partial.5e'
    p.write_text('[character]\nname = "x"\n\n[[spell]]\nname = "Fireball"\n\n[[spell]]\nlookup = "Cold Shoulder"\n\n[[spell]]\nlookup = "0"\n\n[[spell]]\nname = ""\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert loaded['spells'][0]=={'name':'Fireball'}
    assert loaded['spells'][1]=={'lookup':'Cold Shoulder'}
    assert loaded['spells'][2]=={'lookup':'0'}
    assert loaded['spells'][3]=={'name':''}

def test_garbage_file_raises_sheet_error(tmp_path):
    p=tmp_path/'garbage.5e'
    p.write_text('this is not a sheet at all\n',encoding='utf-8')
    with pytest.raises(SheetError):
        sheetfile.load(str(p))

def test_toml_without_a_character_table_raises_sheet_error(tmp_path):
    p=tmp_path/'nochar.5e'
    p.write_text('format = 1\nnotes = "x"\n',encoding='utf-8')
    with pytest.raises(SheetError):
        sheetfile.load(str(p))

def test_future_format_is_rejected(tmp_path):
    p=tmp_path/'future.5e'
    p.write_text('format = 2\n\n[character]\nname = "x"\n',encoding='utf-8')
    with pytest.raises(SheetError) as excinfo:
        sheetfile.load(str(p))
    assert 'format' in str(excinfo.value)

def test_missing_file_raises_oserror_not_sheet_error(tmp_path):
    #file-level problems are not format errors: they propagate untouched, as before
    with pytest.raises(OSError):
        sheetfile.load(str(tmp_path/'missing.5e'))

# --- format detection ----------------------------------------------------------

def test_legacy_sheet_loads_through_the_same_entrypoint(tmp_path):
    p=tmp_path/'old.5e'
    p.write_text('%%CHARACTER\nNAME=Old Sheet\nHP=10\nGOLD=250\n%%ATTRIBUTES\n%ABILITY\nNAME=Luck\nREST=none\n%%BACKPACK\nRope:1:hemp\n%%NOTES\nold notes\n',encoding='utf-8')
    loaded=sheetfile.load(str(p))
    assert loaded['format'] is None #a legacy sheet has no format stamp
    assert loaded['character']['name']=='Old Sheet'
    assert loaded['character']['hp']==10
    assert loaded['character']['gold']==250.0
    assert loaded['abilities']==[{'name':'Luck','rest':''}]
    assert loaded['items']==[{'name':'Rope','quantity':1,'text':'hemp'}]
    assert loaded['notes']=='old notes\n'

def test_toml_sheet_whose_notes_mention_the_legacy_marker_stays_toml(tmp_path):
    #detection is TOML-first on purpose: multiline strings let a sheet's notes
    #legitimately contain a line starting with '%%', and marker sniffing alone
    #would misread such a sheet as legacy
    document=_doc(notes='%%CHARACTER\nNAME=trap\n')
    out=str(tmp_path/'trap.5e')
    sheetfile.save(out,document)
    with open(out,encoding='utf-8') as f:
        assert any(line.startswith('%%') for line in f) #the file really does contain the marker line
    loaded=sheetfile.load(out)
    assert loaded['format']==1
    assert loaded['notes']=='%%CHARACTER\nNAME=trap\n'

def test_load_opens_a_legacy_sheet_exactly_once(tmp_path, monkeypatch):
    #the single-read contract: sheetfile.load reads the sheet once and hands the
    #same bytes to the TOML attempt, the format detection, and the legacy parser -
    #no second open, no window in which the file could change between two reads
    #(the rule the color scan already follows). The legacy parser's encoding
    #fallback used to reopen the file on every attempt: 2 opens for a utf-8
    #legacy sheet, 3 for a cp1252-only one; it must be 1 for both
    import builtins
    plain=str(Path(__file__).resolve().parent/'TestCharacter_legacy.5e')
    p=tmp_path/'enc.5e'
    p.write_bytes(b'%%CHARACTER\nNAME=\x93Quoted\x94\nHP=7\n%%ATTRIBUTES\n') #0x93/0x94: cp1252 curly quotes, invalid utf-8
    real_open=builtins.open
    opens=[]
    def counting_open(*args, **kwargs):
        opens.append(args[0])
        return real_open(*args, **kwargs)
    monkeypatch.setattr(builtins, 'open', counting_open)
    sheetfile.load(plain)
    assert len(opens)==1, opens
    sheetfile.load(str(p))
    assert len(opens)==2, opens #the cp1252 fallback is still one read, not two

# --- the bundled current-format sheet --------------------------------------------

def test_bundled_toml_sheet_loads():
    #the project root's TestCharacter.5e is the bundled current-format sheet:
    #valid TOML, format-stamped, and carrying the reference character's data
    #(its legacy twin lives at tests/TestCharacter_legacy.5e)
    doc=sheetfile.load(str(PROJECT_ROOT/'TestCharacter.5e'))
    assert doc['format']==1
    assert doc['app_version'] #stamped with a real version, not a test stub
    ch=doc['character']
    assert ch['name']=='Test Character'
    assert ch['hp']==24 and ch['temphp']==5
    assert ch['color']==[210,215,220] and ch['fontcolor']==[50,0,100]
    assert doc['items'][0]=={'name':'Gold','quantity':100,'text':''}
    assert doc['abilities'] and doc['equips'] and doc['spells'] and doc['features']
    assert doc['notes'].startswith('Test Character')

# --- the select window's color scan --------------------------------------------

def test_sheet_colors_from_a_toml_sheet(tmp_path):
    p=tmp_path/'c.5e'
    p.write_text('[character]\ncolor = [1, 2, 3]\nfontcolor = [4, 5, 6]\n',encoding='utf-8')
    assert sheet_colors(str(p))==[[1,2,3],[4,5,6]]

def test_sheet_colors_from_a_legacy_sheet(tmp_path):
    p=tmp_path/'c.5e'
    p.write_text('%%CHARACTER\nCOLOR=210,215,220\nFONTCOLOR=50,0,100\n',encoding='utf-8')
    assert sheet_colors(str(p))==[[210,215,220],[50,0,100]]

def test_sheet_colors_malformed_or_missing_degrade_to_defaults(tmp_path):
    p=tmp_path/'c.5e'
    p.write_text('%%CHARACTER\nCOLOR=not,a,color\n',encoding='utf-8')
    assert sheet_colors(str(p))==[[236,230,220],[0,0,0]]
    assert sheet_colors(str(tmp_path/'missing.5e'))==[[236,230,220],[0,0,0]] #a missing sheet keeps the standard colors, exactly as the old scan did

# --- BOM tolerance -------------------------------------------------------------------

BOM=b'\xef\xbb\xbf' #the leading UTF-8 byte order mark editors add (Notepad's "UTF-8 with BOM", PowerShell redirects)

def test_toml_sheet_with_bom_loads(tmp_path):
    #tomllib rejects a leading BOM character, so a BOM-saved sheet used to fail the TOML
    #parse, miss the legacy check, and die as "not a readable Py5e sheet"; every read path
    #now strips the BOM, and the sheet loads exactly as its BOM-less twin
    out=str(tmp_path/'plain.5e')
    sheetfile.save(out,_doc(notes='bom tolerance'))
    bommed=str(tmp_path/'bommed.5e')
    with open(out,'rb') as f: raw=f.read()
    with open(bommed,'wb') as f: f.write(BOM+raw)
    loaded=sheetfile.load(bommed)
    assert loaded['format']==1
    assert loaded['notes']=='bom tolerance'
    assert loaded['character']['name']=='Test'

def test_legacy_sheet_with_bom_loads(tmp_path):
    #the legacy reader hid the first line's %% marker behind the BOM: this fixture's first
    #line is %%CHARACTER, so the whole character block was lost (KeyError -> SheetError).
    #With the BOM stripped, the sheet loads to the identical canonical document
    plain=str(Path(__file__).resolve().parent/'TestCharacter_legacy.5e')
    with open(plain,'rb') as f: raw=f.read()
    bommed=str(tmp_path/'bommed_legacy.5e')
    with open(bommed,'wb') as f: f.write(BOM+raw)
    assert sheetfile.load(bommed)==sheetfile.load(plain)

def test_sheet_colors_reads_a_bommed_toml_sheet(tmp_path):
    #the select screen's color scan runs the same readers: a BOM'd sheet used to fall
    #through to the legacy scan and come back with the default colors
    p=tmp_path/'c.5e'
    p.write_bytes(BOM+b'[character]\ncolor = [1, 2, 3]\nfontcolor = [4, 5, 6]\n')
    assert sheet_colors(str(p))==[[1,2,3],[4,5,6]]

def test_sheet_colors_bommed_legacy_is_unchanged(tmp_path):
    #characterization pin: a BOM'd legacy sheet's colors were already readable before BOM
    #tolerance (the COLOR lines are never on the BOM'd first line), and the fix must not
    #disturb that path - the scan returns the same colors for both copies
    plain=str(Path(__file__).resolve().parent/'TestCharacter_legacy.5e')
    with open(plain,'rb') as f: raw=f.read()
    bommed=str(tmp_path/'bommed_legacy.5e')
    with open(bommed,'wb') as f: f.write(BOM+raw)
    assert sheet_colors(bommed)==sheet_colors(plain)

def test_sheet_colors_legacy_crlf_scans_identically(tmp_path):
    #characterization pin: the legacy color scan reads the sheet in text mode, so the
    #universal-newline translation makes a CRLF-terminated sheet scan identically to its
    #LF twin. The single-read rework must keep exactly that: it replaces the file read
    #with a decode of the bytes already in memory plus a line split, and the split has
    #to reproduce universal newlines exactly (a naive splitlines() also splits on
    #characters like NEL or the line/paragraph separators, and could change which
    #fragment a COLOR line lands in)
    lf=tmp_path/'lf.5e'
    lf.write_bytes(b'%%CHARACTER\nCOLOR=210,215,220\nFONTCOLOR=50,0,100\n')
    crlf=tmp_path/'crlf.5e'
    crlf.write_bytes(b'%%CHARACTER\r\nCOLOR=210,215,220\r\nFONTCOLOR=50,0,100\r\n')
    assert sheet_colors(str(crlf))==sheet_colors(str(lf))==[[210,215,220],[50,0,100]]

def test_sheet_colors_from_a_cp1252_legacy_sheet(tmp_path):
    #characterization pin: a legacy sheet that is not valid UTF-8 falls back to cp1252
    #(the encoding fallback loop) and its colors are still found. The single-read rework
    #decodes from the in-memory bytes instead of reopening the file; the fallback order
    #and the result must not change
    p=tmp_path/'c.5e'
    p.write_bytes('%%CHARACTER\nNAME=caf\xe9\nCOLOR=1,2,3\n'.encode('cp1252')) #0xE9 is 'é' in cp1252, invalid UTF-8 standalone
    assert sheet_colors(str(p))==[[1,2,3],[0,0,0]] #no FONTCOLOR line: the font stays the default

def test_sheet_colors_legacy_cr_only_line_endings_scan_identically(tmp_path):
    #characterization pin: text-mode file reading translates lone \r (old-Mac line
    #endings) to newlines too, so such a sheet's colors were found before the rework;
    #the decode-from-raw line split must reproduce that exactly
    lf=tmp_path/'lf.5e'
    lf.write_bytes(b'%%CHARACTER\nCOLOR=1,2,3\nFONTCOLOR=4,5,6\n')
    cr=tmp_path/'cr.5e'
    cr.write_bytes(b'%%CHARACTER\rCOLOR=1,2,3\rFONTCOLOR=4,5,6\r')
    assert sheet_colors(str(cr))==sheet_colors(str(lf))==[[1,2,3],[4,5,6]]

def test_sheet_colors_line_splitting_is_universal_newlines_only(tmp_path):
    #boundary pin for the line-split contract: a line counts only when it literally
    #starts with COLOR/FONTCOLOR, and 'line' means universal newlines (\n, \r\n, \r) -
    #nothing else. A \u2028-prefixed line does NOT start with COLOR, so its color is
    #not found; str.splitlines() would split on \u2028 and find it, which is exactly
    #the behavior change this rework must not introduce
    p=tmp_path/'c.5e'
    p.write_bytes('%%CHARACTER\n\u2028COLOR=1,2,3\n'.encode('utf-8'))
    assert sheet_colors(str(p))==[[236,230,220],[0,0,0]]

def test_save_never_writes_a_bom(tmp_path):
    #the reader tolerates a BOM; the writer never emits one: the canonical bytes of a
    #saved sheet start with its first key, not the byte order mark
    out=str(tmp_path/'nobom.5e')
    sheetfile.save(out,_doc(notes='x'))
    with open(out,'rb') as f: data=f.read()
    assert not data.startswith(BOM)

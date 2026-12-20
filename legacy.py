"""Read-only parser for the legacy handrolled .5e character-sheet format.

Py5e's original sheet format was a custom line-based scheme: %%BLOCK headers
with KEY=VALUE lines, %TYPE sub-blocks inside %%ATTRIBUTES, colon-delimited
backpack lines, and a raw-text %%NOTES block. This module owns every piece of
that format's parsing and normalization so the rest of the codebase never has
to think about it; sheets saved from now on are TOML (see sheetfile.py), but
legacy files stay readable forever.

parse() takes the sheet's raw bytes - sheetfile.load reads a sheet once and
hands the same bytes to the parser and the format detection, so there is no
second open and no window in which the file could change between two reads -
and returns the canonical document: the same shape sheetfile.load() produces
for TOML sheets, with lowercase keys, typed values (bools, ints, lists),
real-newline text, and validated colors. The legacy file's quirks are all
shimmed here, at the boundary, and never leak inward:

  - YES/NO and y/n strings become real bools (spellslot, prof, equipped, prep)
  - comma-joined list strings become real lists (empty entries dropped, exactly
    as the old parser dropped them, so they cannot persist as phantom entries)
  - 'r,g,b' color strings become validated [r,g,b] lists (malformed keeps the
    standard color, the same fallback the select screen uses)
  - backslash-encoded TEXT values become real newlines (unescape_text); the
    encoding's known ambiguity - a literal backslash reads back as a newline -
    is a property of the old format only, TOML sheets escape properly
  - the legacy LOOKUP='1'/'0' transition markers are left as-is: Spell.load
    interprets them, because the edit dialogs exercise the same path
  - ability REST='none' becomes '' (the legacy value for "no rest track")
  - the single CASTINGSTAT stat is retired: it seeds both new casting-stat sets
    (dc_stats and sab_stats) with its value, validated through the same
    parse_ability_scores the TOML reader uses, so the canonical document carries
    the new keys and a save upgrades the sheet in place. sdmb_stats is deliberately
    not seeded - the legacy format never recorded a spell damage bonus stat

The original parser's tolerant semantics are preserved exactly: text before
the first %% block is ignored, blank lines and malformed KEY lines are skipped,
unknown CHARACTER keys are ignored, a missing %%CHARACTER or %%ATTRIBUTES
block raises KeyError, and malformed numeric values raise (the caller turns
that into the open-failed UX). A KEY=VALUE line inside %%ATTRIBUTES before any
%TYPE line fails the same way it always did.

Maintenance note: this module is a read-only compatibility bridge, and its
looseness is deliberate - not defects waiting to be fixed. The loose parsing
here is the price of keeping every legacy sheet ever written openable: the
substring-based SPELLSLOT test, the int(float()) truncations for SPEED and
FONTSIZE, the float GOLD value, the silent LEVEL=0 coercion for malformed spell
levels, and the first-token HITDAMAGE split are all intentional legacy
tolerances. They would be bugs in the TOML path; here they are the bridge. Do
not flag or repair them in this file - any change must preserve compatibility
with old sheets, and new-format behavior belongs in sheetfile.py and the
entity load() methods, never backported into the shim.
"""
from utilities import parse_color, parse_ability_scores, DEFAULT_COLOR, DEFAULT_FONTCOLOR

def unescape_text(text):
    #reverse of the legacy TEXT encoding: turn the stored backslash-newlines back into real line breaks
    return text.replace('\\','\n')

def parse(content):
    """Read a legacy .5e sheet's raw bytes and return its canonical document dict.

    content is the sheet's bytes as read, not a path: sheetfile.load reads the
    sheet once and hands the same bytes it already used for format detection to
    the parser, so the load cannot observe a file changed between two reads and
    needs no second open (the single-read rule the color scan follows).
    """
    blocks, attributes = _read(content)
    doc={'format':None,'app_version':None,'notes':'',
         'character':{},'abilities':[],'equips':[],'spells':[],'features':[],'items':[],
         'custom_skills':[]} #legacy sheets have no custom-skill concept: the empty section keeps the canonical document shape identical for both readers
    if 'VERSION' in blocks: doc['app_version']=''.join(blocks['VERSION']).strip() #for version tracking in future updates in case of breaking changes to the sheet format
    ch=doc['character']
    for line in blocks['CHARACTER']: #KeyError when the block is missing, exactly as the inline parser always did
        line=line.strip()
        if line=='': continue
        line=line.split('=',1) #split on the first '=' only, so values containing '=' are preserved
        if len(line)<2: continue #skip malformed lines with no value
        key,value=line
        if key=='NAME': ch['name']=value.strip()
        elif key=='CLASS': ch['class']=value.strip()
        elif key in ['HP','MAXHP','TEMPHP','STR','DEX','CON','INT','WIS','CHA','PRO']: ch[key.lower()]=int(value)
        elif key=='SPEED': ch['speed']=int(float(value))
        elif key=='GOLD': ch['gold']=float(value) #to be removed in future versions as the gold stat will be removed
        elif key=='LANGUAGES': ch['languages']=[i.strip() for i in value.split(',') if i.strip()!='']
        elif key=='PROFS': ch['profs']=[i.strip() for i in value.split(',') if i.strip()!='']
        elif key=='SKILLS': ch['skills']=[i.strip() for i in value.split(',') if i.strip()!='']
        elif key=='EXPERT': ch['experts']=[i.strip() for i in value.split(',') if i.strip()!='']
        elif key=='SAVETHROWS': ch['savethrows']=[i.strip() for i in value.split(',') if i.strip()!='']
        elif key=='COLOR': ch['color']=parse_color(value,DEFAULT_COLOR)
        elif key=='FONTCOLOR': ch['fontcolor']=parse_color(value,DEFAULT_FONTCOLOR)
        elif key=='FONTSIZE': ch['fontsize']=int(float(value.strip()))
        elif key=='CASTINGSTAT':
            #the legacy single casting stat is retired: seed BOTH new sets with it, so a legacy
            #sheet's DC and Spell Attack both start from the one stat it recorded. A valid ability
            #score becomes a one-element list in each; an empty value leaves both unset (they default
            #to empty). An invalid value raises ValueError, which sheetfile.load wraps into SheetError
            #naming it - today that value crashes the open with a bare KeyError in the header instead.
            #sdmb_stats is deliberately NOT seeded: the legacy format never recorded a spell damage
            #bonus stat, and inventing one would put a value on a 5e sheet its rules don't have.
            v=value.strip()
            if v:
                scores=parse_ability_scores([v],'CASTINGSTAT')
                ch['dc_stats']=list(scores)
                ch['sab_stats']=list(scores)
        else: pass #unknown keys are ignored, exactly as before
    for raw in attributes.get('ABILITY',[]):
        d={}
        if 'NAME' in raw: d['name']=raw['NAME']
        if 'MAX' in raw: d['max']=raw['MAX'] #kept as written: an int maximum or a skill/score name, resolved by Ability.recompute_max
        if 'REMAINING' in raw: d['remaining']=int(raw['REMAINING'])
        if 'REST' in raw:
            rest=raw['REST']
            if rest.lower()=='none': rest='' #remove legacy 'none' value
            d['rest']=rest
        if 'SPELLSLOT' in raw: d['spellslot']='y' in raw['SPELLSLOT'].lower()
        if 'TEXT' in raw: d['text']=unescape_text(raw['TEXT'])
        doc['abilities'].append(d)
    for raw in attributes.get('EQUIP',[]):
        d={}
        if 'NAME' in raw: d['name']=raw['NAME']
        if 'MODS' in raw: d['mods']=raw['MODS'].split(',') if raw['MODS'].strip() else [] #parse_mods validates the entries
        if 'HITDAMAGE' in raw:
            v=raw['HITDAMAGE']
            if v.strip(): d['hitdamage']=[int(v.split()[0]), v.split()[1]] #token split unchanged (spaces in the damage part are a known legacy-format issue; TOML sheets store the pair natively)
        if 'SCALING' in raw: d['scaling']=raw['SCALING']
        if 'PROF' in raw: d['prof']=raw['PROF'].strip().lower() in ('y','yes')
        if 'MAXDEX' in raw:
            v=raw['MAXDEX']
            if v.strip(): d['maxdex']=int(v)
        if 'EQUIPPED' in raw: d['equipped']=raw['EQUIPPED'].strip().lower() in ('y','yes')
        if 'TEXT' in raw: d['text']=unescape_text(raw['TEXT'])
        doc['equips'].append(d)
    for raw in attributes.get('SPELL',[]):
        d={}
        if 'NAME' in raw: d['name']=raw['NAME']
        if 'LOOKUP' in raw: d['lookup']=raw['LOOKUP'] #the '1'/'0' transition markers are interpreted by Spell.load
        if 'LEVEL' in raw:
            try: d['level']=int(raw['LEVEL'])
            except ValueError: d['level']=0 #a malformed level marker reads as a cantrip, exactly as before
        if 'PREP' in raw: d['prep']=bool(int(raw['PREP']))
        if 'TEXT' in raw: d['text']=unescape_text(raw['TEXT'])
        doc['spells'].append(d)
    for raw in attributes.get('FEATURE',[]):
        d={}
        if 'NAME' in raw: d['name']=raw['NAME']
        if 'MODS' in raw: d['mods']=raw['MODS'].split(',') if raw['MODS'].strip() else [] #parse_mods validates the entries
        if 'TEXT' in raw: d['text']=unescape_text(raw['TEXT'])
        doc['features'].append(d)
    for line in blocks.get('BACKPACK',[]):
        if len(line)<=2: continue #the old filter on raw line length, unchanged
        parts=line.split(':')
        d={'name':parts[0].strip(),'quantity':int(parts[1])}
        d['text']=unescape_text(':'.join(parts[2:]).strip()) #everything after the second colon is the description, colons and all
        doc['items'].append(d)
    if 'NOTES' in blocks: doc['notes']=''.join(blocks['NOTES'])
    return doc

def _read(raw):
    """The original block splitter, verbatim, over the sheet's raw bytes: returns (blocks, attributes).

    blocks maps block name (VERSION, CHARACTER, ATTRIBUTES, BACKPACK, NOTES) to
    its raw lines, newlines preserved exactly as the text-mode read the parser
    used to do returned them; attributes maps entity type (ABILITY, EQUIP,
    SPELL, FEATURE) to the list of KEY=VALUE dicts parsed from its %TYPE
    sub-blocks.
    """
    for encoding in ['utf-8-sig','cp1252']: #utf-8-sig strips a leading BOM at the decode layer: plain utf-8 would leave it on the first line and hide its %% marker (encoding tolerance, not a parsing-looseness change - the tolerant parsing below is untouched)
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            if encoding=='cp1252': raise #neither utf-8 nor cp1252 can decode this file
    #the line split reproduces text-mode universal newlines exactly (\r\n and \r
    #become \n, split on \n) with the line endings kept, as readlines returned
    #them: the NOTES join and the backpack's length filter both count the ending.
    #splitlines() would NOT do: it also splits on characters like NEL and the
    #line/paragraph separators, which the text-mode newlines never split on
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    parts = text.split('\n')
    lines = [part + '\n' for part in parts[:-1]]
    if parts[-1] != '': lines.append(parts[-1]) #a final fragment without a line ending, as readlines returns it
    linesdict={}
    currentblock=None
    for line in lines:
        stripped=line.strip()
        if stripped=='': continue
        elif stripped.startswith('%%'):
            currentblock=stripped[2:]
            linesdict[currentblock]=[]
        elif currentblock is None: continue #ignore any text before the first %% block
        else: linesdict[currentblock].append(line)
    attributes={}
    for line in linesdict['ATTRIBUTES']: #KeyError when the block is missing, exactly as before
        line=line.strip()
        if line=='': continue
        elif line[0]=='%':
            currenttype=line[1:]
            if currenttype not in attributes: attributes[currenttype]=[]
            attributes[currenttype].append({})
        elif '=' in line:
            key,value=line.split('=',1) #split on the first '=' only, so values containing '=' are preserved
            attributes[currenttype][-1][key.strip()]=value.strip()
    return linesdict, attributes
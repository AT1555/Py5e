import sys
from pathlib import Path

from crashlog import write_crash

def app_dir():
    #the folder Py5e treats as home for user data: the character-sheet scan, the
    #5e.tools spell cache (read and written), and downloaded updates all resolve
    #here - never against the process's current working directory. Frozen builds:
    #the folder containing the executable, wherever it was launched from (a
    #shortcut's 'Start in', a terminal, or Run as administrator must not change
    #where Py5e finds or writes the user's data). Source runs: this module's own
    #directory (the repo root; __file__ is absolute by construction).
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent

def parse_mod_entry(entry):
    #one 'KEY:VAL' MODS entry -> [KEY, int(VAL)]: exactly one colon, and a value that
    #parses as an integer (signs and surrounding whitespace accepted, exactly as int()
    #always has). Raises ValueError naming the offending entry. The shape rule lives
    #here - one definition - so the file layer (sheetfile rejects such entries at the
    #load boundary, naming the section and row) and parse_mods can never disagree
    #about what a well-formed entry is; for callers that do not go through the file
    #layer, this error is the second line of defense.
    parts=entry.strip().split(':')
    if len(parts)!=2: raise ValueError(f"invalid MODS entry {entry!r}: expected 'KEY:VALUE', e.g. 'AC:+3'")
    try: value=int(parts[1])
    except ValueError: raise ValueError(f"invalid MODS entry {entry!r}: the value {parts[1]!r} is not an integer") from None
    return [parts[0],value]

def parse_mods(mods, validkeys, source):
    #parse a list of 'KEY:VAL' MODS entries into [[KEY, int(VAL)], ...], the format used by
    #Equipment and Feature. TOML sheets store mods as a list of strings; the legacy parser
    #splits its comma-joined string into the same list shape. Malformed entries raise
    #ValueError naming them (parse_mod_entry) - the old code raised a bare IndexError on
    #an entry with no colon, and silently applied only the first segment of one with
    #several. Entries whose key is not in validkeys are dropped: applying them would
    #raise KeyError in enable()/disable() and crash sheet load. The drop is recorded in
    #the crashlog so a typo stays diagnosable instead of failing silently.
    if len(mods)==0: return []
    parsed=[parse_mod_entry(entry) for entry in mods]
    bad=[mod[0] for mod in parsed if mod[0] not in validkeys]
    if len(bad)>0:
        write_crash(f'{source} - skipped unknown MODS key(s): {bad}', None, None)
        parsed=[mod for mod in parsed if mod[0] in validkeys]
    return parsed

def format_mods(mods):
    #the write side of parse_mods: [KEY, int(VAL)] pairs (its output shape) back to
    #'KEY:+VAL' strings - what Equipment.save/Feature.save write. The explicit sign
    #is the canonical form the edit dialogs produce and parse_mod_entry accepts;
    #the round trip parse_mods(format_mods(mods)) is pinned by tests
    return [f'{mod[0]}:{mod[1]:+d}' for mod in mods]

def valid_spell_level(value):
    #'spell level is an integer 0-9': the one rule the file boundary (sheetfile._validate_document)
    #enforces on saved sheets and the downloaded 5e.tools database must satisfy too - the level picks
    #the spellbook column and is written back on save, so a malformed level would crash the open
    #(KeyError on the column) or save a sheet the boundary could never read again. Bools are rejected
    #like every other numeric path in the format layer.
    return isinstance(value,int) and not isinstance(value,bool) and 0<=value<=9

def parse_ability_scores(values, source):
    #any iterable of ability-score names -> a validated list: uppercased, de-duplicated, and returned
    #in ABILITY_SCORES order. This is the single definition of a well-formed casting-stat list, shared
    #by both file readers (the TOML boundary in sheetfile and the legacy CASTINGSTAT mapping), so a
    #sheet can never carry a name the display would KeyError on. Raises ValueError naming the source
    #and the offending value for anything that is not one of the six scores - the sets are closed, and
    #silently dropping a bad name would just recreate the 'accepted but ignored' trap.
    result=[]
    for value in values:
        if not isinstance(value,str) or value.strip().upper() not in ABILITY_SCORES:
            raise ValueError(f'{source}: {value!r} is not an ability score (valid: {", ".join(ABILITY_SCORES)})')
        name=value.strip().upper()
        if name not in result: result.append(name)
    return [stat for stat in ABILITY_SCORES if stat in result]

def normalize_custom_skill(name, ability, taken_names, source):
    #one custom skill definition -> its canonical [name, ability] form: the name is
    #stripped, the ability is validated and uppercased through parse_ability_scores
    #(the one definition of a well-formed ability name, shared with dc_stats/sab_stats).
    #Anything the model cannot represent raises ValueError naming the source:
    #- an empty name;
    #- a name containing '(P)': update() reads that substring as a passive sense and
    #  would look for a base skill that does not exist (KeyError on the load cascade);
    #- a case-insensitive collision with a builtin skill name or a reserved stat key
    #  (cstats is one shared namespace: a custom 'STR' would zero out the Strength
    #  score itself on every rebuild, and 'AC'/'DC'/'SAB'/'SDMB' would collide with values
    #  that recompute_ac and the spell header overwrite on every update);
    #- a collision with any name in taken_names - the other custom skills of the same
    #  sheet, passed in by the caller so this function stays independent of model state;
    #- a collision in the derived-key namespace: a skill named X occupies the cstats
    #  slots X, Xbonus and Xmark, so a second skill whose name or derived key matches
    #  another skill's name or derived key (in either direction, 'Perceptionbonus' vs
    #  'Perception') would share a cstats slot - update() writes the derived bonus over
    #  the other skill's flat-modifier key. Both directions are checked, against the
    #  builtins and the other customs alike.
    #The file boundary (sheetfile) and the manage dialog share this one definition, so
    #they can never disagree about what is well-formed. Uniqueness is case-insensitive
    #('engineering' cannot shadow 'Engineering'); reference lookups and MODS keys stay
    #exact-match, because that is engine semantics (cstats[mod[0]]), not validation.
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f'{source}: a custom skill must have a name')
    name=name.strip()
    if '(P)' in name:
        raise ValueError(f"{source}: {name!r} may not contain '(P)': that suffix marks the builtin passive senses")
    if name.upper() in FORBIDDEN_SKILL_NAMES:
        raise ValueError(f"{source}: {name!r} is a builtin skill name or a reserved stat key and cannot be a custom skill")
    for taken in taken_names:
        if taken.upper()==name.upper():
            raise ValueError(f"{source}: {name!r} duplicates another custom skill on this sheet")
    nu=name.upper()
    known={n.upper() for n,_ in BUILTIN_SKILLS}|{t.upper() for t in taken_names}
    for other in known:
        if nu+'BONUS'==other or nu+'MARK'==other or other+'BONUS'==nu or other+'MARK'==nu:
            raise ValueError(f"{source}: {name!r} collides with another skill's bonus/mark keys (the 'X', 'Xbonus', 'Xmark' namespace)")
    if not isinstance(ability, str) or not ability.strip():
        raise ValueError(f'{source}: a custom skill must name the ability score it scales with (valid: {", ".join(ABILITY_SCORES)})')
    return [name, parse_ability_scores([ability], source)[0]]

def numsuffix(num):
    if 11<=int(num)%100<=13: return f'{num}th' #the teens take 'th': 11th, 12th, 13th (as do 111th, 112th, 113th, ...)
    elif int(num)%10==1: return f'{num}st'
    elif int(num)%10==2: return f'{num}nd'
    elif int(num)%10==3: return f'{num}rd'
    else: return f'{num}th'

def statmod(stat):
    return int((stat-10)//2)

def basename(path):
    #the window-title logic must work with either separator on any platform:
    #a path can contain backslashes (or forward slashes) regardless of the OS
    return path.split('/')[-1].split('\\')[-1]

def rgb2hex(rgb):
    r, g, b = rgb[0],rgb[1],rgb[2]
    return f'#{r:02x}{g:02x}{b:02x}'

#The standard sheet colors: the cream background and black text every new sheet starts
#with, and the fallback whenever a stored color is malformed. Defined once, here - the
#layer the model, both readers, and the writer all import - so a change to the default
#is a one-line edit. Consumers pass them to parse_color/normalize_color (which always
#return fresh lists) or copy them explicitly; nothing mutates them.
DEFAULT_COLOR=[236,230,220]
DEFAULT_FONTCOLOR=[0,0,0]

#the six core ability scores, in order. Defined once - utilities is the layer the
#model, both readers, the writer, and the GUI all import - so the set has a single
#definition instead of a literal repeated across six files. A tuple (immutable) so
#no consumer can mutate the shared value.
ABILITY_SCORES=('STR','DEX','CON','INT','WIS','CHA')

#the three equipment categories, in the order the edit dialog's Type combo offers
#them: 'weapon' (to-hit/damage, proficiency, scaling - and it may still carry flat
#AC mods), 'armor' (Base AC + the DEX cap; it never carries AC mods), 'other' (the
#neutral category: flat mods only). One definition - the file boundary validates
#against it, the dialog offers exactly it, and Equipment.load infers it for rows
#that predate the key. A tuple (immutable), like ABILITY_SCORES.
EQUIP_TYPES=('weapon','armor','other')

#the builtin skills, exactly as the sheet has always defined them: the 18 standard
#skills plus Initiative (a DEX check the sheet treats as a skill) and the three
#passive senses (the '(P)' suffix marks a passive: its displayed value is 10 + the
#bonus, and it inherits the base skill's flat modifiers and proficiency). Defined
#once, here - the model builds its effective skill list from it, the file boundary
#checks custom skill names against it, and the GUI renders from it - so the list has
#a single definition instead of a literal inside Character.__init__. Entries are
#(name, ability) pairs, in the canonical sorted order.
BUILTIN_SKILLS=(
    ('Acrobatics','DEX'),
    ('Animal Handling','WIS'),
    ('Arcana','INT'),
    ('Athletics','STR'),
    ('Deception','CHA'),
    ('History','INT'),
    ('Initiative','DEX'),
    ('Insight','WIS'),
    ('Insight (P)','WIS'),
    ('Intimidation','CHA'),
    ('Investigation','INT'),
    ('Investigation (P)','INT'),
    ('Medicine','WIS'),
    ('Nature','INT'),
    ('Perception','WIS'),
    ('Perception (P)','WIS'),
    ('Performance','CHA'),
    ('Persuasion','CHA'),
    ('Religion','INT'),
    ('Sleight of Hand','DEX'),
    ('Stealth','DEX'),
    ('Survival','WIS'),
)

#the cstats keys a custom skill may never take, compared case-insensitively: every
#stats key (the six scores plus MAXHP/SPEED/PRO - HP and TEMPHP are stats-only but
#reserved for symmetry) and the derived keys the model owns (AC is rewritten by
#recompute_ac, DC/SAB/SDMB by the spell header). A custom skill named 'STR' would zero out
#the Strength score itself on every rebuild, and 'AC'/'DC'/'SAB'/'SDMB' would collide with
#values that are overwritten on every update.
RESERVED_STAT_KEYS=('HP','MAXHP','TEMPHP','SPEED',*ABILITY_SCORES,'PRO','AC','DC','SAB','SDMB')

#the closed set of skill names a custom skill definition may not use, in UPPERCASE
#because the one check (normalize_custom_skill) compares case-insensitively: the
#builtin names (a custom 'Athletics' would duplicate the cstats['Athletics'] keys
#and double-count proficiency in update()) and the reserved stat keys above. One
#definition, shared by the file boundary and the manage dialog.
FORBIDDEN_SKILL_NAMES=tuple(name.upper() for name,_ in BUILTIN_SKILLS)+RESERVED_STAT_KEYS

#the two layouts the ability/skills column can take (Display > Display Options...):
#'flat' lists every skill under its own 'Skills:' header, each line naming the
#ability score that drives it ('Athletics: +3 (STR)'); 'grouped' files each skill
#under its ability score's own line. Defined once - utilities is the layer the
#model, both readers, the writer, and the GUI all import - so the closed set has a
#single definition: the file layer validates against it and the dialog offers
#exactly it. A tuple (immutable), like ABILITY_SCORES.
SKILL_DISPLAY_MODES=('flat','grouped')
DEFAULT_SKILL_DISPLAY='flat'

#the info popup's fallback for an entity with nothing to show. Every entity load
#derives its display description from the saved text - the stripped text, or this
#placeholder when empty - so the popup never comes up empty, and the placeholder
#is a display value derived at load time, never saved text.
NO_DESCRIPTION='(No Description)'

def parse_color(value, default):
    #'r,g,b' value -> [r,g,b]; anything malformed (non-integer, wrong component count, outside
    #0-255) keeps the default, so a hand-edited or truncated COLOR/FONTCOLOR line degrades to
    #the standard colors instead of crashing the load or emitting an invalid hex. The default
    #comes back as a fresh list, so the caller's list is never aliased into the result.
    try: components=[int(i) for i in value.split(',')]
    except ValueError: return list(default)
    return components if len(components)==3 and all(0<=i<=255 for i in components) else list(default)

def normalize_color(value, default):
    #any canonical color value -> validated [r,g,b]: accepts the 'r,g,b' string form and
    #[r,g,b] sequences (ints); anything malformed keeps the default, so a hand-edited color
    #degrades to the standard colors instead of crashing the load or emitting an invalid hex.
    #Bools are rejected like every other numeric path in the format layer: [true,false,false]
    #is not a color. The default comes back as a fresh list, so the caller's list is never aliased.
    if isinstance(value, str): return parse_color(value, default)
    try:
        if any(isinstance(i, bool) for i in value): return list(default)
        components=[int(i) for i in value]
    except (TypeError, ValueError): return list(default)
    return components if len(components)==3 and all(0<=i<=255 for i in components) else list(default)

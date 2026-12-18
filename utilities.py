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

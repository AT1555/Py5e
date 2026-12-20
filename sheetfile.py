"""Character-sheet file I/O: TOML (current format) and legacy .5e (read-only).

Py5e character sheets are TOML documents: hand-editable, properly escaped, and
read by the stdlib (tomllib) and written by tomli_w. The old handrolled .5e
format stays readable forever through legacy.py, and every sheet upgrades
itself the first time it is saved.

THE CANONICAL DOCUMENT - the shape load() returns and save() consumes:

    format:        1 for TOML sheets, None for legacy files
    app_version:   the version stamp written at save time (None if absent)
    notes:         the free-text notes block ('' when absent)
    character:     {name, class, hp, maxhp, temphp, speed, str, dex, con, int,
                    wis, cha, pro, languages, profs, skills, experts,
                    savethrows, dc_stats, sab_stats, sdmb_stats, color,
                    fontcolor, fontsize, skill_display}
                   (stat keys are the sheet's own stats lowercased; gold is
                    legacy-only: legacy.py surfaces it and Character.load turns
                    it into a Gold backpack item, so the TOML writer never emits
                    it and the TOML reader does not accept it - a gold key in a
                    hand-edited TOML sheet is ignored like any other unknown key)
    abilities:     [{name, max, remaining, rest, spellslot, text}]
    equips:        [{name, type, mods, hitdamage, tohit_scaling, damage_scaling,
                     prof, baseac, maxdex, equipped, text}]
                   #type: 'weapon' | 'armor' | 'other' (utilities.EQUIP_TYPES). Rows
                   #that predate the key - legacy .5e sheets and pre-category TOML -
                   #carry no type and are inferred by Equipment.load exactly as before
                   #(a maxdex row becomes armor with its AC mods folded into baseac).
                   #The writer emits type-appropriate keys only: weapons carry
                   #hitdamage/tohit_scaling/damage_scaling/prof, armors carry
                   #baseac/maxdex. The legacy single 'scaling' key is read for the
                   #migration seed (Equipment.load seeds both scaling keys from it when
                   #both are absent) but never written
    spells:        [{name, lookup, level, prep, text}]
    features:      [{name, mods, text}]
    items:         [{name, quantity, text}]
    custom_skills: [{name, ability}]  #the character's own skills beyond the builtin
                                      #list, merged into the skill namespace by
                                      #Character.rebuild_skill_list (an absent or
                                      #empty section means builtin skills only)

Keys may be absent on load (hand-edited or minimal files): consumers apply
their own defaults, exactly as the legacy loader always did - with one
exception: a spell entry with no resolvable identity (neither name nor
lookup, or a legacy LOOKUP='1' marker with no name) fails to load, exactly
as the legacy parser always did - a SheetError from the validation below,
naming the section and row, instead of the bare KeyError the construction
used to raise mid-open. The edit flow raises the same question per
entity, and each load() documents what an absent key means for it:
Equipment.load resets absent keys to defaults (so a dialog that omits
cleared fields actually clears them), while SpellDialog's omitted 'prep' and
AbilityDialog's omitted 'remaining' are deliberate - an edit keeps those.
Feature/Item dialogs emit every key, so absence there only ever arises on a
hand-edited file at construction, where the __init__ default applies.
save() writes the type-appropriate keys for each equipment row (weapons carry
hitdamage/tohit_scaling/damage_scaling/prof, armors carry baseac and maxdex,
which is omitted while uncapped - TOML has no null); the booleans are real
TOML bools and the colors
validated [r,g,b] lists. Text carries real newlines - the legacy backslash
encoding is unwrapped at the legacy boundary and never reaches the document.

TOML LAYOUT - what save() writes:

    format = 1
    app-version = "..."
    notes = "..."

    [character]
    ...

    [[ability]]
    [[equip]]
    [[spell]]
    [[feature]]
    [[item]]
    [[custom_skill]]

Scalar keys always precede tables (TOML tables extend to the end of a
document). Entity sections render as [[section]] tables when their inline form
would exceed tomli_w's 100-character heuristic, and as inline arrays of tables
otherwise - both are valid TOML and parse identically; the choice is
deterministic, so re-saving a sheet is byte-stable. Strings containing
newlines are written as triple-quote blocks (multiline_strings=True): notes
and flavor text stay readable and hand-editable.

FORMAT DETECTION: load() tries the TOML parser first; a file that is not valid
TOML (or not UTF-8) falls back to the legacy parser when it contains a line
starting with '%%' (the legacy parser's own activation rule). TOML-first
matters because multiline strings let a TOML sheet's notes legitimately
contain a line starting with '%%' - marker sniffing alone would misread such a
sheet, and valid TOML always wins. Files that are neither format fail with
SheetError. A leading UTF-8 BOM is tolerated on every read path (the writer
never emits one): sheets saved with a byte order mark load exactly as their
BOM-less twins.

SHEETERROR is the one error type load() raises for files that are not readable
sheets (missing blocks, malformed values, invalid TOML); file-level problems
(missing or unreadable files) propagate untouched, as before.

VALUE RULES: beyond key types, load() checks the structural requirements the
GUI layer depends on, for both formats: a spell-slot ability's name must start
with a level digit (0-9) - its first character picks the level column - a
spell's stored level must be 0-9, every MODS entry must be 'KEY:VALUE'
with an integer value, and an equipment's type, when present, must be one of
utilities.EQUIP_TYPES ('weapon', 'armor', 'other') - rows without the key stay
legal forever and are inferred by Equipment.load exactly as before. A custom
skill's name must be non-empty, must not
carry the '(P)' passive marker, must not collide (case-insensitively) with a
builtin skill name, a reserved stat key, or another custom skill, and must not
collide in the derived-key namespace (a skill named X occupies the cstats slots
X, Xbonus and Xmark); its ability must be one of the six scores. Well-formed
rows are normalized in place (name stripped, ability uppercased) so consumers
see the canonical form. A violation raises SheetError naming the section and
row, so a hand-edited sheet fails at the boundary instead of crashing
mid-open; nothing that opens successfully today can be newly rejected, since
every one of those cases crashed the open before.
"""
import os
import tempfile
import tomllib

import tomli_w

import legacy
from utilities import parse_color, normalize_color, parse_mod_entry, parse_ability_scores, normalize_custom_skill, valid_spell_level, EQUIP_TYPES, DEFAULT_COLOR, DEFAULT_FONTCOLOR, SKILL_DISPLAY_MODES, DEFAULT_SKILL_DISPLAY, BUILTIN_SKILLS
from formula import FormulaError, looks_like_formula, parse_formula

FORMAT = 1

class SheetError(ValueError):
    """A file that cannot be read as a Py5e character sheet."""

def load(filepath):
    """Read a sheet (TOML or legacy .5e) and return its canonical document.

    The sheet is read exactly once: the same bytes feed the TOML attempt, the
    format detection, and the legacy parser - no second open, no window in
    which the file could change between two reads.
    """
    with open(filepath, 'rb') as f: #OSError (missing/unreadable) propagates untouched: that is not a format error
        raw = f.read()
    doc = None
    try:
        doc = _load_toml(raw) #TOML first: valid TOML always wins, even when a
        #multiline string happens to contain a line starting with '%%'
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        pass #not TOML: fall through to the legacy check
    if doc is None and _is_legacy(raw):
        try:
            doc = legacy.parse(raw) #the bytes already read - the same bytes the format detection saw, so the load cannot observe a file changed between two reads, and no second open is needed (the single-read rule sheet_colors follows)
        except (KeyError, ValueError, IndexError, TypeError, NameError) as exc: #NameError: a KEY=VALUE line before any %TYPE line in %%ATTRIBUTES leaves currenttype unbound - the old parser failed the same way; wrap it so SheetError stays the one error type
            raise SheetError(f"'{filepath}' is not a readable legacy sheet: {exc}") from exc
    if doc is None:
        raise SheetError(f"'{filepath}' is not a readable Py5e sheet: not valid TOML and no legacy markers")
    _validate_document(doc) #value rules both readers must satisfy: see _validate_document
    return doc

def save(filepath, document):
    """Write a canonical document as TOML, atomically.

    Atomic save: the whole sheet is built in a temp file next to the target (same
    directory, so the rename stays atomic on one filesystem), fsynced, then moved
    into place with os.replace(). The temp name is unique per save (mkstemp in the
    target's directory), so two saves - or two Py5e instances saving the same sheet
    - can never clobber each other's temp file mid-write. A failure mid-write (disk
    full, crash, a bug in an entity's save()) leaves the previously saved file
    intact instead of half-overwriting it, and the temp file is cleaned up. LF on
    every platform: a sheet is byte-identical no matter which machine saved it (loads
    use universal newlines, so existing CRLF sheets still read fine)
    """
    text = tomli_w.dumps(_to_toml(document), multiline_strings=True)
    directory = os.path.dirname(os.path.abspath(filepath))
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(filepath) + '.', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno()) #push the bytes out before the rename: the sheet survives a power loss too
        os.replace(tmp, filepath)
    except BaseException:
        #nothing was moved into place: remove the temp file and re-raise so the caller's
        #error handling still runs (and the sheet stays marked modified)
        try: os.remove(tmp)
        except OSError: pass
        raise

def sheet_colors(filepath):
    #the select window's quick color scan: [color, fontcolor] for a sheet's button
    #without building the whole character. Both formats are honored; anything
    #malformed or unreadable degrades to the standard colors, exactly as the old
    #line-scan did.
    bg = list(DEFAULT_COLOR)
    font = list(DEFAULT_FONTCOLOR)
    try:
        with open(filepath, 'rb') as f:
            raw = f.read()
    except OSError:
        return [bg, font] #missing or unreadable: keep the defaults
    try:
        ch = tomllib.loads(raw.decode('utf-8-sig')).get('character') #BOM-tolerant, the same reader rule as _load_toml
        if isinstance(ch, dict):
            bg = normalize_color(ch.get('color', bg), bg)
            font = normalize_color(ch.get('fontcolor', font), font)
            return [bg, font]
    except (UnicodeDecodeError, tomllib.TOMLDecodeError, AttributeError, TypeError):
        pass #not TOML: fall through to the legacy scan
    if _is_legacy(raw):
        #decode from the bytes already read - the same bytes the format detection
        #saw, so the scan cannot observe a file changed between two reads, and no
        #second open is needed. The line split reproduces text-mode universal
        #newlines exactly (\r\n and \r become \n, split on \n), so the lines come
        #out identical to what file iteration gave (splitlines() would NOT do: it
        #also splits on characters like NEL and the line/paragraph separators).
        #_is_legacy has already proven the bytes decode as one of the two
        #encodings, so the fallback always lands; the old OSError case is gone
        #with the file handle.
        for encoding in ['utf-8-sig', 'cp1252']: #utf-8-sig: a BOM'd legacy sheet decodes without hiding its first line
            try:
                text = raw.decode(encoding)
            except UnicodeDecodeError:
                continue
            for line in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
                if line.startswith('COLOR') and '=' in line: bg = parse_color(line.split('=', 1)[1], bg)
                elif line.startswith('FONTCOLOR') and '=' in line: font = parse_color(line.split('=', 1)[1], font)
            break
    return [bg, font]

def _is_legacy(raw):
    #the legacy parser's own activation rule: any line starting with '%%'.
    #Only consulted when the TOML parse failed, so a TOML sheet whose notes
    #contain such a line is never misrouted
    try:
        text = raw.decode('utf-8-sig') #utf-8-sig strips a leading BOM: it would otherwise hide the first line's %% marker and misroute the sheet
    except UnicodeDecodeError:
        try:
            text = raw.decode('cp1252')
        except UnicodeDecodeError:
            return False #undecodable as either legacy encoding: let the TOML path report it
    return any(line.startswith('%%') for line in text.splitlines())

# --- reading TOML -----------------------------------------------------------------

def _load_toml(raw):
    doc = tomllib.loads(raw.decode('utf-8-sig')) #utf-8-sig strips a leading BOM: tomllib rejects the BOM character itself, so a BOM-saved sheet would otherwise fail the TOML parse
    if not isinstance(doc, dict):
        raise SheetError('not a Py5e sheet: expected a TOML table')
    ch_raw = doc.get('character')
    if not isinstance(ch_raw, dict):
        raise SheetError('not a Py5e sheet: missing or malformed [character] table')
    fmt = doc.get('format', FORMAT) #absent: a TOML sheet with a [character] table is assumed current
    if isinstance(fmt, bool) or not isinstance(fmt, int) or fmt != FORMAT:
        raise SheetError(f'unsupported sheet format: {fmt!r} (this build reads format {FORMAT})')
    return {'format': FORMAT,
            'app_version': _opt(doc, 'app-version', str, 'sheet'),
            'notes': _opt(doc, 'notes', str, 'sheet') or '',
            'character': _load_character(ch_raw),
            'abilities': _load_entities(doc, 'ability', _ABILITY_SPEC),
            'equips': _load_entities(doc, 'equip', _EQUIP_SPEC),
            'spells': _load_entities(doc, 'spell', _SPELL_SPEC),
            'features': _load_entities(doc, 'feature', _FEATURE_SPEC),
            'items': _load_entities(doc, 'item', _ITEM_SPEC),
            'custom_skills': _load_entities(doc, 'custom_skill', _CUSTOM_SKILL_SPEC)}

def _opt(table, key, typ, where):
    #one optional, type-checked key: absent -> None (consumers apply their defaults),
    #present -> the validated value, or SheetError naming the offending key. Unknown
    #keys are ignored, matching the legacy loader's hand-editing tolerance.
    if key not in table:
        return None
    value = table[key]
    if typ is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise SheetError(f'{where}.{key}: expected an integer, got {value!r}')
    elif typ is str:
        if not isinstance(value, str):
            raise SheetError(f'{where}.{key}: expected a string, got {value!r}')
    elif typ is bool:
        if not isinstance(value, bool):
            raise SheetError(f'{where}.{key}: expected true/false, got {value!r}')
    elif typ is list:
        if not isinstance(value, list) or not all(isinstance(i, str) for i in value):
            raise SheetError(f'{where}.{key}: expected a list of strings, got {value!r}')
    elif typ == 'int|str':
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise SheetError(f'{where}.{key}: expected an integer or a string, got {value!r}')
    elif typ == 'pair':
        if (not isinstance(value, list) or len(value) != 2
                or isinstance(value[0], bool) or not isinstance(value[0], int)
                or not isinstance(value[1], str)):
            raise SheetError(f'{where}.{key}: expected [an integer, a string], got {value!r}')
    return value

_CHAR_STR_KEYS = ('name', 'class')
_CHAR_INT_KEYS = ('hp', 'maxhp', 'temphp', 'speed', 'str', 'dex', 'con', 'int', 'wis', 'cha', 'pro', 'fontsize')
_CHAR_LIST_KEYS = ('languages', 'profs', 'skills', 'experts', 'savethrows')
#casting-stat sets: lists of ability scores, validated beyond 'list of strings' by parse_ability_scores
_CHAR_ABILITY_LIST_KEYS = ('dc_stats', 'sab_stats', 'sdmb_stats')

def _load_character(raw):
    out = {}
    for key in _CHAR_STR_KEYS:
        v = _opt(raw, key, str, 'character')
        if v is not None: out[key] = v
    for key in _CHAR_INT_KEYS:
        v = _opt(raw, key, int, 'character')
        if v is not None: out[key] = v
    for key in _CHAR_LIST_KEYS:
        v = _opt(raw, key, list, 'character')
        if v is not None: out[key] = v
    for key in _CHAR_ABILITY_LIST_KEYS:
        v = _opt(raw, key, list, 'character') #shape first: a list of strings, else the generic type error
        if v is not None:
            try: out[key] = parse_ability_scores(v, f'character.{key}') #then the closed-set rule: names the offending value
            except ValueError as exc: raise SheetError(str(exc)) from exc
    for key, default in (('color', DEFAULT_COLOR), ('fontcolor', DEFAULT_FONTCOLOR)):
        if key in raw: out[key] = normalize_color(raw[key], default) #validated: malformed keeps the default, the same fallback the select screen uses
    v = _opt(raw, 'skill_display', str, 'character')
    if v is not None:
        if v not in SKILL_DISPLAY_MODES: #the closed-set rule, enforced loudly like dc_stats/sab_stats: a typo must be visible, not silently defaulted
            raise SheetError(f'character.skill_display: {v!r} is not a display mode (valid: {", ".join(SKILL_DISPLAY_MODES)})')
        out['skill_display'] = v
    return out

_ABILITY_SPEC = {'name': str, 'max': 'int|str', 'remaining': int, 'rest': str, 'spellslot': bool, 'text': str}
_EQUIP_SPEC = {'name': str, 'type': str, 'mods': list, 'hitdamage': 'pair', 'tohit_scaling': str, 'damage_scaling': str, 'scaling': str, 'prof': bool, 'baseac': int, 'maxdex': int, 'equipped': bool, 'text': str} # 'scaling' is read for the migration seed only (Equipment.load folds it into tohit_scaling/damage_scaling when both are absent) and never written
_SPELL_SPEC = {'name': str, 'lookup': str, 'level': int, 'prep': bool, 'text': str}
_FEATURE_SPEC = {'name': str, 'mods': list, 'text': str}
_ITEM_SPEC = {'name': str, 'quantity': int, 'text': str}
_CUSTOM_SKILL_SPEC = {'name': str, 'ability': str}

def _load_entities(doc, section, spec):
    rows = doc.get(section, [])
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise SheetError(f'[[{section}]]: expected an array of tables')
    out = []
    for i, row in enumerate(rows):
        where = f'[[{section}]] #{i + 1}'
        d = {}
        for key, typ in spec.items():
            v = _opt(row, key, typ, where)
            if v is not None: d[key] = v
        out.append(d)
    return out

_LEVEL_DIGITS = '0123456789'

def _validate_document(doc):
    #value rules the type validation cannot express, checked once after the reader
    #boundary so both formats get them. Each is a structural requirement of the GUI
    #layer: a spell-slot ability's first name character picks its level column (a
    #missing or non-digit name used to crash the open with a bare KeyError/IndexError
    #mid-construction), a spell's stored level picks its column, a spell's
    #identity (name or lookup) is what Spell.load resolves its description and level
    #from - a row with neither used to crash the open with a bare KeyError, an
    #equipment's type steers every type-scoped behavior, a formula Maximum Uses is
    #parsed here so a typo is named against its row - and malformed
    #MODS entries are rejected here too, naming the section and row; parse_mods
    #carries the same rule (via parse_mod_entry) as the second line of defense for
    #callers that do not go through the file layer.
    #the skill names an ability's max may resolve from: the builtin list plus this
    #sheet's custom skills, compared exactly as the runtime compares them
    #(Ability.recompute_max checks allskills). The exact-name exemption below comes
    #first, matching the runtime's precedence and the dialog's: a max that is
    #exactly a skill name is a skill reference, never a formula. The passive skills
    #('Insight (P)', 'Investigation (P)', 'Perception (P)') carry parentheses -
    #formula characters - so without the exemption their builtin names would be
    #rejected here as malformed formulas. Custom names are compared stripped, the
    #form the custom_skills loop below normalizes them to; a non-str name is
    #skipped (that row is rejected by the custom_skills loop regardless, and can
    #never equal a max string)
    skill_names = {n for n, _ in BUILTIN_SKILLS} | {cs.get('name', '').strip() for cs in doc['custom_skills'] if isinstance(cs.get('name'), str)}
    for i, row in enumerate(doc['abilities']):
        if row.get('spellslot'):
            name = row.get('name')
            if not name or name[0] not in _LEVEL_DIGITS:
                raise SheetError(f"[[ability]] #{i + 1}: a spell-slot ability must have a name starting with a level digit (0-9), got {name!r}")
        raw_max = row.get('max')
        if isinstance(raw_max, str) and raw_max not in skill_names and looks_like_formula(raw_max):
            #a formula Maximum Uses is parsed here, at the boundary both readers
            #share, so a typo is named against its row instead of silently
            #resolving to 0 uses deep in a cascade. The dialog validates with the
            #same call, so nothing malformed can be typed in either
            try:
                parse_formula(raw_max)
            except FormulaError as exc:
                raise SheetError(f"[[ability]] #{i + 1}: {exc}") from exc
    for i, row in enumerate(doc['spells']):
        name = row.get('name')
        lookup = row.get('lookup')
        #a spell's identity: name, lookup, or both. A row with neither, or with the
        #legacy LOOKUP='1' marker ('the lookup is the name') but no name, has nothing
        #to resolve: Spell.load would raise a bare KeyError mid-construction. Reject
        #here, naming the section and row, exactly as the other structural rules do.
        #Present-but-empty keys are NOT rejected: an empty name or lookup='0'
        #resolves today (to '' or to no lookup) and keeps loading, so nothing that
        #opens successfully today can be newly rejected.
        if name is None and lookup is None:
            raise SheetError(f'[[spell]] #{i + 1}: a spell must have a name or a lookup, got neither')
        if lookup == '1' and name is None:
            raise SheetError(f"[[spell]] #{i + 1}: a spell with the legacy lookup marker '1' must also have a name, got none")
        level = row.get('level') #absent is legal: the consumer defaults it (master spell data, else 0)
        if level is not None and not valid_spell_level(level): #the one rule spells.py also applies to the downloaded database's level
            raise SheetError(f'[[spell]] #{i + 1}: spell level must be 0-9, got {level!r}')
    for section, plural in (('equip', 'equips'), ('feature', 'features')):
        for i, row in enumerate(doc[plural]):
            for entry in row.get('mods', []):
                try:
                    parse_mod_entry(entry)
                except ValueError as exc:
                    raise SheetError(f'[[{section}]] #{i + 1}: {exc}') from exc
    for i, row in enumerate(doc['equips']):
        #the category closed set: a typo'd type would steer every type-scoped behavior
        #(row visibility, key scoping, the AC engine) on a value nothing else knows,
        #so it is rejected loudly here - exactly like skill_display. Rows without the
        #key are NOT rejected: legacy and pre-category sheets stay legal forever and
        #Equipment.load infers their type
        t = row.get('type')
        if t is not None and t not in EQUIP_TYPES:
            raise SheetError(f"[[equip]] #{i + 1}: {t!r} is not an equipment type (valid: {', '.join(EQUIP_TYPES)})")
    for i, row in enumerate(doc['custom_skills']):
        #the same one definition the manage dialog uses (utilities.normalize_custom_skill),
        #applied at the reader boundary: names and abilities are normalized in place
        #(stripped name, uppercased ability), so every consumer downstream sees the
        #canonical form exactly as dc_stats/sab_stats do. taken excludes the row itself,
        #so an edit of a saved sheet never collides with its own previous name.
        where = f'[[custom_skill]] #{i + 1}'
        taken = [other.get('name', '') for j, other in enumerate(doc['custom_skills']) if j != i]
        try:
            row['name'], row['ability'] = normalize_custom_skill(row.get('name'), row.get('ability'), taken, where)
        except ValueError as exc:
            raise SheetError(str(exc)) from exc

# --- writing TOML ------------------------------------------------------------------

_CHAR_TABLE_ORDER = ('name', 'class', 'hp', 'maxhp', 'temphp', 'speed', 'str', 'dex', 'con', 'int', 'wis', 'cha', 'pro',
                     'languages', 'profs', 'skills', 'experts', 'savethrows', 'dc_stats', 'sab_stats', 'sdmb_stats',
                     'color', 'fontcolor', 'fontsize', 'skill_display')
_CHAR_TABLE_DEFAULTS = {'name': '', 'class': '', 'hp': 0, 'maxhp': 0, 'temphp': 0, 'speed': 30,
                        'str': 10, 'dex': 10, 'con': 10, 'int': 10, 'wis': 10, 'cha': 10, 'pro': 0,
                        'languages': [], 'profs': [], 'skills': [], 'experts': [], 'savethrows': [],
                        'dc_stats': [], 'sab_stats': [], 'sdmb_stats': [], 'color': DEFAULT_COLOR, 'fontcolor': DEFAULT_FONTCOLOR, 'fontsize': 10,
                        'skill_display': DEFAULT_SKILL_DISPLAY}

_ENTITY_TABLE_ORDER = {'ability': ('name', 'max', 'remaining', 'rest', 'spellslot', 'text'),
                       'equip': ('name', 'type', 'mods', 'hitdamage', 'tohit_scaling', 'damage_scaling', 'prof', 'baseac', 'maxdex', 'equipped', 'text'), # 'scaling' is deliberately absent: read for the migration seed, never written
                       'spell': ('name', 'lookup', 'level', 'prep', 'text'),
                       'feature': ('name', 'mods', 'text'),
                       'item': ('name', 'quantity', 'text'),
                       'custom_skill': ('name', 'ability')}
_ENTITY_TABLE_DEFAULTS = {'ability': {'name': '', 'max': 0, 'remaining': 0, 'rest': '', 'spellslot': False, 'text': ''},
                          #no 'equip' entry: the writer special-cases it (_equip_table) -
                          #equipment emits its type-appropriate keys by presence, not
                          #the always-write fill every other section gets
                          'spell': {'name': '', 'lookup': '', 'level': 0, 'prep': False, 'text': ''},
                          'feature': {'name': '', 'mods': [], 'text': ''},
                          'item': {'name': '', 'quantity': 0, 'text': ''},
                          'custom_skill': {'name': '', 'ability': 'STR'}}

def _to_toml(document):
    #fixed key order everywhere: tomli_w dumps in insertion order, so the same
    #document always produces the same bytes
    out = {}
    out['format'] = FORMAT
    app_version = document.get('app_version')
    if app_version is not None: out['app-version'] = app_version
    out['notes'] = document.get('notes') or ''
    out['character'] = _character_table(document.get('character') or {})
    for section in _ENTITY_TABLE_ORDER:
        out[section] = [_entity_table(section, e) for e in (document.get(_ENTITY_PLURAL[section]) or [])]
    return out

_ENTITY_PLURAL = {'ability': 'abilities', 'equip': 'equips', 'spell': 'spells', 'feature': 'features', 'item': 'items', 'custom_skill': 'custom_skills'}

def _character_table(ch):
    #always-write policy: every key appears, missing ones fall back to the model's
    #own defaults, so a partially-filled document still produces a complete sheet
    out = {}
    for key in _CHAR_TABLE_ORDER:
        value = ch.get(key)
        if value is None: value = _CHAR_TABLE_DEFAULTS[key]
        if key in ('color', 'fontcolor'): value = normalize_color(value, _CHAR_TABLE_DEFAULTS[key])
        out[key] = value
    #safety net: any stat key outside the fixed order (the stat keys are the model's
    #own, lowercased) still gets written, in insertion order - a renamed stat can
    #never be silently dropped again (this exact class of bug zeroed TEMPHP once)
    for key, value in ch.items():
        if key not in out: out[key] = value
    return out

def _entity_table(section, entity):
    if section == 'equip':
        return _equip_table(entity)
    defaults = _ENTITY_TABLE_DEFAULTS[section]
    out = {}
    for key in _ENTITY_TABLE_ORDER[section]:
        value = entity.get(key)
        if value is None:
            value = defaults[key]
        out[key] = value
    return out

def _equip_table(entity):
    #equipment emits its keys BY PRESENCE, not the always-write fill every other
    #section gets: the model's Equipment.save() emits only the type-appropriate keys
    #(a weapon never carries armor keys, an armor never carries weapon keys), and a
    #hand-edited document round-trips exactly as written (hand-editing tolerance).
    #A None value is omitted - the one legitimate case is maxdex while an armor is
    #uncapped (TOML has no null). hitdamage keeps its one consistent [int, str] shape.
    out = {}
    for key in _ENTITY_TABLE_ORDER['equip']:
        value = entity.get(key)
        if value is None: continue
        if key == 'hitdamage': value = [int(value[0]), str(value[1])] #one consistent shape: [to-hit int, damage string]
        out[key] = value
    return out
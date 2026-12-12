"""Plain-text rendering of 5e.tools spell data.

A port of the text-display rules of the 5e.tools website renderer, so spell
descriptions shown by Py5e match what 5e.tools itself produces for the same
data. Everything here is pure string logic (no Qt), safe to run on malformed
input, and structured so future 5e.tools data degrades gracefully instead of
breaking a sheet.

Ported from 5etools-src (MIT license, (c) 2017 TheGiddyLimit and contributors):
  - js/render.js: Renderer.splitByTags, Renderer.splitTagByPipe,
    Renderer.splitFirstSpace, Renderer.stripTags (with its recursion into
    stripped text), the Renderer.tag.TAGS getStripped table, Renderer.attackTagToFull,
    and Renderer.generic.getRenderableDurationEntriesMeta.
  - js/parser.js: Parser.spLevelSchoolMetaToFull (spMetaToArr, spLevelToFull,
    spSchoolAbvToFull), Parser.spTimeListToFull (getTimeToFull), Parser.spRangeToFull,
    Parser.spComponentsToFull, and the "classic" site style throughout.

Deliberate deviations from upstream, each documented where it occurs:
  - Unknown tags degrade to their display text instead of raising: 5e.tools
    throws on tags it does not know, but the spell database is downloaded
    automatically and a new upstream tag must never block a character sheet.
  - A trailing unclosed `{@tag` keeps its full text; 5e.tools' slice(1, -1)
    would silently drop the last character.
  - No links, hover previews, or dice rollers: content tags (@condition,
    @spell, @variantrule, ...) reduce to their display text, exactly as
    5e.tools' own plain-text mode (stripTags) does for its Roll20 export and
    search index.
"""
from utilities import numsuffix

# ---------------------------------------------------------------------------
# String splitting (js/render.js: splitFirstSpace, splitByTags, splitTagByPipe)
# ---------------------------------------------------------------------------

def split_first_space(string):
    first = string.find(' ')
    if first == -1: return string, ''
    return string[:first], string[first + 1:]

def split_by_tags(string):
    """Split a string into plain segments and tag segments (`{@...}`/`{=...}`).

    Brace depth is tracked so a tag nested inside another tag's text stays
    attached to its outer tag, matching Renderer.splitByTags. A `{` not
    followed by `@` or `=` is literal text.
    """
    tag_depth = 0
    out = []
    cur = ''
    i = 0
    n = len(string)
    while i < n:
        ch = string[i]
        ch2 = string[i + 1] if i + 1 < n else ''
        if ch == '{':
            if ch2 not in ('@', '='):
                cur += '{'
            else:
                previous_depth = tag_depth
                tag_depth += 1
                if previous_depth > 0: #a tag inside a tag: part of the outer tag's text
                    cur += '{'
                else:
                    if cur: out.append(cur)
                    cur = '{' + ch2
                    i += 1
        elif ch == '}':
            cur += '}'
            if tag_depth != 0:
                tag_depth -= 1
                if tag_depth == 0:
                    if cur: out.append(cur)
                    cur = ''
        else:
            cur += ch
        i += 1
    if cur: out.append(cur) #includes an unclosed trailing tag, handled by _parse_tag_segment
    return out

def split_tag_by_pipe(string):
    """Split a tag's text on '|', ignoring pipes nested inside inner tags
    (`{@...}`) and keeping backslash-escaped pipes literal (dropping the
    backslash), matching Renderer.splitTagByPipe."""
    tag_depth = 0
    out = []
    cur = ''
    n = len(string)
    for i in range(n):
        ch = string[i]
        if ch == '{':
            if i + 1 < n and string[i + 1] == '@': tag_depth += 1
            cur += '{'
        elif ch == '}':
            if tag_depth: tag_depth -= 1
            cur += '}'
        elif ch == '|':
            if i > 0 and string[i - 1] == '\\': cur += ch #escaped pipe: literal
            elif tag_depth: cur += '|'
            else:
                out.append(cur)
                cur = ''
        else:
            cur += ch
    if cur: out.append(cur)
    return out

def join_conjunct(parts, joiner, last_joiner, non_oxford=False):
    """Array.prototype.joinConjunct (utils.js): 'a', 'a or b', 'a, b, or c'.

    The default keeps the Oxford comma before 'or' ('a, b, or c'); 5e.tools
    passes nonOxford only where it wants 'a, b or c'.
    """
    if not parts: return ''
    if len(parts) == 1: return parts[0]
    if len(parts) == 2: return last_joiner.join(parts)
    out = ''
    for i, part in enumerate(parts):
        out += part
        if i < len(parts) - 2: out += joiner
        elif i == len(parts) - 2: out += ('' if non_oxford else joiner.strip()) + last_joiner
    return out

# ---------------------------------------------------------------------------
# Inline tag stripping (js/render.js: Renderer.stripTags + Renderer.tag.TAGS)
# ---------------------------------------------------------------------------
# Each family below mirrors a base class of the 5e.tools tag registry:
#   _TagTextStyle / _TagPipedNoDisplayText -> first pipe segment
#   _TagPipedDisplayTextThird              -> third pipe segment, else first
#   _TagDiceFlavor / _TagDiceFlavorScaling -> the per-tag rules in getStripped
#   fixed-text tags (@h, @actSave, ...)    -> their literal strings

_STYLE_TAGS = { #_TagTextStyle: stripped text is the display text (first segment)
    'b', 'bold', 'i', 'italic', 's', 'strike', 's2', 'strikeDouble',
    'u', 'underline', 'u2', 'underlineDouble', 'sup', 'sub', 'kbd', 'code',
    'style', 'font', 'comic', 'comicH1', 'comicH2', 'comicH3', 'comicH4',
    'comicNote', 'note', 'tip',
}

_PIPED_NO_DISPLAY = { #_TagPipedNoDisplayText: first segment, no display-text slot
    '5etools', '5etoolsImg', '5etoolsAudio', 'adventure', 'book', 'filter',
    'footnote', 'link', 'loader', 'color', 'highlight', 'help',
}

_DISPLAY_THIRD = { #_TagPipedDisplayTextThird: 'name|source|display text'
    'action', 'background', 'backgroundFluff', 'boon', 'charoption', 'class',
    'classFluff', 'condition', 'creature', 'creatureFluff', 'cult', 'deck',
    'disease', 'facility', 'feat', 'hazard', 'item', 'itemFluff',
    'itemProperty', 'itemMastery', 'language', 'legroup', 'object',
    'optfeature', 'psionic', 'race', 'raceFluff', 'recipe', 'recipeFluff',
    'crochet', 'reward', 'vehicle', 'vehupgrade', 'sense', 'skill', 'spell',
    'spellFluff', 'status', 'table', 'trap', 'variantrule', 'cite',
}

_DICE_FLAVOR = {'damage', 'dice', 'autodice', 'd20', 'hit', 'initiative',
                'chance', 'recharge', 'ability', 'savingThrow', 'skillCheck'}
_SCALING_DICE = {'scaledice', 'scaledamage'}

_ABILITY_FULL = {'str': 'Strength', 'dex': 'Dexterity', 'con': 'Constitution',
                 'int': 'Intelligence', 'wis': 'Wisdom', 'cha': 'Charisma'}

_ORDINAL_WORDS = {1: 'first', 2: 'second', 3: 'third', 4: 'fourth', 5: 'fifth',
                  6: 'sixth', 7: 'seventh', 8: 'eighth', 9: 'ninth', 10: 'tenth',
                  11: 'eleventh', 12: 'twelfth', 13: 'thirteenth', 14: 'fourteenth',
                  15: 'fifteenth', 16: 'sixteenth', 17: 'seventeenth', 18: 'eighteenth',
                  19: 'nineteenth', 20: 'twentieth'}

def _pipe(text):
    return split_tag_by_pipe(text)

def _display_first(text):
    parts = _pipe(text)
    return parts[0] if parts else ''

def _display_third(text):
    parts = _pipe(text)
    if len(parts) >= 3: return parts[2]
    return parts[0] if parts else ''

def _parse_js_number(value):
    """Number(value) as far as spell data needs it: returns None when NaN."""
    text = (value or '').strip() if isinstance(value, str) else value
    if text is None or text == '': return 0.0 #Number('') === 0, as in JS
    try: return float(text)
    except (TypeError, ValueError): return None

def _js_number_string(number):
    """Template-literal formatting: integers lose any trailing .0."""
    if number.is_integer(): return str(int(number))
    return str(number)

def _ability_modifier(score):
    return (score - 10) // 2 #Math.floor((score - 10) / 2), floor for negatives too

def _to_plural(word):
    #a small approximation of StrUtil.toPlural for @unit; @unit never appears
    #in official spell data, so irregular forms (foot -> feet) are not covered
    if not word: return word
    if word.endswith('y') and len(word) > 1 and word[-2] not in 'aeiou':
        return word[:-1] + 'ies'
    if word.endswith(('s', 'x', 'z', 'ch', 'sh')): return word + 'es'
    return word + 's'

def _strip_dice_flavor(name, text):
    """_TagDiceFlavor._getStripped (render.js)."""
    parts = _pipe(text)
    roll_text = parts[0] if parts else ''
    display_text = parts[1] if len(parts) > 1 else None
    if name in ('damage', 'dice', 'autodice'):
        return display_text or roll_text.replace(';', '/')
    if name in ('d20', 'hit', 'initiative'):
        if display_text: return display_text
        as_number = _parse_js_number(roll_text)
        if as_number is None: return roll_text
        return f"{'+' if as_number >= 0 else ''}{_js_number_string(as_number)}"
    if name == 'chance':
        return display_text or f'{roll_text} percent'
    if name == 'recharge':
        as_number = _parse_js_number(roll_text or 6) #Number(rollText || 6)
        if as_number is None: return '(Recharge ?)'
        below_six = '\u20136' if as_number < 6 else ''
        return f"(Recharge {_js_number_string(as_number)}{below_six})"
    if name == 'ability':
        tokens = [token.strip() for token in roll_text.split(' ') if token.strip()]
        raw_score = tokens[1] if len(tokens) > 1 else None #JS destructure [, rawScore]
        as_number = _parse_js_number(raw_score)
        score = int(as_number) if as_number is not None and as_number == int(as_number) else 0
        return display_text or f'{score} ({_ability_modifier(score)})'
    #savingThrow, skillCheck
    return display_text or roll_text

def _strip_scaling_dice(text):
    """_TagDiceFlavorScaling._getStripped: display text, else the per-step die."""
    parts = _pipe(text)
    add_per_progress = parts[2] if len(parts) > 2 else ''
    display_text = parts[4] if len(parts) > 4 else None
    return display_text or add_per_progress

def _strip_unit(text):
    parts = _pipe(text)
    amount = parts[0] if parts else ''
    unit_single = parts[1] if len(parts) > 1 else ''
    unit_plural = parts[2] if len(parts) > 2 else None
    as_number = _parse_js_number(amount)
    if as_number is None: return unit_single
    if as_number > 1: return unit_plural or _to_plural(unit_single)
    return unit_single

def _strip_act_save_fail(text):
    parts = _pipe(text)
    ordinal = parts[0] if parts else ''
    if not ordinal: return 'Failure:'
    as_number = _parse_js_number(ordinal)
    if as_number is not None and as_number.is_integer() and int(as_number) in _ORDINAL_WORDS:
        return f"{_ORDINAL_WORDS[int(as_number)].title()} Failure:"
    return f'{ordinal} Failure:'

def _strip_quickref(text):
    #DataUtil.quickreference.unpackUid: name|source|ixChapter|ixHeader|displayText
    parts = _pipe(text)
    display_text = parts[4] if len(parts) >= 5 else None
    return display_text or (parts[0] if parts else '')

def _strip_act_save(text):
    return f"{_ABILITY_FULL.get(text.strip().lower(), text)} Saving Throw:"

def _strip_act_save_fail_by(text):
    parts = _pipe(text)
    amount = parts[0] if parts else ''
    return f'Failure by {amount} or More:'

def attack_tag_to_full(tag_str, is_roll=False):
    """Renderer.attackTagToFull: '@atk m,w' -> 'Melee Weapon Attack:'."""
    def render_tag(chars):
        pt_type = 'Melee ' if 'm' in chars else 'Ranged ' if 'r' in chars else 'Magical ' if 'g' in chars else 'Area ' if 'a' in chars else ''
        pt_method = 'Weapon ' if 'w' in chars else 'Spell ' if 's' in chars else 'Power ' if 'p' in chars else ''
        return pt_type + pt_method

    groups = [list(group.strip()) for group in tag_str.lower().split(',') if group.strip()]
    if len(groups) > 1: #later groups absorb repeated letters from earlier ones
        seen = set(groups[-1])
        for i in range(len(groups) - 2, -1, -1):
            filtered = []
            for char in groups[i]:
                if char not in seen: filtered.append(char)
                seen.add(char)
            groups[i] = filtered
    return ' or '.join(render_tag(group) for group in groups) + 'Attack' + (' Roll' if is_roll else '') + ':'

def _strip_tag(tag, text):
    """Strip one `{@tag text}` to its plain-text form. The tag includes '@'."""
    name = tag[1:] if tag.startswith('@') else tag
    if name in _STYLE_TAGS or name in _PIPED_NO_DISPLAY: return _display_first(text)
    if name in _DISPLAY_THIRD: return _display_third(text)
    if name in _DICE_FLAVOR: return _strip_dice_flavor(name, text)
    if name in _SCALING_DICE: return _strip_scaling_dice(text)
    if name == 'unit': return _strip_unit(text)
    if name == 'quickref': return _strip_quickref(text)
    if name == 'atk': return attack_tag_to_full(text)
    if name == 'atkr': return attack_tag_to_full(text, is_roll=True)
    if name == 'dc':
        parts = _pipe(text)
        dc_text = parts[0] if parts else ''
        display_text = parts[1] if len(parts) > 1 else None
        return f'DC {display_text or dc_text}'
    if name == 'dcYourSpellSave':
        parts = _pipe(text)
        return (parts[0] if parts else '') or 'your spell save DC'
    if name == 'hitYourSpellAttack':
        parts = _pipe(text)
        return (parts[0] if parts else '') or 'your spell attack modifier'
    if name == 'coinflip':
        parts = _pipe(text)
        return (parts[0] if parts else '') or 'flip a coin'
    if name == 'h': return 'Hit: '
    if name == 'm': return 'Miss: '
    if name == 'hom': return 'Hit or Miss: '
    if name == 'actSave': return _strip_act_save(text)
    if name == 'actSaveSuccess': return 'Success:'
    if name == 'actSaveFail': return _strip_act_save_fail(text)
    if name == 'actSaveFailBy': return _strip_act_save_fail_by(text)
    if name == 'actSaveSuccessOrFail': return 'Failure or Success:'
    if name == 'actTrigger': return 'Trigger:'
    if name == 'actResponse': return 'Response\u2014' if 'd' in text else 'Response:'
    #Deviation from upstream: 5e.tools throws on unknown tags; a downloaded
    #database must never break a sheet, so degrade to the display text.
    return _display_first(text)

_MAX_STRIP_DEPTH = 10 #guards against pathological self-referential tag text

def _parse_tag_segment(segment):
    """Split a `{@tag text}` segment into (tag, text); the tag includes '@'."""
    inner = segment[1:]
    if inner.endswith('}'): inner = inner[:-1]
    #5e.tools always slices the closing brace off (slice(1, -1)); for a trailing
    #unclosed tag that would eat the last character, so the full text is kept.
    return split_first_space(inner)

def strip_tags(string, _depth=0):
    """Renderer.stripTags: plain text with every inline tag reduced to its
    stripped form. Stripped output is re-scanned, as upstream does, so tags can
    nest. `{=...}` property injections pass through untouched (they do not occur
    in official spell data)."""
    if string is None: return ''
    if not isinstance(string, str): string = str(string)
    if not string: return ''
    out = []
    for segment in split_by_tags(string):
        if not segment: continue
        if not segment.startswith('{@'):
            out.append(segment)
            continue
        tag, text = _parse_tag_segment(segment)
        try: stripped = _strip_tag(tag, text)
        except Exception: stripped = _display_first(text) #never let one tag kill the sheet
        out.append(strip_tags(stripped, _depth + 1) if _depth < _MAX_STRIP_DEPTH else stripped)
    return ''.join(out)

# ---------------------------------------------------------------------------
# Spell header formatters (js/parser.js, "classic" site style)
# ---------------------------------------------------------------------------

SCHOOLS = {'A': 'Abjuration', 'C': 'Conjuration', 'D': 'Divination',
           'E': 'Enchantment', 'I': 'Illusion', 'N': 'Necromancy',
           'P': 'Psionic', 'T': 'Transmutation', 'V': 'Evocation'}

RANGE_TYPE_FULL = {'special': 'Special', 'point': 'Point', 'line': 'Line',
                   'cube': 'Cube', 'cone': 'Cone', 'emanation': 'Emanation',
                   'radius': 'Radius', 'sphere': 'Sphere', 'hemisphere': 'Hemisphere',
                   'cylinder': 'Cylinder', 'self': 'Self', 'sight': 'Sight',
                   'unlimited': 'Unlimited', 'plane': 'Unlimited on the same plane',
                   'touch': 'Touch'}

END_TYPE_FULL = {'dispel': 'dispelled', 'trigger': 'triggered', 'discharge': 'discharged'}

def singleton_unit(unit):
    """Parser.getSingletonUnit (brew lookups omitted: not applicable offline)."""
    if not unit: return unit
    return {'inches': 'inch', 'feet': 'foot', 'yards': 'yard', 'miles': 'mile'}.get(
        unit, unit[:-1] if unit.endswith('s') else unit)

def level_school_to_full(level, school, meta=None, subschools=None):
    """Parser.spLevelSchoolMetaToFull, classic style.

    Cantrips read 'Evocation cantrip'; leveled spells read '3rd-level evocation';
    a ritual appends '(ritual)'. Missing/unknown schools raise KeyError on
    purpose: Spell.load turns that into its crashlogged fallback.
    """
    if level == 0:
        base = f"{SCHOOLS[school]} cantrip"
    else:
        base = f"{numsuffix(level)}-level {SCHOOLS[school].lower()}"
    extras = []
    if subschools:
        extras.append(', '.join(SCHOOLS.get(sub, sub) for sub in subschools))
    meta_keys = sorted(key for key, value in (meta or {}).items() if value) #spMetaToArr
    if meta_keys:
        extras.append(', '.join(meta_keys))
    if extras:
        return f"{base} ({'; '.join(extras).lower()})"
    return base

def time_to_full(times):
    """Parser.spTimeListToFull, classic style: '1 action', '1 bonus action',
    '10 minutes', '1 hour'. Rituals are not appended here (that is the site's
    'one' style only); conditions and notes are stripped like any other text."""
    parts = []
    for time in times:
        number = time.get('number')
        unit = time.get('unit') or ''
        pt_number = f"{number} " if number else ''
        unit_full = 'bonus action' if unit == 'bonus' else unit
        part = f"{pt_number}{unit_full}{'s' if number and number > 1 else ''}"
        condition = time.get('condition')
        if condition: part += f", {strip_tags(condition)}"
        note = time.get('note')
        if note: part += f" ({strip_tags(note)})"
        parts.append(part)
    return join_conjunct(parts, ', ', ' or ')

def _area_style_string(rng):
    rng_type = rng['type']
    if rng_type == 'sphere': return ' radius'
    if rng_type == 'hemisphere': return f'-radius {rng_type}'
    if rng_type == 'cylinder': return '-radius'
    return f" {rng_type}"

def range_to_full(rng):
    """Parser.spRangeToFull, classic style: '150 feet', 'Self', 'Touch',
    'Self (60-foot cone)', 'Self (20-foot radius)', ..."""
    rng_type = rng['type']
    if rng_type == 'special': return 'Special'
    if rng_type == 'point':
        distance = rng['distance']
        distance_type = distance['type']
        if distance_type in ('self', 'sight', 'unlimited', 'plane', 'special', 'touch'):
            return RANGE_TYPE_FULL[distance_type]
        amount = distance['amount']
        return f"{amount} {singleton_unit(distance_type) if amount == 1 else distance_type}"
    size = rng['distance']
    out = f"Self ({size['amount']}-{singleton_unit(size['type'])}{_area_style_string(rng)}"
    if rng_type == 'cylinder' and size.get('amountSecondary') is not None and size.get('typeSecondary') is not None:
        out += f", {size['amountSecondary']}-{singleton_unit(size['typeSecondary'])}-high cylinder"
    out += ')'
    return out

def components_to_full(components, level):
    """Parser.spComponentsToFull: 'V, S', 'V, S, M (a tiny ball of bat guano
    and sulfur)', 'None'. The 'r' (gold-piece cost) component renders as
    'R (<level> gp)', exactly as upstream does."""
    if not components: return 'None'
    out = []
    if components.get('v'): out.append('V')
    if components.get('s'): out.append('S')
    material = components.get('m')
    if material is not None:
        if material is True:
            out.append('M')
        else:
            text = material.get('text') if isinstance(material, dict) else material
            out.append(f'M ({strip_tags(text)})' if text else 'M')
    if components.get('r'): out.append(f'R ({level} gp)')
    return ', '.join(out) or 'None'

def duration_to_full(durations):
    """Renderer.generic.getRenderableDurationEntriesMeta, classic style, plain
    text: 'Instantaneous', '1 minute', 'Concentration, up to 1 hour',
    'Permanent', 'Until triggered', 'Special'."""
    parts = []
    has_sub_or = False
    for duration in durations:
        condition = f" ({duration['condition']})" if duration.get('condition') else ''
        duration_type = duration.get('type')
        if duration_type == 'special':
            parts.append('Concentration' if duration.get('concentration') else f'Special{condition}')
        elif duration_type == 'instant':
            parts.append(f'Instantaneous{condition}')
        elif duration_type == 'timed':
            timed = duration.get('duration') or {}
            amount = timed.get('amount')
            unit = timed.get('type') or ''
            plural = '' if amount == 1 else 's'
            if duration.get('concentration'):
                #upstream assembles 'Concentration, ' + 'u' + 'p to ' for concentration
                part = f'Concentration, up to {amount} {unit}{plural}'
            elif timed.get('upTo'):
                part = f'Up to {amount} {unit}{plural}'
            else:
                part = f'{amount} {unit}{plural}'
            parts.append(part + condition)
        elif duration_type == 'permanent':
            ends = duration.get('ends')
            if not ends:
                parts.append(f'Permanent{condition}')
            else:
                end_parts = [END_TYPE_FULL.get(end, end) for end in ends]
                if len(end_parts) > 1: has_sub_or = True
                parts.append(f"Until {join_conjunct(end_parts, ', ', ' or ')}{condition}")
    joined = join_conjunct(parts, '; ' if has_sub_or else ', ', ' or ')
    if len(durations) > 1: joined += ' (see below)'
    return joined

# ---------------------------------------------------------------------------
# Entry structure flattening (js/render.js: recursiveRender, plain-text mode)
# ---------------------------------------------------------------------------
# 5e.tools renders entries as HTML; this mirrors the same structure in plain
# text: paragraph-level blocks are separated by blank lines, named blocks
# ('At Higher Levels', option names) become 'Name:' headers, lists become
# hanging items, and tables become 'Label: value' rows.

def render_entries(entries):
    """Flatten a 5e.tools `entries` list (or single entry) to plain text."""
    if entries is None: return ''
    if isinstance(entries, dict): entries = [entries]
    blocks = []
    for entry in entries:
        blocks.extend(_entry_blocks(entry))
    text = '\n\n'.join(block for block in blocks if block and block.strip())
    #Legacy data hygiene: pre-2024 sources embedded this literal marker; the
    #2024 PHB moved it inside {@variantrule} tags, where stripping handles it.
    text = text.replace('[Area of Effect]', '')
    return text.strip()

def _entry_blocks(entry):
    if entry is None: return []
    if isinstance(entry, str): return [strip_tags(entry)]
    if isinstance(entry, (int, float)): return [str(entry)]
    if not isinstance(entry, dict): return [str(entry)]
    entry_type = entry.get('type') or 'entries'
    if entry_type in ('entries', 'section', 'inset', 'insetReadaloud'):
        return _named_blocks(entry)
    if entry_type == 'list':
        return [_list_block(entry)]
    if entry_type == 'table':
        return [_table_block(entry)]
    if entry_type in ('item', 'itemSub', 'itemSpell'):
        return [_item_line(entry)]
    if entry_type == 'quote':
        return [_quote_block(entry)]
    if entry_type in ('divider', 'hr'):
        return []
    #Types that do not occur in spell data: degrade to whatever structure they carry.
    if 'entries' in entry: return _named_blocks(entry)
    if 'items' in entry: return [_list_block(entry)]
    return []

def _named_blocks(entry):
    """An `entries`-style block with an optional `name` header."""
    name = _rendered_name(entry.get('name'))
    inner = render_entries(entry.get('entries'))
    if name:
        return [f"{name}:\n{inner}" if inner else f"{name}:"]
    return [inner] if inner else []

def _inline(entry):
    """Render an entry to a single line (list items, table cells, attributions)."""
    if entry is None: return ''
    if isinstance(entry, str): return strip_tags(entry)
    if isinstance(entry, (int, float)): return str(entry)
    if isinstance(entry, list): return _inline_join(entry)
    if not isinstance(entry, dict): return str(entry)
    entry_type = entry.get('type') or 'entries'
    if entry_type in ('entries', 'section', 'inset', 'insetReadaloud'):
        name = _rendered_name(entry.get('name'))
        inner = _inline_join(entry.get('entries'))
        if name: return f"{name}: {inner}" if inner else name
        return inner
    if entry_type == 'list':
        return '; '.join(part for part in (_inline(item) for item in entry.get('items') or []) if part)
    if entry_type in ('item', 'itemSub', 'itemSpell'):
        return _item_line(entry)
    if entry_type == 'quote':
        return _inline_join(entry.get('entries'))
    if entry_type == 'table':
        return _table_block(entry)
    if 'entries' in entry: return _inline(entry['entries'])
    return ''

def _inline_join(entries):
    if isinstance(entries, str): entries = [entries]
    return ' '.join(part for part in (_inline(entry) for entry in entries or []) if part)

def _rendered_name(value):
    """Render a display name (entry name, list title, table column label).

    5e.tools renders these through the full entry renderer, so they can carry
    inline tags; plain text gets the same stripping."""
    if value is None: return ''
    if isinstance(value, str): return strip_tags(value)
    return _inline(value)

def _item_line(entry):
    name = _rendered_name(entry.get('name'))
    inner = _inline_join(entry.get('entries'))
    if name: return f"{name}: {inner}" if inner else name
    return inner

def _list_block(entry):
    items = entry.get('items') or []
    style = entry.get('style') or ''
    #the site's CSS gives every 'list-hang*' token list-style:none (hanging
    #indent, no bullets), so hanging lists become plain 'Name: text' lines
    is_hang = any(token.startswith('list-hang') for token in style.split())
    lines = []
    name = _rendered_name(entry.get('name'))
    if name: lines.append(f"{name}:")
    for item in items:
        line = _inline(item)
        if line: lines.append(line)
    if not lines: return ''
    if is_hang: return '\n'.join(lines)
    return '\n'.join(f'- {line}' for line in lines)

def _quote_block(entry):
    lines = []
    inner = render_entries(entry.get('entries'))
    if inner:
        if not entry.get('skipMarks'):
            inner = f'\u201c{inner}\u201d' #the site wraps quotes in curly quotes
        lines.append(inner)
    attribution = []
    if entry.get('by'): attribution.append(_inline(entry['by']))
    if entry.get('from'): attribution.append(_inline(entry['from']))
    if attribution:
        lines.append('\u2014 ' + ', '.join(attribution))
    return '\n'.join(lines)

def _roll_text(roll):
    """A table cell's `roll` object, as _renderTable renders it (the site's
    infinite-result marker never occurs in spell data)."""
    if not isinstance(roll, dict): return _inline(roll)
    exact = roll.get('exact')
    if exact is not None:
        text = str(exact)
        return text.zfill(2) if roll.get('pad') else text
    minimum = roll.get('displayMin', roll.get('min'))
    maximum = roll.get('displayMax', roll.get('max'))
    if maximum is None:
        return f"{minimum}+" if minimum is not None else ''
    if roll.get('pad'):
        return f"{str(minimum).zfill(2)}-{str(maximum).zfill(2)}"
    return f'{minimum}-{maximum}'

def _cell_text(cell):
    if isinstance(cell, dict):
        if cell.get('type') == 'cellHeader': return _inline(cell.get('entry'))
        if 'roll' in cell:
            #upstream prefers the cell's entry text over its roll value when both exist
            if cell.get('entry') is not None: return _inline(cell['entry'])
            return _roll_text(cell['roll'])
        if 'entry' in cell: return _inline(cell['entry'])
        return _inline(cell)
    return _inline(cell)

def _table_block(entry):
    lines = []
    caption = entry.get('caption')
    if caption: lines.append(_rendered_name(caption))
    col_labels = entry.get('colLabels') or []
    for row in entry.get('rows') or []:
        cells = row.get('row') if isinstance(row, dict) and row.get('type') == 'row' else row
        if not isinstance(cells, list): cells = [cells]
        parts = []
        for index, cell in enumerate(cells):
            value = _cell_text(cell)
            if not value: continue
            label = _rendered_name(col_labels[index]) if index < len(col_labels) else None
            parts.append(f'{label}: {value}' if label else value)
        if parts: lines.append(', '.join(parts))
    return '\n'.join(lines)
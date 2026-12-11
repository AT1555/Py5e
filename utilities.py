from crashlog import write_crash

def parse_mods(modsstring, validkeys, source):
    #parse a 'KEY:VAL, KEY:VAL' MODS string into [[KEY, int(VAL)], ...], the format used by
    #Equipment and Feature. Entries whose key is not in validkeys are dropped: applying them
    #would raise KeyError in enable()/disable() and crash sheet load. The drop is recorded in
    #the crashlog so a typo stays diagnosable instead of failing silently.
    if modsstring.strip()=='': return []
    mods=[mod.strip().split(':') for mod in modsstring.split(',')]
    for mod in mods: mod[1]=int(mod[1])
    bad=[mod[0] for mod in mods if mod[0] not in validkeys]
    if len(bad)>0:
        write_crash(f'{source} - skipped unknown MODS key(s): {bad}', None, None)
        mods=[mod for mod in mods if mod[0] in validkeys]
    return mods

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

def parse_color(value, default):
    #'r,g,b' value -> [r,g,b]; anything malformed (non-integer, wrong component count, outside
    #0-255) keeps the default, so a hand-edited or truncated COLOR/FONTCOLOR line degrades to
    #the standard colors instead of crashing the load or emitting an invalid hex. The default
    #comes back as a fresh list, so the caller's list is never aliased into the result.
    try: components=[int(i) for i in value.split(',')]
    except ValueError: return list(default)
    return components if len(components)==3 and all(0<=i<=255 for i in components) else list(default)

def escape_text(text):
    #the .5e save format stores each TEXT value on a single line, so newlines are written as backslashes
    return text.replace('\n','\\')

def unescape_text(text):
    #reverse of escape_text: turn the stored backslash-newlines back into real line breaks for display
    return text.replace('\\','\n')
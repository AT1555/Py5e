#Derive the session's color scheme from a sheet's two chosen colors.
#build_palette() takes the background and font colors stored on a Character
#(the sheet's color/fontcolor fields, whatever file format they came from) and
#returns a dict of named
#[r,g,b] roles (window, surface, button, ...); build_stylesheet() turns that
#dict into one Qt stylesheet string, applied app-wide when the character
#session opens. Shades are derived in HSV space - hue and saturation kept,
#value scaled - so any base color (dark, light, or saturated) yields a
#coherent family. The chosen font color is used exactly as stored - the
#user's choice wins even at low contrast - and is replaced only when it is
#identical to the background color (which would make the text invisible),
#in which case a readable color is substituted. Pure Python (stdlib colorsys,
#no Qt), so the math is unit-testable headless.
import colorsys

from utilities import rgb2hex

#the border is the one role guaranteed to stay visible whatever the sheet's
#colors: it darkens on light bases and flips to lighten on dark ones (Win11
#dark mode outlines controls in lighter gray), and it must contrast enough
#with the window to outline structure - quiet, never competing with text
_BORDER_DARKEN=0.76
_BORDER_FLOOR=1.5


def _clamp8(value):
    #round to the nearest 8-bit channel value; the HSV math can overshoot 0-255
    return max(0, min(255, int(round(value))))


def _rgb_to_hsv(rgb):
    #[r,g,b] (0-255) -> (h, s, v), each in [0,1]
    h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    return h, s, v


def _hsv_to_rgb(h, s, v):
    #(h, s, v) in [0,1] -> [r,g,b] (0-255), clamped
    r, g, b = colorsys.hsv_to_rgb(max(0.0, min(1.0, h)), max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return [_clamp8(r * 255), _clamp8(g * 255), _clamp8(b * 255)]


def _shade(rgb, value_scale=1.0, saturation_scale=1.0):
    #one HSV component scaled, the others kept: the workhorse for every derived shade
    h, s, v = _rgb_to_hsv(rgb)
    return _hsv_to_rgb(h, s * saturation_scale, v * value_scale)


def _relative_luminance(rgb):
    #WCAG relative luminance (the sRGB channel formula): 0.0 black to 1.0 white
    def channel(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2])


def _contrast_ratio(luminance1, luminance2):
    #WCAG contrast ratio of two relative luminances: 1.0 (identical) to 21.0 (black/white)
    lighter, darker = max(luminance1, luminance2), min(luminance1, luminance2)
    return (lighter + 0.05) / (darker + 0.05)


def _step_toward(text, target, bg_lum, min_ratio):
    #blend text toward target five percent of the way per step; return the first
    #candidate that clears the contrast bar against bg_lum, or None when no step does
    for step in range(1, 21):
        fraction = step / 20.0
        candidate = [_clamp8(text[i] + (target[i] - text[i]) * fraction) for i in range(3)]
        if _contrast_ratio(_relative_luminance(candidate), bg_lum) >= min_ratio:
            return candidate
    return None


def _ensure_contrast(text, backgrounds, min_ratio=3.0):
    #return a copy of text, stepped toward white or black just far enough to
    #clear min_ratio contrast against every background. build_palette() only
    #calls this for the one case it cannot honor as chosen - a font identical
    #to the background, which would be invisible - substituting the nearest
    #readable color; 3:1 is the WCAG large-text floor, legible without forcing
    #maximum-contrast black or white. The sweep repeats until a whole pass
    #changes nothing: an adjustment made for one background can, in principle,
    #drop the contrast for another, so a single pass would only guarantee the
    #last background it happened to check. The pass count is bounded, so a
    #pathological input cannot loop forever.
    text = list(text)
    for _ in range(len(backgrounds) * 2 + 1):
        stable = True
        text_lum = _relative_luminance(text)
        for bg in backgrounds:
            bg_lum = _relative_luminance(bg)
            if _contrast_ratio(text_lum, bg_lum) >= min_ratio:
                continue
            #move away from this background: lighten when it is darker than the
            #text, darken when it is lighter; on an exact tie go whichever way has room.
            #If even the extreme of that direction cannot clear the bar - pure white
            #text on a light background can never reach 3:1, for instance - the
            #adjustment flips to the opposite side
            if bg_lum < text_lum:
                up = True
            elif bg_lum > text_lum:
                up = False
            else:
                up = text_lum <= 0.5
            target = [255, 255, 255] if up else [0, 0, 0]
            adjusted = _step_toward(text, target, bg_lum, min_ratio)
            if adjusted is None:  # the extreme cannot clear the bar: try the other side
                target = [0, 0, 0] if up else [255, 255, 255]
                adjusted = _step_toward(text, target, bg_lum, min_ratio)
            if adjusted is None:  # neither side clears it (unreachable for valid inputs): take the extreme
                adjusted = list(target)
            text = adjusted
            text_lum = _relative_luminance(text)
            stable = False
        if stable:
            break
    return text


def _derive_border(bg, darken_scale=_BORDER_DARKEN, min_ratio=_BORDER_FLOOR):
    #Win11-style border direction: darker than the background on light bases,
    #lighter on dark ones. Try the darkening first, then verify it clears the
    #visibility floor against the window: on dark bases no darkening can (black
    #on near-black never reaches the floor), so the verification flips the
    #direction and lightens by the mirrored scale instead. If even the mirror
    #falls short - a saturated dark base compresses against its own window -
    #step toward white until the floor is met. The hue stays the background's
    #in both directions, so the border keeps its place in the shade family.
    bg_lum = _relative_luminance(bg)
    border = _shade(bg, value_scale=darken_scale, saturation_scale=1.2)
    if _contrast_ratio(_relative_luminance(border), bg_lum) >= min_ratio:
        return border
    border = _shade(bg, value_scale=1 / darken_scale, saturation_scale=1.2)
    if _contrast_ratio(_relative_luminance(border), bg_lum) >= min_ratio:
        return border
    adjusted = _step_toward(border, [255, 255, 255], bg_lum, min_ratio)
    return adjusted if adjusted is not None else [255, 255, 255]


def readable_text(bg):
    #black or white, whichever contrasts better against bg - for surfaces whose
    #label sits directly on a picked color (the color dialog's swatch buttons)
    bg_lum = _relative_luminance(bg)
    return [255, 255, 255] if _contrast_ratio(1.0, bg_lum) >= _contrast_ratio(bg_lum, 0.0) else [0, 0, 0]


def build_palette(bg, font):
    #the two sheet colors -> the ten named roles build_stylesheet() consumes.
    #Every shade keeps the base hue and scales value (and, for the border and
    #the highlight, saturation a little) in HSV space, so the family stays
    #coherent for any input. The scales are spaced apart deliberately: button
    #and border sit far enough from the window, and the input fill far enough
    #above it, that adjacent elements stay distinguishable instead of blending
    #together - value scaling is multiplicative, so the spacing matters most
    #on light sheets, where dark sheets compress every shade toward the base.
    #The border is the one shade without a fixed direction: _derive_border()
    #puts it on the visible side of the background (Win11-style) and guarantees
    #it clears the visibility floor.
    bg = [_clamp8(c) for c in bg]
    font = [_clamp8(c) for c in font]
    window = list(bg)
    button = _shade(bg, value_scale=0.88)
    border = _derive_border(bg)
    #the font color is kept exactly as chosen - the user's choice wins, even at
    #low contrast. The single exception is a font identical to the background,
    #which would be invisible: that case is replaced with a readable color
    text = _ensure_contrast(font, [window, button]) if font == window else list(font)
    return {
        'window': window,
        'surface': _shade(bg, value_scale=1.05),
        'button': button,
        'button_hover': _shade(bg, value_scale=1.10),
        'button_pressed': _shade(bg, value_scale=0.76),
        'border': border,
        'text': text,
        'muted_text': [(font[i] + border[i]) // 2 for i in range(3)],
        'highlight': _shade(bg, saturation_scale=1.4),
        'base': _shade(bg, value_scale=1.20),
    }


def build_stylesheet(palette, glyphs=None, scale=1.0):
    #the palette -> one Qt stylesheet string. Type selectors cover every widget
    #in the session (tabs, scroll areas, spin boxes, text edits, menus,
    #tooltips, scrollbars) plus all dialogs and popups, because the string is
    #applied app-wide; no widget needs an objectName or a per-widget rule. The
    #separator rule targets HLine/VLine frames by their enum values - Qt only
    #matches the quoted numeric form - and paints the line from `color`, the
    #property QStyleSheetStyle actually uses for frame lines. The button padding
    #is deliberately modest and symmetric: the square +/-/? icon buttons are
    #sized setFixedWidth(height), so horizontal padding beyond the vertical
    #would squeeze that fixed width and clip the glyph.
    #
    #glyphs is the {'up','down','check'} png path dict from gui/glyphs.glyph_paths().
    #Styling a subcontrol's background - or the checkbox indicator itself - makes
    #Qt drop the style's native artwork for it, and that artwork cannot be
    #recolored (it ignores QPalette and the color property), so the themed sheet
    #supplies its own glyphs through the image property. Without glyphs the
    #subcontrol rules are omitted entirely and the spin/combo buttons and
    #checkbox indicators stay native - their arrows and checkmarks keep
    #rendering, they just cannot be themed.
    #
    #scale tracks the sheet's font size (apply_theme passes fontsize/9, the same
    #heuristic the window resize uses): without it the fixed 16px spin buttons,
    #13px checkbox indicators, 14px scrollbars, and paddings would stay
    #default-size while everything around them grows with the font. Layout
    #dimensions scale; hairline rules (1px borders, the menu separator) stay
    #1px - a hairline is meant to stay thin.
    def px(value):
        return f'{max(1, round(value * scale))}px'
    hexes = {role: rgb2hex(color) for role, color in palette.items()}
    if glyphs:
        spin_buttons = f"""
QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {hexes['button']};
    width: {px(16)};
}}
QSpinBox::up-button {{
    image: url("{glyphs['up']}");
}}
QSpinBox::down-button {{
    image: url("{glyphs['down']}");
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {hexes['button_hover']};
}}
"""
        combo_dropdown = f"""
QComboBox::drop-down {{
    background-color: {hexes['button']};
    border-left: 1px solid {hexes['border']};
    image: url("{glyphs['down']}");
}}
"""
        #the indicator gets the base fill so it matches every other input field;
        #left to palette derivation its outline and checkmark are themed, but
        #the fill comes out as the window color instead. Styling the indicator
        #drops the native checkmark, hence the glyph.
        checkbox_indicator = f"""
QCheckBox::indicator {{
    width: {px(13)};
    height: {px(13)};
    border: 1px solid {hexes['border']};
    background-color: {hexes['base']};
}}
QCheckBox::indicator:checked {{
    image: url("{glyphs['check']}");
}}
QCheckBox::indicator:disabled {{
    border-color: {hexes['muted_text']};
}}
"""
    else:
        spin_buttons = ''
        combo_dropdown = ''
        checkbox_indicator = ''
    return f"""
QWidget {{
    background-color: {hexes['window']};
    color: {hexes['text']};
}}

QMainWindow, QDialog {{
    background-color: {hexes['window']};
}}

QPushButton {{
    background-color: {hexes['button']};
    color: {hexes['text']};
    border: 1px solid {hexes['border']};
    border-radius: {px(4)};
    padding: {px(3)} {px(3)};
}}
QPushButton:hover {{
    background-color: {hexes['button_hover']};
}}
QPushButton:pressed, QPushButton:checked {{
    background-color: {hexes['button_pressed']};
}}
QPushButton:disabled {{
    color: {hexes['muted_text']};
}}

QTabWidget::pane {{
    border: 1px solid {hexes['border']};
}}
QTabBar::tab {{
    background-color: {hexes['button']};
    color: {hexes['text']};
    border: 1px solid {hexes['border']};
    padding: {px(4)} {px(10)};
}}
QTabBar::tab:selected {{
    background-color: {hexes['highlight']};
}}
QTabBar::tab:hover:!selected {{
    background-color: {hexes['button_hover']};
}}

QLineEdit, QSpinBox, QTextEdit {{
    background-color: {hexes['base']};
    color: {hexes['text']};
    border: 1px solid {hexes['border']};
    selection-background-color: {hexes['highlight']};
    selection-color: {hexes['text']};
}}
QLineEdit:disabled, QSpinBox:disabled, QTextEdit:disabled {{
    color: {hexes['muted_text']};
}}
{spin_buttons}
QComboBox {{
    background-color: {hexes['base']};
    color: {hexes['text']};
    border: 1px solid {hexes['border']};
}}
{combo_dropdown}
QComboBox QAbstractItemView {{
    background-color: {hexes['base']};
    color: {hexes['text']};
    border: 1px solid {hexes['border']};
    selection-background-color: {hexes['highlight']};
    selection-color: {hexes['text']};
}}
{checkbox_indicator}
QMenuBar {{
    background-color: {hexes['window']};
    color: {hexes['text']};
}}
QMenuBar::item:selected {{
    background-color: {hexes['highlight']};
}}
QMenu {{
    background-color: {hexes['window']};
    color: {hexes['text']};
    border: 1px solid {hexes['border']};
}}
QMenu::item:selected {{
    background-color: {hexes['highlight']};
}}
QMenu::separator {{
    height: 1px;
    background-color: {hexes['border']};
}}

QToolTip {{
    background-color: {hexes['surface']};
    color: {hexes['text']};
    border: 1px solid {hexes['border']};
}}

QFrame[frameShape="4"], QFrame[frameShape="5"] {{
    color: {hexes['border']};
}}

QScrollBar:vertical {{
    background-color: {hexes['window']};
    width: {px(14)};
}}
QScrollBar::handle:vertical {{
    background-color: {hexes['button']};
    border-radius: {px(6)};
    min-height: {px(24)};
}}
QScrollBar::handle:vertical:hover {{
    background-color: {hexes['button_hover']};
}}
QScrollBar:horizontal {{
    background-color: {hexes['window']};
    height: {px(14)};
}}
QScrollBar::handle:horizontal {{
    background-color: {hexes['button']};
    border-radius: {px(6)};
    min-width: {px(24)};
}}
QScrollBar::handle:horizontal:hover {{
    background-color: {hexes['button_hover']};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: none;
}}
"""

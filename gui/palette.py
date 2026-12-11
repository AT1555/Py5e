#Derive the session's color scheme from a sheet's two chosen colors.
#build_palette() takes the background and font colors stored on a Character
#(the COLOR/FONTCOLOR lines of the .5e file) and returns a dict of named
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
    #maximum-contrast black or white.
    text = list(text)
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
    return text


def readable_text(bg):
    #black or white, whichever contrasts better against bg - for surfaces whose
    #label sits directly on a picked color (the color dialog's swatch buttons)
    bg_lum = _relative_luminance(bg)
    return [255, 255, 255] if _contrast_ratio(1.0, bg_lum) >= _contrast_ratio(bg_lum, 0.0) else [0, 0, 0]


def build_palette(bg, font):
    #the two sheet colors -> the ten named roles build_stylesheet() consumes.
    #Every shade keeps the base hue and scales value (and, for the border and
    #the highlight, saturation a little) in HSV space, so the family stays
    #coherent for any input.
    bg = [_clamp8(c) for c in bg]
    font = [_clamp8(c) for c in font]
    window = list(bg)
    button = _shade(bg, value_scale=0.92)
    border = _shade(bg, value_scale=0.75, saturation_scale=1.2)
    #the font color is kept exactly as chosen - the user's choice wins, even at
    #low contrast. The single exception is a font identical to the background,
    #which would be invisible: that case is replaced with a readable color
    text = _ensure_contrast(font, [window, button]) if font == window else list(font)
    return {
        'window': window,
        'surface': _shade(bg, value_scale=1.05),
        'button': button,
        'button_hover': _shade(bg, value_scale=1.10),
        'button_pressed': _shade(bg, value_scale=0.80),
        'border': border,
        'text': text,
        'muted_text': [(font[i] + border[i]) // 2 for i in range(3)],
        'highlight': _shade(bg, saturation_scale=1.4),
        'base': _shade(bg, value_scale=1.15),
    }


def build_stylesheet(palette, arrows=None):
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
    #arrows is the {'up','down'} png path dict from gui/arrows.arrow_paths().
    #Styling a subcontrol's background makes Qt drop the style's native arrow
    #for it, and that native arrow cannot be recolored (it ignores QPalette and
    #the color property), so the themed sheet supplies its own glyphs through
    #the image property. Without arrows the subcontrol rules are omitted
    #entirely and the spin/combo buttons stay native - their arrows keep
    #rendering, they just cannot be themed.
    hexes = {role: rgb2hex(color) for role, color in palette.items()}
    if arrows:
        spin_buttons = f"""
QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {hexes['button']};
    width: 16px;
}}
QSpinBox::up-button {{
    image: url("{arrows['up']}");
}}
QSpinBox::down-button {{
    image: url("{arrows['down']}");
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {hexes['button_hover']};
}}
"""
        combo_dropdown = f"""
QComboBox::drop-down {{
    background-color: {hexes['button']};
    border-left: 1px solid {hexes['border']};
    image: url("{arrows['down']}");
}}
"""
    else:
        spin_buttons = ''
        combo_dropdown = ''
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
    border-radius: 4px;
    padding: 3px 3px;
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
    padding: 4px 10px;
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
    width: 14px;
}}
QScrollBar::handle:vertical {{
    background-color: {hexes['button']};
    border-radius: 6px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {hexes['button_hover']};
}}
QScrollBar:horizontal {{
    background-color: {hexes['window']};
    height: 14px;
}}
QScrollBar::handle:horizontal {{
    background-color: {hexes['button']};
    border-radius: 6px;
    min-width: 24px;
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

"""Tests for gui/palette.py: shade derivation, the font-color rule, and stylesheet generation.

build_palette/build_stylesheet are pure functions (no Qt), so everything here
runs headless. The golden values pin the default (cream/black) and bundled-sheet
palettes against regressions; the structural tests pin the contracts that matter
for any input: in-range outputs, luminance ordering of the shades, and the rule
that the chosen font color is kept exactly as-is unless it is identical to the
background color (the one case that would be invisible).
"""
from gui.palette import build_palette, build_stylesheet, readable_text, _contrast_ratio, _ensure_contrast, _relative_luminance
from utilities import rgb2hex

DEFAULT_BG = [236, 230, 220]
DEFAULT_FONT = [0, 0, 0]

ROLES = ['window', 'surface', 'button', 'button_hover', 'button_pressed',
         'border', 'text', 'muted_text', 'highlight', 'base']

# background/font pairs swept by the structural tests: light, dark, saturated,
# and the degenerate same-color case
BASE_COLORS = [DEFAULT_BG, [210, 215, 220], [10, 20, 30], [128, 128, 128],
               [255, 0, 0], [0, 0, 0], [255, 255, 255]]
FONT_COLORS = [DEFAULT_FONT, [50, 0, 100], [200, 100, 50], [255, 255, 255],
               [128, 128, 128], [0, 0, 0]]


def ratio(text, bg):
    return _contrast_ratio(_relative_luminance(text), _relative_luminance(bg))


def test_build_palette_returns_every_role_in_range():
    for bg in BASE_COLORS:
        for font in FONT_COLORS:
            palette = build_palette(bg, font)
            assert sorted(palette.keys()) == sorted(ROLES)
            for role in ROLES:
                color = palette[role]
                assert isinstance(color, list) and len(color) == 3
                for channel in color:
                    assert isinstance(channel, int) and 0 <= channel <= 255


def test_build_palette_does_not_mutate_its_inputs():
    bg, font = list(DEFAULT_BG), list(DEFAULT_FONT)
    build_palette(bg, font)
    assert bg == DEFAULT_BG
    assert font == DEFAULT_FONT


def test_default_palette_golden_values():
    # pins the whole default (cream/black) scheme; the window role is the base
    # color exactly as stored, and every other role is a deterministic HSV
    # derivation of it
    palette = build_palette(DEFAULT_BG, DEFAULT_FONT)
    expected = {
        'window': '#ece6dc',
        'surface': '#f8f2e7',
        'button': '#d0cac2',
        'button_hover': '#fff9ee',
        'button_pressed': '#b3afa7',
        'border': '#b3aea5',
        'text': '#000000',
        'muted_text': '#595752',
        'highlight': '#ece4d6',
        'base': '#fff9ee',
    }
    assert {role: rgb2hex(color) for role, color in palette.items()} == expected


def test_bundled_sheet_palette_golden_values():
    # TestCharacter_legacy.5e's colors (COLOR=210,215,220 / FONTCOLOR=50,0,100): the
    # dark purple font is readable on the light blue-gray base, so it is kept
    # exactly as stored
    palette = build_palette([210, 215, 220], [50, 0, 100])
    assert rgb2hex(palette['window']) == '#d2d7dc'
    assert rgb2hex(palette['text']) == '#320064'
    assert rgb2hex(palette['border']) == '#9ea3a7'


def test_shades_order_by_luminance_on_mid_tones():
    # on a mid-tone base (nothing clips at the extremes) the value scales must
    # produce a strict dark-to-light family: border, pressed, button, window,
    # surface, hover, base
    palette = build_palette([210, 215, 220], DEFAULT_FONT)
    order = ['border', 'button_pressed', 'button', 'window', 'surface', 'button_hover', 'base']
    lums = [_relative_luminance(palette[role]) for role in order]
    assert lums == sorted(lums)
    assert all(a < b for a, b in zip(lums, lums[1:], strict=False))  # strict on mid tones (lums is one longer: the last has no successor)


def test_font_is_kept_unless_it_equals_the_background():
    # the softened safeguard: the chosen font color is kept exactly as-is, even
    # at low contrast - the user's choice wins. The single exception is a font
    # identical to the background, which would be invisible: that case is
    # replaced with a readable color
    for bg in BASE_COLORS:
        for font in FONT_COLORS:
            palette = build_palette(bg, font)
            if font == bg:
                assert palette['text'] != font  # replaced, not invisible
                assert ratio(palette['text'], palette['window']) >= 3.0
            else:
                assert palette['text'] == font  # kept exactly as chosen


def test_low_contrast_but_distinct_font_is_still_kept():
    # the headline softening: a font that is merely hard to read (white on a
    # light background, or a shade a breath away from it) is no longer adjusted,
    # as long as it is not exactly the background color
    assert build_palette(DEFAULT_BG, [255, 255, 255])['text'] == [255, 255, 255]
    assert build_palette([210, 215, 220], [205, 210, 215])['text'] == [205, 210, 215]


def test_exact_background_match_is_replaced_with_a_readable_color():
    # same-color sheets (white on white, black on black, gray on gray): the text
    # role changes and ends up readable, stepping only as far as needed
    for color in ([0, 0, 0], [255, 255, 255], [128, 128, 128]):
        palette = build_palette(color, color)
        assert palette['text'] != color
        assert ratio(palette['text'], palette['window']) >= 3.0


def test_ensure_contrast_guarantees_every_background_not_just_the_last():
    # the sweep's guarantee is "clears min_ratio against ALL the backgrounds",
    # independent of their order - not merely the last one it happened to
    # check. Feasible sets only: a background family no color could clear
    # against every member at once has no solution and is out of scope.
    families = [
        [[236, 230, 220], [210, 215, 220], [177, 172, 163]],  # light shades
        [[10, 20, 30], [5, 10, 15], [2, 4, 6]],  # dark shades
    ]
    for backgrounds in families:
        for start in ([0, 0, 0], [255, 255, 255], [128, 128, 128]):
            for order in (backgrounds, backgrounds[::-1]):
                text = _ensure_contrast(start, order)
                for bg in order:
                    assert ratio(text, bg) >= 3.0


def test_muted_text_blends_font_toward_border():
    palette = build_palette([10, 20, 30], [200, 100, 50])
    font, border, muted = [200, 100, 50], palette['border'], palette['muted_text']
    assert muted == [(font[i] + border[i]) // 2 for i in range(3)]


def test_border_sits_on_the_visible_side_of_the_background():
    #Win11-style direction: borders darken on light bases and flip to lighten
    #on dark ones, so structure stays visible whatever the sheet's colors
    light = build_palette([236, 230, 220], DEFAULT_FONT)
    dark = build_palette([10, 20, 30], [200, 100, 50])
    assert _relative_luminance(light['border']) < _relative_luminance(light['window'])
    assert _relative_luminance(dark['border']) > _relative_luminance(dark['window'])


def test_border_clears_the_visibility_floor_on_every_base():
    #the floor guarantee: whatever the background - including pure black, where
    #neither shading direction works on its own - the border contrasts enough
    #with the window to outline structure
    for bg in BASE_COLORS:
        palette = build_palette(bg, DEFAULT_FONT)
        assert ratio(palette['border'], palette['window']) >= 1.5, f'border invisible on {bg}'


def test_readable_text_picks_the_contrasting_extreme():
    assert readable_text([0, 0, 0]) == [255, 255, 255]
    assert readable_text([255, 255, 255]) == [0, 0, 0]
    assert readable_text([128, 128, 128]) in ([0, 0, 0], [255, 255, 255])


def test_stylesheet_contains_every_role_hex():
    palette = build_palette(DEFAULT_BG, DEFAULT_FONT)
    sheet = build_stylesheet(palette)
    for color in palette.values():
        assert rgb2hex(color) in sheet


def test_stylesheet_contains_the_expected_selectors():
    sheet = build_stylesheet(build_palette(DEFAULT_BG, DEFAULT_FONT))
    for selector in ['QWidget', 'QPushButton', 'QPushButton:hover', 'QTabBar::tab',
                     'QTabWidget::pane', 'QLineEdit', 'QSpinBox', 'QTextEdit',
                     'QMenu', 'QMenuBar', 'QToolTip', 'QScrollBar::handle',
                     'QFrame[frameShape="4"]', 'QFrame[frameShape="5"]']:
        assert selector in sheet


def test_stylesheet_reflects_custom_colors():
    sheet = build_stylesheet(build_palette([10, 20, 30], [200, 100, 50]))
    assert '#0a141e' in sheet  # the window role is the base color as stored
    assert '#c86432' in sheet  # the readable font, kept as stored

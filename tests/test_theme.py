"""Tests for session theming: the app-level stylesheet derived from the sheet's colors.

apply_theme() runs from MainWindow.__init__, so every test that builds or loads a
character themes the shared QApplication. The autouse fixture clears the stylesheet
after each test so a themed session cannot leak into the next test's windows.
"""
import os
import pytest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QFrame, QPushButton, QSpinBox

from gui.glyphs import glyph_paths
from gui.main_window import ColorDialog, DisplayDialog, apply_theme
from gui.palette import build_palette, build_stylesheet
from utilities import rgb2hex


@pytest.fixture(autouse=True)
def reset_stylesheet(qapp):
    yield
    QApplication.instance().setStyleSheet('')


def test_loaded_sheet_themes_the_session(loaded_character, qapp):
    #TestCharacter_legacy.5e carries COLOR=210,215,220 / FONTCOLOR=50,0,100, and the
    #MainWindow built during its load applied the derived theme app-wide
    sheet = qapp.styleSheet()
    assert sheet != ''
    palette = build_palette(loaded_character.color, loaded_character.fontcolor)
    for color in palette.values():
        assert rgb2hex(color) in sheet
    assert rgb2hex([210, 215, 220]) in sheet  # the window role is the base color as stored


def test_new_character_themes_with_default_colors(character, qapp):
    character.show()  # builds the MainWindow, which applies the theme
    sheet = qapp.styleSheet()
    assert rgb2hex([236, 230, 220]) in sheet  # the default cream background
    assert rgb2hex([0, 0, 0]) in sheet


def test_apply_theme_follows_color_changes(loaded_character, qapp):
    c = loaded_character
    c.color = [10, 20, 30]
    c.fontcolor = [200, 100, 50]
    apply_theme(c)
    sheet = qapp.styleSheet()
    for color in build_palette([10, 20, 30], [200, 100, 50]).values():
        assert rgb2hex(color) in sheet


def test_color_dialog_commits_picks_and_marks_dirty(loaded_character, qapp):
    c = loaded_character
    dialog = ColorDialog(c)
    dialog.background = [1, 2, 3]  # simulate a picker result without opening the modal
    dialog.fontcolor = [250, 251, 252]
    dialog.get_data()
    assert c.color == [1, 2, 3]
    assert c.fontcolor == [250, 251, 252]
    assert rgb2hex([1, 2, 3]) in qapp.styleSheet()  # the session repainted immediately
    assert c.gui.is_clean is False  # colors are saved data: the sheet is dirty now


def test_color_dialog_keeps_picks_until_accepted(loaded_character):
    # the dialog holds its picks; nothing reaches the character until get_data()
    # runs (which MainWindow only calls after the dialog is accepted)
    c = loaded_character
    dialog = ColorDialog(c)
    dialog.background = [1, 2, 3]
    assert c.color != [1, 2, 3]
    assert c.gui.is_clean is True  # loading left the sheet clean


def test_display_menu_has_colors_action(loaded_character):
    # the Colors action lives in the Display menu (moved out of Edit; Font...
    # went further still, into the Display Options dialog); the scan covers
    # every menu, so the test keeps pinning its presence wherever it lives
    gui = loaded_character.gui
    actions = [a for menu in gui.menuBar().actions() for a in menu.menu().actions()]
    assert any(a.text() == 'Colors...' for a in actions)


def test_stylesheet_actually_paints_widgets(qapp):
    # end-to-end: the generated stylesheet must reach real widgets - a button
    # takes the derived button color, and an HLine separator the derived border
    # color (frame lines are painted from the `color` property)
    palette = build_palette([10, 20, 30], [200, 100, 50])
    qapp.setStyleSheet(build_stylesheet(palette))
    button = QPushButton('')
    button.resize(80, 40)
    img = button.grab().toImage()
    assert img.pixelColor(40, 20).name() == rgb2hex(palette['button'])
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setFrameShadow(QFrame.Plain)
    line.resize(80, 10)
    img = line.grab().toImage()
    assert img.pixelColor(40, 5).name() == rgb2hex(palette['border'])


def test_square_icon_button_glyph_is_not_clipped(qapp):
    # regression: the +/- and ballot-box icon buttons are made square with
    # setFixedWidth(sizeHint().height()); when horizontal padding squeezed that
    # fixed width, the glyph was clipped to a sliver (it once rendered as ~20% of
    # itself). Render a '+' button at natural width (glyph fully visible) and
    # square, and require the square one to keep most of the glyph.
    qapp.setStyleSheet(build_stylesheet(build_palette([236, 230, 220], [0, 0, 0])))

    def glyph_pixels(button):
        img = button.grab().toImage()
        count = 0
        for x in range(img.width()):
            for y in range(img.height()):
                col = img.pixelColor(x, y)
                if col.red() < 100 and col.green() < 100 and col.blue() < 100:
                    count += 1
        return count

    natural = QPushButton('+')
    natural.resize(natural.sizeHint())
    reference = glyph_pixels(natural)

    square = QPushButton('+')
    square.setFixedWidth(square.sizeHint().height())  # exactly the icon buttons' sizing
    square.resize(square.width(), square.sizeHint().height())
    clipped = glyph_pixels(square)

    assert reference > 0
    assert clipped >= reference * 0.6  # the glyph survives the square sizing


def _arrow_pixels(img, text, x, y, w, h, tolerance=60):
    # pixels close to the font color: the arrow glyph itself (the antialias
    # tails blend toward the button background and fall outside the tolerance)
    count = 0
    for py in range(y, y + h):
        for px in range(x, x + w):
            col = img.pixelColor(px, py)
            if (abs(col.red() - text[0]) <= tolerance
                    and abs(col.green() - text[1]) <= tolerance
                    and abs(col.blue() - text[2]) <= tolerance):
                count += 1
    return count


def test_spinbox_and_combo_buttons_show_arrow_glyphs(qapp):
    # regression: styling a subcontrol's background makes Qt drop the style's
    # native up/down arrows, and the native arrows cannot be recolored (they
    # ignore QPalette and the stylesheet color property) - the quantity spin
    # boxes' +/- arrows once vanished entirely, and stayed invisible on dark
    # sheets. The theme ships its own arrow images instead; a light and a dark
    # sheet must both show glyph pixels on the spin box buttons and the combo
    # box drop-down.
    for bg, font in [([236, 230, 220], [0, 0, 0]), ([10, 20, 30], [200, 100, 50])]:
        palette = build_palette(bg, font)
        qapp.setStyleSheet(build_stylesheet(palette, glyph_paths(palette['text'])))
        text = palette['text']

        box = QSpinBox()
        box.setRange(-2147483648, 2147483647)  # the quantity spin boxes' signed range
        box.setValue(3)
        box.setFixedWidth(box.sizeHint().height() * 5)  # ItemWidget.quantity sizing
        box.resize(box.width(), box.sizeHint().height())
        img = box.grab().toImage()
        w, h = img.width(), img.height()
        col = img.copy(w - 15, 1, 14, h - 2)  # the button column, inside the border
        up = _arrow_pixels(col, text, 0, 0, col.width(), col.height() // 2)
        down = _arrow_pixels(col, text, 0, col.height() // 2,
                             col.width(), col.height() - col.height() // 2)
        assert up > 5 and down > 5, f'spin box arrows missing on sheet {bg}'

        combo = QComboBox()
        combo.addItems(['one', 'two', 'three'])
        cimg = combo.grab().toImage()
        assert _arrow_pixels(cimg, text, cimg.width() - 15, 1, 14, cimg.height() - 2) > 5, \
            f'combo drop-down arrow missing on sheet {bg}'


def test_checkbox_indicator_is_themed(qapp):
    # a styled indicator drops the native artwork entirely, so the theme paints
    # it: base fill (matching every other input field - left to palette
    # derivation the fill comes out as the window color instead), border
    # outline, and the check glyph in the text color. The mid-tone palette
    # keeps base and window far enough apart that the fill assertion actually
    # distinguishes them, and the textless checkbox means nothing but the
    # indicator lives in the scanned strip.
    palette = build_palette([128, 128, 128], [200, 100, 50])
    qapp.setStyleSheet(build_stylesheet(palette, glyph_paths(palette['text'])))

    def grab(checked):
        box = QCheckBox()
        box.setChecked(checked)
        box.resize(80, 30)
        return box.grab().toImage()

    on, off = grab(True), grab(False)

    def count(img, rgb, tol=8):
        n = 0
        for y in range(img.height()):
            for x in range(40):  # the indicator strip; a textless box has nothing right of it
                col = img.pixelColor(x, y)
                if (abs(col.red() - rgb[0]) <= tol and abs(col.green() - rgb[1]) <= tol
                        and abs(col.blue() - rgb[2]) <= tol):
                    n += 1
        return n

    assert count(on, palette['base']) > 20  # the fill is the input-field role
    assert count(on, palette['border']) > 10  # the outline is the border role
    assert _arrow_pixels(on, palette['text'], 0, 0, 40, 30) > 3  # the checkmark paints
    assert _arrow_pixels(off, palette['text'], 0, 0, 40, 30) == 0  # unchecked: no tick


def test_stylesheet_without_glyphs_keeps_the_native_subcontrols(qapp):
    # without glyph images the subcontrol rules must be absent entirely: a
    # background-only rule would suppress the native arrows (the bug above),
    # and a styled indicator would drop the native checkmark
    sheet = build_stylesheet(build_palette([236, 230, 220], [0, 0, 0]))
    assert 'up-button' not in sheet
    assert 'down-button' not in sheet
    assert 'drop-down' not in sheet
    assert 'indicator' not in sheet


def test_glyph_paths_are_written_once_per_color(qapp):
    # the file name embeds the color so every theme version gets its own path
    # (Qt caches stylesheet images by path); the in-process cache then makes
    # repeat applications free: the same color comes back as the same dict
    paths = glyph_paths([200, 100, 50])
    assert set(paths) == {'up', 'down', 'check'}
    for path in paths.values():
        assert os.path.isfile(path)
    assert glyph_paths([200, 100, 50]) is paths  # same color -> cached dict
    assert glyph_paths([0, 0, 0])['up'] != paths['up']  # different color -> new file


def test_scale_grows_the_fixed_dimensions(qapp):
    # the theme's layout dimensions track the font size (apply_theme passes
    # fontsize/9): at scale 2 the spin button column is 32px wide (not 16),
    # the checkbox indicator 26px, the scrollbar 28px - and the glyph images
    # are drawn on a larger grid, the grid size riding in the file name so
    # the two sizes never share a cached image
    palette = build_palette([236, 230, 220], [0, 0, 0])
    glyphs = glyph_paths(palette['text'])
    sheet = build_stylesheet(palette, glyphs, scale=2)
    assert 'width: 32px;' in sheet  # spin button column: 16 x 2
    assert 'width: 26px;' in sheet  # checkbox indicator: 13 x 2
    assert 'width: 28px;' in sheet  # vertical scrollbar: 14 x 2
    assert 'width: 16px;' not in sheet
    big = glyph_paths(palette['text'], 2)
    assert not set(big.values()) & set(glyphs.values())  # same color, other size -> new files
    for path in big.values():
        assert os.path.isfile(path)


def test_font_change_rescales_the_session_theme(loaded_character, qapp):
    # regression: changing the sheet's fontsize must re-apply the theme, so the
    # theme's fixed pixel dimensions (all tracking fontsize/9) keep the new
    # scale instead of the old one until relaunch. The font size now lives in
    # the Display Options dialog; the Colors dialog already re-applied, the font
    # path must do the same
    c = loaded_character
    old_font = QApplication.font()  # set_font changes the app-wide font: restore it so later tests see the default metrics
    try:
        dialog = DisplayDialog(c)
        dialog.fontsize.setValue(27)
        dialog.get_data()
    finally:
        QApplication.setFont(old_font)
    assert c.fontsize == 27
    sheet = qapp.styleSheet()
    assert 'width: 48px;' in sheet  # spin button column: 16 x 27/9
    assert 'width: 39px;' in sheet  # checkbox indicator: 13 x 27/9
    assert 'width: 42px;' in sheet  # vertical scrollbar: 14 x 27/9
    assert c.gui.is_clean is False  # fontsize is saved data: the sheet is dirty now


def test_font_edit_marks_dirty_without_cascading(loaded_character, monkeypatch):
    # changing the font size changes nothing derived from cstats - every label
    # repaints through QApplication.setFont and the theme rescale - so the flow
    # ends with a dirty mark instead of the full cascade it used to run just to
    # set the flag (fontsize is saved data)
    c = loaded_character
    old_font = QApplication.font()  # set_font changes the app-wide font: restore it afterwards
    calls = []
    real_update = c.update
    def counting_update():
        calls.append(1)
        real_update()
    monkeypatch.setattr(c, 'update', counting_update)
    c.gui.is_clean = True
    try:
        dialog = DisplayDialog(c)
        dialog.fontsize.setValue(12)
        dialog.get_data()
    finally:
        QApplication.setFont(old_font)
    assert len(calls) == 0  # no cascade: nothing derived changed
    assert c.gui.is_clean is False  # fontsize is saved data: dirty

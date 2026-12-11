"""Tests for session theming: the app-level stylesheet derived from the sheet's colors.

apply_theme() runs from MainWindow.__init__, so every test that builds or loads a
character themes the shared QApplication. The autouse fixture clears the stylesheet
after each test so a themed session cannot leak into the next test's windows.
"""
import os
import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QFrame, QPushButton, QSpinBox

from gui.arrows import arrow_paths
from gui.main_window import ColorDialog, apply_theme
from gui.palette import build_palette, build_stylesheet
from utilities import rgb2hex


@pytest.fixture(autouse=True)
def reset_stylesheet(qapp):
    yield
    QApplication.instance().setStyleSheet('')


def test_loaded_sheet_themes_the_session(loaded_character, qapp):
    #TestCharacter.5e carries COLOR=210,215,220 / FONTCOLOR=50,0,100, and the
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
    assert c.gui.quitAllowed is False  # colors are saved data: the sheet is dirty now


def test_color_dialog_keeps_picks_until_accepted(loaded_character):
    # the dialog holds its picks; nothing reaches the character until get_data()
    # runs (which MainWindow only calls after the dialog is accepted)
    c = loaded_character
    dialog = ColorDialog(c)
    dialog.background = [1, 2, 3]
    assert c.color != [1, 2, 3]
    assert c.gui.quitAllowed is True  # loading left the sheet clean


def test_edit_menu_has_colors_action(loaded_character):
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
        qapp.setStyleSheet(build_stylesheet(palette, arrow_paths(palette['text'])))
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


def test_stylesheet_without_arrows_keeps_the_native_subcontrols(qapp):
    # without arrow images the subcontrol rules must be absent entirely: a
    # background-only rule would suppress the native arrows (the bug above)
    sheet = build_stylesheet(build_palette([236, 230, 220], [0, 0, 0]))
    assert 'up-button' not in sheet
    assert 'down-button' not in sheet
    assert 'drop-down' not in sheet


def test_arrow_paths_are_written_once_per_color(qapp):
    # the file name embeds the color so every theme version gets its own path
    # (Qt caches stylesheet images by path); the same color reuses its files
    paths = arrow_paths([200, 100, 50])
    assert set(paths) == {'up', 'down'}
    for path in paths.values():
        assert os.path.isfile(path)
    assert arrow_paths([200, 100, 50]) == paths  # same color -> same paths
    assert arrow_paths([0, 0, 0])['up'] != paths['up']  # different color -> new file

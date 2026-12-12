"""Tests for the main-flow open phase (Py5e.open_character) and the select-window handoff.

The __main__ flow itself cannot be exercised headless (it runs two event loops and,
for NEW_CHARACTER, a modal dialog), so the tests cover the extracted open phase: a
readable sheet opens, an unreadable one raises (the __main__ handler turns that into
a crashlog + dialog + clean exit), and the chosen sheet is carried on the window
attribute rather than a module-level global.
"""
import inspect
import re

import pytest

from Py5e import CharacterSelectWindow, open_character
from sheetfile import SheetError


def test_open_character_loads_an_existing_sheet(qapp, tmp_path):
    sheet = tmp_path / 'minimal.5e'
    sheet.write_text('%%CHARACTER\nNAME=Minimal\n\n%%ATTRIBUTES\n\n%%NOTES\n.\n', encoding='utf-8')
    c = open_character('TEST', str(sheet))
    assert c.name == 'Minimal'
    assert c.gui is not None
    c.gui.quitAllowed = True
    c.gui.close()
    qapp.processEvents()


def test_open_character_raises_on_a_file_that_is_not_a_sheet(qapp, tmp_path):
    sheet = tmp_path / 'corrupt.5e'
    sheet.write_text('this is not a .5e file at all\n', encoding='utf-8')
    with pytest.raises(SheetError):  # not valid TOML and no legacy %% markers
        open_character('TEST', str(sheet))


def test_chosen_is_carried_on_the_window(qapp):
    # regression: the choice used to be a module-level global mutated via `global`
    window = CharacterSelectWindow('TEST')
    assert window.chosen is None
    window.pickchar(infile='some_sheet.5e')
    assert window.chosen == 'some_sheet.5e'  # pickchar also closed the window


def test_pye_module_uses_sys_exit_not_the_builtin_exit():
    # exit()/quit() are provided by the site module and are not guaranteed to exist in
    # frozen (PyInstaller) builds; sys.exit() is always available. The __main__ block
    # cannot be run headless, so this guards the handoff by scanning the source: a bare
    # exit(/quit( call (not a sys.exit()/os.replace()-style dotted call) is a failure.
    import Py5e
    source = inspect.getsource(Py5e)
    bare_exit = re.search(r'(?<![\w.])exit\s*\(', source)
    bare_quit = re.search(r'(?<![\w.])quit\s*\(', source)
    assert bare_exit is None, f'bare exit() call found: use sys.exit() (found: {bare_exit.group(0)!r})'
    assert bare_quit is None, f'bare quit() call found: use QApplication.quit() or sys.exit() (found: {bare_quit.group(0)!r})'
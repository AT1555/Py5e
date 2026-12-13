"""Tests for the select window's content build (CharacterSelectWindow._build_content).

_build_content had no coverage before the panel-swap refactor. These tests build the
finished content against fake sheets in a temp directory (the app-dir anchor
monkeypatched, spell loading stubbed) and check the listing, the alphabetical order,
the color-parsing fallbacks, the empty-directory case, and that the scan follows the
app dir rather than the process CWD.
"""
import pytest

import Py5e
from Py5e import CharacterSelectWindow
from PySide6.QtWidgets import QPushButton


@pytest.fixture
def built_window(qapp, tmp_path, monkeypatch):
    #isolate the sheet scan and the spell load from the real project directory:
    #the scan is anchored at the app dir, not the CWD (utilities.app_dir)
    monkeypatch.setattr(Py5e, 'app_dir', lambda: tmp_path)
    monkeypatch.setattr(Py5e, 'load_spells', lambda: {'Fireball': {}, 'Magic Missile': {}})
    return CharacterSelectWindow('TEST')


def sheet_buttons(window):
    #the panel's buttons in layout order (New Character first, then one per sheet)
    layout = window.centralWidget().layout()
    return [layout.itemAt(i).widget() for i in range(layout.count())
            if isinstance(layout.itemAt(i).widget(), QPushButton)]


def test_build_content_lists_each_sheet(built_window, tmp_path):
    (tmp_path / 'Alpha.5e').write_text('%%CHARACTER\nNAME=Alpha\n', encoding='utf-8')
    (tmp_path / 'Beta.5e').write_text('%%CHARACTER\nNAME=Beta\n', encoding='utf-8')
    built_window._build_content({'status': 'current', 'detail': 'Up to date.'})
    texts = [b.text() for b in sheet_buttons(built_window)]
    assert texts == ['New Character', 'Alpha.5e', 'Beta.5e']  # the pending Close button is gone
    assert built_window.statusLabel.text().startswith('Up to date.')
    assert '2 spells loaded.' in built_window.statusLabel.text()


def test_build_content_lists_sheets_alphabetically(built_window, tmp_path):
    for name in ['Zeta.5e', 'alpha.5e', 'Mid.5e']:
        (tmp_path / name).write_text('', encoding='utf-8')
    built_window._build_content({'status': 'current', 'detail': 'Up to date.'})
    texts = [b.text() for b in sheet_buttons(built_window)]
    assert texts == ['New Character', 'Mid.5e', 'Zeta.5e', 'alpha.5e']  # sorted(): capitals before lowercase


def test_build_content_falls_back_on_malformed_colors(built_window, tmp_path):
    #a two-component COLOR line used to slip past the ValueError guard and crash the
    #build inside rgb2hex (IndexError); wrong component counts must keep the defaults
    (tmp_path / 'BadColor.5e').write_text('%%CHARACTER\nNAME=Bad\nCOLOR=236,230\nFONTCOLOR=0,0\n', encoding='utf-8')
    built_window._build_content({'status': 'current', 'detail': 'Up to date.'})
    button = next(b for b in sheet_buttons(built_window) if b.text() == 'BadColor.5e')
    assert button.styleSheet() == 'background-color: #ece6dc; color: #000000'


def test_build_content_recovers_cp1252_sheets(built_window, tmp_path):
    #0x93 is a cp1252 quote, invalid utf-8: the utf-8 pass fails on the first line,
    #the cp1252 pass recovers the custom colors
    (tmp_path / 'Enc.5e').write_bytes(b'\x93\n%%CHARACTER\nNAME=Enc\nCOLOR=10,20,30\nFONTCOLOR=200,100,50\n')
    built_window._build_content({'status': 'current', 'detail': 'Up to date.'})
    button = next(b for b in sheet_buttons(built_window) if b.text() == 'Enc.5e')
    assert button.styleSheet() == 'background-color: #0a141e; color: #c86432'


def test_build_content_with_no_sheets(built_window):
    #the empty-directory case (the old `if len(files)>0` guard was redundant)
    built_window._build_content({'status': 'current', 'detail': 'Up to date.'})
    assert [b.text() for b in sheet_buttons(built_window)] == ['New Character']
    assert 'spells loaded.' in built_window.statusLabel.text()

def test_build_content_finds_sheets_next_to_the_app_not_the_cwd(qapp, tmp_path, monkeypatch):
    #regression: the sheet scan used to follow the process CWD, so launching Py5e
    #from anywhere else (a shortcut's 'Start in', a terminal, Run as administrator)
    #listed nothing. The scan is anchored at the app dir (utilities.app_dir).
    app = tmp_path / 'app'
    app.mkdir()
    (app / 'Hero.5e').write_text('%%CHARACTER\nNAME=Hero\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)  #the CWD is deliberately NOT the app dir
    monkeypatch.setattr(Py5e, 'app_dir', lambda: app)
    monkeypatch.setattr(Py5e, 'load_spells', lambda: {})
    window = CharacterSelectWindow('TEST')
    window._build_content({'status': 'current', 'detail': 'Up to date.'})
    assert [b.text() for b in sheet_buttons(window)] == ['New Character', 'Hero.5e']
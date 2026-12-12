"""Pytest configuration for Py5e.

Sets up headless (offscreen) Qt so widget/GUI code can be exercised without a
display, and provides fixtures for loading character sheets.

QT_QPA_PLATFORM must be set BEFORE PySide6 is imported anywhere in the process,
so it is applied at conftest import time (pytest imports conftest first).
"""
import os

# Headless Qt. Must precede any PySide6 import.
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import sys
from pathlib import Path

import pytest

# Py5e resolves spell data and save files relative to the launch directory, so
# tests must run from the project root regardless of where pytest was invoked.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.chdir(PROJECT_ROOT)
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt


@pytest.fixture(scope='session')
def qapp():
    """A single QApplication for the whole session (Qt requires exactly one)."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture
def character(qapp):
    """A fresh blank Character (spells are cached process-wide by load_spells)."""
    from character import Character
    c = Character('TEST')
    qapp.processEvents()
    yield c
    _dispose(qapp, c)


@pytest.fixture
def loaded_character(qapp):
    """A fresh Character loaded from the bundled TestCharacter.5e test sheet.

    Function-scoped so each test gets an independent sheet it can mutate
    (move/delete) without affecting other tests.
    """
    from character import Character
    c = Character('TEST')
    c.load(str(PROJECT_ROOT / 'TestCharacter.5e'))
    qapp.processEvents()
    yield c
    _dispose(qapp, c)


def _dispose(qapp, c):
    """Close the character's window and drain events so widgets are torn down.

    quitAllowed is forced True first: closeEvent otherwise raises a modal
    "Are you sure?" QMessageBox when the sheet has been mutated (save/update
    clears the flag), and a modal dialog blocks forever in headless offscreen
    mode with no user to answer it.
    """
    try:
        if c.gui is not None:
            c.gui.quitAllowed = True
            # A closed top-level window is only hidden, never destroyed: Qt
            # keeps it registered, and every later test then pays for all the
            # windows leaked before it (setups grew from a flat ~40ms to 3-4s
            # each across the suite). WA_DeleteOnClose destroys the window on
            # close, releasing the widget tree - and the Character it roots -
            # back to the collector.
            c.gui.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            c.gui.close()
    except Exception:
        pass
    qapp.processEvents()

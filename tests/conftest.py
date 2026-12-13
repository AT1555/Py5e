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

# The app anchors its data at its own folder (utilities.app_dir: the repo root in
# a source run, the exe's folder when frozen), but the harness still pins the CWD
# to the project root so any stray relative path in a test resolves the same way
# regardless of where pytest was invoked.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = Path(__file__).resolve().parent
os.chdir(PROJECT_ROOT)
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QEvent


@pytest.fixture(scope='session')
def qapp():
    """A single QApplication for the whole session (Qt requires exactly one)."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture(scope='session', autouse=True)
def _no_network():
    """The suite is hermetic by design: no test may make a real HTTP request.

    Py5e's network code (update.py) takes an injectable session for exactly this
    reason: every test passes a fake. This guard makes that a hard invariant
    instead of a convention - requests' single chokepoint (Session.send) is
    patched so an accidental network call fails loudly with instructions rather
    than silently consuming GitHub's rate limit or going flaky offline. The CI
    spell-data fetch runs as a separate process outside pytest, so it is
    unaffected.
    """
    import requests.sessions
    orig_send = requests.sessions.Session.send
    def blocked_send(self, request, **kwargs):
        raise AssertionError(
            f'{request.method} {request.url} - Py5e\'s test suite is hermetic by design: '
            'no test may make a real HTTP request (GitHub rate limits, offline CI, flakiness). '
            'Inject a fake session (the session parameter of UpdateWorker/download_spells) instead.')
    requests.sessions.Session.send = blocked_send
    yield
    requests.sessions.Session.send = orig_send


@pytest.fixture(autouse=True)
def _destroy_windows_on_close():
    """Every window shown during a test is destroyed when it closes.

    A plain close() only hides a top-level window: the Character<->MainWindow
    reference cycle plus Qt's registry keep it (and its 5 context menus, built
    alongside the window) alive forever, and every leaked window taxes all
    subsequent tests' window builds and processEvents - setup times grew from
    a flat ~40ms to 0.6s+ per widget test before this was pinned. Setting
    WA_DeleteOnClose at show() time makes every close path destroy the whole
    set: the tests' own plain closes and _dispose alike. (_dispose's set/close
    on a window the test already closed is a no-op under its try/except.)
    """
    import character as character_module
    orig = character_module.Character.show
    def patched_show(self):
        orig(self)
        if self.gui is not None:
            self.gui.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    character_module.Character.show = patched_show
    yield
    character_module.Character.show = orig


@pytest.fixture(autouse=True)
def _destroy_stray_top_levels():
    """Backstop: every top-level widget a test creates is destroyed at teardown.

    The _destroy_windows_on_close fixture covers Character windows, but tests
    also create standalone top-level widgets - dialogs under test (StatsDialog,
    EquipDialog, the color dialog), the select window, entity info popups and
    delete confirmations - and a parentless top-level widget outlives the test
    that made it: Qt keeps it registered, so strays accumulate (the tracer
    measured ~27 per suite run before this backstop). Snapshot the live set
    before the test, deleteLater everything new afterwards, and flush the
    deferred-deletion queue - plain processEvents() does NOT run DeferredDelete
    events (verified by probe), so the strays would survive the sweep. Widgets
    that already existed (the session QApplication's, other fixtures') are in
    the snapshot and are never swept; pure-logic tests without a QApplication
    skip the sweep.
    """
    app = QApplication.instance()
    if app is None:
        yield
        return
    before = set(QApplication.topLevelWidgets())
    yield
    for w in QApplication.topLevelWidgets():
        if w not in before:
            w.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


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
    """A fresh Character loaded from the bundled legacy-format sheet
    (tests/TestCharacter_legacy.5e).

    Function-scoped so each test gets an independent sheet it can mutate
    (move/delete) without affecting other tests.
    """
    from character import Character
    c = Character('TEST')
    c.load(str(TESTS_DIR / 'TestCharacter_legacy.5e'))
    qapp.processEvents()
    yield c
    _dispose(qapp, c)


@pytest.fixture
def bundled_toml_character(qapp):
    """A fresh Character loaded from the bundled current-format sheet (the
    project root's TestCharacter.5e, a TOML sheet): the new-format twin of
    loaded_character, for tests that need a real current-format sheet through
    the full model path.
    """
    from character import Character
    c = Character('TEST')
    c.load(str(PROJECT_ROOT / 'TestCharacter.5e'))
    qapp.processEvents()
    yield c
    _dispose(qapp, c)


def _dispose(qapp, c):
    """Close the character's window and drain events so widgets are torn down.

    is_clean is forced True first: closeEvent otherwise raises a modal
    "Are you sure?" QMessageBox when the sheet has been mutated (save/update
    clears the flag), and a modal dialog blocks forever in headless offscreen
    mode with no user to answer it.
    """
    try:
        if c.gui is not None:
            c.gui.is_clean = True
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

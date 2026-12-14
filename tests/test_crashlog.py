"""Tests for crashlog.py: the app's one logging surface.

write_crash must never raise (every caller is a safety net - the excepthook,
the spell-data fallbacks, dropped MODS keys, failed saves, the update worker),
must return the log path on a successful write and None when the write failed
(callers phrase the failure through crash_details, which never sends the user
to a file that was never written), and must record a timestamped, contexted
section. A log over MAX_SIZE is rotated to .old (one generation) and a fresh
log starts; a failed rotation is swallowed and the write still lands.
install_excepthook routes uncaught exceptions to write_crash, shows the dialog
only when a QApplication exists (the hook is installed before the app), and
always still calls sys.__excepthook__ - surviving failures of the log and the
dialog alike.

Every test writes to its own tmp_path log (crashlog.logpath is monkeypatched),
so the real %TEMP% log is never touched and the suites cannot interfere.
"""
import os
import sys
import tempfile
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

import crashlog

@pytest.fixture
def isolated_log(tmp_path, monkeypatch):
    # each crashlog test writes its own file: the real %TEMP% log is never touched
    path = tmp_path / crashlog.LOG_NAME
    monkeypatch.setattr(crashlog, 'logpath', lambda: path)
    return path

# ---------------- format and append ----------------

def test_logpath_points_into_the_temp_dir():
    # pure path resolution: no filesystem access
    assert crashlog.logpath() == Path(tempfile.gettempdir()) / crashlog.LOG_NAME

def test_write_crash_records_context_version_and_traceback(isolated_log):
    try:
        raise ValueError('boom')
    except ValueError as exc:
        path = crashlog.write_crash('test context', '2026_12_12', exc)
    assert path == isolated_log
    text = isolated_log.read_text(encoding='utf-8')
    lines = text.splitlines()
    assert lines[0] == '=' * 80
    header = lines[1]
    assert header.startswith('20')  # the timestamp leads the header
    assert 'Py5e 2026_12_12' in header
    assert 'Python' in header and 'frozen=' in header
    assert 'context: test context' in text
    assert 'ValueError: boom' in text
    assert 'Traceback (most recent call last):' in text

def test_write_crash_without_exception_or_version(isolated_log):
    crashlog.write_crash('no exc', None)
    text = isolated_log.read_text(encoding='utf-8')
    assert '(no exception)' in text
    header = text.splitlines()[1]
    assert 'Py5e' not in header  # the version segment appears only with a version
    assert 'context: no exc' in text

def test_repeated_writes_append_in_order(isolated_log):
    crashlog.write_crash('first', None)
    crashlog.write_crash('second', None)
    text = isolated_log.read_text(encoding='utf-8')
    assert 'context: first' in text
    assert 'context: second' in text
    assert text.index('context: first') < text.index('context: second')

# ---------------- rotation ----------------

def test_oversized_log_rotates_to_old_and_starts_fresh(isolated_log):
    old_content = 'x' * (crashlog.MAX_SIZE + 1)
    isolated_log.write_text(old_content, encoding='utf-8')
    crashlog.write_crash('after rotation', None)
    old = Path(str(isolated_log) + '.old')
    assert old.exists()
    assert old.read_text(encoding='utf-8') == old_content  # byte-for-byte
    text = isolated_log.read_text(encoding='utf-8')
    assert 'context: after rotation' in text
    assert 'x' * 100 not in text  # the new log starts fresh

def test_rotation_keeps_only_one_generation(isolated_log):
    # .old holds the most recent overflow only: a second rotation replaces it
    big = 'x' * (crashlog.MAX_SIZE + 1)
    isolated_log.write_text(big + 'gen1', encoding='utf-8')
    crashlog.write_crash('trigger1', None)  # rotate: .old = big + gen1
    isolated_log.write_text(big + 'gen2', encoding='utf-8')
    crashlog.write_crash('trigger2', None)  # rotate again: .old is replaced
    text = Path(str(isolated_log) + '.old').read_text(encoding='utf-8')
    assert 'gen2' in text
    assert 'gen1' not in text

def test_small_log_is_not_rotated(isolated_log):
    crashlog.write_crash('one', None)
    crashlog.write_crash('two', None)
    assert not Path(str(isolated_log) + '.old').exists()

def test_rotation_failure_is_swallowed(isolated_log, monkeypatch):
    # a failed os.replace (locked .old) must not stop the write
    isolated_log.write_text('x' * (crashlog.MAX_SIZE + 1), encoding='utf-8')
    def locked(*args):
        raise OSError('the file is being used by another process')
    monkeypatch.setattr(os, 'replace', locked)
    path = crashlog.write_crash('still written', None)
    assert path == isolated_log
    assert 'context: still written' in isolated_log.read_text(encoding='utf-8')

# ---------------- hostile paths: write_crash never raises ----------------

def test_write_crash_never_raises_when_the_log_path_is_a_directory(isolated_log):
    isolated_log.mkdir()  # open() on a directory fails
    result = crashlog.write_crash('hostile', None)
    assert result is None  # a failed write reports None: callers must not send the user to a file that was never written

def test_write_crash_never_raises_when_the_parent_dir_is_missing(tmp_path, monkeypatch):
    missing = tmp_path / 'no_such_dir' / crashlog.LOG_NAME
    monkeypatch.setattr(crashlog, 'logpath', lambda: missing)
    result = crashlog.write_crash('hostile', None)  # open() raises FileNotFoundError
    assert result is None

# ---------------- crash_details: the one phrasing, and caller honesty ----------------

def test_crash_details_phrasing(tmp_path):
    # the single phrasing for "where are the details", embedded verbatim in the
    # app's error dialogs: a written log names the file; a failed write says so
    # plainly instead of pointing at a file that does not exist
    path = tmp_path / crashlog.LOG_NAME
    assert crashlog.crash_details(path) == f'Details were written to: {path}'
    assert crashlog.crash_details(None) == 'The error details could not be written to the crashlog.'

def test_save_failure_with_an_unwritable_crashlog_says_so(loaded_character, monkeypatch):
    # caller honesty, end to end: when write_crash itself fails (returns None),
    # the Save Failed dialog must not claim the details were written somewhere -
    # it says the details could not be written and names no file
    import gui.main_window as main_window_module
    c = loaded_character
    c.spellbookdict['0'][0].toggle()  # dirty the sheet
    critical=[]
    monkeypatch.setattr(main_window_module.QMessageBox, 'critical', lambda *a: critical.append(a))
    monkeypatch.setattr(main_window_module, 'write_crash', lambda *a, **k: None)  # the log write failed
    def boom(*args):
        raise OSError('disk full')
    monkeypatch.setattr(c, 'save', boom)
    c.gui.save()
    assert len(critical)==1 and critical[0][1]=='Save Failed'
    assert crashlog.crash_details(None) in critical[0][2]
    assert 'written to:' not in critical[0][2]  # no file is named

# ---------------- excepthook ----------------

def _install_and_snapshot(monkeypatch):
    # snapshot the global hook for auto-restoration, then install Py5e's
    monkeypatch.setattr(sys, 'excepthook', sys.__excepthook__)
    crashlog.install_excepthook('2026_12_12')

def _exercise_excepthook():
    # raise and capture a real traceback, then invoke the installed hook
    try:
        raise ValueError('hook boom')
    except ValueError:
        typ, value, tb = sys.exc_info()
        sys.excepthook(typ, value, tb)

def test_excepthook_logs_dialogs_and_preserves_default(isolated_log, monkeypatch, qapp):
    _install_and_snapshot(monkeypatch)
    defaults = []
    monkeypatch.setattr(sys, '__excepthook__', lambda *args: defaults.append(args))
    critical = []
    monkeypatch.setattr(QMessageBox, 'critical', lambda *args: critical.append(args))
    _exercise_excepthook()
    text = isolated_log.read_text(encoding='utf-8')
    assert 'context: uncaught exception' in text
    assert 'ValueError: hook boom' in text
    assert len(defaults) == 1  # the default hook still runs (traceback to stderr)
    assert len(critical) == 1  # the dialog shows because a QApplication exists
    assert critical[0][1] == 'Py5e'
    assert str(isolated_log) in critical[0][2]  # the dialog names the log file

def test_excepthook_without_a_qapplication_logs_only(isolated_log, monkeypatch, qapp):
    _install_and_snapshot(monkeypatch)
    # the pre-app phase: Py5e.py installs the hook before the QApplication exists
    monkeypatch.setattr(QApplication, 'instance', staticmethod(lambda: None))
    monkeypatch.setattr(sys, '__excepthook__', lambda *args: None)
    critical = []
    monkeypatch.setattr(QMessageBox, 'critical', lambda *args: critical.append(args))
    _exercise_excepthook()
    text = isolated_log.read_text(encoding='utf-8')
    assert 'context: uncaught exception' in text
    assert critical == []  # no app, no dialog

def test_excepthook_survives_a_failing_dialog(isolated_log, monkeypatch, qapp):
    _install_and_snapshot(monkeypatch)
    defaults = []
    monkeypatch.setattr(sys, '__excepthook__', lambda *args: defaults.append(args))
    def exploding(*args):
        raise RuntimeError('dialog failure')
    monkeypatch.setattr(QMessageBox, 'critical', exploding)
    _exercise_excepthook()  # must not raise
    assert len(defaults) == 1  # the default hook still runs

def test_excepthook_survives_a_failing_write_crash(isolated_log, monkeypatch, qapp):
    _install_and_snapshot(monkeypatch)
    defaults = []
    monkeypatch.setattr(sys, '__excepthook__', lambda *args: defaults.append(args))
    def exploding(*args):
        raise RuntimeError('crashlog failure')
    monkeypatch.setattr(crashlog, 'write_crash', exploding)
    _exercise_excepthook()  # must not raise
    assert len(defaults) == 1  # the default hook still runs
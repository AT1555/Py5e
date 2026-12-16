"""Tests for the main-flow open phase (Py5e.open_character), the select-window
handoff, and the startup wiring (Py5e.main).

The startup wiring used to live inline in the __main__ block, where it could
not be exercised headless at all; it is now an extracted main() (the former
block, moved verbatim) and these tests run it against a fake worker and a
patched QApplication.exec. The one piece that still cannot run headless - the
real event loops and, for NEW_CHARACTER, a modal dialog - stays guarded by the
source scans below (bare exit/quit; the excepthook-before-QApplication order).
A readable sheet opens, an unreadable one raises (main's handler turns that
into a crashlog + dialog + clean exit), and the chosen sheet is carried on the
window attribute rather than a module-level global.
"""
import inspect
import re

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QMessageBox

import Py5e
from Py5e import CharacterSelectWindow, open_character
from sheetfile import SheetError
from update import UpdateWindow


def test_open_character_loads_an_existing_sheet(qapp, tmp_path):
    sheet = tmp_path / 'minimal.5e'
    sheet.write_text('%%CHARACTER\nNAME=Minimal\n\n%%ATTRIBUTES\n\n%%NOTES\n.\n', encoding='utf-8')
    c = open_character('TEST', str(sheet))
    assert c.name == 'Minimal'
    assert c.gui is not None
    c.gui.is_clean = True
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
    # frozen (PyInstaller) builds; sys.exit() is always available. The startup wiring
    # is now tested behaviorally (main(), below); this scan remains as the whole-module
    # guard: a bare exit(/quit( call (not a sys.exit()/os.replace()-style dotted call)
    # is a failure.
    import Py5e
    source = inspect.getsource(Py5e)
    bare_exit = re.search(r'(?<![\w.])exit\s*\(', source)
    bare_quit = re.search(r'(?<![\w.])quit\s*\(', source)
    assert bare_exit is None, f'bare exit() call found: use sys.exit() (found: {bare_exit.group(0)!r})'
    assert bare_quit is None, f'bare quit() call found: use QApplication.quit() or sys.exit() (found: {bare_quit.group(0)!r})'


# ---------------- startup wiring: Py5e.main ----------------
# main() is the former __main__ block, moved verbatim. These tests run it fully
# faked - a fake worker with real Qt signals, a patched QApplication.exec (a
# second real QApplication would raise: the session singleton exists), and a
# stubbed sheet open - and pin every wiring step the block carried.

class _FakeWorker(QObject):
    # stands in for UpdateWorker: real signals (the wiring connects to them), no
    # thread, no network. Records the lifecycle calls stop_worker/closeEvent make.
    progress = Signal(str)
    done = Signal(dict)
    download_progress = Signal(int, int, float, float)
    def __init__(self, version):
        super().__init__()
        self.version=version
        self.started=False
        self.cancelled=False
        self.waited=None
    def start(self): self.started=True
    def isRunning(self): return True
    def cancel(self): self.cancelled=True
    def wait(self, timeout): self.waited=timeout; return True

class _AppFactory:
    # Py5e.QApplication patched for the main() tests: main() calls QApplication()
    # (which must hand back the live instance - a second QApplication raises),
    # while CharacterSelectWindow.__init__ calls QApplication.font()/setFont(),
    # so attribute access forwards to the real class.
    def __getattr__(self, name): return getattr(QApplication, name)
    def __call__(self): return QApplication.instance()

class _Recorder:
    # everything main() touched, for the assertions
    def __init__(self):
        self.exec_calls=0
        self.hook_versions=[]
        self.crash_calls=[]
        self.criticals=[]
        self.open_calls=[]
        self.workers=[]
        self.choice=None  # the sheet fake_exec "picks" at the phase-1 boundary
        self.open_result=object()  # sentinel: main() only needs a return value
        self.open_error=None
        self.exited=None  # the SystemExit, if main() raised one
    def new_windows(self, before):
        return [w for w in QApplication.topLevelWidgets()
                if isinstance(w, CharacterSelectWindow) and w not in before]
    def run(self):
        try: Py5e.main()
        except SystemExit as exc: self.exited=exc
        return self

@pytest.fixture
def main_env(qapp, tmp_path, monkeypatch):
    rec=_Recorder()
    before=set(QApplication.topLevelWidgets())
    def FakeWorkerClass(version):
        worker=_FakeWorker(version)
        rec.workers.append(worker)
        return worker
    def fake_exec(self):
        rec.exec_calls+=1
        if rec.exec_calls==1 and rec.choice is not None:
            # phase 1 ends when the user picks: simulate the pick on the live window
            for w in rec.new_windows(before):
                if not w.isHidden():
                    w.pickchar(infile=rec.choice)
                    break
        return 0
    def fake_open(version, chosen):
        rec.open_calls.append((version, chosen))
        if rec.open_error is not None: raise rec.open_error
        return rec.open_result
    monkeypatch.setattr(Py5e, 'UpdateWorker', FakeWorkerClass)
    monkeypatch.setattr(Py5e, 'QApplication', _AppFactory())  # an instance: QApplication() -> the live app, QApplication.font() -> the real classmethod
    monkeypatch.setattr(QApplication, 'exec', fake_exec)
    monkeypatch.setattr(Py5e, 'get_version', lambda: '2026_12_13')
    monkeypatch.setattr(Py5e, 'install_excepthook', lambda v: rec.hook_versions.append(v))
    monkeypatch.setattr(Py5e, 'open_character', fake_open)
    monkeypatch.setattr(Py5e, 'app_dir', lambda: tmp_path)
    monkeypatch.setattr(Py5e, 'load_spells', lambda: {})
    monkeypatch.setattr(Py5e, 'write_crash',
                        lambda context, version, exc: rec.crash_calls.append((context, version, exc)) or tmp_path / 'crash.log')
    monkeypatch.setattr(QMessageBox, 'critical', lambda *a: rec.criticals.append(a))
    rec.before=before
    return rec

def test_main_installs_the_excepthook_before_the_app():
    # source-order pin (this file's established scan pattern): the hook must be
    # installed before any QApplication exists, so a crash during window or
    # worker construction is still logged. The behavioral tests stub the hook
    # installer, so the order itself can only be pinned by the scan.
    import Py5e
    source = inspect.getsource(Py5e)
    assert source.index('install_excepthook(') < source.index('QApplication()')

def test_main_phase1_wires_worker_to_window(main_env):
    # both connects, end to end: progress updates the status label, done builds
    # the content (the normal branch of on_update_done)
    main_env.run()  # no choice: exits after phase 1
    window = main_env.new_windows(main_env.before)[0]
    worker = main_env.workers[0]
    worker.progress.emit('working...')
    assert window.statusLabel.text() == 'working...'  # set_update_status connected
    worker.done.emit({'status': 'current', 'detail': 'Up to date.'})
    assert window.statusLabel.text().startswith('Up to date.')  # on_update_done -> _build_content
    assert '0 spells loaded.' in window.statusLabel.text()

def test_main_without_a_choice_stops_the_worker_and_exits(main_env):
    main_env.run()
    assert main_env.exited is not None  # sys.exit(): closed without choosing
    assert main_env.exited.code is None
    assert main_env.hook_versions == ['2026_12_13']  # the hook, with the version
    assert main_env.exec_calls == 1  # phase 1 only: no character session
    worker = main_env.workers[0]
    assert worker.started  # worker.start() ran
    assert worker.cancelled and worker.waited == 10000  # the post-loop safety net
    window = main_env.new_windows(main_env.before)[0]
    assert window.worker is worker  # window.worker=worker: closeEvent can reach it
    assert window.version == '2026_12_13'

def test_main_open_failure_crashlogs_dialogs_and_exits(main_env):
    main_env.choice = 'broken.5e'
    main_env.open_error = SheetError('not a sheet')
    main_env.run()
    assert main_env.open_calls == [('2026_12_13', 'broken.5e')]
    assert main_env.crash_calls == [('opening the character sheet failed', '2026_12_13', main_env.open_error)]
    assert len(main_env.criticals) == 1 and main_env.criticals[0][1] == 'Py5e'
    assert 'could not be opened' in main_env.criticals[0][2]
    assert 'Details were written to' in main_env.criticals[0][2]  # the honest phrasing
    assert main_env.exited is not None
    assert main_env.exec_calls == 1  # a failed open never reaches phase 2

def test_main_opens_the_chosen_sheet_and_reaches_phase2(main_env):
    main_env.choice = 'Hero.5e'
    main_env.run()
    assert main_env.exited is None  # the session starts: main() returns
    assert main_env.open_calls == [('2026_12_13', 'Hero.5e')]
    assert main_env.exec_calls == 2  # phase 1 + phase 2
    assert main_env.criticals == [] and main_env.crash_calls == []

def test_select_window_close_stops_the_worker(qapp):
    # the closeEvent contract, independent of main(): the worker is stopped
    # before the window goes away, and a window without a worker is a no-op
    worker = _FakeWorker('V')
    window = CharacterSelectWindow('V')
    window.worker = worker
    window.show()
    window.close()
    assert worker.cancelled and worker.waited == 5000
    quiet = CharacterSelectWindow('V')  # worker stays None: close must not raise
    quiet.show()
    quiet.close()

def test_on_update_done_updated_branch_defers_to_the_update_window(qapp, tmp_path, monkeypatch):
    # the 'updated' branch: the update window opens first, and the content only
    # builds after its closed signal ("Launch Old Version" returns here)
    monkeypatch.setattr(Py5e, 'app_dir', lambda: tmp_path)
    monkeypatch.setattr(Py5e, 'load_spells', lambda: {'Fireball': {}})
    window = CharacterSelectWindow('2026_12_13')
    result = {'status': 'updated', 'latest': '2026_12_14', 'detail': 'Installed.'}
    window.on_update_done(result)
    assert isinstance(window.updateWindow, UpdateWindow)
    assert window.updateWindow.isVisible()
    assert 'Installed.' not in window.statusLabel.text()  # deferred: content not built yet
    window.updateWindow.closed.emit()
    assert window.statusLabel.text().startswith('Installed.')
    window.updateWindow.close()
    window.close()

def test_set_download_progress_shows_the_bar_with_rate_and_eta(qapp):
    #the stretch goal's whole point: a slow download shows motion, a rate, and a time
    #remaining instead of a stalled label
    window = CharacterSelectWindow('2026_12_13')
    window.set_download_progress(23500000, 52317925, 2.1e6, 14.0)
    assert window.downloadBar.maximum() == 52317925
    assert window.downloadBar.value() == 23500000
    text = window.statusLabel.text()
    assert '23.5 of 52.3 MB' in text and '2.1 MB/s' in text and 'about 14 s left' in text
    window.close()

def test_set_download_progress_unknown_size_is_indeterminate(qapp):
    window = CharacterSelectWindow('2026_12_13')
    window.set_download_progress(23500000, 0, 2.1e6, -1.0)
    assert window.downloadBar.maximum() == 0   #range (0, 0): the indeterminate busy mode
    text = window.statusLabel.text()
    assert '23.5 MB' in text and '2.1 MB/s' in text
    assert 'left' not in text   #no ETA without a known total
    window.close()

def test_main_phase1_wires_download_progress_to_window(main_env):
    main_env.run()  #no choice: exits after phase 1
    window = main_env.new_windows(main_env.before)[0]
    worker = main_env.workers[0]
    worker.download_progress.emit(23500000, 52317925, 2.1e6, 14.0)
    assert window.downloadBar.value() == 23500000  #set_download_progress connected
    assert window.downloadBar.maximum() == 52317925
    assert 'MB/s' in window.statusLabel.text()
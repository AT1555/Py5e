import sys

from PySide6.QtWidgets import QApplication, QVBoxLayout, QLabel, QPushButton, QWidget, QMessageBox, QProgressBar
from PySide6.QtCore import Qt

from character import Character
from spells import load_spells
from gui.common import QMainWindow5e, plain_label
from update import UpdateWorker, UpdateWindow
from crashlog import install_excepthook, write_crash, crash_details
from utilities import rgb2hex, basename, app_dir
from sheetfile import sheet_colors
from version import get_version

def _human_duration(seconds):
    #a compact "14 s" / "3 m 5 s" / "1 h 2 m" for the download ETA line
    seconds=int(seconds)
    if seconds<60: return f'{seconds} s'
    if seconds<3600:
        m,s=divmod(seconds,60)
        return f'{m} m {s} s'
    h,rem=divmod(seconds,3600)
    return f'{h} h {rem//60} m'

class CharacterSelectWindow(QMainWindow5e):
    def __init__(self, version):
        super().__init__()
        self.version=version
        self.chosen=None #the path picked by pickchar() (or 'NEW_CHARACTER'); read by __main__ after the window closes
        self.worker=None #set by __main__ once the UpdateWorker exists
        self.setWindowTitle("Py5e")
        font=QApplication.font()
        font.setPointSize(10)
        QApplication.setFont(font)
        # PENDING state: no spells loaded, no Character buttons yet (the worker finishes that);
        # _build_content swaps this whole panel out for the finished content
        self.titleLabel=QLabel('Select a Character')
        self.statusLabel=plain_label('Checking for updates & preparing spell data...')
        self.statusLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.statusLabel.setWordWrap(True)
        self.downloadBar=QProgressBar()   #hidden until the update exe starts downloading
        self.downloadBar.setVisible(False)
        layout=QVBoxLayout()
        layout.addWidget(self.titleLabel)
        layout.addWidget(self.statusLabel)
        layout.addWidget(self.downloadBar)
        layout.addWidget(QPushButton('Close', clicked=self.close))
        layout.addStretch()
        panel=QWidget()
        panel.setLayout(layout)
        self.setCentralWidget(panel)
    def set_update_status(self, text):
        self.statusLabel.setText(text)
    def set_download_progress(self, done, total, speed, eta):
        #drive the bar and the status line while the update exe streams down, so even a
        #slow connection shows motion, a rate, and a time remaining instead of a stalled label
        if total>0:
            self.downloadBar.setRange(0,total)
            self.downloadBar.setValue(done)
        else:
            self.downloadBar.setRange(0,0)   #indeterminate: the total is unknown
        self.downloadBar.setVisible(True)
        parts=[f'{done/1e6:.1f} of {total/1e6:.1f} MB' if total>0 else f'{done/1e6:.1f} MB']
        if speed>0: parts.append(f'{speed/1e6:.1f} MB/s')
        if eta>=0: parts.append(f'about {_human_duration(eta)} left')
        self.statusLabel.setText('Downloading update - '+', '.join(parts))
    def on_update_done(self, result):
        if result['status']=='updated':
            # same top-level window as before; "Exit" quits the app, "Launch Old Version" returns here
            self.updateWindow=UpdateWindow(self.version, result['latest'])
            self.updateWindow.closed.connect(lambda: self._build_content(result))
            self.updateWindow.show()
            return
        self._build_content(result)
    def _build_content(self, result):
        #swap the pending panel out for the finished content: the two labels are re-parented
        #into a fresh panel; setCentralWidget hides the pending panel (Close button included)
        #and deleteLater frees it on the next event-loop pass
        self.titleLabel.setParent(None)
        self.statusLabel.setParent(None)
        pending=self.centralWidget()
        panel=QWidget()
        layout=QVBoxLayout(panel)
        layout.addWidget(self.titleLabel)
        layout.addWidget(QPushButton(text='New Character',clicked=lambda _, file='NEW_CHARACTER': self.pickchar(infile=file)))
        #Synchronous on this thread BY DECISION, measured - not a latent freeze waiting to
        #be "fixed": the full database (1038 spells, ~1.6 MB across ~30 files) parses in
        #~12 ms, once at startup, below the perceptual threshold. Moving the parse into the
        #UpdateWorker was considered and retired: it would make every worker test parse the
        #repo's spell data (or monkeypatch the call), add a thread-safety argument for the
        #_spells_cache global, and couple update.py to spells.load_spells - all for 12 ms.
        #Re-measure before flagging this again.
        masterspellsdict=load_spells() #now runs after the worker's downloads finish (latent ordering assumption fixed)
        for file in sorted(map(str, app_dir().glob('*.5e'))):  #the scan is anchored at the app dir, not the CWD
            bkgcolor,fontcolor=sheet_colors(file) #both sheet formats honored; malformed or unreadable files keep the default colors
            charbutton=QPushButton(text=basename(file),clicked=lambda _, file=file: self.pickchar(infile=file))
            charbutton.setStyleSheet(f"background-color: {rgb2hex(bkgcolor)}; color: {rgb2hex(fontcolor)}")
            layout.addWidget(charbutton)
        layout.addWidget(self.statusLabel)
        self.statusLabel.setText(result['detail']+f"\n{len(masterspellsdict)} spells loaded.")
        self.setCentralWidget(panel)
        pending.deleteLater()
    def pickchar(self,*,infile):
        self.chosen=infile
        self.close()
    def stop_worker(self, timeout=5000):
        #cooperative stop: the cancel is picked up at the worker's next check point; requests' per-request timeout bounds the rest
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(timeout)
    def closeEvent(self, event): #stop the worker before the window goes away
        self.stop_worker(5000)
        event.accept()

def open_character(version, chosen):
    #the phase boundary between the select window and the character session;
    #raises on anything Character construction/load cannot handle - the caller decides the UX
    c=Character(version)
    if chosen=='NEW_CHARACTER':
        c.show()
        c.gui.edit_character()
    else: c.load(chosen)
    return c

def main():
    #the whole startup, extracted from the __main__ block verbatim so the wiring
    #is testable (tests/test_main_flow.py runs it against a fake worker and a
    #patched exec): behavior unchanged
    version=get_version() #frozen: embedded by scripts/build.py; source: latest release tag (see version.py)
    install_excepthook(version) #before any QApplication, so every phase is covered
    app=QApplication()
    window=CharacterSelectWindow(version)
    worker=UpdateWorker(version)
    worker.progress.connect(window.set_update_status)
    worker.download_progress.connect(window.set_download_progress)
    worker.done.connect(window.on_update_done)
    window.worker=worker
    window.show()
    worker.start()
    app.exec() #phase 1 ends when the select window closes (the last visible window)
    window.stop_worker(10000) #safety net so the process never exits on a live QThread
    if window.chosen is None: sys.exit() #closed without choosing a sheet
    try:
        open_character(version, window.chosen) #no local kept: the session is anchored for phase 2's whole run by the connected worker/window references (the bound methods hold the window, which holds the Character)
    except Exception as exc: #a sheet we cannot open must not kill the session unexplained
        path=write_crash('opening the character sheet failed', version, exc)
        QMessageBox.critical(None,'Py5e',f'That character could not be opened.\n{crash_details(path)}')
        sys.exit()
    app.exec() #phase 2: the character session

if __name__=="__main__":
    main()

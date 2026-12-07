import sys

from PySide6.QtWidgets import QApplication, QVBoxLayout, QLabel, QPushButton, QWidget, QMessageBox
from PySide6.QtCore import Qt
from glob import glob

from character import Character
from spells import load_spells
from gui.common import QMainWindow5e
from update import UpdateWorker, UpdateWindow
from crashlog import install_excepthook, write_crash
from utilities import rgb2hex, basename
from version import get_version

def parse_color(text, default):
    #'COLOR=r,g,b' line -> [r,g,b]; anything malformed (non-integer, wrong component count) keeps the default
    try: values=[int(i) for i in text.split('=',1)[1].split(',')]
    except ValueError: return default
    return values if len(values)==3 else default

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
        self.statusLabel=QLabel('Checking for updates & preparing spell data...')
        self.statusLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.statusLabel.setWordWrap(True)
        layout=QVBoxLayout()
        layout.addWidget(self.titleLabel)
        layout.addWidget(self.statusLabel)
        layout.addWidget(QPushButton('Close', clicked=self.close))
        layout.addStretch()
        panel=QWidget()
        panel.setLayout(layout)
        self.setCentralWidget(panel)
    def set_update_status(self, text):
        self.statusLabel.setText(text)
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
        masterspellsdict=load_spells() #now runs after the worker's downloads finish (latent ordering assumption fixed)
        for file in sorted(glob('*.5e')):
            bkgcolor=[236,230,220]
            fontcolor=[0,0,0]
            for encoding in ['utf-8','cp1252']:
                try:
                    with open(file,'r',encoding=encoding) as openfile:
                        for line in openfile:
                            if line.startswith('COLOR') and '=' in line: bkgcolor=parse_color(line,bkgcolor)
                            elif line.startswith('FONTCOLOR') and '=' in line: fontcolor=parse_color(line,fontcolor)
                except (UnicodeDecodeError,OSError): pass #non-utf-8 or unreadable sheet: keep the default colors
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

if __name__=="__main__":
    version=get_version() #frozen: embedded by scripts/build.py; source: latest release tag (see version.py)
    install_excepthook(version) #before any QApplication, so every phase is covered
    app=QApplication()
    window=CharacterSelectWindow(version)
    worker=UpdateWorker(version)
    worker.progress.connect(window.set_update_status)
    worker.done.connect(window.on_update_done)
    window.worker=worker
    window.show()
    worker.start()
    app.exec() #phase 1 ends when the select window closes (the last visible window)
    window.stop_worker(10000) #safety net so the process never exits on a live QThread
    if window.chosen is None: sys.exit() #closed without choosing a sheet
    try:
        c=open_character(version, window.chosen)
    except Exception as exc: #a sheet we cannot open must not kill the session unexplained
        path=write_crash('opening the character sheet failed', version, exc)
        QMessageBox.critical(None,'Py5e',f'That character could not be opened.\nDetails were written to: {path}')
        sys.exit()
    app.exec() #phase 2: the character session

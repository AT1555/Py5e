from PySide6.QtWidgets import QApplication, QVBoxLayout, QLabel, QPushButton, QWidget, QMessageBox
from PySide6.QtCore import Qt
from glob import glob

from character import Character
from spells import load_spells
from gui.common import QMainWindow5e
from update import UpdateWorker, UpdateWindow
from crashlog import install_excepthook, write_crash
from utilities import rgb2hex, basename

VERSION='2026_07_18'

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
        self.layout=QVBoxLayout()
        # PENDING state: no spells loaded, no Character buttons yet (the worker finishes that)
        self.titleLabel=QLabel('Select a Character')
        self.statusLabel=QLabel('Checking for updates & preparing spell data...')
        self.statusLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.statusLabel.setWordWrap(True)
        self.closeButton=QPushButton('Close', clicked=self.close)
        self.layout.addWidget(self.titleLabel)
        self.layout.addWidget(self.statusLabel)
        self.layout.addWidget(self.closeButton)
        self.layout.addStretch()
        widget=QWidget()
        widget.setLayout(self.layout)
        self.setCentralWidget(widget)
    def setUpdateStatus(self, text):
        self.statusLabel.setText(text)
    def onUpdateDone(self, result):
        if result['status']=='updated':
            # same top-level window as before; "Exit" quits the app, "Launch Old Version" returns here
            self.updateWindow=UpdateWindow(self.version, result['latest'])
            self.updateWindow.closed.connect(lambda: self._buildContent(result))
            self.updateWindow.show()
            return
        self._buildContent(result)
    def _buildContent(self, result):
        #clear the pending layout (the Close button goes away; title and status labels are kept and re-added)
        if self.closeButton is not None:
            self.layout.removeWidget(self.closeButton)
            self.closeButton.setParent(None) #orphan it (deleteLater alone is not reliable on this PySide6)
            self.closeButton.deleteLater()
            self.closeButton=None
        while self.layout.count()>0:
            item=self.layout.takeAt(0)
            w=item.widget()
            if w is not None and w is not self.titleLabel and w is not self.statusLabel:
                w.setParent(None)
                w.deleteLater()
        self.layout.addWidget(self.titleLabel)
        self.layout.addWidget(QPushButton(text='New Character',clicked=lambda _, file='NEW_CHARACTER': self.pickchar(infile=file)))
        masterspellsdict=load_spells() #now runs after the worker's downloads finish (latent ordering assumption fixed)
        FiveEfiles=glob('*.5e')
        if len(FiveEfiles)>0:
            for file in FiveEfiles:
                bkgcolor=[236,230,220]
                fontcolor=[0,0,0]
                for encoding in ['utf-8','cp1252']:
                    try:
                        with open(file,'r',encoding=encoding) as openfile:
                            for line in openfile:
                                if line.startswith('COLOR') and '=' in line:
                                    try: bkgcolor=[int(i) for i in line.strip().split('=',1)[1].split(',')]
                                    except ValueError: pass #malformed color value: keep the default
                                elif line.startswith('FONTCOLOR') and '=' in line:
                                    try: fontcolor=[int(i) for i in line.strip().split('=',1)[1].split(',')]
                                    except ValueError: pass #malformed color value: keep the default
                    except UnicodeDecodeError: pass
                charbutton=QPushButton(text=basename(file),clicked=lambda _, file=file: self.pickchar(infile=file))
                charbutton.setStyleSheet(f"background-color: {rgb2hex(bkgcolor)}; color: {rgb2hex(fontcolor)}")
                self.layout.addWidget(charbutton)
        self.layout.addWidget(self.statusLabel)
        self.statusLabel.setText(result['detail']+f"\n{len(masterspellsdict)} spells loaded.")
    def pickchar(self,*,infile):
        self.chosen=infile
        self.close()
    def stopWorker(self, timeout=5000):
        #cooperative stop: the cancel is picked up at the worker's next check point; requests' per-request timeout bounds the rest
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(timeout)
    def closeEvent(self, event): #stop the worker before the window goes away
        self.stopWorker(5000)
        event.accept()

def open_character(version, chosen):
    #the phase boundary between the select window and the character session;
    #raises on anything Character construction/load cannot handle - the caller decides the UX
    c=Character(version)
    if chosen=='NEW_CHARACTER':
        c.show()
        c.gui.editCharacter()
    else: c.load(chosen)
    return c

if __name__=="__main__":
    install_excepthook(VERSION) #before any QApplication, so every phase is covered
    app=QApplication()
    window=CharacterSelectWindow(VERSION)
    worker=UpdateWorker(VERSION)
    worker.progress.connect(window.setUpdateStatus)
    worker.done.connect(window.onUpdateDone)
    window.worker=worker
    window.show()
    worker.start()
    app.exec() #phase 1 ends when the select window closes (the last visible window)
    window.stopWorker(10000) #safety net so the process never exits on a live QThread
    if window.chosen is None: exit() #closed without choosing a sheet
    try:
        c=open_character(VERSION, window.chosen)
    except Exception as exc: #a sheet we cannot open must not kill the session unexplained
        path=write_crash('opening the character sheet failed', VERSION, exc)
        QMessageBox.critical(None,'Py5e',f'That character could not be opened.\nDetails were written to: {path}')
        exit()
    app.exec() #phase 2: the character session

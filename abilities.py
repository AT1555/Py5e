from PySide6.QtWidgets import QVBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit, QComboBox, QCheckBox
from gui.common import ContextWidget, QDialog5e
from utilities import statmod, escape_text, unescape_text

class Ability():
    def __init__(self,abilitydict,c):
        self.c=c
        self.name='(N/A)'
        self.maxnum=0
        self.maxnumraw=0
        self.numleft=0
        self.resttype=''
        self.spellslot=False
        self.description='(No Description)'
        self.text=''
        self.gui=None #non-spell-slot widget on the main page; created in show()
        self.spellgui=None #spell-slot widget on the Spells page; created in show() only if spellslot
        self.load(abilitydict)
    def load(self,abilitydict):
        if 'NAME' in abilitydict: self.name=abilitydict['NAME']
        if 'MAX' in abilitydict:
            self.maxnumraw=abilitydict['MAX']
            self.recomputeMax()
        if 'REMAINING' in abilitydict: self.numleft=int(abilitydict['REMAINING'])
        if 'REST' in abilitydict: 
            self.resttype=abilitydict['REST']
            if self.resttype.lower()=='none': self.resttype='' #remove legacy 'none' value
        if 'SPELLSLOT' in abilitydict: 
            if 'y' in abilitydict['SPELLSLOT'].lower(): self.spellslot=True
        if 'TEXT' in abilitydict: 
            self.text=escape_text(abilitydict['TEXT'])
            self.description=unescape_text(abilitydict['TEXT'])
    def recomputeMax(self):
        #MAX is either a literal count or a name whose current value supplies the maximum.
        try:
            self.maxnum=int(self.maxnumraw) #a plain integer maximum
            return
        except ValueError:
            pass #not a number: resolve the name below
        name=self.maxnumraw
        if name in [i[0] for i in self.c.allskills]: #a skill: use its computed bonus (at least 1)
            self.maxnum=max(1,self.c.cstats[name+'bonus'])
        elif name in ('STR','DEX','CON','INT','WIS','CHA'): #an ability score: use its modifier (at least 1)
            self.maxnum=max(1,statmod(self.c.cstats[name]))
        elif name=='PRO': #proficiency bonus, used as-is
            self.maxnum=self.c.cstats['PRO']
        else: #an unrecognized name (e.g. a typo): no uses available
            self.maxnum=0
    def refreshDisplay(self): #update the buttons without triggering a full character update
        if self.maxnum>0: 
            if self.spellslot: self.spellgui.useButton.setText(f"{self.numleft}/{self.maxnum}: {self.name}")
            self.gui.infoButton.setText(f"{self.numleft}/{self.maxnum}: {self.name}")
        else: 
            if self.spellslot: self.spellgui.useButton.setText(f"{self.numleft}: {self.name}")
            self.gui.infoButton.setText(f"{self.numleft}: {self.name}")
        if self.numleft==0: 
            if self.spellslot: self.spellgui.useButton.setEnabled(False)
            self.gui.useButton.setEnabled(False)
        else: 
            if self.spellslot: self.spellgui.useButton.setEnabled(True)
            self.gui.useButton.setEnabled(True)
    def update(self):
        self.recomputeMax()
        self.refreshDisplay()
        self.c.update()
    def use(self):
        if self.numleft>0: self.numleft-=1
        self.update()
    def unuse(self):
        self.numleft+=1
        self.update()
    def rest(self,resttype):
        #only cascade when uses actually refill: a rest that changes nothing needs no
        #refresh (Character.rest() ends with one update() that refreshes everything, and
        #the ability loop in Character.update() keeps displays current). A Long Rest used
        #to run a full cascade for every ability on both passes, even the ones already
        #full or of the other rest type.
        if resttype==self.resttype.upper() and self.numleft!=self.maxnum:
            self.numleft=self.maxnum
            self.update()
    def show(self):
        self.gui=AbilityWidget(self)
        if self.spellslot: self.spellgui=AbilityWidget(self,spellslot=True)
        self.recomputeMax()
        self.refreshDisplay() #paint this ability's own buttons only: the callers (newAbility, the load flow's final update()) settle the character. show() used to run a full c.update() cascade per ability, which - with equipment displays now refreshed inside every cascade - meant rebuilding every item's text once per ability on load
    def delete(self):
        #model-only: widget teardown is the widget's responsibility (see AbilityWidget.delete),
        #which must remove both the main-page and spell-page widgets of a spell-slot ability
        self.c.abilitylist.remove(self)
        self.c.markDirty() #deletion is saved data: mark modified even when no cascade runs
    def save(self):
        return f"%ABILITY\nNAME={self.name}\nMAX={self.maxnumraw}\nREMAINING={self.numleft}\nREST={self.resttype}\nSPELLSLOT={'YES' if self.spellslot else 'NO'}\nTEXT={self.text}\n\n" #maxnumraw (not maxnum) so that skill/score-based maximums stay dynamic across save/reload

class AbilityWidget(ContextWidget):
    def __init__(self,entity,spellslot=False):
        super().__init__(movable=not spellslot)
        self.entity=entity
        self.unuseButton=QPushButton(text='+',clicked=self.entity.unuse)
        self.unuseButton.setFixedWidth(self.unuseButton.sizeHint().height())
        self.layout.addWidget(self.unuseButton)
        if spellslot: 
            # self.useButton.setFlat(True)
            # self.uesButton.setStyleSheet("border: none;")# background: none;")
            self.useButton=QPushButton(text='?',clicked=self.entity.use)
            self.layout.addWidget(self.useButton)
            self.guiLocation=self.entity.c.gui.spellsPage.spellLVLLayouts[self.entity.name[0]]
            self.guiLocation.insertWidget(0,self)
        else: 
            self.useButton=QPushButton(text='-',clicked=self.entity.use)
            self.useButton.setFixedWidth(self.unuseButton.sizeHint().height())
            self.infoButton=QPushButton(text='?',clicked=self.showinfo)
            self.layout.addWidget(self.useButton)
            self.layout.addWidget(self.infoButton)
            self.guiLocation=self.entity.c.gui.mainPage.cAbilityLayout
            self.guiLocation.insertWidget(self.guiLocation.count()-1,self)
    def delete(self): #override ContextWidget: a spell-slot ability owns two widgets (main page + Spells page); remove both, then the model
        for w in (self.entity.gui,self.entity.spellgui):
            if w is not None: w.removeSelf()
        self.entity.delete()
    def edit(self):
        dialog=AbilityDialog(self.entity.c,self.entity)
        if dialog.exec()==QDialog.Accepted:
            newDict=dialog.getData()
            self.entity.load(newDict)
            self.entity.update()
    def moveUp(self):
        if self.move(self.entity,self.entity.c.abilitylist,self.guiLocation,up=True): self.entity.c.update()
    def moveDown(self):
        if self.move(self.entity,self.entity.c.abilitylist,self.guiLocation,up=False): self.entity.c.update()

class AbilityDialog(QDialog5e):
    def __init__(self,c,oldAbility=None):
        super().__init__()
        self.c=c
        self.setWindowTitle('New Ability')
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        formLayout=QFormLayout()
        self.name=QLineEdit()
        self.maxuse=QLineEdit()
        self.resttype=QComboBox()
        self.resttype.addItem('','')
        self.resttype.addItem('Short Rest','SR')
        self.resttype.addItem('Long Rest','LR')
        self.resttype.addItem('Day','Day')
        self.description=QTextEdit()
        self.spellslot=QCheckBox()
        formLayout.addRow('Name:',self.name)
        formLayout.addRow('Maximum Uses (optional, enter an integer or a skill/ability score name)',self.maxuse)
        formLayout.addRow('Resets on:',self.resttype)
        if oldAbility is None: formLayout.addRow('Spellslot?',self.spellslot) #hide the spellslot toggle when editing to avoid GUI Character/Spells page desync
        formLayout.addRow('Description:',self.description)
        mainLayout.addLayout(formLayout)
        self.addButtonBox(mainLayout)
        if oldAbility is not None:
            self.name.setText(oldAbility.name)
            self.maxuse.setText(str(oldAbility.maxnumraw)) #str() because maxnumraw is an int for legacy abilities saved without a MAX line
            self.resttype.setCurrentIndex(self.resttype.findData(oldAbility.resttype))
            self.description.setText(oldAbility.description)
            if oldAbility.spellslot: self.spellslot.setChecked(True)
    def verifyData(self):
        if not self.validateName(): return
        if self.spellslot.isChecked() and self.name.text()[0] not in [str(i) for i in range(10)]:
            QMessageBox.warning(self,'Invalid Name','The first character of a Spell Slot name must start with [0-9] to assign an appropriate level.')
            return
        if len(self.maxuse.text().strip())>0:
            try: maxnum=int(self.maxuse.text().strip())
            except ValueError: 
                if self.maxuse.text().strip() not in [i[0] for i in self.c.allskills]+['PRO','STR','DEX','CON','INT','WIS','CHA']: 
                    QMessageBox.warning(self,'Invalid Maximum Uses','Invalid Maximum Uses. Valid inputs are: an integer, '+', '.join([i[0] for i in self.c.allskills]+['PRO','STR','DEX','CON','INT','WIS','CHA'])) 
                    return 
        self.accept()
    def getData(self):
        return {'NAME':self.name.text().strip(),'MAX':self.maxuse.text().strip(),'REST':self.resttype.currentData(),'SPELLSLOT':'y' if self.spellslot.isChecked() else 'n','TEXT':self.description.toPlainText().strip()}
    

from PySide6.QtWidgets import QVBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit, QComboBox, QCheckBox
from gui.common import ContextWidget, QDialog5e, NoWheelSpinBox
from utilities import statmod, parseMods, escape_text, unescape_text

class Equipment():
    def __init__(self,equipdict,c):
        self.c=c
        self.mods=[]
        self.hitdamage=[0,0]
        self.scaling='no' 
        self.equipped=False
        self.prof=False
        self.maxdex=None
        self.description='(No Description)'
        self.text=''
        self.gui=None
        self.load(equipdict)
        self.update()
    def load(self,equipdict):
        #data keys absent from equipdict mean "cleared", not "keep the old value": the edit
        #dialog omits fields the user emptied. At construction the resets are identical to
        #the __init__ defaults, so file loading is unaffected. EQUIPPED is the exception -
        #the edit flow manages equip state itself and never emits the key.
        self.name=equipdict.get('NAME','?')
        self.mods=parseMods(equipdict.get('MODS',''), self.c.modKeys, f"equipment '{self.name}'")
        hitdamage=equipdict.get('HITDAMAGE','')
        self.hitdamage=[int(hitdamage.split()[0]),hitdamage.split()[1]] if hitdamage.strip() else [0,0] #token split unchanged (see B5: spaces in the damage part are a known migration-era issue)
        self.scaling=equipdict.get('SCALING','no')
        self.prof=equipdict.get('PROF','').strip().lower() in ('y','yes')
        maxdex=equipdict.get('MAXDEX','')
        self.maxdex=int(maxdex) if maxdex.strip() else None
        if 'EQUIPPED' in equipdict: #tuple membership, not substring: 'e' in 'yes' used to match
            if equipdict['EQUIPPED'].strip().lower() in ('y','yes'): self.equipped=True
            elif equipdict['EQUIPPED'].strip().lower() in ('n','no'): self.equipped=False
        if 'TEXT' in equipdict: 
            self.text=escape_text(equipdict['TEXT'])
            self.description=unescape_text(equipdict['TEXT'])
        else: self.text=''; self.description='(No Description)'
        if self.equipped: self.enable()
    def update(self,upc=False,upe=False): #need to update again after character update if ability scores change for calculating to hit and damage, prevent infinite recursion with upc and upe
        tempstring=f"{self.name}"
        for mod in self.mods:
            if mod[1]!=0: tempstring+=f", {mod[1]:+d} {mod[0]}"
        if str(self.hitdamage[1])!='0':
            if self.prof:
                if self.scaling.lower() in ('str','dex','con','int','wis','cha'): tempstring+=f", To Hit:{self.hitdamage[0]+statmod(self.c.cstats[self.scaling])+self.c.cstats['PRO']:+d}, {self.hitdamage[1]}{statmod(self.c.cstats[self.scaling]):+d}"
                else: tempstring+=f", To Hit:{self.hitdamage[0]+self.c.cstats['PRO']:+d}, {self.hitdamage[1]}"
            else: 
                if self.scaling.lower() in ('str','dex','con','int','wis','cha'): tempstring+=f", To Hit:{self.hitdamage[0]+statmod(self.c.cstats[self.scaling]):+d}, {self.hitdamage[1]}{statmod(self.c.cstats[self.scaling]):+d}"
                else: tempstring+=f", To Hit:{self.hitdamage[0]:+d}, {self.hitdamage[1]}"
        if self.gui is not None:
            if self.equipped: self.gui.toggleButton.setText('\u2611')
            else: self.gui.toggleButton.setText('\u2610')
            self.gui.infoButton.setText(tempstring)
        if upc: 
            self.c.update()
            self.update()
        if upe:
            for i in self.c.equiplist: i.update()
    def enable(self):
        self.equipped=True
        for mod in self.mods:
            if mod[0]=='AC' and self.maxdex is not None and (self.maxdex<statmod(self.c.cstats['DEX']) or self.maxdex==0): #heavy armor, maxdex==0 and negative dex mod is not counted
                self.ACadded=mod[1]+self.maxdex-statmod(self.c.cstats['DEX']) #fix infinite AC exploit
                self.c.cstats[mod[0]]+=self.ACadded
            elif mod[0]=='AC' and self.maxdex is not None:
                self.ACadded=mod[1]
                self.c.cstats[mod[0]]+=self.ACadded
            else: self.c.cstats[mod[0]]+=mod[1]
        self.update(upc=True,upe=True)
    def disable(self):
        self.equipped=False
        for mod in self.mods:
            if mod[0]=='AC' and self.maxdex is not None and (self.maxdex<statmod(self.c.cstats['DEX']) or self.maxdex==0): #heavy armor, maxdex==0 and negative dex mod is not counted
                self.c.cstats[mod[0]]-=self.ACadded #fix infinite AC exploit
            elif mod[0]=='AC' and self.maxdex is not None: self.c.cstats[mod[0]]-=self.ACadded
            else: self.c.cstats[mod[0]]-=mod[1]
        self.update(upc=True,upe=True)
    def recomputeAC(self):
        #enable() snapshots ACadded at equip time; if DEX changes later (Edit Character,
        #or another item/feature with a DEX MOD), a MAXDEX-capped armor's stored AC
        #contribution is stale and the cap leaks. Re-derive the contribution from the
        #current DEX using enable()'s exact branch conditions; a no-op when nothing
        #changed. (Items with multiple AC mods are already broken by the single ACadded
        #snapshot - enable()/disable() misbehave there too - and this shifts their
        #numbers rather than fixing them; per-mod tracking is the durable fix, out of scope.)
        if not self.equipped: return
        for mod in self.mods:
            if mod[0]=='AC' and self.maxdex is not None:
                if self.maxdex!=0 and self.maxdex>=statmod(self.c.cstats['DEX']): new=mod[1] #under the cap: full contribution
                else: new=mod[1]+self.maxdex-statmod(self.c.cstats['DEX']) #capped (incl. heavy armor): DEX part held at the cap
                self.c.cstats['AC']+=new-self.ACadded
                self.ACadded=new
    def toggle(self):
        if self.equipped: self.disable()            
        else: self.enable()
    def show(self):
        self.gui=EquipWidget(self)
        self.update()
    def delete(self):
        if self.equipped: self.toggle()
        self.c.equiplist.remove(self)
    def save(self):
        tempstring=f"%EQUIP\nNAME={self.name}"
        if len(self.mods)>0: 
            tempstring+="\nMODS="
            for mod in self.mods: tempstring+=f"{mod[0]}:{mod[1]:+d}, "
            tempstring=tempstring[:-2]
        if str(self.hitdamage[1])!='0':tempstring+=f"\nHITDAMAGE={self.hitdamage[0]} {self.hitdamage[1]}"
        if self.scaling!='no':tempstring+=f"\nSCALING={self.scaling}"
        if self.prof: tempstring+="\nPROF=YES"
        if self.maxdex is not None: tempstring+=f"\nMAXDEX={self.maxdex:+d}"
        if self.equipped: tempstring+='\nEQUIPPED=YES'
        return tempstring+f'\nTEXT={self.text}\n\n'

class EquipWidget(ContextWidget):
    def __init__(self,entity):
        super().__init__(movable=True)
        self.entity=entity
        self.toggleButton=QPushButton(text='[?]',clicked=self.entity.toggle)
        self.toggleButton.setFixedWidth(self.toggleButton.sizeHint().height())
        self.layout.addWidget(self.toggleButton)
        self.infoButton=QPushButton(text=self.entity.name,clicked=self.showinfo)
        self.layout.addWidget(self.infoButton)
        self.guiLocation=self.entity.c.gui.mainPage.cEquipLayout
        self.guiLocation.insertWidget(self.guiLocation.count(),self)
    def edit(self):
        if self.entity.equipped: 
            self.entity.disable()
            reEnable=True
        else: reEnable=False
        dialog=EquipDialog(self.entity.c,self.entity)
        if dialog.exec()==QDialog.Accepted:
            newDict=dialog.getData()
            self.entity.load(newDict)
            if reEnable: self.entity.enable()
            self.entity.update(upc=True,upe=True)
    def moveUp(self):
        self.move(self.entity,self.entity.c.equiplist,self.guiLocation,up=True)
        self.entity.c.update()
    def moveDown(self):
        self.move(self.entity,self.entity.c.equiplist,self.guiLocation,up=False)
        self.entity.c.update()

class EquipDialog(QDialog5e):
    def __init__(self,c,oldEquip=None):
        super().__init__()
        self.c=c
        self.setWindowTitle('New Equipment')
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        formLayout=QFormLayout()
        self.name=QLineEdit()
        self.bonuses=QLineEdit()
        self.maxdex=NoWheelSpinBox()
        self.maxdexcheck=QCheckBox()
        self.tohit=QLineEdit()
        self.tohitstring='' #validated ToHit Damage string, filled in by verifyData
        self.scaling=QComboBox()
        self.scaling.addItems(['','STR','DEX','CON','INT','WIS','CHA'])
        self.prof=QCheckBox()
        self.description=QTextEdit()
        formLayout.addRow('Name:',self.name)
        formLayout.addRow('Bonuses (e.g. AC:3, STR:2):',self.bonuses)
        formLayout.addRow('Limits Max DEX Mod?',self.maxdexcheck)
        formLayout.addRow('Maximum DEX Mod:',self.maxdex)
        formLayout.addRow('To Hit/Damage (e.g. 1/1d6+1):',self.tohit)
        formLayout.addRow('Scaling:',self.scaling)
        formLayout.addRow('Proficient?',self.prof)
        formLayout.addRow('Description:',self.description)
        mainLayout.addLayout(formLayout)
        self.addButtonBox(mainLayout)
        if oldEquip is not None:
            self.name.setText(oldEquip.name)
            if len(oldEquip.mods)>0: self.bonuses.setText(', '.join([f'{i[0]}:{i[1]:+d}' for i in oldEquip.mods]))
            if oldEquip.maxdex is not None: 
                self.maxdexcheck.setChecked(True)
                self.maxdex.setValue(oldEquip.maxdex)
            if oldEquip.hitdamage!=[0,0]: self.tohit.setText(f'{oldEquip.hitdamage[0]}/{oldEquip.hitdamage[1]}') #slash-separated, the format this field validates (a space here made untouched fields fail validation on edit)
            if oldEquip.scaling!='no': self.scaling.setCurrentText(oldEquip.scaling)
            if oldEquip.prof: self.prof.setChecked(True)
            self.description.setText(oldEquip.description)
    def verifyData(self):
        if not self.validateName(): return
        if len(self.bonuses.text().strip())>0:
            try:
                temp=[mod.strip().split(':') for mod in self.bonuses.text().split(',')]
                for mod in temp: mod[1]=int(mod[1])
            except (ValueError, IndexError): #malformed bonus entries like "AC" or "AC:two"
                QMessageBox.warning(self,'Invalid Bonus Syntax','Invalid Bonus Syntax')
                return
            if not self.validateBonusKeys(temp): return
        if len(self.tohit.text().strip())>0:
            tohitparts=self.tohit.text().strip().split('/')
            try:
                tohit=int(tohitparts[0])
                damage=tohitparts[1].strip()
                if len(damage)<1: raise ValueError #empty damage portion, e.g. "0/"
                self.tohitstring=f"{tohit} {damage}"
            except (ValueError, IndexError): #malformed To Hit/Damage entries like "d6" or "1/"
                QMessageBox.warning(self,'Invalid To Hit/Damage Syntax','Invalid To Hit/Damage Syntax. Expected format: ToHit/Damage (e.g. 1/1d6+1).')
                return
        else: self.tohitstring=''
        self.accept()
    def getData(self):
        outdict={'NAME':self.name.text().strip()}
        if len(self.tohitstring)>0: outdict['HITDAMAGE']=self.tohitstring #use the string validated by verifyData instead of re-parsing the field
        if len(self.bonuses.text().strip())>0: outdict['MODS']=self.bonuses.text().strip()
        if self.prof.isChecked(): outdict['PROF']="YES"
        else: outdict['PROF']="NO"
        if self.maxdexcheck.isChecked(): outdict['MAXDEX']=self.maxdex.value()
        if self.scaling.currentText()!='': outdict['SCALING']=self.scaling.currentText()
        if self.description.toPlainText().strip()!='': outdict['TEXT']=self.description.toPlainText().strip()
        return outdict
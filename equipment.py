from PySide6.QtWidgets import QVBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit, QComboBox, QCheckBox
from gui.common import ContextWidget, QDialog5e, NoWheelSpinBox
from utilities import statmod, parse_mods, escape_text, unescape_text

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
    def load(self,equipdict):
        #data keys absent from equipdict mean "cleared", not "keep the old value": the edit
        #dialog omits fields the user emptied. At construction the resets are identical to
        #the __init__ defaults, so file loading is unaffected. EQUIPPED is the exception -
        #the edit flow manages equip state itself and never emits the key.
        self.name=equipdict.get('NAME','?')
        self.mods=parse_mods(equipdict.get('MODS',''), self.c.modKeys, f"equipment '{self.name}'")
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
    def refresh_display(self):
        #the display half of the refresh: rebuild this item's info button (name, mods,
        #to-hit/damage derived from the CURRENT cstats - the scaling stat and PRO) and
        #the equip glyph. Character.update() calls this for every item in the equiplist
        #on every update, so a stat change from anywhere (character edit, feature,
        #equip toggle) can never leave a weapon's to-hit stale. Never calls back into
        #the character, so it cannot recurse; no-ops while the widget doesn't exist yet
        #(mid-load), where the old code built display strings that were thrown away.
        if self.gui is None: return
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
        if self.equipped: self.gui.toggleButton.setText('\u2611')
        else: self.gui.toggleButton.setText('\u2610')
        self.gui.infoButton.setText(tempstring)
    def enable(self):
        self.equipped=True
        for mod in self.mods:
            if mod[0]!='AC': self.c.cstats[mod[0]]+=mod[1] #AC is derived: Character.recompute_ac() owns it (see ac_contribution)
        self.c.update() #the single cascade: refreshes cstats-derived values AND every equipment display (Character.update's refresh loop)
    def disable(self):
        self.equipped=False
        for mod in self.mods:
            if mod[0]!='AC': self.c.cstats[mod[0]]-=mod[1] #AC is derived: Character.recompute_ac() owns it (see ac_contribution)
        self.c.update()
    def ac_contribution(self,dexmod):
        #this item's net effect on the sheet's AC, as a pure function of (mods, maxdex,
        #DEX modifier): its AC mods in full, minus the part of the sheet's global DEX
        #portion that this item's cap reclaims. The sheet counts the DEX modifier once
        #for the whole character (Character.recompute_ac); heavy armor (maxdex 0) reclaims
        #all of it - DEX never counts toward AC, bonus or penalty - while a capped armor
        #reclaims only the excess over its cap, and an uncapped item reclaims nothing.
        #Nothing is stored on the item, so the contribution can never go stale.
        if not self.equipped: return 0
        total=0
        for mod in self.mods:
            if mod[0]=='AC': total+=mod[1]
        if self.maxdex is None: return total
        if self.maxdex==0: return total-dexmod
        return total-max(0,dexmod-self.maxdex)
    def toggle(self):
        if self.equipped: self.disable()            
        else: self.enable()
    def show(self):
        self.gui=EquipWidget(self)
        self.refresh_display()
    def delete(self):
        if self.equipped: self.toggle()
        self.c.equiplist.remove(self)
        self.c.mark_dirty() #deletion is saved data: mark modified even when no cascade runs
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
        self.infoButton=QPushButton(text=self.entity.name,clicked=self.show_info)
        self.layout.addWidget(self.infoButton)
        self.guiLocation=self.entity.c.gui.mainPage.cEquipLayout
        self.guiLocation.insertWidget(self.guiLocation.count(),self)
    def edit(self):
        #the dialog opens FIRST: canceling must be a clean no-op. (The old code disabled
        #an equipped item before the dialog and never re-enabled it on Rejected, so
        #canceling silently unequipped the item - AC dropped, sheet marked modified.)
        dialog=EquipDialog(self.entity.c,self.entity)
        if dialog.exec()==QDialog.Accepted:
            wasEquipped=self.entity.equipped
            if wasEquipped: self.entity.disable() #strip the old mods before re-loading (mirrors FeatureWidget.edit)
            newDict=dialog.get_data()
            self.entity.load(newDict)
            if wasEquipped: self.entity.enable() #enable()'s c.update() cascade refreshes every display
            else:
                #an unequipped item's mods are not in cstats and its AC contribution is 0,
                #so only its own display and the saved data can have changed (ItemWidget.edit pattern)
                self.entity.refresh_display()
                self.entity.c.mark_dirty()
    def move_up(self):
        if self.move(self.entity,self.entity.c.equiplist,self.guiLocation,up=True): self.entity.c.update()
    def move_down(self):
        if self.move(self.entity,self.entity.c.equiplist,self.guiLocation,up=False): self.entity.c.update()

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
        self.tohitstring='' #validated ToHit Damage string, filled in by verify_data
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
        self.add_button_box(mainLayout)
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
    def verify_data(self):
        if not self.validate_name(): return
        if len(self.bonuses.text().strip())>0:
            try:
                temp=[mod.strip().split(':') for mod in self.bonuses.text().split(',')]
                for mod in temp: mod[1]=int(mod[1])
            except (ValueError, IndexError): #malformed bonus entries like "AC" or "AC:two"
                QMessageBox.warning(self,'Invalid Bonus Syntax','Invalid Bonus Syntax')
                return
            if not self.validate_bonus_keys(temp): return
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
    def get_data(self):
        outdict={'NAME':self.name.text().strip()}
        if len(self.tohitstring)>0: outdict['HITDAMAGE']=self.tohitstring #use the string validated by verify_data instead of re-parsing the field
        if len(self.bonuses.text().strip())>0: outdict['MODS']=self.bonuses.text().strip()
        if self.prof.isChecked(): outdict['PROF']="YES"
        else: outdict['PROF']="NO"
        if self.maxdexcheck.isChecked(): outdict['MAXDEX']=self.maxdex.value()
        if self.scaling.currentText()!='': outdict['SCALING']=self.scaling.currentText()
        if self.description.toPlainText().strip()!='': outdict['TEXT']=self.description.toPlainText().strip()
        return outdict
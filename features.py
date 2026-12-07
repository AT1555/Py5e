from PySide6.QtWidgets import QVBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit
from gui.common import ContextWidget, QDialog5e
from utilities import parse_mods, escape_text, unescape_text

class Feature():
    def __init__(self,featdict,c):
        self.c=c
        self.name='?'
        self.mods=[]
        self.description='(No Description)'
        self.text=''
        self.load(featdict)
        self.enable()
    def load(self,featdict):
        if 'NAME' in featdict: self.name=featdict['NAME']
        if 'MODS' in featdict: 
            self.mods=parse_mods(featdict['MODS'], self.c.modKeys, f"feature '{self.name}'")
        if 'TEXT' in featdict: 
            self.text=escape_text(featdict['TEXT'])
            self.description=unescape_text(featdict['TEXT'])
    def show(self):
        self.gui=FeatureWidget(self)
    def delete(self):
        self.c.featurelist.remove(self)
        self.disable()
        self.c.update()
    def enable(self):
        for mod in self.mods:
            if mod[0]!='AC': self.c.cstats[mod[0]]+=mod[1] #AC is derived: Character.recompute_ac() owns it (AC mods are enumerated there, not applied here)
        self.c.update()
    def disable(self):
        for mod in self.mods:
            if mod[0]!='AC': self.c.cstats[mod[0]]-=mod[1] #AC is derived: Character.recompute_ac() owns it (AC mods are enumerated there, not applied here)
        self.c.update()
    def save(self):
        tempstring=f"%FEATURE\nNAME={self.name}"
        if len(self.mods)>0: 
            tempstring+="\nMODS="
            for mod in self.mods: tempstring+=f"{mod[0]}:{mod[1]:+d}, "
            tempstring=tempstring[:-2]
        return tempstring+f'\nTEXT={self.text}\n\n'

class FeatureWidget(ContextWidget):
    def __init__(self,entity):
        super().__init__(movable=True)
        self.entity=entity
        self.button=QPushButton(text=self.entity.name,clicked=self.show_info)
        self.layout.addWidget(self.button)
        self.guiLocation=self.entity.c.gui.mainPage.featureLayout
        self.guiLocation.insertWidget(self.guiLocation.count()-1,self) #before the trailing stretch, matching the abilities section
    def edit(self):
        dialog=FeatureDialog(self.entity.c,self.entity)
        if dialog.exec()==QDialog.Accepted:
            self.entity.disable()
            newdict=dialog.get_data()
            self.entity.load(newdict)
            self.button.setText(self.entity.name)
            self.entity.enable()
    def move_up(self):
        if self.move(self.entity,self.entity.c.featurelist,self.guiLocation,up=True): self.entity.c.update()
    def move_down(self):
        if self.move(self.entity,self.entity.c.featurelist,self.guiLocation,up=False): self.entity.c.update()

class FeatureDialog(QDialog5e):
    def __init__(self,c,oldFeature=None):
        super().__init__()
        self.c=c
        self.setWindowTitle('New Feature')
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        formLayout=QFormLayout()
        self.name=QLineEdit()
        self.bonuses=QLineEdit()
        self.description=QTextEdit()
        formLayout.addRow('Name:',self.name)
        formLayout.addRow('Bonuses (e.g. AC:3, STR:2):',self.bonuses)
        formLayout.addRow('Description',self.description)
        mainLayout.addLayout(formLayout)
        self.add_button_box(mainLayout)
        if oldFeature is not None:
            self.name.setText(oldFeature.name)
            if len(oldFeature.mods)>0: self.bonuses.setText(', '.join([f'{i[0]}:{i[1]:+d}' for i in oldFeature.mods]))
            self.description.setText(oldFeature.description)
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
        self.accept()
    def get_data(self):
        return {'NAME':self.name.text().strip(),'MODS':self.bonuses.text().strip(),'TEXT':self.description.toPlainText().strip()}
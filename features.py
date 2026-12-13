from PySide6.QtWidgets import QVBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit
from gui.common import ContextWidget, QDialog5e
from utilities import parse_mods, parse_mod_entry, NO_DESCRIPTION

class Feature():
    def __init__(self,featdict,c):
        self.c=c
        self.name='?'
        self.mods=[]
        self.text=''
        self.load(featdict)
        #constructors apply their mods silently: the caller settles (Character.load
        #ends with one update(); MainWindow.new_feature appends, shows, then updates).
        #The cascade here used to fire once per feature on load and per new feature -
        #always redundant, because the caller's own cascade recomputes everything
        self.enable(refresh=False)
    def load(self,featdict):
        #canonical document shape (see sheetfile.py): lowercase keys, typed values, real-newline text
        if 'name' in featdict: self.name=featdict['name']
        if 'mods' in featdict: 
            self.mods=parse_mods(featdict['mods'], self.c.modKeys, f"feature '{self.name}'")
        if 'text' in featdict: self.text=featdict['text']
        self.description=self.text.strip() or NO_DESCRIPTION #the one derivation rule all four entity classes share (see Ability.load)
    def show(self):
        self.gui=FeatureWidget(self)
    def delete(self):
        self.c.featurelist.remove(self)
        #disable() strips the mods and cascades once: the feature is already out of
        #featurelist, so that single cascade is the complete post-delete refresh (AC,
        #Jack of All Trades, skills, ability maximums, displays) - a second c.update()
        #here used to recompute the identical state for nothing
        self.disable()
    def enable(self,refresh=True):
        for mod in self.mods:
            if mod[0]!='AC': self.c.cstats[mod[0]]+=mod[1] #AC is derived: Character.recompute_ac() owns it (AC mods are enumerated there, not applied here)
        #refresh=False: the edit flow applies/strips mods silently and runs its single
        #cascade at the end (see FeatureWidget.edit) - cascading between strip and
        #re-apply clamped HP against the transiently stripped MAXHP
        if refresh: self.c.update()
    def disable(self,refresh=True):
        for mod in self.mods:
            if mod[0]!='AC': self.c.cstats[mod[0]]-=mod[1] #AC is derived: Character.recompute_ac() owns it (AC mods are enumerated there, not applied here)
        if refresh: self.c.update() #see enable(): refresh=False defers the cascade to the edit flow's single final pass
    def save(self):
        #canonical document shape (see sheetfile.py): mods as 'KEY:VAL' entries, parse_mods reads them back
        return {'name':self.name,'mods':[f'{mod[0]}:{mod[1]:+d}' for mod in self.mods],'text':self.text}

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
            #strip and re-apply SILENTLY, then cascade once: cascading between the two
            #clamped HP against the transiently stripped MAXHP (even a name-only edit
            #lost HP), and nothing observed the stripped state anyway - the single
            #final cascade is the complete post-edit refresh and the dirty mark
            self.entity.disable(refresh=False)
            newdict=dialog.get_data()
            self.entity.load(newdict)
            self.button.setText(self.entity.name)
            self.entity.enable(refresh=False)
            self.entity.c.update()
    def move_up(self):
        if self.move(self.entity,self.entity.c.featurelist,self.guiLocation,up=True): self.entity.c.mark_dirty()
    def move_down(self):
        if self.move(self.entity,self.entity.c.featurelist,self.guiLocation,up=False): self.entity.c.mark_dirty()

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
            self.description.setText(oldFeature.text) #the saved field, never .description: the display field's '(No Description)' placeholder would round-trip into the sheet on any edit
    def verify_data(self):
        if not self.validate_name(): return
        if len(self.bonuses.text().strip())>0:
            try:
                #parse_mod_entry is the single shape definition (the file layer and parse_mods
                #use it too), so the dialog can no longer accept an entry the model would
                #reject: multi-colon entries like 'AC:3:+1' used to pass this ad-hoc check
                #and then raise in Feature.load
                temp=[parse_mod_entry(mod) for mod in self.bonuses.text().split(',')]
            except ValueError as exc: #the error names the offending entry: show it to the user
                QMessageBox.warning(self,'Invalid Bonus Syntax',f'Invalid Bonus Syntax. {exc}')
                return
            if not self.validate_bonus_keys(temp): return
        self.accept()
    def get_data(self):
        #canonical document shape: mods as a list of 'KEY:VAL' entries (parse_mods validates)
        mods=[mod.strip() for mod in self.bonuses.text().split(',')] if self.bonuses.text().strip() else []
        return {'name':self.name.text().strip(),'mods':mods,'text':self.description.toPlainText().strip()}
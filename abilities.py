from PySide6.QtWidgets import QVBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit, QComboBox, QCheckBox
from gui.common import ContextWidget, QDialog5e, pin_width_to_height
from utilities import statmod, ABILITY_SCORES, NO_DESCRIPTION

class Ability():
    def __init__(self,abilitydict,c):
        self.c=c
        self.name='(N/A)'
        self.maxnum=0
        self.maxnumraw=0
        self.numleft=0
        self.resttype=''
        self.spellslot=False
        self.text=''
        self.gui=None #non-spell-slot widget on the main page; created in show()
        self.spellgui=None #spell-slot widget on the Spells page; created in show() only if spellslot
        self.load(abilitydict)
    def load(self,abilitydict):
        #canonical document shape (see sheetfile.py): lowercase keys, typed values, real-newline text.
        #Absent keys keep the current value: at construction that is the __init__ default
        #(a file load); AbilityDialog emits every key except 'remaining' (below), which it
        #means to omit. Equipment.load resets absent keys to defaults instead (sheetfile.py)
        if 'name' in abilitydict: self.name=abilitydict['name']
        if 'max' in abilitydict:
            raw=abilitydict['max']
            #a negative literal maximum is meaningless: clamp it here, on the raw value,
            #so the corrected number is what the next save writes. Only the plain-integer
            #form is clamped - a name ('CHA', 'Perception') resolves in recompute_max,
            #which floors the result at 1, and a legacy stringified negative is floored
            #there too (see recompute_max).
            if isinstance(raw,int) and raw<0: raw=0
            self.maxnumraw=raw
            self.recompute_max()
        if 'remaining' in abilitydict: self.numleft=max(0,int(abilitydict['remaining'])) #uses can never go below zero: a hand-edited negative count floors at 0 and the sheet still opens. AbilityDialog never emits 'remaining': an edit keeps the current count - uses are not part of the edit form
        if 'rest' in abilitydict: self.resttype=abilitydict['rest']
        if 'spellslot' in abilitydict: self.spellslot=bool(abilitydict['spellslot'])
        if 'text' in abilitydict: self.text=abilitydict['text']
        #the display field derives from the saved text on every load - the one rule
        #all four entity classes share: the stripped text, or the popup's placeholder
        #when empty (utilities.NO_DESCRIPTION). The old rule fell back to the
        #placeholder only when the key was absent, which never happens on a saved
        #sheet (the writer emits every key), so a saved entity with an empty
        #description loaded with description='' and the info popup came up empty.
        self.description=self.text.strip() or NO_DESCRIPTION
    def recompute_max(self):
        #MAX is either a literal count or a name whose current value supplies the maximum.
        try:
            self.maxnum=max(0,int(self.maxnumraw)) #a plain integer maximum, floored at 0 (a legacy stringified negative is meaningless: uses never go below zero)
            return
        except ValueError:
            pass #not a number: resolve the name below
        name=self.maxnumraw
        if name in [i[0] for i in self.c.allskills]: #a skill: use its computed bonus (at least 1)
            self.maxnum=max(1,self.c.cstats[name+'bonus'])
        elif name in ABILITY_SCORES: #an ability score: use its modifier (at least 1)
            self.maxnum=max(1,statmod(self.c.cstats[name]))
        elif name=='PRO': #proficiency bonus, used as-is
            self.maxnum=self.c.cstats['PRO']
        else: #an unrecognized name (e.g. a typo): no uses available
            self.maxnum=0
    def refresh_display(self): #update the buttons without triggering a full character update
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
        #rule: this method runs whenever the ability's OWN saved data changed (use,
        #unuse, edit, a rest refill) - none of which alters anything derived from
        #cstats - so it repaints itself and marks the sheet dirty WITHOUT cascading.
        #The cascade it used to run rebuilt every label on the sheet for a number
        #only this ability displays, and made a Long Rest pay one full cascade per
        #refilled ability. The repaint below is the load-bearing part: the ability
        #loop in Character.update() repaints only when the MAX changed, so use-count
        #changes (numleft) are painted nowhere else.
        self.recompute_max()
        self.refresh_display()
        self.c.mark_dirty()
    def use(self):
        if self.numleft>0: self.numleft-=1
        self.update()
    def unuse(self):
        #deliberately unbounded: the use count is a flexible tracker, not capped at
        #maxnum - uses granted mid-session (or counted differently than the sheet's
        #maximum) can still be tracked, and a rest settles the count back to maxnum.
        #Do not "fix" this by clamping to maxnum.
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
        self.recompute_max()
        self.refresh_display() #paint this ability's own buttons only: the callers (new_ability, the load flow's final update()) settle the character. show() used to run a full c.update() cascade per ability, which - with equipment displays now refreshed inside every cascade - meant rebuilding every item's text once per ability on load
    def delete(self):
        #model-only: widget teardown is the widget's responsibility (see AbilityWidget.delete),
        #which must remove both the main-page and spell-page widgets of a spell-slot ability
        self.c.abilitylist.remove(self)
        self.c.mark_dirty() #deletion is saved data: mark modified even when no cascade runs
    def save(self):
        #canonical document shape (see sheetfile.py); maxnumraw (not maxnum) so that
        #skill/score-based maximums stay dynamic across save/reload
        return {'name':self.name,'max':self.maxnumraw,'remaining':self.numleft,'rest':self.resttype,'spellslot':self.spellslot,'text':self.text}

class AbilityWidget(ContextWidget):
    def __init__(self,entity,spellslot=False):
        super().__init__(movable=not spellslot)
        self.entity=entity
        self.unuseButton=QPushButton(text='+',clicked=self.entity.unuse)
        pin_width_to_height(self.unuseButton) #square icon button: stays square across font-size changes
        self.layout.addWidget(self.unuseButton)
        if spellslot: 
            self.useButton=QPushButton(text='?',clicked=self.entity.use)
            self.layout.addWidget(self.useButton)
            self.guiLocation=self.entity.c.gui.spellsPage.spellLVLLayouts[self.entity.name[0]]
            self.guiLocation.insertWidget(0,self)
        else: 
            self.useButton=QPushButton(text='-',clicked=self.entity.use)
            pin_width_to_height(self.useButton) #square icon button, matched to its '+' sibling
            self.infoButton=QPushButton(text='?',clicked=self.show_info)
            self.layout.addWidget(self.useButton)
            self.layout.addWidget(self.infoButton)
            self.guiLocation=self.entity.c.gui.mainPage.cAbilityLayout
            self.guiLocation.insertWidget(self.guiLocation.count()-1,self)
    def delete(self): #override ContextWidget: a spell-slot ability owns two widgets (main page + Spells page); remove both, then the model
        for w in (self.entity.gui,self.entity.spellgui):
            if w is not None: w.remove_self()
        self.entity.delete()
    def edit(self):
        dialog=AbilityDialog(self.entity.c,self.entity)
        if dialog.exec()==QDialog.Accepted:
            newDict=dialog.get_data()
            #a spell-slot ability's Spells-page column is picked by the first
            #character of its name (AbilityWidget.__init__), so an edit that
            #changes that character must move the column widget too - otherwise
            #it stays under the old level's heading until the sheet is reloaded
            #(the saved name itself was always correct). Capture the old level
            #before load() replaces the name. The main-page widget never moves:
            #every ability owns exactly one slot there.
            oldLevel=self.entity.name[0] if self.entity.spellslot else None
            self.entity.load(newDict)
            self.entity.update()
            if oldLevel is not None and self.entity.name[0]!=oldLevel:
                column=self.entity.spellgui
                newLocation=self.entity.c.gui.spellsPage.spellLVLLayouts[self.entity.name[0]]
                column.guiLocation.removeWidget(column)
                newLocation.insertWidget(0,column) #slots sit at the top of their column, as at construction
                column.guiLocation=newLocation
    def move_list(self):
        return self.entity.c.abilitylist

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
        self.add_button_box(mainLayout)
        if oldAbility is not None:
            self.name.setText(oldAbility.name)
            self.maxuse.setText(str(oldAbility.maxnumraw)) #str() because maxnumraw is an int for legacy abilities saved without a MAX line
            idx=self.resttype.findData(oldAbility.resttype)
            if idx==-1:
                #a hand-written REST value the combo does not offer (Ability.load
                #keeps unknown rest types exactly as written): keep it listed and
                #selected, so accepting an unrelated edit cannot silently drop it -
                #the treatment EquipDialog gives an unknown scaling and SpellDialog
                #an orphaned lookup. Without this, findData's -1 selects nothing,
                #get_data returns rest: None, and the next rest crashes on
                #None.upper() (and the save hands None to tomli_w - TOML has no null)
                self.resttype.insertItem(0,oldAbility.resttype,oldAbility.resttype)
                idx=0
            self.resttype.setCurrentIndex(idx)
            self.description.setPlainText(oldAbility.text) #the saved field, never .description: the display field's '(No Description)' placeholder would round-trip into the sheet on any edit; setPlainText, not setText: literal text, never rich text (markup would be reinterpreted and written back by get_data)
            if oldAbility.spellslot: self.spellslot.setChecked(True)
    def verify_data(self):
        if not self.validate_name(): return
        #the first-character check looks at the STRIPPED text because that is what
        #get_data saves: ' 3 Fire Bolt' saves as '3 Fire Bolt', a valid spell-slot
        #name - the raw-text check rejected it (validate_name has already refused a
        #whitespace-only name, so strip()[0] cannot index an empty string)
        if self.spellslot.isChecked() and self.name.text().strip()[0] not in [str(i) for i in range(10)]:
            QMessageBox.warning(self,'Invalid Name','The first character of a Spell Slot name must start with [0-9] to assign an appropriate level.')
            return
        if len(self.maxuse.text().strip())>0:
            try: maxnum=int(self.maxuse.text().strip())
            except ValueError: 
                if self.maxuse.text().strip() not in [i[0] for i in self.c.allskills]+['PRO',*ABILITY_SCORES]: 
                    QMessageBox.warning(self,'Invalid Maximum Uses','Invalid Maximum Uses. Valid inputs are: an integer, '+', '.join([i[0] for i in self.c.allskills]+['PRO',*ABILITY_SCORES])) 
                    return 
            else:
                if maxnum<0: #uses floor at zero: a negative maximum is meaningless - refuse it at the source (a file-loaded negative is clamped by Ability.load)
                    QMessageBox.warning(self,'Invalid Maximum Uses','Maximum Uses cannot be negative: uses floor at zero.')
                    return
        self.accept()
    def get_data(self):
        #canonical document shape; 'spellslot' is safe to emit even when editing (the row is
        #hidden then, but the checkbox is prefilled with the ability's current value)
        return {'name':self.name.text().strip(),'max':self.maxuse.text().strip(),'rest':self.resttype.currentData(),'spellslot':self.spellslot.isChecked(),'text':self.description.toPlainText().strip()}
    

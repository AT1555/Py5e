from PySide6.QtWidgets import QVBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit, QComboBox, QCheckBox
from gui.common import ContextWidget, QDialog5e, NoWheelSpinBox, pin_width_to_height
from utilities import statmod, parse_mods, format_mods, parse_mod_entry, ABILITY_SCORES, NO_DESCRIPTION

class Equipment():
    def __init__(self,equipdict,c):
        self.c=c
        self.mods=[]
        self.hitdamage=[0,'0'] #one consistent shape: [to-hit int, damage string]; '0' damage means "no weapon"
        self.scaling='no' 
        self.equipped=False
        self.prof=False
        self.maxdex=None
        self.text=''
        self.gui=None
        self.load(equipdict)
    def load(self,equipdict):
        #canonical document shape (see sheetfile.py): lowercase keys, typed values, real-newline text.
        #data keys absent from equipdict mean "cleared", not "keep the old value": the edit
        #dialog omits fields the user emptied. At construction the resets are identical to
        #the __init__ defaults, so file loading is unaffected. 'equipped' is the exception -
        #the edit flow manages equip state itself and never emits the key.
        self.name=equipdict.get('name','?')
        self.mods=parse_mods(equipdict.get('mods',[]), self.c.modKeys, f"equipment '{self.name}'")
        self.hitdamage=equipdict.get('hitdamage',[0,'0'])
        #a valid ability score is stored canonical - uppercase, the form the dialog's
        #combo offers and refresh_display looks up. A hand-edited 'dex' worked at
        #runtime (refresh_display normalizes case) but was silently reset to 'no' on
        #the first accepted edit: the combo cannot display 'dex', so get_data omitted
        #the key and this default overwrote it. Unknown values stay exactly as
        #written - they do nothing at runtime, and erasing hand-written text is worse
        #than keeping it; 'no', '' and anything unrecognized are untouched by the
        #membership check.
        scaling=equipdict.get('scaling','no')
        self.scaling=scaling.upper() if scaling.upper() in ABILITY_SCORES else scaling
        self.prof=bool(equipdict.get('prof',False))
        self.maxdex=equipdict.get('maxdex')
        if 'equipped' in equipdict: self.equipped=bool(equipdict['equipped'])
        if 'text' in equipdict: self.text=equipdict['text']
        else: self.text='' #absent means cleared: the edit dialog omits fields the user emptied
        self.description=self.text.strip() or NO_DESCRIPTION #the one derivation rule all four entity classes share (see Ability.load)
        #constructors apply their mods silently: the caller settles (Character.load
        #ends with one update(); the edit flow runs its own single cascade). The
        #cascade here used to fire once per equipped item on load - always redundant,
        #because the caller's own cascade recomputes everything
        if self.equipped: self.enable(refresh=False)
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
            #to-hit = base + PRO (if proficient) + scaling modifier (if the weapon
            #scales with an ability); the damage suffix is the scaling modifier itself.
            #The two contributions are independent and additive, so adding them once
            #replaces the four prof x scaling branches (byte-identical output; pinned
            #by test_refresh_display_to_hit_covers_every_branch)
            tohit=self.hitdamage[0]
            if self.prof: tohit+=self.c.cstats['PRO']
            dmg_suffix=''
            #normalize: the guard and the cstats lookup must agree on case - a
            #hand-edited 'Str' used to pass the case-insensitive guard (scaling.lower())
            #and then KeyError the case-sensitive lookup (cstats[scaling])
            scaling=self.scaling.upper()
            if scaling in ABILITY_SCORES:
                sm=statmod(self.c.cstats[scaling])
                tohit+=sm
                dmg_suffix=f"{sm:+d}"
            tempstring+=f", To Hit:{tohit:+d}, {self.hitdamage[1]}{dmg_suffix}"
        if self.equipped: self.gui.toggleButton.setText('\u2611')
        else: self.gui.toggleButton.setText('\u2610')
        self.gui.infoButton.setText(tempstring)
    def enable(self,refresh=True):
        self.equipped=True
        self.c.apply_mods(self.mods, +1) #the AC-skip rule lives in Character.apply_mods
        #refresh=False: the edit flow applies/strips mods silently and runs its single
        #cascade at the end (see EquipWidget.edit) - cascading between strip and
        #re-apply clamped HP against the transiently stripped MAXHP
        if refresh: self.c.update() #the single cascade: refreshes cstats-derived values AND every equipment display (Character.update's refresh loop)
    def disable(self,refresh=True):
        self.equipped=False
        self.c.apply_mods(self.mods, -1) #the AC-skip rule lives in Character.apply_mods
        if refresh: self.c.update() #see enable(): refresh=False defers the cascade to the edit flow's single final pass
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
        #canonical document shape (see sheetfile.py): hitdamage as one consistent [int, str] pair
        return {'name':self.name,'mods':format_mods(self.mods),'hitdamage':[int(self.hitdamage[0]),str(self.hitdamage[1])],'scaling':self.scaling,'prof':self.prof,'maxdex':self.maxdex,'equipped':self.equipped,'text':self.text}

class EquipWidget(ContextWidget):
    def __init__(self,entity):
        super().__init__(movable=True)
        self.entity=entity
        self.toggleButton=QPushButton(text='[?]',clicked=self.entity.toggle)
        pin_width_to_height(self.toggleButton) #square icon button: stays square across font-size changes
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
            #strip and re-apply SILENTLY, then cascade once: cascading between the two
            #clamped HP against the transiently stripped MAXHP (even a name-only edit
            #lost HP), and nothing observed the stripped state anyway - the single
            #final cascade is the complete post-edit refresh and the dirty mark
            if wasEquipped: self.entity.disable(refresh=False) #strip the old mods before re-loading (mirrors FeatureWidget.edit)
            newDict=dialog.get_data()
            self.entity.load(newDict)
            if wasEquipped:
                self.entity.enable(refresh=False)
                self.entity.c.update() #the single post-edit cascade refreshes every display
            else:
                #an unequipped item's mods are not in cstats and its AC contribution is 0,
                #so only its own display and the saved data can have changed (ItemWidget.edit pattern)
                self.entity.refresh_display()
                self.entity.c.mark_dirty()
    def move_list(self):
        return self.entity.c.equiplist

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
        self.tohitparts=None #validated [to-hit, damage] pair, filled in by verify_data
        self.scaling=QComboBox()
        self.scaling.addItems(['',*ABILITY_SCORES])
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
            if str(oldEquip.hitdamage[1])!='0': self.tohit.setText(f'{oldEquip.hitdamage[0]}/{oldEquip.hitdamage[1]}') #slash-separated, the format this field validates (a space here made untouched fields fail validation on edit)
            if oldEquip.scaling!='no':
                if oldEquip.scaling and oldEquip.scaling not in ABILITY_SCORES:
                    #a hand-written value the combo does not offer (Equipment.load
                    #keeps unknown scalings exactly as written): keep it listed and
                    #selected, so accepting an unrelated edit cannot silently erase
                    #it - the treatment SpellDialog gives a lookup missing from the
                    #spell database. Without this, setCurrentText matches nothing,
                    #get_data omits the key, and load's default resets it to 'no'.
                    self.scaling.insertItem(0,oldEquip.scaling)
                self.scaling.setCurrentText(oldEquip.scaling)
            if oldEquip.prof: self.prof.setChecked(True)
            self.description.setPlainText(oldEquip.text) #the saved field, never .description: the display field's '(No Description)' placeholder would round-trip into the sheet on any edit; setPlainText, not setText: literal text, never rich text (markup would be reinterpreted and written back by get_data)
    def verify_data(self):
        if not self.validate_name(): return
        if len(self.bonuses.text().strip())>0:
            try:
                #parse_mod_entry is the single shape definition (the file layer and parse_mods
                #use it too), so the dialog can no longer accept an entry the model would
                #reject: multi-colon entries like 'AC:3:+1' used to pass this ad-hoc check
                #and then raise in Equipment.load
                temp=[parse_mod_entry(mod) for mod in self.bonuses.text().split(',')]
            except ValueError as exc: #the error names the offending entry: show it to the user
                QMessageBox.warning(self,'Invalid Bonus Syntax',f'Invalid Bonus Syntax. {exc}')
                return
            if not self.validate_bonus_keys(temp): return
        if len(self.tohit.text().strip())>0:
            tohitparts=self.tohit.text().strip().split('/')
            try:
                #exactly two parts: the field is one ToHit/damage pair, and a
                #third component ('5/1d8/fire') used to be accepted with the extra
                #text silently dropped - the user's input vanished without a word.
                #A slash never appears in the damage notation itself ("1d6+1",
                #"1d8+1 fire"), so any extra part is a mistake worth rejecting.
                if len(tohitparts)!=2: raise ValueError
                tohit=int(tohitparts[0])
                damage=tohitparts[1].strip()
                if len(damage)<1: raise ValueError #empty damage portion, e.g. "0/"
                self.tohitparts=[tohit,damage]
            except ValueError: #malformed To Hit/Damage entries like "d6", "1/", or "1/2/3"
                QMessageBox.warning(self,'Invalid To Hit/Damage Syntax','Invalid To Hit/Damage Syntax. Expected format: ToHit/Damage (e.g. 1/1d6+1).')
                return
        else: self.tohitparts=None
        self.accept()
    def get_data(self):
        #canonical document shape; absent keys mean "cleared" (see Equipment.load)
        outdict={'name':self.name.text().strip()}
        if self.tohitparts is not None: outdict['hitdamage']=list(self.tohitparts) #use the validated pair instead of re-parsing the field
        if len(self.bonuses.text().strip())>0: outdict['mods']=[mod.strip() for mod in self.bonuses.text().split(',')]
        outdict['prof']=self.prof.isChecked()
        if self.maxdexcheck.isChecked(): outdict['maxdex']=self.maxdex.value()
        if self.scaling.currentText()!='': outdict['scaling']=self.scaling.currentText()
        if self.description.toPlainText().strip()!='': outdict['text']=self.description.toPlainText().strip()
        return outdict
from PySide6.QtWidgets import QVBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit, QComboBox, QCheckBox, QLabel
from gui.common import ContextWidget, QDialog5e, NoWheelSpinBox, pin_width_to_height
from utilities import statmod, parse_mods, format_mods, parse_mod_entry, ABILITY_SCORES, EQUIP_TYPES, NO_DESCRIPTION

class Equipment():
    def __init__(self,equipdict,c):
        self.c=c
        self.mods=[]
        self.type='other' #the category (utilities.EQUIP_TYPES); load() overwrites it - explicit key or inference
        self.baseac=10 #armor-only: the AC the worn armor provides in place of the 10 + DEX base
        self.hitdamage=[0,'0'] #one consistent shape: [to-hit int, damage string]; '0' damage means "no weapon"
        self.tohit_scaling='no' #the ability the to-hit scales with ('no' = none); independent of damage scaling
        self.damage_scaling='no' #the ability the damage scales with ('no' = none)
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
        #the category: an explicit closed-set value (the file boundary rejects anything
        #else), or inferred for rows that predate the key - legacy .5e sheets and
        #pre-category TOML sheets. The inference is exactly behavior-preserving: a capped
        #item (maxdex set) becomes armor with its AC mods folded into Base AC (the legacy
        #Plate's AC:+8 -> baseac 18, the same total), a weapon (nonzero damage) stays a
        #weapon with its AC mods flat, and everything else is 'other' (flat AC mods -
        #identical AC, since light armor and +AC rings were indistinguishable from generic
        #gear in the legacy data anyway).
        raw_type=equipdict.get('type')
        if raw_type is None:
            if equipdict.get('maxdex') is not None: self.type='armor'
            elif str(equipdict.get('hitdamage',[0,'0'])[1])!='0': self.type='weapon'
            else: self.type='other'
        elif raw_type in EQUIP_TYPES:
            self.type=raw_type
        else:
            raise ValueError(f"equipment '{self.name}': {raw_type!r} is not an equipment type (valid: {', '.join(EQUIP_TYPES)})")
        self.mods=parse_mods(equipdict.get('mods',[]), self.c.modKeys, f"equipment '{self.name}'")
        #armor AC comes from its Base AC alone: any AC mods are folded in here (baseac
        #defaults to 10, so a legacy armor's '10 + AC mods' becomes the same total) and
        #dropped from the item's mods. The dialog refuses AC bonuses on armor, so the
        #fold only ever fires on legacy/hand-edited rows - and makes them lossless.
        if self.type=='armor':
            self.baseac=equipdict.get('baseac',10)+sum(mod[1] for mod in self.mods if mod[0]=='AC')
            self.mods=[mod for mod in self.mods if mod[0]!='AC']
        else:
            self.baseac=10 #armor-only key: a non-armor row ignores it, so re-categorizing
                           #through the dialog clears it on the next save (self-healing)
        #weapon-only fields: the hitdamage pair, proficiency, and the two scaling
        #stats. A non-weapon row leaves them at their defaults, so re-categorizing an
        #item in the dialog clears the keys it no longer applies to on the next save.
        self.hitdamage=[0,'0']
        self.tohit_scaling='no'
        self.damage_scaling='no'
        self.prof=False
        if self.type=='weapon':
            self.hitdamage=equipdict.get('hitdamage',[0,'0'])
            #the to-hit and damage scale independently now: each names one ability (or
            #'no' for none). Legacy rows predate the split and carry the single 'scaling'
            #key that applied to both: when BOTH new keys are absent, seed each from it
            #(raw, exactly as the old single key behaved), so an old weapon scales
            #identically. New saves write the two keys and never 'scaling'; a row that
            #carries either new key postdates the split, and an absent one there means
            #'no' - the dialog omits a cleared combo, and that must not resurrect the
            #legacy key's value.
            tohit=equipdict.get('tohit_scaling')
            damage=equipdict.get('damage_scaling')
            if tohit is None and damage is None:
                tohit=damage=equipdict.get('scaling','no')
            else:
                tohit='no' if tohit is None else tohit
                damage='no' if damage is None else damage
            #a valid ability score is stored canonical - uppercase, the form the dialog's
            #combos offer and refresh_display looks up. A hand-edited 'dex' worked at
            #runtime (refresh_display normalizes case) but was silently reset to 'no' on
            #the first accepted edit: the combos cannot display 'dex', so get_data omitted
            #the key and this default overwrote it. Unknown values stay exactly as
            #written - they do nothing at runtime, and erasing hand-written text is worse
            #than keeping it; 'no', '' and anything unrecognized are untouched by the
            #membership check.
            self.tohit_scaling=tohit.upper() if tohit.upper() in ABILITY_SCORES else tohit
            self.damage_scaling=damage.upper() if damage.upper() in ABILITY_SCORES else damage
            self.prof=bool(equipdict.get('prof',False))
        #armor-only: the DEX cap. None = uncapped (light), 0 = no DEX at all (heavy),
        #n = capped at +n (medium; a negative DEX mod still penalizes, exactly as the
        #old reclaim model). Non-armor rows ignore the key (self-healing, like baseac).
        self.maxdex=None
        if self.type=='armor': self.maxdex=equipdict.get('maxdex')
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
        #and - for armor its Base AC and DEX cap, for weapons the to-hit/damage derived
        #from the CURRENT cstats - the scaling stat and PRO) and the equip glyph.
        #Character.update() calls this for every item in the equiplist on every update,
        #so a stat change from anywhere (character edit, feature, equip toggle) can never
        #leave a weapon's to-hit stale. Never calls back into the character, so it cannot
        #recurse; no-ops while the widget doesn't exist yet (mid-load), where the old code
        #built display strings that were thrown away.
        if self.gui is None: return
        tempstring=f"{self.name}"
        for mod in self.mods:
            if mod[1]!=0: tempstring+=f", {mod[1]:+d} {mod[0]}"
        if self.type=='armor':
            #the item's own share of the sheet's single derived AC number: its Base AC
            #and its DEX cap (an uncapped armor - maxdex None - shows nothing extra)
            tempstring+=f", Base AC {self.baseac}"
            if self.maxdex is not None: tempstring+=f", Max DEX {self.maxdex:+d}"
        elif str(self.hitdamage[1])!='0':
            #to-hit = base + PRO (if proficient) + the to-hit scaling modifier (if any);
            #the damage suffix is the DAMAGE scaling modifier (if any). The two scalings
            #are independent - each names its own ability or none - so each contribution
            #is computed once and added to its own side only (pinned by
            #test_refresh_display_covers_every_branch)
            tohit=self.hitdamage[0]
            if self.prof: tohit+=self.c.cstats['PRO']
            #normalize: the guard and the cstats lookup must agree on case - a
            #hand-edited 'Str' used to pass the case-insensitive guard (scaling.lower())
            #and then KeyError the case-sensitive lookup (cstats[scaling])
            scaling=self.tohit_scaling.upper()
            if scaling in ABILITY_SCORES:
                tohit+=statmod(self.c.cstats[scaling])
            dmg_suffix=''
            damage_scaling=self.damage_scaling.upper()
            if damage_scaling in ABILITY_SCORES:
                dmg_suffix=f"{statmod(self.c.cstats[damage_scaling]):+d}"
            tempstring+=f", To Hit:{tohit:+d}, {self.hitdamage[1]}{dmg_suffix}"
        if self.equipped: self.gui.toggleButton.setText('\u2611')
        else: self.gui.toggleButton.setText('\u2610')
        self.gui.infoButton.setText(tempstring)
    def enable(self,refresh=True):
        self.equipped=True
        if self.type=='armor':
            #only one armor may be worn: equipping a second silently unequips any other
            #equipped armor (the strip is silent - the single cascade below settles
            #everything, keeping the cascade economy)
            for other in self.c.equiplist:
                if other is not self and other.equipped and other.type=='armor':
                    other.disable(refresh=False)
        self.c.apply_mods(self.mods, +1) #the AC-skip rule lives in Character.apply_mods
        #refresh=False: the edit flow applies/strips mods silently and runs its single
        #cascade at the end (see EquipWidget.edit) - cascading between strip and
        #re-apply clamped HP against the transiently stripped MAXHP
        if refresh: self.c.update() #the single cascade: refreshes cstats-derived values AND every equipment display (Character.update's refresh loop)
    def disable(self,refresh=True):
        self.equipped=False
        self.c.apply_mods(self.mods, -1) #the AC-skip rule lives in Character.apply_mods
        if refresh: self.c.update() #see enable(): refresh=False defers the cascade to the edit flow's single final pass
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
        #canonical document shape (see sheetfile.py): the type-appropriate keys only, so
        #a saved weapon never carries armor keys and a saved armor never carries weapon
        #keys. hitdamage as one consistent [int, str] pair; maxdex None is omitted by the
        #writer while an armor is uncapped (TOML has no null)
        out={'name':self.name,'type':self.type,'mods':format_mods(self.mods),'equipped':self.equipped,'text':self.text}
        if self.type=='weapon':
            out['hitdamage']=[int(self.hitdamage[0]),str(self.hitdamage[1])]
            out['tohit_scaling']=self.tohit_scaling
            out['damage_scaling']=self.damage_scaling
            out['prof']=self.prof
        elif self.type=='armor':
            out['baseac']=self.baseac
            out['maxdex']=self.maxdex
        return out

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
        self.type=QComboBox() #utilities.EQUIP_TYPES, in order: the category drives which rows show and which keys get_data emits
        self.type.addItems([t.capitalize() for t in EQUIP_TYPES])
        self.bonuses=QLineEdit()
        #Signed int32 range, matching the quantity spinboxes (items.py) and the HP dialogs'
        #uncap (d7309d4): the file layer accepts any integer for baseac/maxdex, and the model
        #gives out-of-default values real meaning (recompute_ac reads a negative maxdex as a
        #penalizing cap), so the dialog must display and carry every value a hand-edited sheet
        #can hold - Qt's default 0-99 range silently clamped them on any edit
        self.baseac=NoWheelSpinBox(minimum=-2147483648,maximum=2147483647) #armor: the AC the worn armor provides in place of the 10 + DEX base
        self.baseac.setValue(10) #the model's armor default: a fresh armor starts at 10, not the spinbox's 0
        self.maxdex=NoWheelSpinBox(minimum=-2147483648,maximum=2147483647)
        self.maxdexcheck=QCheckBox()
        self.tohit=QLineEdit()
        self.tohitparts=None #validated [to-hit, damage] pair, filled in by verify_data
        self.tohit_scaling=QComboBox() #independent of the damage scaling: each names one ability or none
        self.tohit_scaling.addItems(['',*ABILITY_SCORES])
        self.damage_scaling=QComboBox()
        self.damage_scaling.addItems(['',*ABILITY_SCORES])
        self.prof=QCheckBox()
        self.description=QTextEdit()
        #rows are grouped so the Type combo can show/hide them: the armor rows (Base AC,
        #DEX cap) and the weapon rows (to-hit/damage, scaling, proficiency); name, type,
        #bonuses, and description belong to every type. Explicit label widgets (not the
        #string-label addRow form) so each row's label hides together with its field.
        self._armor_rows=[]
        self._weapon_rows=[]
        def add_row(label_text,widget,group=None):
            label=QLabel(label_text)
            formLayout.addRow(label,widget)
            if group=='armor': self._armor_rows.append((label,widget))
            elif group=='weapon': self._weapon_rows.append((label,widget))
        add_row('Name:',self.name)
        add_row('Type:',self.type)
        add_row('Bonuses (e.g. AC:3, STR:2):',self.bonuses)
        add_row('Base AC:',self.baseac,group='armor')
        add_row('Limits Max DEX Mod?',self.maxdexcheck,group='armor')
        add_row('Maximum DEX Mod:',self.maxdex,group='armor')
        add_row('To Hit/Damage (e.g. 1/1d6+1):',self.tohit,group='weapon')
        add_row('To Hit Scaling:',self.tohit_scaling,group='weapon')
        add_row('Damage Scaling:',self.damage_scaling,group='weapon')
        add_row('Proficient?',self.prof,group='weapon')
        add_row('Description:',self.description)
        mainLayout.addLayout(formLayout)
        self.add_button_box(mainLayout)
        self.type.currentTextChanged.connect(self._apply_type_visibility)
        self._apply_type_visibility()
        if oldEquip is not None:
            self.type.setCurrentText(oldEquip.type.capitalize()) #a legacy item's inferred category
            self.name.setText(oldEquip.name)
            if len(oldEquip.mods)>0: self.bonuses.setText(', '.join([f'{i[0]}:{i[1]:+d}' for i in oldEquip.mods]))
            if oldEquip.type=='armor':
                self.baseac.setValue(oldEquip.baseac)
                if oldEquip.maxdex is not None: 
                    self.maxdexcheck.setChecked(True)
                    self.maxdex.setValue(oldEquip.maxdex)
            if oldEquip.type=='weapon':
                if str(oldEquip.hitdamage[1])!='0': self.tohit.setText(f'{oldEquip.hitdamage[0]}/{oldEquip.hitdamage[1]}') #slash-separated, the format this field validates (a space here made untouched fields fail validation on edit)
                for combo,value in ((self.tohit_scaling,oldEquip.tohit_scaling),(self.damage_scaling,oldEquip.damage_scaling)):
                    if value!='no':
                        if value and value not in ABILITY_SCORES:
                            #a hand-written value the combos do not offer (Equipment.load
                            #keeps unknown scalings exactly as written): keep it listed and
                            #selected, so accepting an unrelated edit cannot silently erase
                            #it - the treatment SpellDialog gives a lookup missing from the
                            #spell database. Without this, setCurrentText matches nothing,
                            #get_data omits the key, and load's default resets it to 'no'.
                            combo.insertItem(0,value)
                        combo.setCurrentText(value)
                if oldEquip.prof: self.prof.setChecked(True)
            self.description.setPlainText(oldEquip.text) #the saved field, never .description: the display field's '(No Description)' placeholder would round-trip into the sheet on any edit; setPlainText, not setText: literal text, never rich text (markup would be reinterpreted and written back by get_data)
    def _apply_type_visibility(self,*_):
        #show the rows belonging to the selected type and hide the rest: armor rows for
        #armor, weapon rows for weapon, none for other (the shared rows stay)
        current=self.type.currentText().lower()
        for label,widget in self._armor_rows:
            visible=(current=='armor')
            label.setVisible(visible)
            widget.setVisible(visible)
        for label,widget in self._weapon_rows:
            visible=(current=='weapon')
            label.setVisible(visible)
            widget.setVisible(visible)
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
            #armor AC comes from its Base AC value: an AC bonus on an armor would be
            #silently folded into the Base AC on the next load (Equipment.load), so
            #refuse it here instead - the user means the armor's total AC, which is
            #exactly what the Base AC field is for
            if self.type.currentText().lower()=='armor' and any(mod[0]=='AC' for mod in temp):
                QMessageBox.warning(self,'Armor Uses Base AC',"Armor AC comes from its Base AC value - AC bonuses do not apply to armor. Enter the armor's total AC as its Base AC instead.")
                return
        if self.type.currentText().lower()=='weapon' and len(self.tohit.text().strip())>0:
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
        #canonical document shape; type-appropriate keys only, absent keys mean
        #"cleared" (see Equipment.load): a re-categorized item drops the keys its new
        #type does not apply to, so the next load resets them to their defaults
        equip_type=self.type.currentText().lower()
        outdict={'name':self.name.text().strip(),'type':equip_type}
        if len(self.bonuses.text().strip())>0: outdict['mods']=[mod.strip() for mod in self.bonuses.text().split(',')]
        if equip_type=='weapon':
            if self.tohitparts is not None: outdict['hitdamage']=list(self.tohitparts) #use the validated pair instead of re-parsing the field
            outdict['prof']=self.prof.isChecked()
            if self.tohit_scaling.currentText()!='': outdict['tohit_scaling']=self.tohit_scaling.currentText()
            if self.damage_scaling.currentText()!='': outdict['damage_scaling']=self.damage_scaling.currentText()
        elif equip_type=='armor':
            outdict['baseac']=self.baseac.value()
            if self.maxdexcheck.isChecked(): outdict['maxdex']=self.maxdex.value()
        if self.description.toPlainText().strip()!='': outdict['text']=self.description.toPlainText().strip()
        return outdict
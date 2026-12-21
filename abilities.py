import math
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QPushButton, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit, QComboBox, QCheckBox, QWidget
from gui.common import ContextWidget, QDialog5e, PopupDialog, pin_width_to_height
from utilities import statmod, ABILITY_SCORES, NO_DESCRIPTION
from formula import FormulaError, evaluate, looks_like_formula, parse_formula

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
        self._formula=None #the parsed Maximum Uses formula (None when max is a literal, a name, or malformed): compiled in load(), evaluated in recompute_max()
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
            #form is clamped - a name ('CHA', 'Perception') or a formula resolves in
            #recompute_max, which floors the result at 0, and a legacy stringified negative
            #is floored there too (see recompute_max).
            if isinstance(raw,int) and raw<0: raw=0
            self.maxnumraw=raw
            self._compile_formula() #parse the formula once, here: the AST is cached for every recompute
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
    def _compile_formula(self):
        #a Maximum Uses string that carries formula characters (formula.
        #looks_like_formula) is parsed into a cached AST; anything else - a
        #literal, a skill/score name, '' - leaves _formula None and keeps the
        #historical resolution untouched. A malformed formula also leaves None:
        #the TOML boundary and the dialog refuse one before a sheet ever gets
        #here, so the only routes in are a hand-edited file or a direct
        #construction, and those land leniently at 0 uses (the recompute chain's
        #unrecognized-name branch) instead of crashing the open. The raw string
        #is what saves (maxnumraw), so a formula stays dynamic across save/reload.
        self._formula=None
        if isinstance(self.maxnumraw,str) and looks_like_formula(self.maxnumraw):
            try:
                self._formula=parse_formula(self.maxnumraw)
            except FormulaError:
                pass #malformed: the chain falls through to the 0-use landing
    def recompute_max(self):
        #MAX is a literal count, a name whose current value supplies the maximum,
        #or a formula evaluated against the live stats. Every branch floors the
        #result at 0: uses never go below zero. (The skill/score branches used to
        #floor at 1 - a minimum of one use - retired with the formula work: a sheet
        #whose resolved maximum came out negative or zero now opens with 0 uses
        #instead of 1. The floor-at-1 fired only for negative resolutions, rare in
        #practice, and the change is accepted - see the CHANGELOG entry.)
        try:
            self.maxnum=max(0,int(self.maxnumraw)) #a plain integer maximum, floored at 0 (a legacy stringified negative is meaningless: uses never go below zero)
            return
        except ValueError:
            pass #not a number: resolve the name/formula below
        name=self.maxnumraw
        if name in [i[0] for i in self.c.allskills]: #a skill: use its computed bonus. The exact-name match comes first on purpose: a skill name containing formula characters (legal for a custom skill) always resolves as the skill, never as a formula
            self.maxnum=max(0,self.c.cstats[name+'bonus'])
        elif self._formula is not None: #a formula: evaluate it against the live cstats, so an ability edit or a stat change from anywhere refreshes it on the next cascade. A value-dependent failure (division by zero, or a float overflow on the way to int()) lands at 0 - the unrecognized-name landing - rather than crashing the cascade
            try:
                self.maxnum=max(0,math.floor(evaluate(self._formula,self.c.cstats.__getitem__))) #math.floor then max(0,...): the plan's "floor the final result at 0", pool semantics
            except (ZeroDivisionError,OverflowError):
                self.maxnum=0
        elif name in ABILITY_SCORES: #an ability score: use its modifier. Inside a formula the same name means the SCORE - the two never mix, because a string only takes the formula path when it carries formula characters (see formula.py)
            self.maxnum=max(0,statmod(self.c.cstats[name]))
        elif name=='PRO': #proficiency bonus, used as-is (floored like every other branch)
            self.maxnum=max(0,self.c.cstats['PRO'])
        else: #an unrecognized name (e.g. a typo), a malformed formula, or '' : no uses available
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

#the formula-help popup: what the language is and a set of examples covering the
#common shapes. The examples are a structured list, not prose, so a test can parse
#every one of them: the popup can never advertise a formula the parser rejects.
#FORMULA_HELP_TEXT is built FROM the list, so the two cannot drift apart. The
#examples cover the Eclipse-derived use cases (a two-modifier minimum, a pooled
#score maximum, half-proficiency) described by mechanic - the popup never names a
#source, per the user's requirement, and a test pins that absence.
FORMULA_HELP_TITLE='Maximum Uses Formulas'
FORMULA_HELP_EXAMPLES=(
    ('min(MOD(STR),MOD(CHA))','the lesser of two ability modifiers'),
    ('STR+DEX/2+max(CON+5,PRO+2)','a pooled maximum blending several scores, with a proficiency floor'),
    ('PRO/2','half the proficiency bonus, rounded down'),
    ('MOD(STR)+PRO','an ability modifier plus proficiency'),
    ('2*PRO','double the proficiency bonus'),
    ('(STR+CON)/2','the average of two scores'),
    ('MOD(CHA)-5','a steep threshold - negative results floor at 0'),
)
FORMULA_HELP_TEXT=(
    "Maximum Uses can be a formula - a calculation over the character's stats - "
    'or a fixed number, a skill or ability score name, or nothing at all.\n\n'
    "A formula is re-evaluated against the character's live stats every time the "
    'sheet updates: editing a score, equipping an item, or toggling a feature '
    'refreshes the maximum automatically, and the formula is saved as written, so '
    'it stays dynamic across saves.\n\n'
    'What a formula can contain:\n'
    '- The six ability scores - STR, DEX, CON, INT, WIS, CHA - and PRO, the '
    'proficiency bonus. Inside a formula a score name is the score itself (STR 16 '
    'means 16, not +3). Names are case-insensitive.\n'
    '- The operators + - * / with ordinary precedence (* and / bind tighter); / is '
    'true division. Parentheses group, and a leading + or - negates.\n'
    '- min(...) and max(...), each taking two or more values, and MOD(X) - the '
    'ability modifier of X (exactly one value).\n\n'
    'How the result is used:\n'
    '- The final result is rounded down and never goes below zero.\n'
    '- A division by zero resolves to 0 uses instead of crashing.\n'
    "- If the text is exactly a skill or ability score name (Perception, CHA, ...), "
    "that name's value is used instead - a name is never read as a formula.\n"
    '- A malformed formula is refused with a message when the dialog is accepted, '
    'and a saved sheet with one will not open.\n\n'
    'Examples:'
)
FORMULA_HELP_TEXT=FORMULA_HELP_TEXT+'\n'+'\n'.join(f'  {formula} - {desc}' for formula,desc in FORMULA_HELP_EXAMPLES)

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
        self.formulaHelp=QPushButton('?',clicked=self.show_formula_help)
        self.formulaHelp.setToolTip('How to write a formula: the rules and examples')
        pin_width_to_height(self.formulaHelp) #square icon button: stays square across font-size changes
        maxuseRow=QWidget() #the field and its help button share one form row
        maxuseLayout=QHBoxLayout(maxuseRow)
        maxuseLayout.setContentsMargins(0,0,0,0)
        maxuseLayout.addWidget(self.maxuse)
        maxuseLayout.addWidget(self.formulaHelp)
        formLayout.addRow('Name:',self.name)
        formLayout.addRow('Maximum Uses:',maxuseRow) #the long '(optional: ...)' explainer is gone: the '?' button carries the guidance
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
        text=self.maxuse.text().strip()
        if len(text)>0:
            try: maxnum=int(text)
            except ValueError:
                if text in [i[0] for i in self.c.allskills]+['PRO',*ABILITY_SCORES]:
                    pass #a skill or ability name: valid, resolved dynamically by recompute_max
                elif looks_like_formula(text):
                    try:
                        parse_formula(text) #a formula is validated here with the parser itself, so a malformed one is flagged at the source with the parser's own message (the same definition the file boundary uses)
                    except FormulaError as exc:
                        QMessageBox.warning(self,'Invalid Maximum Uses',f'Invalid formula: {exc}')
                        return
                else:
                    QMessageBox.warning(self,'Invalid Maximum Uses','Invalid Maximum Uses. Valid inputs are: an integer, '+', '.join([i[0] for i in self.c.allskills]+['PRO',*ABILITY_SCORES])+', or a formula (e.g. min(MOD(STR),MOD(CHA)))')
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
    def show_formula_help(self):
        #the same scrollable popup the sheet's static explainers use (Edit > Remove...),
        #exec'd rather than shown: this dialog runs under exec() itself, and a nested
        #modal loop is exactly how QMessageBox.warning already behaves inside verify_data.
        #Left-aligned: the help is a reference document, not a centered caption
        PopupDialog(FORMULA_HELP_TITLE,FORMULA_HELP_TEXT,self,align=Qt.AlignmentFlag.AlignLeft).exec()
    

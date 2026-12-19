import json
from pathlib import Path
from gui.common import ContextWidget, QDialog5e, NoWheelSpinBox, pin_width_to_height
from utilities import numsuffix, valid_spell_level, app_dir
from spelltext import render_entries, level_school_to_full, time_to_full, range_to_full, components_to_full, duration_to_full
from crashlog import write_crash
from PySide6.QtWidgets import QPushButton, QDialog, QVBoxLayout, QFormLayout, QLineEdit, QComboBox, QTextEdit, QCompleter, QMessageBox
from PySide6.QtCore import Qt

_spells_cache=None #process-lifetime cache: parse the 5e.tools JSON once per launch instead of once per select screen/character. The app never changes directory, and any new downloads finish before the first load, so the cache stays valid.

# Newer printings of previously published books must be processed after the
# original so they win the name collisions below. Entries are the source code
# of 5etools_spells/spells-<code>.json, in the order they should load. Codes
# 5e.tools no longer ships are simply skipped, so if 5e.tools renames or adds
# printings in the future this list is the only thing that needs updating
# (previously the ordering relied on alphabetical file sorting happening to put
# xphb after phb).
REPRINT_PRIORITY=['xphb'] #PHB2024 reprints the 2014 PHB ('phb')

def _source_code(spellfile):
    name=Path(spellfile).name
    if name.startswith('spells-') and name.endswith('.json'): return name[len('spells-'):-len('.json')]
    return name

def valid_spell_database(data):
    #The shape a 5e.tools spell file must have to be worth caching: a JSON object
    #with a 'spell' list - exactly what load_spells indexes below. Defined here, in
    #the module that owns the consumption contract, so the download boundary
    #(update.download_spells) can validate a file before it lands in the cache and
    #the two can never drift apart: a file failing this check is a file load_spells
    #would only crashlog and skip.
    return isinstance(data, dict) and isinstance(data.get('spell'), list)

def load_spells():
    global _spells_cache
    if _spells_cache is not None: return _spells_cache
    masterspellsdict={}
    files=sorted((app_dir() / '5etools_spells').glob('spells*.json'))  #the cache lives next to the app, not wherever the process was launched from
    ordered=[f for f in files if _source_code(f) not in REPRINT_PRIORITY]
    for code in REPRINT_PRIORITY: ordered+=[f for f in files if _source_code(f)==code] #priority sources load last, in list order
    for spellfile in ordered:
        try:
            with open(spellfile, encoding='utf-8') as temp:
                data=json.load(temp)
                for rawspell in data['spell']: 
                    name=rawspell['name']
                    if name in masterspellsdict: #later sources win; REPRINT_PRIORITY keeps newer printings last
                        #every displaced printing keeps a '(Legacy)' slot so none is lost: the newest displaced entry takes '(Legacy)', older ones shift up to '(Legacy 2)', '(Legacy 3)', ... (a saved 'X (Legacy)' lookup resolves as before)
                        displaced=masterspellsdict[name]
                        chain=[]
                        slot=name+' (Legacy)'
                        while slot in masterspellsdict:
                            chain.append(masterspellsdict.pop(slot))
                            slot=f'{name} (Legacy {len(chain)+1})'
                        masterspellsdict[name+' (Legacy)']=displaced
                        for i,entry in enumerate(chain): masterspellsdict[f'{name} (Legacy {i+2})']=entry
                    masterspellsdict[name]=rawspell
        except Exception as exc: write_crash(f'load_spells - {spellfile}', None, exc) #diagnosable in the EXE (print is invisible in a -w build)
    _spells_cache=masterspellsdict
    return masterspellsdict

def process_spell_description(entries):
    #Flatten 5e.tools entry structures to plain text with the site's own tag-
    #stripping rules; the mechanics live in spelltext.py (ported from 5etools-src).
    return render_entries(entries)

def build_spell_description(match):
    #derive the full description text from a 5etools spell entry. Raises on missing keys or
    #unexpected shapes (KeyError/IndexError/ValueError); Spell.load catches and reports that
    #through the crashlog, so one malformed database entry cannot block a whole sheet from loading.
    #Required fields (level, school, time, range, components, duration, entries) are indexed
    #directly so a malformed entry still raises into that fallback.
    description=level_school_to_full(match['level'], match['school'], match.get('meta'), match.get('subschools'))
    description+=f"\nCasting Time: {time_to_full(match['time'])}"
    description+=f"\nRange: {range_to_full(match['range'])}"
    description+=f"\nComponents: {components_to_full(match['components'], match['level'])}"
    description+=f"\nDuration: {duration_to_full(match['duration'])}"
    description+='\n\n'+render_entries(match['entries'])
    if 'entriesHigherLevel' in match: description+='\n\n'+render_entries(match['entriesHigherLevel'])
    return description

class Spell():
    def __init__(self,spelldict,c):
        self.c=c
        self.name='?'
        self.lookup=''
        self.description=''
        self.text=''
        self.level=0
        self.prep=False
        self.load(spelldict)
    def load(self,spelldict):
        #canonical document shape (see sheetfile.py): lowercase keys, typed values, real-newline text.
        #Absent keys keep the current value: at construction that is the __init__ default
        #(a file load), and SpellDialog emits every key except 'prep' (below), which it
        #means to omit so an edit keeps the prepared state. Equipment.load resets absent
        #keys to defaults instead (sheetfile.py)
        if 'name' in spelldict: self.name=spelldict['name']
        if 'lookup' in spelldict: 
            if spelldict['lookup']=='1': self.lookup=spelldict['name'] #needed for the transtion to new code.
            elif spelldict['lookup']=='0': self.lookup=''
            else: self.lookup=spelldict['lookup']
        else: self.lookup=spelldict['name'] #no lookup and no name: a spell with no identity to default to, KeyError here exactly as the legacy parser always raised (carved out in sheetfile's docstring)
        self.description=''
        if self.lookup in self.c.masterspellsdict:
            match=self.c.masterspellsdict[self.lookup]
            try:
                level=match['level']
                #the downloaded entry must satisfy the level rule the file boundary enforces on
                #saved sheets: a malformed level would crash the open (the level picks the
                #spellbook column) or save a sheet that could never be reloaded
                if not valid_spell_level(level): raise ValueError(f"malformed spell level {level!r} in the 5e.tools database entry")
                self.level=level
                self.description=build_spell_description(match)
            except Exception as exc: #5etools data missing keys, unexpectedly shaped, or carrying a level outside 0-9: the sheet must still open
                write_crash(f"spell '{self.lookup}' - spell data could not be used", None, exc)
                try: self.level=int(spelldict['level']) #the sheet's own level marker is the safe fallback
                except (KeyError,ValueError): self.level=0
                self.description=f"{numsuffix(self.level)}-level spell (description unavailable)"
        else:
            if 'level' in spelldict: 
                try: self.level=int(spelldict['level'])
                except ValueError: self.level=0
        if 'prep' in spelldict: self.prep=bool(spelldict['prep']) #deliberate absence: SpellDialog omits 'prep' so an edit keeps the prepared state (see get_data)
        if 'text' in spelldict: 
            self.text=spelldict['text'] #real newlines: the legacy backslash encoding is unwrapped at the file boundary
            if self.text.strip(): #a blank line separates the spell text from the user's flavor text; whitespace-only text adds nothing (and no stray blank line)
                if self.description: self.description+='\n\n'
                self.description+=self.text
    def update(self):
        if not self.prep: self.gui.toggleButton.setText('\u2610')
        else: self.gui.toggleButton.setText('\u2611')
    def toggle(self):
        if self.prep: self.prep=False
        else: self.prep=True
        self.update()
        self.c.mark_dirty() #the prepared state is saved data: mark the sheet modified even though no display refresh is needed
    def show(self):
        self.gui=SpellWidget(self)
        self.update()
    def delete(self):
        self.c.spellbookdict[str(self.level)].remove(self)
        #a spell contributes nothing derived from cstats and the widget was already
        #torn down by ContextWidget.delete before this runs: the deletion is saved
        #data, so mark dirty instead of cascading (the Ability/Item delete shape)
        self.c.mark_dirty()
    def save(self):
        #canonical document shape (see sheetfile.py); prep is a real bool now
        return {'name':self.name,'lookup':self.lookup,'level':self.level,'prep':bool(self.prep),'text':self.text}

class SpellWidget(ContextWidget):
    def __init__(self,entity):
        super().__init__(movable=True)
        self.entity=entity
        self.toggleButton=QPushButton(text='[?]',clicked=self.toggle)
        pin_width_to_height(self.toggleButton) #square icon button: stays square across font-size changes
        self.layout.addWidget(self.toggleButton)
        self.infoButton=QPushButton(text=self.entity.name,clicked=self.show_info)
        self.layout.addWidget(self.infoButton)
        self.guiLocation=self.entity.c.gui.spellsPage.spellLVLLayouts[(str(self.entity.level))]
        self.guiLocation.insertWidget(self.guiLocation.count(),self)
    def toggle(self):
        self.entity.toggle()
    def edit(self):
        dialog=SpellDialog(self.entity.c.masterspellsdict,self.entity)
        if dialog.exec()==QDialog.Accepted:
            oldlevel=self.entity.level
            newDict=dialog.get_data()
            self.entity.load(newDict)
            self.infoButton.setText(self.entity.name)
            if self.entity.level!=oldlevel: #the level changed (a lookup spell of a different level was picked, or a custom spell's level was edited): move the spell to the new level's list and its button to the new level's column, so save, delete, and moves all stay consistent
                self.entity.c.spellbookdict[str(oldlevel)].remove(self.entity)
                self.entity.c.spellbookdict[str(self.entity.level)].append(self.entity)
                newLocation=self.entity.c.gui.spellsPage.spellLVLLayouts[str(self.entity.level)]
                self.guiLocation.removeWidget(self)
                self.guiLocation=newLocation
                newLocation.insertWidget(newLocation.count(),self)
            self.entity.c.mark_dirty() #a spell edit changes only saved data and the widget repainted itself above (name text, column move): dirty-mark instead of cascading
    def move_list(self):
        #resolved per call: an edit can move the spell to another level's list
        return self.entity.c.spellbookdict[str(self.entity.level)]

class SpellDialog(QDialog5e):
    def __init__(self,masterspellsdict,oldSpell=None):
        super().__init__()
        self.setWindowTitle('New Spell')
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        formLayout=QFormLayout()
        self.name=QLineEdit()
        self.lookup=QComboBox()
        self.lookup.addItems(['']+sorted(masterspellsdict))
        #searchable lookup: the combo is editable with a completer over the combo's
        #own model (so the orphaned-lookup insertItem below is searchable too),
        #matching anywhere in the name, case-insensitively - among 1,000+ entries,
        #prefix-jump alone is hopeless. Free typing is validated at accept
        #(verify_data): a lookup that is neither '' nor an exact database name (or
        #the preserved orphaned one) is refused, so the closed set Spell.load
        #resolves against never widens
        self.lookup.setEditable(True)
        completer=QCompleter(self.lookup)
        completer.setModel(self.lookup.model())
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.lookup.setCompleter(completer)
        self.allowed_lookups=set(masterspellsdict) #the exact-match validation set for verify_data ('' is always allowed)
        self.level=NoWheelSpinBox(minimum=0,maximum=9,value=0)
        self.description=QTextEdit()
        formLayout.addRow('Display Name:',self.name)
        formLayout.addRow('Level',self.level)
        formLayout.addRow('Lookup Spell',self.lookup)
        formLayout.addRow('Description',self.description)
        mainLayout.addLayout(formLayout)
        self.add_button_box(mainLayout)
        if oldSpell is not None:
            self.name.setText(oldSpell.name)
            if oldSpell.lookup and oldSpell.lookup not in masterspellsdict:
                #the lookup name is no longer in the spell database (renamed or removed upstream):
                #keep it listed and selected, so accepting an unrelated edit can't silently clear
                #LOOKUP and drop the spell's description link on the next save. If the database
                #ever provides the name again, the link re-resolves on load.
                self.lookup.insertItem(0,oldSpell.lookup)
                self.allowed_lookups.add(oldSpell.lookup) #the preserved orphan stays a valid value
            self.lookup.setCurrentText(oldSpell.lookup)
            self.level.setValue(oldSpell.level) #pre-fill the level: for custom spells (no lookup) the dialog's level is what gets saved, so a blank field would reset the spell to a cantrip on every edit
            self.description.setPlainText(oldSpell.text) #setPlainText, not setText: literal text, never rich text (markup would be reinterpreted and written back by get_data). real newlines: no decoding needed
    def verify_data(self):
        if not self.validate_name('No display name provided.'): return
        #free typing must not widen the closed set: Spell.load resolves the lookup
        #by exact name against the database, so a typo'd lookup would save a broken
        #description link ('description unavailable' on every open) - refuse it the
        #same way the other dialogs refuse malformed input. '' is always allowed:
        #it is the no-lookup choice the list's first entry offers
        lookup=self.lookup.currentText()
        if lookup and lookup not in self.allowed_lookups:
            QMessageBox.warning(self,'Unknown Lookup Spell',f'"{lookup}" is not a spell in the database. Choose one from the list, or clear the field for no lookup.')
            return
        self.accept()
    def get_data(self):
        #canonical document shape; 'prep' is deliberately absent so an edit keeps the spell's prepared state
        return {'name':self.name.text().strip(),'level':self.level.value(),'lookup':self.lookup.currentText(),'text':self.description.toPlainText().strip()}
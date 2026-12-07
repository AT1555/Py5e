from glob import glob
import json
from pathlib import Path
from gui.common import ContextWidget, QDialog5e, NoWheelSpinBox
from utilities import numsuffix, escape_text, unescape_text
from crashlog import write_crash
from PySide6.QtWidgets import QPushButton, QDialog, QVBoxLayout, QFormLayout, QLineEdit, QComboBox, QTextEdit

def get_schools():
    return {'V':'evocation','N':'necromancy','T':'transmutation','I':'illusion','E':'enchantment','D':'divination','C':'conjuration','A':'abjuration'}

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

def load_spells():
    global _spells_cache
    if _spells_cache is not None: return _spells_cache
    masterspellsdict={}
    files=sorted(glob('5etools_spells/spells*.json'))
    ordered=[f for f in files if _source_code(f) not in REPRINT_PRIORITY]
    for code in REPRINT_PRIORITY: ordered+=[f for f in files if _source_code(f)==code] #priority sources load last, in list order
    for spellfile in ordered:
        try:
            with open(spellfile, encoding='utf-8') as temp:
                data=json.load(temp)
                for rawspell in data['spell']: 
                    if rawspell['name'] in masterspellsdict: masterspellsdict[rawspell['name']+' (Legacy)']=masterspellsdict[rawspell['name']] #later sources win; REPRINT_PRIORITY keeps newer printings last
                    masterspellsdict[rawspell['name']]=rawspell
        except Exception as exc: write_crash(f'load_spells - {spellfile}', None, exc) #diagnosable in the EXE (print is invisible in a -w build)
    _spells_cache=masterspellsdict
    return masterspellsdict

def process_spell_description(entries):
    description=''
    for entry in entries:
        if isinstance(entry,str): description+='\n\n'+entry
        elif entry['type']=='list': 
            for item in entry['items']: #inconsistent use of entires vs list in 5e.tools necessitates this section
                if isinstance(item,str): description+='\n'+item
                elif isinstance(item,dict) and 'entries' in item: description+='\n-'+f"{item['name']+': ' if 'name' in item else ''}{process_spell_description(item['entries'])}"
        elif entry['type']=='entries': description+='\n-'+f"{entry['name']+': ' if 'name' in entry else ''}{process_spell_description(entry['entries'])}"
        elif entry['type']=='table': 
            if 'caption' in entry: description+='\n\n'+entry['caption']
            else: description+='\n\n'
            for rowidx in range(len(entry['rows'])): #clean up rows in case of subdictionaries
                for rowidxidx in range(len(entry['rows'][rowidx])):
                    if isinstance(entry['rows'][rowidx][rowidxidx],dict) and 'roll' in entry['rows'][rowidx][rowidxidx]:
                        if 'exact' in entry['rows'][rowidx][rowidxidx]['roll']: entry['rows'][rowidx][rowidxidx]=entry['rows'][rowidx][rowidxidx]['roll']['exact']
                        elif 'min' in entry['rows'][rowidx][rowidxidx]['roll'] and 'max' in entry['rows'][rowidx][rowidxidx]['roll']: entry['rows'][rowidx][rowidxidx]=str(entry['rows'][rowidx][rowidxidx]['roll']['min'])+'-'+str(entry['rows'][rowidx][rowidxidx]['roll']['max'])
            for row in entry['rows']: description+='\n'+', '.join([f"{entry['colLabels'][num]}: {row[num]}" for num in range(len(row))])
        else: pass
    description=description.replace('[Area of Effect]','') 
    while '{' in description: #clean up bracketed text
        start=description.index('{') #first '{'; a '{' at index 0 is a valid position, so no 0-sentinel is needed
        end=description.find('}', start) #the matching '}' that follows it
        if end==-1: #unclosed brace: drop the stray '{' and keep scanning rather than running off the end
            description=description[:start]+description[start+1:]
            continue
        brackets=description[start:end+1]
        if '@' in brackets: 
            if '@chance' in brackets: description=description.replace(brackets,brackets.split(' ')[1].split('|')[0]+'%')
            elif '@note' in brackets: description=description.replace(brackets,brackets.replace('@note','').strip()[1:-1])
            elif '@creature' in brackets: 
                if brackets.count('|')==2: #a second '|' is used is the creature is plural
                    temp=brackets.split('|')[-1].replace('}','').replace('{','').strip()
                    temp=' '.join([i for i in temp.split(' ') if '@' not in i])
                    description=description.replace(brackets,temp)
                else: 
                    temp=brackets.split('|')[0].replace('}','').replace('{','').strip()
                    temp=' '.join([i for i in temp.split(' ') if '@' not in i])
                    description=description.replace(brackets,temp)
            elif any([key in brackets for key in ['@action','@book','@classFeature','@condition','@filter','@hazard','@item','@quickref','@race','@sense','@skill','@spell','@status','@variantrule']]): #grab preceeding phrase
                temp=brackets.split('|')[0].replace('}','').replace('{','').strip()
                temp=' '.join([i for i in temp.split(' ') if '@' not in i])
                description=description.replace(brackets,temp)
            elif any([key in brackets for key in ['@dice','@scaledamage','@scaledice','@status']]): #grab last phrase
                temp=brackets.split('|')[-1].replace('}','').replace('{','').strip()
                temp=' '.join([i for i in temp.split(' ') if '@' not in i])
                description=description.replace(brackets,temp)
            elif '@adventure' in brackets:
                temp=brackets.replace('|',', ').replace('}','').replace('{','').strip()
                temp=' '.join([i for i in temp.split(' ') if '@' not in i])
                description=description.replace(brackets,temp)
            else: #return all non-@ words in the brackets # ['@b','@d20','@damage','@dc','@hit','@i',]
                description=description.replace(brackets,' '.join([i for i in brackets.split(' ') if '@' not in i]).replace('}','').replace('{','').strip())
        elif '|' in brackets: description=description.replace(brackets,brackets.split('|')[-1].replace('}','').replace('{','').strip())
        else: description=description.replace(brackets,brackets.replace('}','').replace('{','').strip())
    return description.strip()

def build_spell_description(match):
    #derive the full description text from a 5etools spell entry. Raises on missing keys or
    #unexpected shapes (KeyError/IndexError/ValueError); Spell.load catches and reports that
    #through the crashlog, so one malformed database entry cannot block a whole sheet from loading.
    description=f"{numsuffix(match['level'])}-level {get_schools()[match['school']]}\nCasting Time: {match['time'][0]['number']} {match['time'][0]['unit']}{'s' if match['time'][0]['number']!=1 else ''}"
    if match['range']['type']!='special': 
        if match['range']['distance']['type']=='feet': description+=f"\nRange: {match['range']['distance']['amount']} {'feet' if match['range']['distance']['amount']!=1 else 'foot'}"
        elif match['range']['distance']['type']=='miles': description+=f"\nRange: {match['range']['distance']['amount']} {'miles' if match['range']['distance']['amount']!=1 else 'mile'}"
        else: description+=f"\nRange: {match['range']['distance']['type']}"
    description+=f"\nComponents: {'V ' if 'v' in match['components'] else ''}{'S ' if 's' in match['components'] else ''}{'M: '+match['components']['m']['text'] if 'm' in match['components'] and 'text' in match['components']['m'] and isinstance(match['components']['m'],dict) else 'M: '+match['components']['m'] if 'm' in match['components'] else ''}"
    description+=f"\nDuration: {match['duration'][0]['type'] if match['duration'][0]['type']!='timed' else str(match['duration'][0]['duration']['amount'])+' '+match['duration'][0]['duration']['type']+(', Concentration' if 'concentration' in match['duration'][0] else '')}"
    description+='\n\n'+process_spell_description(match['entries'])
    if 'entriesHigherLevel' in match: description+='\n\n'+process_spell_description(match['entriesHigherLevel'])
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
        if 'NAME' in spelldict: self.name=spelldict['NAME']
        if 'LOOKUP' in spelldict: 
            if spelldict['LOOKUP']=='1': self.lookup=spelldict['NAME'] #needed for the transtion to new code.
            elif spelldict['LOOKUP']=='0': self.lookup=''
            else: self.lookup=spelldict['LOOKUP']
        else: self.lookup=spelldict['NAME']
        self.description=''
        if self.lookup in self.c.masterspellsdict:
            match=self.c.masterspellsdict[self.lookup]
            try:
                self.level=match['level']
                self.description=build_spell_description(match)
            except Exception as exc: #5etools data missing keys or unexpectedly shaped: the sheet must still open
                write_crash(f"spell '{self.lookup}' - spell data could not be used", None, exc)
                try: self.level=int(spelldict['LEVEL']) #the sheet's own level marker is the safe fallback
                except (KeyError,ValueError): self.level=0
                self.description=f"{numsuffix(self.level)}-level spell (description unavailable)"
        else:
            if 'LEVEL' in spelldict: 
                try: self.level=int(spelldict['LEVEL'])
                except ValueError: self.level=0
        if 'PREP' in spelldict: self.prep=bool(int(spelldict['PREP']))
        if 'TEXT' in spelldict: 
            self.text=escape_text(spelldict['TEXT'])
            self.description+=unescape_text(spelldict['TEXT'])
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
        self.c.update()
    def save(self):
        return f"%SPELL\nNAME={self.name}\nLOOKUP={self.lookup}\nLEVEL={self.level}\nPREP={int(self.prep)}\nTEXT={self.text}\n\n"

class SpellWidget(ContextWidget):
    def __init__(self,entity):
        super().__init__(movable=True)
        self.entity=entity
        self.toggleButton=QPushButton(text='[?]',clicked=self.toggle)
        self.toggleButton.setFixedWidth(self.toggleButton.sizeHint().height())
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
            self.entity.c.update()
    def move_up(self):
        if self.move(self.entity,self.entity.c.spellbookdict[str(self.entity.level)],self.guiLocation,up=True): self.entity.c.update()
    def move_down(self):
        if self.move(self.entity,self.entity.c.spellbookdict[str(self.entity.level)],self.guiLocation,up=False): self.entity.c.update()

class SpellDialog(QDialog5e):
    def __init__(self,masterspellsdict,oldSpell=None):
        super().__init__()
        self.setWindowTitle('New Spell')
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        formLayout=QFormLayout()
        self.name=QLineEdit()
        self.lookup=QComboBox()
        self.lookup.addItems(['']+sorted([i for i in masterspellsdict]))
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
            self.lookup.setCurrentText(oldSpell.lookup)
            self.level.setValue(oldSpell.level) #pre-fill the level: for custom spells (no lookup) the dialog's level is what gets saved, so a blank field would reset the spell to a cantrip on every edit
            self.description.setText(unescape_text(oldSpell.text))
    def verify_data(self):
        if not self.validate_name('No display name provided.'): return
        self.accept()
    def get_data(self):
        return {'NAME':self.name.text().strip(),'LEVEL':self.level.value(),'LOOKUP':self.lookup.currentText(),'TEXT':self.description.toPlainText().strip()}
import os

from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QLabel, QWidget, QTabWidget, QInputDialog, QFileDialog, QMessageBox, QDialog, QTextEdit, QFormLayout, QLineEdit, QCheckBox, QComboBox
from PySide6.QtCore import Qt

from items import Item, ItemDialog
from features import Feature, FeatureDialog
from abilities import Ability, AbilityDialog
from equipment import Equipment, EquipDialog
from spells import load_spells, Spell, SpellDialog
from gui.common import QMainWindow5e, QDialog5e, PopupDialog, NoWheelSpinBox
from gui.spells_page import SpellsPage
from gui.inventory import InventoryPage
from gui.notes_page import NotesPage
from gui.main_page import MainPage
from utilities import statmod, basename
from crashlog import write_crash

class Character():
    def __init__(self,currentversion): #initalize blank character
        self.filepath=None
        self.version=None #.5e file format version, read from the %%VERSION block in load(); stays None until a version-stamped sheet is loaded
        self.attributes={} #raw %%ATTRIBUTES blocks keyed by type; repopulated from scratch by load()
        self.name='NAME'
        self.classes='CLASS'
        self.stats={'HP':0,'MAXHP':0,'TEMPHP':0,'SPEED':30,'STR':10,'DEX':10,'CON':10,'INT':10,'WIS':10,'CHA':10,'PRO':0}
        self.langs=[]
        self.profs=[]
        self.skills=[]
        self.experts=[]
        self.savethrows=[]
        self.caststat=''
        self.notes=''
        self.featurelist=[]
        self.abilitylist=[]
        self.equiplist=[]
        self.backpacklist=[]
        self.spellbookdict={str(i):[] for i in range(10)}
        self.masterspellsdict=load_spells()
        self.color=[236,230,220]
        self.fontcolor=[0,0,0]
        self.fontsize=10
        self.allskills=sorted([['Investigation (P)','INT'],['Insight (P)','WIS'],['Perception (P)','WIS'],['Initiative', 'DEX'],['Athletics','STR'],['Acrobatics','DEX'],['Sleight of Hand','DEX'],['Stealth','DEX'],['Arcana','INT'],['History','INT'],['Investigation','INT'],['Nature','INT'],['Religion','INT'],['Animal Handling','WIS'],['Insight','WIS'],['Medicine','WIS'],['Perception','WIS'],['Survival','WIS'],['Deception','CHA'],['Intimidation','CHA'],['Performance','CHA'],['Persuasion','CHA']])
        self.cstats={i:self.stats[i] for i in self.stats} #make dictionary of current stats that can be modified by items etc
        self.cstats['AC']=10 #placeholder: the full derived AC value is computed by recompute_ac() on every update
        self.cstats['CAST'],self.cstats['DC'],self.cstats['SAB']=0,0,0 #even if a character doesn't have spells, they could still have equipment that buffs these values
        for skill in self.allskills: 
            self.cstats[skill[0]]=0 #store bonuses to skills granted by items etc. Zero to start.
            self.cstats[skill[0]+'bonus']=0 #store the actual bonus with ability scores, skills, and expertises (and Jack of All Trades) for easy lookup
            self.cstats[skill[0]+'mark']='' #store the training marker ('','*','**') for the GUI
        #the stats that equipment/feature MODS may target: every cstats entry except the derived
        #per-skill display values (Xbonus/Xmark) that update() overwrites. A MODS key outside this
        #set would raise KeyError in enable()/disable() and crash sheet load, so parseMods() rejects it.
        derived={skill[0]+'bonus' for skill in self.allskills}|{skill[0]+'mark' for skill in self.allskills}
        self.modKeys=frozenset(self.cstats)-derived
        self.gui=None
        self.currentversion=currentversion
    def load(self,filepath):
        self.filepath=filepath
        for encoding in ['utf-8','cp1252']:
            try:
                with open(filepath,'r',encoding=encoding) as file: lines=file.readlines()
                break
            except UnicodeDecodeError:
                if encoding=='cp1252': raise #neither utf-8 nor cp1252 can decode this file
        linesdict={}
        currentblock=None
        for line in lines:
            stripped=line.strip()
            if stripped=='': continue
            elif stripped.startswith('%%'):
                currentblock=stripped[2:]
                linesdict[currentblock]=[]
            elif currentblock is None: continue #ignore any text before the first %% block
            else: linesdict[currentblock].append(line)
        if 'VERSION' in linesdict: self.version=linesdict['VERSION'] #for version tracking in future updates in case of breaking changes to .5e file format
        for line in linesdict['CHARACTER']:
            line=line.strip()
            if line=='': continue
            line=line.split('=',1) #split on the first '=' only, so values containing '=' are preserved
            if len(line)<2: continue #skip malformed lines with no value
            if line[0]=='NAME': self.name=line[1].strip()
            elif line[0]=='CLASS': self.classes=line[1].strip()
            elif line[0] in ['HP','MAXHP','TEMPHP','STR','DEX','CON','INT','WIS','CHA','PRO']: self.stats[line[0]]=int(line[1])
            elif line[0]=='SPEED': self.stats['SPEED']=int(float(line[1]))
            elif line[0]=='GOLD': self.stats['GOLD']=float(line[1]) #to be removed in future versions as character.stats['GOLD'] will be removed
            elif line[0]=='LANGUAGES': self.langs=[i.strip() for i in line[1].split(',') if i.strip()!=''] #empty entries (blank value, trailing or double commas) are skipped so they do not persist as phantom entries
            elif line[0]=='PROFS': self.profs=[i.strip() for i in line[1].split(',') if i.strip()!='']
            elif line[0]=='SKILLS': self.skills=[i.strip() for i in line[1].split(',') if i.strip()!='']
            elif line[0]=='EXPERT': self.experts=[i.strip() for i in line[1].split(',') if i.strip()!='']
            elif line[0]=='SAVETHROWS': self.savethrows=[i.strip() for i in line[1].split(',') if i.strip()!='']
            elif line[0]=='COLOR': self.color=[int(i) for i in line[1].strip().split(',')]
            elif line[0]=='FONTCOLOR': self.fontcolor=[int(i) for i in line[1].strip().split(',')]
            elif line[0]=='FONTSIZE': self.fontsize=int(float(line[1].strip()))
            elif line[0]=='CASTINGSTAT': self.caststat=line[1].strip()
            else: pass
        for i in self.stats: self.cstats[i]=self.stats[i]
        self.cstats['AC']=10 #placeholder: the full derived AC value is computed by recompute_ac() on every update
        for skill in self.allskills: self.cstats[skill[0]]=0 #store bonuses to skills granted by items etc. Zero to start.
        self.attributes={}
        for line in linesdict['ATTRIBUTES']:
            line=line.strip()
            if line=='': continue
            elif line[0]=='%':
                currenttype=line[1:]
                if currenttype not in self.attributes: self.attributes[currenttype]=[]
                self.attributes[currenttype].append({})
            elif '=' in line:
                key,value=line.split('=',1) #split on the first '=' only, so values containing '=' are preserved
                self.attributes[currenttype][-1][key.strip()]=value.strip()
        if 'ABILITY' in self.attributes: self.abilitylist=[Ability(abilitydict,self) for abilitydict in self.attributes['ABILITY']]
        else: self.abilitylist=[]
        if 'SPELL' in self.attributes: 
            for spelldict in self.attributes['SPELL']:
                temp=Spell(spelldict,self)
                self.spellbookdict[str(temp.level)].append(temp)
        self.cstats['CAST'],self.cstats['DC'],self.cstats['SAB']=0,0,0 #even if a character doesn't have spells, they could still have equipment that buffs these values
        if 'FEATURE' in self.attributes: self.featurelist=[Feature(featuredict,self) for featuredict in self.attributes['FEATURE']]
        else: self.featurelist=[]
        if 'EQUIP' in self.attributes: self.equiplist=[Equipment(equipdict,self) for equipdict in self.attributes['EQUIP']]
        else: self.equiplist=[]
        if 'BACKPACK' in linesdict: self.backpacklist=[Item(bpline,self) for bpline in linesdict['BACKPACK'] if len(bpline)>2]
        else: self.backpacklist=[]
        if 'GOLD' in self.stats: self.backpacklist.insert(0,Item(f"Gold:{int(self.stats['GOLD'])}",self)) #to be removed in future versions as character.stats['GOLD'] will be removed
        if 'NOTES' in linesdict: 
            if len(linesdict['NOTES'])>0:
                for line in linesdict['NOTES']: self.notes+=line
        else: self.notes=''
        self.show()
        self.update()
        if self.filepath is not None: self.gui.setWindowTitle(basename(self.filepath))
        self.gui.quitAllowed=True #override after inital load to permit quitting without saving
    def show(self):
        self.gui=MainWindow(self)
        self.gui.show()
        self.gui.showContent()
    def update(self):
        if self.stats['HP']>self.cstats['MAXHP']: self.stats['HP']=self.cstats['MAXHP']
        if self.stats['HP']<0: self.stats['HP']=0 #HP floors at 0 rather than going negative
        self.recompute_ac() #AC is fully derived from the current state on every update - see recompute_ac()
        #Jack of All Trades is recognized by the presence of all four words - "jack",
        #"of", "all", and "trades" - anywhere in the feature's name, case-insensitive:
        #the hyphenated "Jack-of-All-Trades" and other variants match too, while names
        #that merely start with "Jack" ("Jackal Ambusher") or are missing one of the
        #words ("Jack of All") do not. Computed once per update, not once per skill.
        hasjack=any([all(word in feat.name.upper() for word in ('JACK','OF','ALL','TRADES')) for feat in self.featurelist])
        for skill in self.allskills: #computed here, the single computation site; MainWindow.update only displays the results
            training=''
            bonus=self.cstats[skill[0]]
            if '(P)' in skill[0]: bonus+=self.cstats[skill[0].replace(' (P)','')]
            bonus+=statmod(self.cstats[skill[1]])
            if skill[0] in self.experts or skill[0].replace(' (P)','') in self.experts: 
                bonus+=2*self.cstats['PRO']
                training+='**'
            elif skill[0] in self.skills or skill[0].replace(' (P)','') in self.skills: 
                bonus+=self.cstats['PRO']
                training+='*'
            elif hasjack: bonus+=self.cstats['PRO']//2
            self.cstats[skill[0]+'bonus']=bonus #save bonus for easier lookup
            self.cstats[skill[0]+'mark']=training #save the training marker for the GUI
        for ability in self.abilitylist: #keep dynamic (skill/score based) maximums current when stats or skill bonuses change
            oldmax=ability.maxnum
            ability.recomputeMax()
            if ability.maxnum!=oldmax and ability.gui is not None: ability.refreshDisplay()
        for equip in self.equiplist: #equipment to-hit/damage text derives from cstats (the scaling stat and PRO), so refresh every item's display on every update - the same derivation principle as AC above. refresh_display() is display-only (never calls back into the character) and no-ops while the widget doesn't exist yet (mid-load)
            equip.refresh_display()
        if self.gui is not None: self.gui.update()
    def recompute_ac(self):
        #AC is fully derived, never snapshotted: base 10, plus the character's DEX modifier
        #(counted exactly once for the whole sheet), plus every feature's and every equipped
        #item's AC mods - each item reclaiming the part of the DEX portion its own cap does
        #not allow (Equipment.ac_contribution). Recomputed from scratch on every update(),
        #so DEX edits, mod edits, several AC mods on one item, and several armors equipped
        #at once are all handled by the same pure computation: there is no stored state
        #that could go stale, and no branch logic that could drift out of sync.
        dexmod=statmod(self.cstats['DEX'])
        ac=10+dexmod
        for feat in self.featurelist:
            for mod in feat.mods:
                if mod[0]=='AC': ac+=mod[1]
        for equip in self.equiplist:
            ac+=equip.ac_contribution(dexmod)
        self.cstats['AC']=ac
    def markDirty(self):
        #the sheet's saved data changed in a way that does not need a full refresh (quick toggles, quantity edits, notes text); mark it modified so closing asks to save
        if self.gui is not None: self.gui.markDirty()
    def rest(self,resttype):
        if resttype=='LR': resttype=['LR','SR']
        else: resttype=[resttype]
        for j in resttype:
            for i in self.abilitylist: i.rest(j.upper())
            if j=='LR': 
                self.stats['TEMPHP']=0
                self.stats['HP']=self.cstats['MAXHP'] #restore to the current (modified) max, matching the cap in update()
        self.update()
    def save(self,filepath):
        self.update()
        #atomic save: the whole sheet is built in a temp file next to the target (same
        #directory, so the rename stays atomic on one filesystem), fsynced, then moved
        #into place with os.replace(). A failure mid-write (disk full, crash, a bug in an
        #entity's save()) leaves the previously saved file intact instead of half-
        #overwriting it, and the temp file is cleaned up. LF on every platform: a sheet is
        #byte-identical no matter which machine saved it (loads use universal newlines, so
        #existing CRLF sheets still read fine)
        tmp=filepath+'.tmp'
        try:
            with open(tmp,'w',encoding='utf-8',newline='\n') as file:
                file.write(f"%%CHARACTER\nNAME={self.name}\nCLASS={self.classes}\n")
                for i in self.stats: 
                    if 'GOLD' not in i: #GOLD will become a backpack item now. To be removed in a future version
                        file.write(f"{i}={self.stats[i]}\n")
                if len(self.savethrows)>0:
                    savethrowstring='SAVETHROWS='
                    for savethrow in self.savethrows: savethrowstring+=f'{savethrow},'
                    file.write(savethrowstring[:-1]+'\n')
                if len(self.skills)>0:
                    skillstring='SKILLS='
                    for skill in self.skills: skillstring+=f'{skill},'
                    file.write(skillstring[:-1]+'\n')
                if len(self.experts)>0:
                    expertstring='EXPERT='
                    for expert in self.experts: expertstring+=f'{expert},'
                    file.write(expertstring[:-1]+'\n')
                if self.caststat!='': file.write('CASTINGSTAT='+self.caststat+'\n')
                langsstring='LANGUAGES='
                if len(self.langs)>0:
                    for lang in self.langs: langsstring+=f'{lang},'
                    file.write(langsstring[:-1]+'\n')
                else: file.write(langsstring+'\n')
                profsstring='PROFS='
                if len(self.profs)>0:
                    for prof in self.profs: profsstring+=f'{prof},'
                    file.write(profsstring[:-1]+'\n')
                else: file.write(profsstring+'\n')
                file.write(f"COLOR={self.color[0]},{self.color[1]},{self.color[2]}\n")
                file.write(f"FONTCOLOR={self.fontcolor[0]},{self.fontcolor[1]},{self.fontcolor[2]}\n")
                file.write(f"FONTSIZE={self.fontsize}\n")
                file.write('\n%%ATTRIBUTES\n')
                for ability in self.abilitylist: file.write(ability.save())
                for equip in self.equiplist: file.write(equip.save())
                for level in self.spellbookdict: 
                    for spell in self.spellbookdict[level]: file.write(spell.save())
                for feature in self.featurelist: file.write(feature.save())
                file.write('%%BACKPACK\n')
                for item in self.backpacklist:file.write(item.save())
                file.write(f"\n%%NOTES\n{self.notes}") #the model is the source of truth: it syncs on every textChanged
                file.write(f"\n%%VERSION\n{self.currentversion}") #newline ensures the marker starts its own line even if the notes have no trailing newline
                file.flush()
                os.fsync(file.fileno()) #push the bytes out before the rename: the sheet survives a power loss too
            os.replace(tmp,filepath)
        except BaseException:
            #nothing was moved into place: remove the temp file and re-raise so the caller's
            #error handling still runs (and the sheet stays marked modified)
            try: os.remove(tmp)
            except OSError: pass
            raise
        #the file now reflects the sheet: retitle and mark it clean, but only after a successful
        #write - a failed save must leave the sheet marked modified so closing still confirms
        self.filepath=filepath
        if self.gui is not None: #a model-level save has no window to retitle or clean
            self.gui.setWindowTitle(basename(filepath))
            self.gui.quitAllowed=True


class MainWindow(QMainWindow5e):
    def __init__(self,c):
        super().__init__()
        self.c=c
        self.setFont(c.fontsize)
        self.resize(int(700*(c.fontsize/9)),int(800*(c.fontsize/9))) #700 is a guess for width, 800 perfectly fits all skills
        # self.resize(700,800)
        self.setWindowTitle('Py5e')
        self.quitAllowed=False #new (never-saved) sheets must confirm on close; character.load() re-allows silent quit for unmodified loaded sheets

        saveShortcut=QShortcut(QKeySequence("Ctrl+S"), self)
        saveShortcut.activated.connect(self.save)

        menu_bar=self.menuBar()
        file_menu=menu_bar.addMenu("File")
        save_action=QAction("Save",self)
        save_action.triggered.connect(self.save)
        file_menu.addAction(save_action)
        saveAs_action=QAction("Save As...",self)
        saveAs_action.triggered.connect(self.saveAs)
        file_menu.addAction(saveAs_action)
        save_and_quit_action=QAction("Save and Quit",self)
        save_and_quit_action.triggered.connect(self.save_and_quit)
        file_menu.addAction(save_and_quit_action)
        quit_action=QAction("Quit",self)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        newMenu=menu_bar.addMenu("Add")
        newAbilityAction=QAction("Ability...",self)
        newAbilityAction.triggered.connect(self.newAbility)
        newMenu.addAction(newAbilityAction)
        newEquipAction=QAction("Equipment...",self)
        newEquipAction.triggered.connect(self.newEquip)
        newMenu.addAction(newEquipAction)
        newFeatureAction=QAction("Feature...",self)
        newFeatureAction.triggered.connect(self.newFeature)
        newMenu.addAction(newFeatureAction)
        newItemAction=QAction("Item...",self)
        newItemAction.triggered.connect(self.newItem)
        newMenu.addAction(newItemAction)
        newSpellAction=QAction("Spell...",self)
        newSpellAction.triggered.connect(self.newSpell)
        newMenu.addAction(newSpellAction)

        editMenu=menu_bar.addMenu("Edit")
        editCharacterAction=QAction("Character...",self)
        editCharacterAction.triggered.connect(self.editCharacter)
        editMenu.addAction(editCharacterAction)
        editFontAction=QAction("Font...",self)
        editFontAction.triggered.connect(self.editFont)
        editMenu.addAction(editFontAction)
        editRemoveAction=QAction("Remove...",self)
        editRemoveAction.triggered.connect(self.editRemove)
        editMenu.addAction(editRemoveAction)

        rest_menu=menu_bar.addMenu("Rest")
        short_rest=QAction("Short Rest",self)
        short_rest.triggered.connect(lambda: self.rest('SR'))
        rest_menu.addAction(short_rest)
        long_rest=QAction("Long Rest",self)
        long_rest.triggered.connect(lambda: self.rest('LR'))        
        rest_menu.addAction(long_rest)
        day_rest=QAction("Next Day",self)
        day_rest.triggered.connect(lambda: self.rest('DAY'))
        rest_menu.addAction(day_rest)

        self.content=QWidget()
        self.setCentralWidget(self.content)

        tabLayout=QVBoxLayout()
        self.content.setLayout(tabLayout)
        self.tabs=QTabWidget(self.content)
        tabLayout.addWidget(self.tabs)

        self.mainPage=MainPage(self.c)
        self.tabs.addTab(self.mainPage,'Character')
        self.spellsPage=SpellsPage()
        self.tabs.addTab(self.spellsPage,'Spells')
        self.bpPage=InventoryPage()
        self.tabs.addTab(self.bpPage,'Inventory')
        self.notesPage=NotesPage()
        self.notesPage.notes.textChanged.connect(self.onNotesChanged) #typing in Notes changes saved data: sync the model and mark the sheet modified
        self.tabs.addTab(self.notesPage,'Notes')

    def showContent(self):
        for feat in self.c.featurelist: feat.show()
        for ability in self.c.abilitylist: ability.show()
        for equip in self.c.equiplist: equip.show()
        for item in self.c.backpacklist: item.show()
        if len(self.c.spellbookdict['0'])>0: self.spellsPage.spellLVLLayouts['0'].addWidget(QLabel('Cantrips',alignment=Qt.AlignmentFlag.AlignCenter)) #only when the character actually has cantrips
        for level in self.c.spellbookdict: 
            for spell in self.c.spellbookdict[level]: spell.show()
        self.notesPage.notes.setText(self.c.notes) #setText fires textChanged -> onNotesChanged, which syncs the model to the widget's normalized text (keeps saves byte-stable)
    def update(self):
        if self.c.filepath is not None: self.setWindowTitle('*'+basename(self.c.filepath))
        self.mainPage.displayNameClass.setText(f"{self.c.name}\n{self.c.classes}")
        self.mainPage.displayHP.setText(f"HP: {self.c.stats['HP']}/{self.c.cstats['MAXHP']}") #denominator is the current (modified) max
        if self.c.stats['TEMPHP']>0: self.mainPage.displayTempHP.setText(f"{self.c.stats['TEMPHP']:+d}")
        else: self.mainPage.displayTempHP.setText("")
        self.mainPage.displayACSpeed.setText(f"AC: {self.c.cstats['AC']}, Speed: {self.c.cstats['SPEED']}ft") #cstats['AC'] is the full derived AC (Character.recompute_ac)
        self.mainPage.displayStats['Proficiency'].setText(f"Proficiency: {self.c.cstats['PRO']}")
        for stat in ['STR','DEX','CON','INT','WIS','CHA']:
            savebonus=statmod(self.c.cstats[stat])
            if stat in self.c.savethrows: savebonus+=self.c.cstats['PRO']
            self.mainPage.displayStats[stat].setText(f"{stat}: {self.c.cstats[stat]} ({statmod(self.c.cstats[stat]):+d}) ({savebonus:+d})")
        for skill in self.c.allskills: #bonuses and training markers are computed by character.update(); display only
            self.mainPage.displayStats[skill[0]].setText(f"{self.c.cstats[skill[0]+'mark']}{skill[0]}: {self.c.cstats[skill[0]+'bonus']:+d}")
        if self.c.caststat!='': self.spellsPage.spellsHeader.setText(f"Casting ability: {statmod(self.c.cstats[self.c.caststat])+self.c.cstats['PRO']:+d}, Save DC: {8+statmod(self.c.cstats[self.c.caststat])+self.c.cstats['PRO']:+d}, Spell Attack Bonus: {statmod(self.c.cstats[self.c.caststat])+self.c.cstats['PRO']:+d}")
        else: self.spellsPage.spellsHeader.setText('Casting ability: ?, Save DC: ?, Spell Attack Bonus: ?') #cleared casting stat: reset to the placeholder instead of leaving the old modifier standing
        #remove and reconstruct land and profs in case of new ones added during editing
        while self.mainPage.langLayout.count(): 
            item=self.mainPage.langLayout.takeAt(0)
            widget=item.widget()
            if widget is not None: widget.deleteLater()
        self.mainPage.langLayout.addWidget(QLabel('Languages:',alignment=Qt.AlignmentFlag.AlignCenter))
        for lang in self.c.langs: self.mainPage.langLayout.addWidget(QLabel(lang))
        while self.mainPage.profLayout.count():
            item=self.mainPage.profLayout.takeAt(0)
            widget=item.widget()
            if widget is not None: widget.deleteLater()
        self.mainPage.profLayout.addWidget(QLabel('Proficiencies:',alignment=Qt.AlignmentFlag.AlignCenter))
        for prof in self.c.profs: self.mainPage.profLayout.addWidget(QLabel(prof))
        self.mainPage.profLayout.addStretch()
        self.quitAllowed=False
    def markDirty(self):
        #lightweight version of update()'s modified marker: set the unsaved flag and the '*' title, without rebuilding any displays
        self.quitAllowed=False
        if self.c.filepath is not None: self.setWindowTitle('*'+basename(self.c.filepath))
    def onNotesChanged(self):
        self.c.notes=self.notesPage.notes.toPlainText() #keep the model current so save() never needs the GUI
        self.markDirty()
    def rest(self,restType):
        self.c.rest(restType)
    def saveAs(self):
        filepath,selectedfilter=QFileDialog.getSaveFileName(self,"Save File","","Py5e Files (*.5e);;All Files (*)")
        if filepath=='': return #canceling the dialog returns an empty path, which would crash save() on open('')
        self.c.save(filepath) #Character.save marks the sheet clean itself
    def save(self):
        if self.c.filepath is not None: 
            self.c.save(self.c.filepath) #Character.save marks the sheet clean itself
        else: self.saveAs()
    def save_and_quit(self):
        self.save()
        self.close()
    def askToQuit(self):
        #a modified sheet offers Save / Discard / Cancel instead of a bare Yes/Cancel,
        #so closing never silently throws away the session's work
        reply=QMessageBox.question(self,"Unsaved Changes","You have unsaved changes.",QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,QMessageBox.Save)
        if reply==QMessageBox.Save:
            try: self.save()
            except Exception as exc:
                path=write_crash('save on quit failed', self.c.currentversion, exc)
                QMessageBox.critical(self,'Save Failed',f'The sheet could not be saved. Details were written to: {path}')
                return False #the sheet stays open and marked modified
            #save() marks the sheet clean on success; a canceled Save As (or any other
            #save that does not complete) leaves it dirty and keeps the window open
            return self.quitAllowed
        elif reply==QMessageBox.Discard: return True
        else: return False
    def closeEvent(self,event): #intercept close events to prompt to exit unless save_and_quit has been called
        if self.quitAllowed: event.accept()
        else:
            if self.askToQuit(): event.accept()
            else: event.ignore()

    def newFeature(self):
        dialog=FeatureDialog(self.c)
        if dialog.exec()==QDialog.Accepted:
            self.c.featurelist.append(Feature(dialog.getData(),self.c))
            self.c.featurelist[-1].show()
            self.c.update()
    def newAbility(self):
        dialog=AbilityDialog(self.c)
        if dialog.exec()==QDialog.Accepted:
            self.c.abilitylist.append(Ability(dialog.getData(),self.c))
            self.c.abilitylist[-1].show()
            self.c.update()
    def newItem(self):
        dialog=ItemDialog()
        if dialog.exec()==QDialog.Accepted:
            self.c.backpacklist.append(Item(dialog.getData(),self.c))
            self.c.backpacklist[-1].show()
            self.c.update()
    def newEquip(self):
        dialog=EquipDialog(self.c)
        if dialog.exec()==QDialog.Accepted:
            self.c.equiplist.append(Equipment(dialog.getData(),self.c))
            self.c.equiplist[-1].show()
            self.c.update()
    def newSpell(self):
        dialog=SpellDialog(self.c.masterspellsdict)
        if dialog.exec()==QDialog.Accepted:
            temp=Spell(dialog.getData(),self.c)
            self.c.spellbookdict[str(temp.level)].append(temp)
            self.c.spellbookdict[str(temp.level)][-1].show()
            self.c.update()
    def editCharacter(self):
        dialog=StatsDialog(self.c)
        if dialog.exec()==QDialog.Accepted: dialog.getData()
    def editFont(self):
        fontSize,ok=QInputDialog.getInt(self,"Set Font Size",'Enter Font Size',value=QApplication.font().pointSize(),minValue=1,maxValue=200)
        if ok: 
            self.setFont(fontSize)
            self.c.fontsize=fontSize
            self.c.update()
    def setFont(self,fontsize):
        font=QApplication.font()
        font.setPointSize(fontsize)
        QApplication.setFont(font)
        # temp=self.menuBar()
        # temp.setFont(font)
        # for menu in temp.findChildren(QWidget): menu.setFont(font)
    def editRemove(self):
        self.removedialog=PopupDialog('Remove...','To remove an Ability, Equipment, Feature, Item, or Spell, simply Right-Click that object and select "Delete" from the drop-down menu.')
        self.removedialog.show()

class StatsDialog(QDialog5e):
    def __init__(self,c):
        super().__init__()
        self.c=c
        self.setWindowTitle('Edit Character')
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        LRLayout=QHBoxLayout()
        mainLayout.addLayout(LRLayout)
        formLayoutL=QFormLayout()
        formLayoutR=QFormLayout()
        LRLayout.addLayout(formLayoutL)
        LRLayout.addLayout(formLayoutR)
        self.name=QLineEdit(text=self.c.name)
        self.classes=QLineEdit(text=self.c.classes)
        self.maxhp=NoWheelSpinBox(minimum=0,maximum=999999,value=self.c.stats['MAXHP'])
        self.speed=NoWheelSpinBox(minimum=0,maximum=999999,value=self.c.stats['SPEED'])
        self.abscores={i:NoWheelSpinBox(minimum=0,maximum=999999,value=self.c.stats[i]) for i in ['STR','DEX','CON','INT','WIS','CHA','PRO']}
        self.savethrows={i:QCheckBox() for i in ['STR','DEX','CON','INT','WIS','CHA']}
        for i in ['STR','DEX','CON','INT','WIS','CHA']:
            if i in self.c.savethrows: self.savethrows[i].setChecked(True)
        self.skills={i:QCheckBox() for i in [j[0] for j in c.allskills]}
        self.experts={i:QCheckBox() for i in [j[0] for j in c.allskills]}
        for i in [j[0] for j in c.allskills]:
            if i in self.c.skills: self.skills[i].setChecked(True)
            if i in self.c.experts: self.experts[i].setChecked(True)            
        self.caststat=QComboBox()
        self.caststat.addItems(['','STR','DEX','CON','INT','WIS','CHA'])
        self.caststat.setCurrentText(self.c.caststat)
        self.profs=QTextEdit(plainText='\n'.join(self.c.profs))
        self.langs=QTextEdit(plainText='\n'.join(self.c.langs))
        formLayoutL.addRow('Name:',self.name)
        formLayoutL.addRow('Classes',self.classes)
        formLayoutL.addRow('Max HP',self.maxhp)
        formLayoutL.addRow('Speed',self.speed)
        formLayoutL.addRow('Casting Stat',self.caststat)
        formLayoutR.addRow(QLabel('Proficient / Expert'))
        for i in self.abscores:
            temp=QHBoxLayout()
            temp.addWidget(self.abscores[i])
            if i!='PRO': temp.addWidget(self.savethrows[i])
            formLayoutL.addRow(i,temp)
        for i in self.skills:
            temp=QHBoxLayout()
            temp.addWidget(self.skills[i])
            temp.addWidget(self.experts[i])
            formLayoutR.addRow(i,temp)
        formLayoutL.addRow('Proficiencies (one per line)',self.profs)
        formLayoutL.addRow('Languages (one per line)',self.langs)
        self.addButtonBox(mainLayout)
    def verifyData(self):
        if not self.validateName('No character name provided.'): return
        self.accept()
    def getData(self):
        self.c.name=self.name.text().strip()
        self.c.classes=self.classes.text().strip()
        self.c.caststat=self.caststat.currentText()
        self.c.savethrows=[i for i in ['STR','DEX','CON','INT','WIS','CHA'] if self.savethrows[i].isChecked()]
        self.c.cstats['MAXHP']+=self.maxhp.value()-self.c.stats['MAXHP']
        self.c.stats['MAXHP']=self.maxhp.value()
        self.c.cstats['SPEED']+=self.speed.value()-self.c.stats['SPEED']
        self.c.stats['SPEED']=self.speed.value()
        for i in ['PRO','STR','DEX','CON','INT','WIS','CHA']:
            self.c.cstats[i]+=self.abscores[i].value()-self.c.stats[i]
            self.c.stats[i]=self.abscores[i].value()
        self.c.skills=[i[0] for i in self.c.allskills if self.skills[i[0]].isChecked()]
        self.c.experts=[i[0] for i in self.c.allskills if self.experts[i[0]].isChecked()]
        self.c.langs=sorted([lang.strip() for lang in self.langs.toPlainText().split('\n') if len(lang.strip())>0])
        self.c.profs=sorted([prof.strip() for prof in self.profs.toPlainText().split('\n') if len(prof.strip())>0])
        self.c.update()
        return
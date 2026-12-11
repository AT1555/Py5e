import os

from items import Item
from features import Feature
from abilities import Ability
from equipment import Equipment
from spells import load_spells, Spell
from gui.main_window import MainWindow
from utilities import statmod, basename, parse_color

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
        #set would raise KeyError in enable()/disable() and crash sheet load, so parse_mods() rejects it.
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
            elif line[0]=='COLOR': self.color=parse_color(line[1],self.color) #malformed or out-of-range: keep the current (default) color, the same fallback the select screen uses
            elif line[0]=='FONTCOLOR': self.fontcolor=parse_color(line[1],self.fontcolor)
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
        self.gui.show_content()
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
            ability.recompute_max()
            if ability.maxnum!=oldmax and ability.gui is not None: ability.refresh_display()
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
    def mark_dirty(self):
        #the sheet's saved data changed in a way that does not need a full refresh (quick toggles, quantity edits, notes text); mark it modified so closing asks to save
        if self.gui is not None: self.gui.mark_dirty()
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

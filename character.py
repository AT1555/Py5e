import sheetfile
from items import Item
from features import Feature
from abilities import Ability
from equipment import Equipment
from spells import load_spells, Spell
from gui.main_window import MainWindow
from utilities import statmod, basename, DEFAULT_COLOR, DEFAULT_FONTCOLOR, DEFAULT_SKILL_DISPLAY, BUILTIN_SKILLS

class Character():
    def __init__(self,app_version): #initialize blank character
        self.reset()
        self.gui=None
        self.app_version=app_version
    def reset(self):
        #the blank-sheet state, in one place: __init__ calls it for a new character,
        #and load() calls it first so a load REPLACES the sheet instead of merging
        #into it. Before this, a second load() on the same instance appended its
        #spells to the first load's (the spellbookdict was never cleared - the
        #reference sheet's 16 spells became 32) and kept every key the new document
        #did not carry (skills, savethrows, notes, colors, custom skills...) from
        #the previous sheet. The app loads each sheet into a fresh Character, so no
        #live path was affected; the contract is now safe by construction.
        self.filepath=None
        self.file_version=None #the app-version stamp written by the Py5e build that last saved this sheet: read in load() for future format migrations (the sheet's own format version is the separate 'format' key); stays None until a version-stamped sheet is loaded
        self.name='NAME'
        self.class_name='CLASS'
        self.stats={'HP':0,'MAXHP':0,'TEMPHP':0,'SPEED':30,'STR':10,'DEX':10,'CON':10,'INT':10,'WIS':10,'CHA':10,'PRO':0}
        self.langs=[]
        self.profs=[]
        self.skills=[]
        self.experts=[]
        self.savethrows=[]
        #the ability scores driving Save DC, Spell Attack and Spell Damage Bonus, kept as independent
        #sets so a character can use different abilities (or several) for each; empty means
        #'not configured' - the header renders an empty DC/SAB set as a placeholder, but omits an
        #empty Spell Damage Bonus set entirely (5e has no universal value there)
        self.dc_stats=[]
        self.sab_stats=[]
        self.sdmb_stats=[]
        self.notes=''
        self.featurelist=[]
        self.abilitylist=[]
        self.equiplist=[]
        self.inventorylist=[]
        self.spellbookdict={str(i):[] for i in range(10)}
        self.masterspellsdict=load_spells()
        self.color=list(DEFAULT_COLOR) #a fresh copy per sheet: the Colors dialog edits this list in place
        self.fontcolor=list(DEFAULT_FONTCOLOR)
        self.fontsize=10
        self.skill_display=DEFAULT_SKILL_DISPLAY #the ability/skills column's layout ('flat'|'grouped'): see utilities.SKILL_DISPLAY_MODES and the Display Options dialog
        #the character's own skills beyond the builtin list (utilities.BUILTIN_SKILLS):
        #[name, ability] pairs, managed through Edit > Custom Skills... and saved as
        #[[custom_skill]] tables. rebuild_skill_list() merges them into allskills.
        self.custom_skills=[]
        self._custom_skill_names=set() #the custom names whose cstats keys rebuild_skill_list created: the diff basis for removing/re-adding keys on edits and reloads
        self.cstats={i:self.stats[i] for i in self.stats if i not in ('HP','TEMPHP')} #make dictionary of current stats that can be modified by items etc; HP/TEMPHP are excluded - stats-only values, see the modKeys comment
        self.cstats['AC']=10 #placeholder: the full derived AC value is computed by recompute_ac() on every update
        self.cstats['DC'],self.cstats['SAB'],self.cstats['SDMB']=0,0,0 #flat bonuses to Save DC, Spell Attack and Spell Damage Bonus, folded into every header entry by MainWindow.refresh_displays
        for skill in BUILTIN_SKILLS: #the builtin skill keys are fixed for the object's lifetime: created once here, never touched again by rebuild_skill_list (a rebuild must not wipe an item's flat skill modifier)
            self.cstats[skill[0]]=0 #store bonuses to skills granted by items etc. Zero to start.
            self.cstats[skill[0]+'bonus']=0 #store the actual bonus with ability scores, skills, and expertises (and Jack of All Trades) for easy lookup
            self.cstats[skill[0]+'mark']='' #store the training marker ('','*','**') for the GUI
        self.rebuild_skill_list() #allskills (builtins + customs), the custom cstats keys, and modKeys
    def load(self,filepath):
        self.reset() #the sheet is replaced, never merged into: see reset()
        self.filepath=filepath
        doc=sheetfile.load(filepath) #canonical document: TOML or legacy .5e, lowercase keys, typed values, real-newline text
        if doc['app_version'] is not None: self.file_version=doc['app_version'] #for version tracking in future updates in case of breaking changes to the sheet format
        ch=doc['character']
        if 'name' in ch: self.name=ch['name']
        if 'class' in ch: self.class_name=ch['class']
        for i in self.stats: #the stat keys are the file keys uppercased: HP<->hp, MAXHP<->maxhp, ...
            k=i.lower()
            if k in ch: self.stats[i]=ch[k]
        if 'savethrows' in ch: self.savethrows=ch['savethrows']
        if 'skills' in ch: self.skills=ch['skills']
        if 'experts' in ch: self.experts=ch['experts']
        if 'languages' in ch: self.langs=ch['languages'] #empty entries are dropped by the parser, so they cannot persist as phantom entries
        if 'profs' in ch: self.profs=ch['profs']
        if 'color' in ch: self.color=ch['color'] #validated by the parser: malformed keeps the default, the same fallback the select screen uses
        if 'fontcolor' in ch: self.fontcolor=ch['fontcolor']
        if 'fontsize' in ch: self.fontsize=ch['fontsize']
        if 'skill_display' in ch: self.skill_display=ch['skill_display'] #validated by the reader (closed set): legacy sheets never carry the key and keep the default
        if 'dc_stats' in ch: self.dc_stats=ch['dc_stats'] #validated and normalized by the readers (parse_ability_scores)
        if 'sab_stats' in ch: self.sab_stats=ch['sab_stats']
        if 'sdmb_stats' in ch: self.sdmb_stats=ch['sdmb_stats']
        self.custom_skills=[[row['name'],row['ability']] for row in doc['custom_skills']] #every row validated and normalized at the reader boundary (sheetfile._validate_document)
        self.rebuild_skill_list() #merge the customs into allskills and rebuild the custom cstats keys and modKeys before any entity is built: parse_mods validates MODS keys against them
        for i in self.stats:
            if i not in ('HP','TEMPHP'): self.cstats[i]=self.stats[i] #HP/TEMPHP are stats-only: never mirrored into cstats (see the modKeys comment)
        self.cstats['AC']=10 #placeholder: the full derived AC value is computed by recompute_ac() on every update
        for skill in self.allskills: self.cstats[skill[0]]=0 #store bonuses to skills granted by items etc. Zero to start.
        self.abilitylist=[Ability(abilitydict,self) for abilitydict in doc['abilities']]
        for spelldict in doc['spells']:
            temp=Spell(spelldict,self)
            self.spellbookdict[str(temp.level)].append(temp)
        self.cstats['DC'],self.cstats['SAB'],self.cstats['SDMB']=0,0,0 #even if a character doesn't have spells, they could still have equipment that buffs these values
        self.featurelist=[Feature(featuredict,self) for featuredict in doc['features']]
        self.equiplist=[Equipment(equipdict,self) for equipdict in doc['equips']]
        #the one-armor invariant: a hand-edited or legacy sheet can carry two or more
        #equipped armors (the old model stacked them). Keep the first in list order and
        #silently unequip the rest - an unequipped item's mods must not sit in cstats -
        #so the invariant holds in memory from here on (the GUI can no longer create
        #this state: Equipment.enable auto-unequips, and recompute_ac counts one armor)
        worn_armor=False
        for equip in self.equiplist:
            if equip.type=='armor' and equip.equipped:
                if worn_armor: equip.disable(refresh=False)
                else: worn_armor=True
        self.inventorylist=[Item(itemdict,self) for itemdict in doc['items']]
        gold=ch.get('gold')
        if gold is not None: self.inventorylist.insert(0,Item({'name':'Gold','quantity':int(gold),'text':''},self)) #legacy GOLD stat: the amount becomes the Gold item's quantity, exactly as before; to be removed in future versions
        self.notes=doc['notes']
        self.show()
        self.update()
        if self.filepath is not None: self.gui.setWindowTitle(basename(self.filepath))
        self.gui.mark_clean() #the freshly loaded sheet is unmodified: closing it needs no save prompt until something changes
    def show(self):
        self.gui=MainWindow(self)
        self.gui.show()
        self.gui.show_content()
    def rebuild_skill_list(self):
        #the one owner of the sheet's skill namespace. Rebuilds allskills - the effective
        #list every computation and display iterates: the builtin skills (utilities.
        #BUILTIN_SKILLS) plus the character's custom_skills, sorted case-insensitively
        #by name. For the all-title-case builtin list that sort is identical to the old
        #plain sort (pinned by the characterization tests in test_custom_skills), and
        #custom names interleave alphabetically whatever their case. Then reconciles the
        #cstats keys this method owns: keys for custom names no longer on the sheet are
        #removed, keys for new ones are created (flat bonus 0, derived bonus 0, mark ''),
        #and modKeys is recomputed so equipment/feature MODS validate against the current
        #set. Idempotent - safe after any custom-skill edit and on every load. The
        #builtin keys are created once in __init__ and never touched here: a rebuild
        #must not wipe an item's flat skill modifier. Safe to remove a skill's keys only
        #because the Custom Skills dialog refuses to remove a referenced skill, so no
        #MODS can still be writing its flat key (see find_skill_references).
        self.allskills=sorted([list(s) for s in BUILTIN_SKILLS]+[list(cs) for cs in self.custom_skills],key=lambda s: s[0].lower())
        current={name for name,_ in self.custom_skills}
        for name in self._custom_skill_names-current:
            for suffix in ('','bonus','mark'): del self.cstats[name+suffix]
        for name in current-self._custom_skill_names:
            self.cstats[name]=0
            self.cstats[name+'bonus']=0
            self.cstats[name+'mark']=''
        self._custom_skill_names=current
        self._recompute_mod_keys()
    def _recompute_mod_keys(self):
        #the stats that equipment/feature MODS may target: every cstats entry except the derived
        #per-skill display values (Xbonus/Xmark) that update() overwrites. HP/TEMPHP are not in
        #cstats at all - the displays and the damage/rest paths read stats, so a mirror would be a
        #dead stale snapshot - which also keeps them out of this set: the dialogs reject a MODS
        #targeting them and parse_mods drops a hand-written one loudly instead of writing it to an
        #unread slot. A MODS key outside this set would raise KeyError in enable()/disable() and
        #crash sheet load, so parse_mods() rejects it. (CAST was retired with the casting-stat
        #split and is no longer a cstats entry at all.) Called from __init__ (via
        #rebuild_skill_list) and from rebuild_skill_list itself, so custom skills join and
        #leave the closed set exactly when they join and leave the sheet.
        derived={skill[0]+'bonus' for skill in self.allskills}|{skill[0]+'mark' for skill in self.allskills}
        self.modKeys=frozenset(self.cstats)-derived
    def find_skill_references(self,name):
        #every place that names a skill, in the engine's own exact-match semantics
        #(cstats[mod[0]] for MODS, maxnumraw equality for ability maximums, membership
        #for the training marks): the proficient/expert marks, abilities whose maximum
        #uses resolve from this skill, and equipment/feature bonuses targeting it. The
        #Custom Skills dialog refuses to rename or delete a skill while any of these
        #exist, so a removal can never silently drop a proficiency, zero an ability's
        #maximum, or make parse_mods drop a bonus. Returns human-readable source strings.
        refs=[]
        if name in self.skills: refs.append('the proficient mark (Edit > Character...)')
        if name in self.experts: refs.append('the expert mark (Edit > Character...)')
        for ability in self.abilitylist:
            if ability.maxnumraw==name: refs.append(f'ability "{ability.name}" (maximum uses)')
        for equip in self.equiplist:
            if any(mod[0]==name for mod in equip.mods): refs.append(f'equipment "{equip.name}" (bonus)')
        for feature in self.featurelist:
            if any(mod[0]==name for mod in feature.mods): refs.append(f'feature "{feature.name}" (bonus)')
        return refs
    #the cascade contract - the rules every operation follows (count-pinned by tests):
    #1. settle once: an operation runs at most one cascade, at its end, after every
    #   state change is in - nothing cascades mid-operation (a mid-operation cascade
    #   clamps HP against transient state and its work is discarded by the final one)
    #2. cascade only for derived-state changes: a cascade is warranted iff the
    #   operation changed something derived from cstats (stats, mods, the feature
    #   list, equip state, skills/experts/PRO/casting stats). Every other saved-data
    #   change ends in mark_dirty() instead: moves, stat-free deletions and spell
    #   edits, ability use/edit, the font size, new non-stat entities
    #3. construction applies silently: constructors/load apply their mods without
    #   cascading; the caller settles (load ends with the one update() below)
    #a cascade always ends dirty-marking the sheet (gui.refresh_displays): derived-state
    #changes always come with saved-data changes, so the two never diverge
    def update(self):
        if self.stats['HP']>self.cstats['MAXHP']: self.stats['HP']=self.cstats['MAXHP']
        if self.stats['HP']<0: self.stats['HP']=0 #HP floors at 0 rather than going negative
        self.recompute_ac() #AC is fully derived from the current state on every update - see recompute_ac()
        #Jack of All Trades is recognized by the presence of all four words - "jack",
        #"of", "all", and "trades" - anywhere in the feature's name, case-insensitive:
        #the hyphenated "Jack-of-All-Trades" and other variants match too, while names
        #that merely start with "Jack" ("Jackal Ambusher") or are missing one of the
        #words ("Jack of All") do not. Computed once per update, not once per skill.
        hasjack=any(all(word in feat.name.upper() for word in ('JACK','OF','ALL','TRADES')) for feat in self.featurelist)
        for skill in self.allskills: #computed here, the single computation site; MainWindow.refresh_displays only displays the results
            training=''
            bonus=self.cstats[skill[0]]
            if '(P)' in skill[0]: bonus+=self.cstats[skill[0].replace(' (P)','')]
            bonus+=statmod(self.cstats[skill[1]])
            #expertise doubles a proficiency the character actually holds (5e): an
            #expert mark without proficiency earns nothing and falls through to the
            #Jack branch like any other untrained skill. The passive entries follow
            #the same rule through their base skill's name.
            proficient=skill[0] in self.skills or skill[0].replace(' (P)','') in self.skills
            expert=skill[0] in self.experts or skill[0].replace(' (P)','') in self.experts
            if expert and proficient:
                bonus+=2*self.cstats['PRO']
                training+='**'
            elif proficient:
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
        if self.gui is not None: self.gui.refresh_displays()
    def apply_mods(self, mods, sign):
        #the one site where a MODS list is added to / subtracted from cstats
        #(Equipment/Feature enable/disable): AC mods are never applied here -
        #recompute_ac() below owns AC entirely (it enumerates the whole sheet's AC
        #mods and recomputes from scratch), so applying them here too would
        #double-count them; sign is +1 (enable) or -1 (disable)
        for mod in mods:
            if mod[0]!='AC': self.cstats[mod[0]]+=sign*mod[1]
    def recompute_ac(self):
        #AC is fully derived, never snapshotted: the worn armor (at most one -
        #Equipment.enable and Character.load enforce that) REPLACES the 10 + DEX base
        #entirely with its Base AC and its own DEX cap (None = uncapped, 0 = no DEX at
        #all, heavy; n = capped at +n, medium; a negative DEX mod still penalizes a
        #capped armor, exactly as the old reclaim model did). With no armor worn, the
        #base is 10 + the full DEX modifier. Every feature's AC mods and every equipped
        #weapon's/other item's flat AC mods stack on top (an armor never carries AC
        #mods - Equipment.load folds them into its Base AC). Recomputed from scratch on
        #every update(), so there is no stored state that could go stale and no branch
        #logic that could drift out of sync.
        dexmod=statmod(self.cstats['DEX'])
        armor=next((e for e in self.equiplist if e.equipped and e.type=='armor'), None)
        if armor is None:
            ac=10+dexmod
        elif armor.maxdex is None:
            ac=armor.baseac+dexmod #light armor: the full DEX modifier
        elif armor.maxdex==0:
            ac=armor.baseac #heavy armor: DEX never counts, bonus or penalty
        else:
            ac=armor.baseac+min(dexmod,armor.maxdex) #medium: capped, negatives still apply
        for feat in self.featurelist:
            for mod in feat.mods:
                if mod[0]=='AC': ac+=mod[1]
        for equip in self.equiplist:
            if equip.type=='armor' or not equip.equipped: continue #the armor is handled above
            for mod in equip.mods:
                if mod[0]=='AC': ac+=mod[1]
        self.cstats['AC']=ac
    def mark_dirty(self):
        #the sheet's saved data changed in a way that does not need a full refresh
        #(quick toggles, quantity edits, notes text, reorders, stat-free deletions,
        #ability self-changes): mark it modified so closing asks to save. This is the
        #ending for every operation that changed saved data without changing anything
        #derived from cstats - see the cascade contract on update() above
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
        #settle before writing: the one deliberate exception to rule 2. Every mutation
        #path already settles or dirty-marks, so this cascade is redundant today - but
        #save is where the model is observed (written), and the defensive settle is
        #cheap insurance against a future unsettled mutation. (It dirty-marks via
        #gui.refresh_displays(); the successful write below cleans the sheet again.)
        self.update()
        #the sheet is written as TOML by sheetfile.save() (atomic: temp file, fsync,
        #rename - see that function for why). The document is the canonical shape both
        #readers understand; the writer fills in every key, so the file is always complete
        document={
            'app_version': self.app_version,
            'notes': self.notes, #the model is the source of truth: it syncs on every textChanged
            'character': {
                'name': self.name,
                'class': self.class_name,
                'savethrows': self.savethrows,
                'skills': self.skills,
                'experts': self.experts,
                'languages': self.langs,
                'profs': self.profs,
                'dc_stats': self.dc_stats,
                'sab_stats': self.sab_stats,
                'sdmb_stats': self.sdmb_stats,
                'color': self.color,
                'fontcolor': self.fontcolor,
                'fontsize': self.fontsize,
                'skill_display': self.skill_display,
            },
            'abilities': [ability.save() for ability in self.abilitylist],
            'equips': [equip.save() for equip in self.equiplist],
            'spells': [spell.save() for level in self.spellbookdict for spell in self.spellbookdict[level]],
            'features': [feature.save() for feature in self.featurelist],
            'items': [item.save() for item in self.inventorylist],
            'custom_skills': [{'name': name, 'ability': ability} for name, ability in self.custom_skills],
        }
        for i in self.stats: document['character'][i.lower()]=self.stats[i]
        sheetfile.save(filepath, document)
        #the file now reflects the sheet: retitle and mark it clean, but only after a successful
        #write - a failed save must leave the sheet marked modified so closing still confirms
        self.filepath=filepath
        if self.gui is not None: #a model-level save has no window to retitle or clean
            self.gui.setWindowTitle(basename(filepath))
            self.gui.mark_clean()

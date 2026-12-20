from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QCheckBox, QWidget, QTextEdit, QLabel

from gui.common import QDialog5e, NoWheelSpinBox
from utilities import ABILITY_SCORES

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
        self.class_name=QLineEdit(text=self.c.class_name)
        #signed int32 range on purpose, not a generous-looking 0-999999 cap: the file layer
        #accepts any integer for these keys, the model gives out-of-range values real meaning
        #(HP clamps to MAXHP, a Long Rest restores to it, statmod computes negative modifiers,
        #refresh_displays paints them), and get_data's delta math would silently rewrite a
        #value the spinbox could not carry the moment ANY field was edited and accepted - the
        #same silent-clamp bug class the HP dialogs (d7309d4) and the equipment dialog (7e1f7c3)
        #were uncapped for. So the dialog displays and carries every value a hand-edited sheet
        #can hold; Qt spinboxes are int32, so the range stops there, exactly like the quantity
        #and equipment spinboxes.
        self.maxhp=NoWheelSpinBox(minimum=-2147483648,maximum=2147483647,value=self.c.stats['MAXHP'])
        self.speed=NoWheelSpinBox(minimum=-2147483648,maximum=2147483647,value=self.c.stats['SPEED'])
        self.abscores={i:NoWheelSpinBox(minimum=-2147483648,maximum=2147483647,value=self.c.stats[i]) for i in [*ABILITY_SCORES,'PRO']}
        self.savethrows={i:QCheckBox() for i in ABILITY_SCORES}
        for i in ABILITY_SCORES:
            if i in self.c.savethrows: self.savethrows[i].setChecked(True)
        self.skills={i:QCheckBox() for i in [j[0] for j in c.allskills]}
        self.experts={i:QCheckBox() for i in [j[0] for j in c.allskills]}
        for i in [j[0] for j in c.allskills]:
            if i in self.c.skills: self.skills[i].setChecked(True)
            if i in self.c.experts: self.experts[i].setChecked(True)            
        #expertise requires proficiency (5e): checking Expert also checks
        #Proficient, and unchecking Proficient clears Expert - the dialog cannot
        #produce the pairing the model rule (character.update) refuses to reward.
        #Wired after the pre-fill above, so the initial setChecked calls never fire
        #the handlers.
        for i in [j[0] for j in c.allskills]:
            self.experts[i].toggled.connect(lambda checked,skill=i: self.on_expert_toggled(checked,skill))
            self.skills[i].toggled.connect(lambda checked,skill=i: self.on_proficient_toggled(checked,skill))
        #Save DC, Spell Attack and Spell Damage Bonus each pick their own set of ability scores
        #(zero or more), so a character can use different abilities - or several - for each. One
        #checkbox per score, in ABILITY_SCORES order; get_data reads the checked ones back in that
        #same order.
        self.dc_checks={i:QCheckBox(i) for i in ABILITY_SCORES}
        for i in ABILITY_SCORES:
            if i in self.c.dc_stats: self.dc_checks[i].setChecked(True)
        self.sab_checks={i:QCheckBox(i) for i in ABILITY_SCORES}
        for i in ABILITY_SCORES:
            if i in self.c.sab_stats: self.sab_checks[i].setChecked(True)
        self.sdmb_checks={i:QCheckBox(i) for i in ABILITY_SCORES}
        for i in ABILITY_SCORES:
            if i in self.c.sdmb_stats: self.sdmb_checks[i].setChecked(True)
        self.profs=QTextEdit(plainText='\n'.join(self.c.profs))
        self.langs=QTextEdit(plainText='\n'.join(self.c.langs))
        formLayoutL.addRow('Name:',self.name)
        formLayoutL.addRow('Classes',self.class_name)
        formLayoutL.addRow('Max HP',self.maxhp)
        formLayoutL.addRow('Speed',self.speed)
        dcBox=QWidget()
        dcRow=QHBoxLayout(dcBox)
        dcRow.setContentsMargins(0,0,0,0)
        for i in ABILITY_SCORES: dcRow.addWidget(self.dc_checks[i])
        sabBox=QWidget()
        sabRow=QHBoxLayout(sabBox)
        sabRow.setContentsMargins(0,0,0,0)
        for i in ABILITY_SCORES: sabRow.addWidget(self.sab_checks[i])
        sdmbBox=QWidget()
        sdmbRow=QHBoxLayout(sdmbBox)
        sdmbRow.setContentsMargins(0,0,0,0)
        for i in ABILITY_SCORES: sdmbRow.addWidget(self.sdmb_checks[i])
        formLayoutL.addRow('Save DC uses:',dcBox)
        formLayoutL.addRow('Spell Attack uses:',sabBox)
        formLayoutL.addRow('Spell Damage Bonus uses:',sdmbBox)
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
        self.add_button_box(mainLayout)
    def verify_data(self):
        if not self.validate_name('No character name provided.'): return
        self.accept()
    def on_expert_toggled(self,checked,skill):
        #expertise implies proficiency: the Expert mark cannot exist on its own
        if checked: self.skills[skill].setChecked(True)
    def on_proficient_toggled(self,checked,skill):
        #...and losing the proficiency loses the Expert mark with it
        if not checked: self.experts[skill].setChecked(False)
    def get_data(self):
        #an OK that changes nothing is a no-op too: no cascade, no dirty mark (the
        #DisplayDialog precedent). Compare every incoming value against the sheet's
        #current state before applying. The mark lists compare as sets and the text
        #lists as sorted contents: the dialog rebuilds them in its own canonical
        #order (savethrows in ABILITY_SCORES order, skills/experts in allskills
        #order, languages/proficiencies sorted), so a pure reordering is not a
        #change the user made. Membership differences ARE changes: a hand-edited
        #entry the dialog cannot display (a savethrow outside the six scores, a
        #skill outside allskills) is dropped by the apply, so it must not
        #short-circuit.
        name=self.name.text().strip()
        class_name=self.class_name.text().strip()
        skills=[i[0] for i in self.c.allskills if self.skills[i[0]].isChecked()]
        experts=[i[0] for i in self.c.allskills if self.experts[i[0]].isChecked()]
        savethrows=[i for i in ABILITY_SCORES if self.savethrows[i].isChecked()]
        dc_stats=[i for i in ABILITY_SCORES if self.dc_checks[i].isChecked()]
        sab_stats=[i for i in ABILITY_SCORES if self.sab_checks[i].isChecked()]
        sdmb_stats=[i for i in ABILITY_SCORES if self.sdmb_checks[i].isChecked()]
        langs=sorted([lang.strip() for lang in self.langs.toPlainText().split('\n') if len(lang.strip())>0])
        profs=sorted([prof.strip() for prof in self.profs.toPlainText().split('\n') if len(prof.strip())>0])
        if (name==self.c.name and class_name==self.c.class_name
                and dc_stats==self.c.dc_stats and sab_stats==self.c.sab_stats
                and sdmb_stats==self.c.sdmb_stats
                and set(savethrows)==set(self.c.savethrows)
                and set(skills)==set(self.c.skills) and set(experts)==set(self.c.experts)
                and langs==sorted(self.c.langs) and profs==sorted(self.c.profs)
                and self.maxhp.value()==self.c.stats['MAXHP'] and self.speed.value()==self.c.stats['SPEED']
                and all(self.abscores[i].value()==self.c.stats[i] for i in ['PRO',*ABILITY_SCORES])): return
        self.c.name=name
        self.c.class_name=class_name
        self.c.dc_stats=dc_stats
        self.c.sab_stats=sab_stats
        self.c.sdmb_stats=sdmb_stats
        self.c.savethrows=savethrows
        self.c.cstats['MAXHP']+=self.maxhp.value()-self.c.stats['MAXHP']
        self.c.stats['MAXHP']=self.maxhp.value()
        self.c.cstats['SPEED']+=self.speed.value()-self.c.stats['SPEED']
        self.c.stats['SPEED']=self.speed.value()
        for i in ['PRO',*ABILITY_SCORES]:
            self.c.cstats[i]+=self.abscores[i].value()-self.c.stats[i]
            self.c.stats[i]=self.abscores[i].value()
        self.c.skills=skills
        self.c.experts=experts
        self.c.langs=langs
        self.c.profs=profs
        self.c.update()
        return

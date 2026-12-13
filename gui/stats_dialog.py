from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QCheckBox, QComboBox, QTextEdit, QLabel

from gui.common import QDialog5e, NoWheelSpinBox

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
        #expertise requires proficiency (5e): checking Expert also checks
        #Proficient, and unchecking Proficient clears Expert - the dialog cannot
        #produce the pairing the model rule (character.update) refuses to reward.
        #Wired after the pre-fill above, so the initial setChecked calls never fire
        #the handlers.
        for i in [j[0] for j in c.allskills]:
            self.experts[i].toggled.connect(lambda checked,skill=i: self.on_expert_toggled(checked,skill))
            self.skills[i].toggled.connect(lambda checked,skill=i: self.on_proficient_toggled(checked,skill))
        self.caststat=QComboBox()
        self.caststat.addItems(['','STR','DEX','CON','INT','WIS','CHA'])
        self.caststat.setCurrentText(self.c.caststat)
        self.profs=QTextEdit(plainText='\n'.join(self.c.profs))
        self.langs=QTextEdit(plainText='\n'.join(self.c.langs))
        formLayoutL.addRow('Name:',self.name)
        formLayoutL.addRow('Classes',self.class_name)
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
        self.c.name=self.name.text().strip()
        self.c.class_name=self.class_name.text().strip()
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

from PySide6.QtWidgets import QVBoxLayout, QFormLayout, QHBoxLayout, QLineEdit, QComboBox, QListWidget, QPushButton, QMessageBox

from gui.common import QDialog5e
from utilities import ABILITY_SCORES, normalize_custom_skill

class CustomSkillsDialog(QDialog5e):
    #manage the character's custom skills (Edit > Custom Skills...). A custom skill is
    #a [name, ability] pair that joins the skill namespace through
    #Character.rebuild_skill_list as a full skill citizen: proficiency/expertise
    #checkboxes in Edit Character, +PRO / +2xPRO bonuses, Jack of All Trades eligibility,
    #a valid MODS target, and a usable ability-maximum source.
    #The list is a working copy: Add/Edit/Delete propose changes here and nothing
    #reaches the character until get_data(), so Canceling changes nothing - the
    #ColorDialog contract. Name validity is checked per action, through the same
    #normalize_custom_skill the file boundary uses, so the two can never disagree.
    #The block on removing or renaming away a REFERENCED skill is enforced at OK
    #(verify_data) instead: the dialog refuses and lists every place on the sheet
    #that still names the skill (training marks, ability maximums, equipment/feature
    #bonuses), because nothing would crash without the block - parse_mods silently
    #drops an unknown MODS key and an ability maximum silently falls to its floor -
    #the references would just vanish. An ability-only edit is always allowed: no
    #reference anywhere names a skill's ability.
    def __init__(self,c):
        super().__init__()
        self.c=c
        self.setWindowTitle('Custom Skills')
        self.skills=[[name,ability] for name,ability in c.custom_skills] #the working copy: the proposal until get_data() applies it
        self.selected=None #the working-list index the form edits; None = add mode
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        self.skillList=QListWidget()
        mainLayout.addWidget(self.skillList)
        formLayout=QFormLayout()
        mainLayout.addLayout(formLayout)
        self.name=QLineEdit()
        self.ability=QComboBox()
        for score in ABILITY_SCORES: self.ability.addItem(score)
        formLayout.addRow('Name:',self.name)
        formLayout.addRow('Ability:',self.ability)
        buttonRow=QHBoxLayout()
        mainLayout.addLayout(buttonRow)
        self.addButton=QPushButton('Add')
        self.editButton=QPushButton('Edit')
        self.deleteButton=QPushButton('Delete')
        self.addButton.clicked.connect(self.add_skill)
        self.editButton.clicked.connect(self.edit_skill)
        self.deleteButton.clicked.connect(self.delete_skill)
        buttonRow.addWidget(self.addButton)
        buttonRow.addWidget(self.editButton)
        buttonRow.addWidget(self.deleteButton)
        self.skillList.currentRowChanged.connect(self.on_selected)
        self.add_button_box(mainLayout)
        self._refresh_list()
    def _refresh_list(self):
        #rebuild the rows from the working copy. Signal-blocked so the rebuild does
        #not re-trigger on_selected mid-update; the selection is restored by row
        #index, and the form re-populated from it, so an add or an edit leaves the
        #touched row selected and loaded in the form.
        self.skillList.blockSignals(True)
        self.skillList.clear()
        for name,ability in self.skills: self.skillList.addItem(f'{name} ({ability})')
        if self.selected is not None and self.selected<len(self.skills): self.skillList.setCurrentRow(self.selected)
        else: self.selected=None
        self.skillList.blockSignals(False)
        if self.selected is not None: self.on_selected(self.selected)
        else: self._update_buttons()
    def _update_buttons(self):
        editing=self.selected is not None and self.selected<len(self.skills)
        self.editButton.setEnabled(editing)
        self.deleteButton.setEnabled(editing)
    def on_selected(self,row):
        #selecting a row loads it into the form for editing; clearing the selection
        #disables Edit/Delete but leaves the form's text alone (re-selecting reloads it)
        if 0<=row<len(self.skills):
            self.selected=row
            self.name.setText(self.skills[row][0])
            self.ability.setCurrentText(self.skills[row][1])
        else:
            self.selected=None
        self._update_buttons()
    def add_skill(self):
        try:
            name,ability=normalize_custom_skill(self.name.text(),self.ability.currentText(),[n for n,_ in self.skills],'Custom Skills')
        except ValueError as exc:
            QMessageBox.warning(self,'Invalid Custom Skill',str(exc))
            return
        self.skills.append([name,ability])
        self.selected=len(self.skills)-1
        self._refresh_list()
    def edit_skill(self):
        if self.selected is None: return
        #the skill's own current name is excluded from its own collision check:
        #re-confirming it (or changing only the ability) must not collide with itself
        taken=[n for i,(n,_) in enumerate(self.skills) if i!=self.selected]
        try:
            name,ability=normalize_custom_skill(self.name.text(),self.ability.currentText(),taken,'Custom Skills')
        except ValueError as exc:
            QMessageBox.warning(self,'Invalid Custom Skill',str(exc))
            return
        self.skills[self.selected]=[name,ability]
        self._refresh_list()
    def delete_skill(self):
        #removes from the working copy only: the reference block is enforced at OK
        #(verify_data), against the character's references - the working copy is
        #just the proposal until then
        if self.selected is None: return
        self.skills.pop(self.selected)
        self.selected=None
        self._refresh_list()
    def blocked_references(self):
        #the skills the working copy would remove or rename away from the character,
        #mapped to every place on the sheet that still names them (exact-match engine
        #semantics - Character.find_skill_references). Empty means the change is safe
        #to apply. A case-only rename ('Engineering' -> 'engineering') counts as a
        #removal: training marks, ability maximums and MODS keys all match exactly,
        #so the rename would orphan them anyway.
        kept={name for name,_ in self.skills}
        blocked={}
        for name,_ in self.c.custom_skills:
            if name in kept: continue
            refs=self.c.find_skill_references(name)
            if refs: blocked[name]=refs
        return blocked
    def verify_data(self):
        blocked=self.blocked_references()
        if blocked:
            lines=[]
            for name,refs in blocked.items():
                lines.append(f'"{name}" is still used by:')
                lines.extend(f'  - {ref}' for ref in refs)
            QMessageBox.warning(self,'Skill Still Referenced','A skill cannot be removed or renamed while the sheet still references it. Clear these first, then try again:\n\n'+'\n'.join(lines))
            return #the dialog stays open: the user fixes the references and tries again
        self.accept()
    def get_data(self):
        if self.skills==[list(cs) for cs in self.c.custom_skills]: return #an OK that changes nothing is a no-op too: no rebuild, no cascade, no dirty mark (the DisplayDialog precedent)
        #custom skills change derived state - the skill namespace, every bonus computed
        #from it, and any ability maximum that resolves from it - so this ends in the
        #cascade contract's update(): recompute everything and dirty-mark the sheet
        self.c.custom_skills=self.skills
        self.c.rebuild_skill_list()
        self.c.gui.mainPage.rebuild_stats_display() #the column's labels are rebuilt from allskills: new skills get rows, removed ones lose theirs - they come up as '?' placeholders and the cascade's terminal refresh paints them
        self.c.update()
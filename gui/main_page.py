from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget, QScrollArea, QFrame, QInputDialog
from PySide6.QtCore import Qt

from utilities import ABILITY_SCORES
from gui.common import plain_label

class MainPage(QWidget):
    def __init__(self,c):
        super().__init__()
        self.c=c
        self.cLayout=QVBoxLayout()
        self.setLayout(self.cLayout)
        
        self.titleBar=QHBoxLayout()
        self.cLayout.addLayout(self.titleBar)
        self.displayNameClass=plain_label("Name and Class Go Here",alignment=Qt.AlignmentFlag.AlignCenter|Qt.AlignmentFlag.AlignTop)
        self.titleBar.addWidget(self.displayNameClass)
        self.displayHP=QPushButton('HP: ?/?',clicked=self.damage)
        self.titleBar.addWidget(self.displayHP)
        self.displayTempHP=QPushButton('?',clicked=self.add_temp_hp)
        self.titleBar.addWidget(self.displayTempHP)
        self.displayACSpeed=QLabel("AC: ? Speed: ?")
        self.titleBar.addWidget(self.displayACSpeed)
        self.titleBar.addStretch()

        self.cBody=QWidget()
        self.cScroll=QScrollArea()
        self.cScroll.setWidget(self.cBody)
        self.cScroll.setWidgetResizable(True)
        self.cScroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.cScroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.cLayout.addWidget(self.cScroll)
        self.cBodyLayout=QHBoxLayout()
        self.cBody.setLayout(self.cBodyLayout)

        self.cStatsLayout=QVBoxLayout()
        self.cBodyLayout.addStretch() #left side stretch
        self.cBodyLayout.addLayout(self.cStatsLayout)
        self.displayStats={}
        self.rebuild_stats_display() #fill the column in the sheet's current display mode
        
        self.cMiddleLayout=QVBoxLayout()
        self.cBodyLayout.addWidget(QFrame(frameShape=QFrame.VLine))
        self.cBodyLayout.addLayout(self.cMiddleLayout)
        self.cBodyLayout.addWidget(QFrame(frameShape=QFrame.VLine))

        self.cAbilityLayout=QVBoxLayout()
        self.cMiddleLayout.addLayout(self.cAbilityLayout)
        self.cMiddleLayout.addWidget(QFrame(frameShape=QFrame.HLine))
        
        self.cAbilityLayout.addWidget(QLabel('Abilities:',alignment=Qt.AlignmentFlag.AlignCenter))
        self.cAbilityLayout.addStretch()

        self.cEquipLayout=QVBoxLayout()
        self.cMiddleLayout.addLayout(self.cEquipLayout)
        self.cEquipLayout.addWidget(QLabel('Equipment:',alignment=Qt.AlignmentFlag.AlignCenter))
        self.cMiddleLayout.addStretch()
        
        self.featurecolumnLayout=QVBoxLayout()
        self.cBodyLayout.addLayout(self.featurecolumnLayout)
        self.featureLayout=QVBoxLayout()
        self.featurecolumnLayout.addLayout(self.featureLayout)
        self.cBodyLayout.addStretch() #right side stretch
        self.featurecolumnLayout.addWidget(QFrame(frameShape=QFrame.HLine))
        self.featureLayout.addWidget(QLabel('Features:',alignment=Qt.AlignmentFlag.AlignCenter))
        #no trailing stretch: the Languages separator follows this sub-layout, and
        #an expanding stretch mid-column opens a hole under the last feature
        self.langLayout=QVBoxLayout()
        self.featurecolumnLayout.addLayout(self.langLayout)
        self.featurecolumnLayout.addWidget(QFrame(frameShape=QFrame.HLine))
        self.langLayout.addWidget(QLabel('Languages:',alignment=Qt.AlignmentFlag.AlignCenter))
        for lang in self.c.langs: self.langLayout.addWidget(plain_label(lang))
        self.profLayout=QVBoxLayout()
        self.featurecolumnLayout.addLayout(self.profLayout)
        self.profLayout.addWidget(QLabel('Proficiencies:',alignment=Qt.AlignmentFlag.AlignCenter))
        for prof in self.c.profs: self.profLayout.addWidget(plain_label(prof))
        self.profLayout.addStretch()
        self.featurecolumnLayout.addStretch()
    def rebuild_stats_display(self):
        #rebuild the ability/skills column in the sheet's current display mode
        #(c.skill_display, switched from Display > Display Options...):
        #'flat'    - proficiency, the six ability scores, then every skill under a
        #            'Skills:' header (the classic column);
        #'grouped' - proficiency on top, then each ability score's line doubling as
        #            a group header with the skills it influences nested beneath
        #            (passives included). Each header carries a separator line
        #            above it, and one below it when the ability drives skills;
        #            a skill-less ability gets no bottom separator of its own -
        #            the next header's top line is the one sitting below it, so
        #            separators never sit adjacent.
        #The displayStats keys are the same in both modes, so
        #MainWindow.refresh_displays paints either layout without knowing which
        #one it is - it only branches on the mode for the skill-line text. Called
        #at construction and whenever the mode changes; the old widgets are torn
        #down first.
        while self.cStatsLayout.count():
            item=self.cStatsLayout.takeAt(0)
            widget=item.widget()
            if widget is not None: widget.deleteLater() #a stretch item has no widget: dropped with the take
        self.displayStats={}
        grouped=self.c.skill_display=='grouped'
        self.displayStats['Proficiency']=QLabel('Proficiency: ?',alignment=Qt.AlignmentFlag.AlignCenter)
        self.cStatsLayout.addWidget(self.displayStats['Proficiency'])
        for stat in ABILITY_SCORES:
            #grouped mode sandwiches each ability header between separator
            #lines so the group headers read as headers: one above every
            #header, and one below it when the ability drives skills (the
            #skills hang beneath it). A skill-less ability gets no bottom
            #separator of its own - the next header's top line is the one
            #sitting below it, so separators never sit adjacent
            if grouped: self.cStatsLayout.addWidget(QFrame(frameShape=QFrame.HLine))
            self.displayStats[stat]=QLabel(f'{stat}: ?',alignment=Qt.AlignmentFlag.AlignCenter)
            self.cStatsLayout.addWidget(self.displayStats[stat])
            if not grouped: continue
            if not any(skill[1]==stat for skill in self.c.allskills): continue #no dependent skills: no bottom separator
            self.cStatsLayout.addWidget(QFrame(frameShape=QFrame.HLine))
            for skill in self.c.allskills: #the skills this ability drives, in the sheet's order
                if skill[1]!=stat: continue
                #right-aligned exactly like the flat view's skills: the separator
                #lines carry the nesting under the centered header, not an indent
                #setIndent would pull the text in from the right edge, breaking
                #the flush-right the flat view shows
                self.displayStats[skill[0]]=QLabel(f'{skill[0]}: ?',alignment=Qt.AlignmentFlag.AlignRight)
                self.cStatsLayout.addWidget(self.displayStats[skill[0]])
        if not grouped:
            self.cStatsLayout.addWidget(QFrame(frameShape=QFrame.HLine))
            self.cStatsLayout.addWidget(QLabel('Skills:'),alignment=Qt.AlignmentFlag.AlignCenter)
            for skill in self.c.allskills:
                self.displayStats[skill[0]]=QLabel(f'{skill[0]}: ?',alignment=Qt.AlignmentFlag.AlignRight)
                self.cStatsLayout.addWidget(self.displayStats[skill[0]])
        self.cStatsLayout.addStretch()
    def damage(self):
        #the full int32 range on purpose: QInputDialog's defaults are min=-99/max=99,
        #and a single hit or heal can exceed 99 (an 18d6 breath weapon rolls up to
        #108) - the dialog silently clamped the entry instead. The cascade clamps HP
        #to [0, MAXHP], so the wide range is safe
        value,ok=QInputDialog.getInt(self,'Input','Enter HP Change:',minValue=-2147483648,maxValue=2147483647)
        if not ok: return #canceling the dialog returns value=None, which would crash the comparisons below
        if value<0:
            if abs(value)<self.c.stats['TEMPHP']: self.c.stats['TEMPHP']+=value
            else: 
                self.c.stats['HP']+=self.c.stats['TEMPHP']+value
                self.c.stats['TEMPHP']=0
            self.c.update()
        if value>0:  
            self.c.stats['HP']+=value
            self.c.update()
    def add_temp_hp(self):
        #the same int32 range the quantity spin boxes use on the max: QInputDialog's
        #default cap of 99 silently clamped larger grants (the min stays 0 - no
        #negative temp HP: a grant is never a debt)
        value,ok=QInputDialog.getInt(self,'Input','Enter Temp HP:',minValue=0,maxValue=2147483647)
        if not ok: return #canceling the dialog returns value=None, which would crash the comparison below
        if value>0:
            self.c.stats['TEMPHP']=max(self.c.stats['TEMPHP'],value) #5e: temp HP never stacks - you keep the old pool or the new grant, so take the better of the two instead of overwriting (a smaller grant must not shrink the pool)
            self.c.update()
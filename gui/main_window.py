import os

from PySide6.QtGui import QAction, QKeySequence, QShortcut, QColor
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QTabWidget, QLabel, QFileDialog, QMessageBox, QDialog, QColorDialog, QPushButton, QFormLayout, QComboBox, QStyleFactory
from PySide6.QtCore import Qt

from items import Item, ItemDialog
from features import Feature, FeatureDialog
from abilities import Ability, AbilityDialog
from equipment import Equipment, EquipDialog
from spells import Spell, SpellDialog
from gui.common import QMainWindow5e, QDialog5e, PopupDialog, plain_label, NoWheelSpinBox, WIDTH_HEIGHT_FACTOR
from gui.spells_page import SpellsPage
from gui.inventory import InventoryPage
from gui.notes_page import NotesPage
from gui.main_page import MainPage
from gui.stats_dialog import StatsDialog
from gui.custom_skills_dialog import CustomSkillsDialog
from gui.glyphs import glyph_paths
from gui.palette import build_palette, build_stylesheet, readable_text
from utilities import statmod, basename, rgb2hex, app_dir, ABILITY_SCORES
from crashlog import write_crash, crash_details

def apply_theme(c):
    #build the session theme from the sheet's two colors and apply it app-wide:
    #an app-level stylesheet also reaches the dialogs, popups, and context menus
    #that a window-scoped stylesheet would miss. It runs when the character
    #session opens (phase 2), so the select and update windows keep their native look.
    #scale matches the window's own fontsize heuristic (MainWindow resizes at
    #fontsize/9): the theme's fixed pixel dimensions grow with the font, so
    #arrows, indicators, and scrollbars keep their proportions at large fonts.
    palette=build_palette(c.color,c.fontcolor)
    scale=c.fontsize/9
    QApplication.instance().setStyleSheet(build_stylesheet(palette,glyph_paths(palette['text'],scale),scale))
    #the re-polish this triggers re-resolves the menu bar's font from the style,
    #resetting it to the size the bar was constructed with (QStyleSheetStyle
    #caches it), while the dropdowns and the tab bar keep an explicitly set
    #font. Re-apply the top-bar font so the menu titles track the current app
    #font after every theme application. Guarded: apply_theme also runs from
    #MainWindow.__init__, before c.gui is assigned - there the menu bar's
    #construction-time font already is the sheet's fontsize, so nothing to redo
    if c.gui is not None: c.gui.adopt_font_on_top_bar()

class MainWindow(QMainWindow5e):
    def __init__(self,c):
        super().__init__()
        self.c=c
        self.set_font(c.fontsize)
        apply_theme(c) #theme the session from the sheet's color/fontcolor fields (see apply_theme)
        self.resize(int(700*(c.fontsize/9)),int(800*(c.fontsize/9))) #700 is a guess for width, 800 perfectly fits all skills
        self.setWindowTitle('Py5e')
        self.is_clean=False #the unsaved-changes flag, this window's to own: new (never-saved) sheets must confirm on close; character.load() marks the sheet clean via mark_clean(), so an unmodified loaded sheet closes without a prompt. Writers: this __init__ (False), refresh_displays() (False - the cascade's terminal dirty mark), mark_dirty() (False + '*' title), mark_clean() (True)
        self.removedialog=None #the Edit > Remove... popup: created on first use, re-shown thereafter (static text)

        saveShortcut=QShortcut(QKeySequence("Ctrl+S"), self)
        saveShortcut.activated.connect(self.save)

        menu_bar=self.menuBar()
        #the Windows default style paints menu bar titles frozen at the font the
        #app started with: a fresh bar with the app font at 20pt still paints 10pt
        #titles (probe-verified), and no font, repaint, or re-polish lever reaches
        #it - only the base style's text path. Fusion draws the titles from the
        #live font while the palette (themed by apply_theme) keeps the colors, and
        #the app-level stylesheet still wraps this for the QMenuBar rules. Hold
        #the reference: setStyle takes no ownership, and a collected style leaves
        #the bar painting through a freed style (use-after-free, intermittent
        #access violations)
        self._menu_bar_style=QStyleFactory.create('Fusion')
        menu_bar.setStyle(self._menu_bar_style)
        file_menu=menu_bar.addMenu("File")
        save_action=QAction("Save",self)
        save_action.triggered.connect(self.save)
        file_menu.addAction(save_action)
        saveAs_action=QAction("Save As...",self)
        saveAs_action.triggered.connect(self.save_as)
        file_menu.addAction(saveAs_action)
        save_and_quit_action=QAction("Save and Quit",self)
        save_and_quit_action.triggered.connect(self.save_and_quit)
        file_menu.addAction(save_and_quit_action)
        quit_action=QAction("Quit",self)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        newMenu=menu_bar.addMenu("Add")
        newAbilityAction=QAction("Ability...",self)
        newAbilityAction.triggered.connect(self.new_ability)
        newMenu.addAction(newAbilityAction)
        newEquipAction=QAction("Equipment...",self)
        newEquipAction.triggered.connect(self.new_equip)
        newMenu.addAction(newEquipAction)
        newFeatureAction=QAction("Feature...",self)
        newFeatureAction.triggered.connect(self.new_feature)
        newMenu.addAction(newFeatureAction)
        newItemAction=QAction("Item...",self)
        newItemAction.triggered.connect(self.new_item)
        newMenu.addAction(newItemAction)
        newSpellAction=QAction("Spell...",self)
        newSpellAction.triggered.connect(self.new_spell)
        newMenu.addAction(newSpellAction)

        editMenu=menu_bar.addMenu("Edit")
        editCharacterAction=QAction("Character...",self)
        editCharacterAction.triggered.connect(self.edit_character)
        editMenu.addAction(editCharacterAction)
        editCustomSkillsAction=QAction("Custom Skills...",self)
        editCustomSkillsAction.triggered.connect(self.edit_custom_skills)
        editMenu.addAction(editCustomSkillsAction)
        editRemoveAction=QAction("Remove...",self)
        editRemoveAction.triggered.connect(self.edit_remove)
        editMenu.addAction(editRemoveAction)

        displayMenu=menu_bar.addMenu("Display")
        editColorsAction=QAction("Colors...",self)
        editColorsAction.triggered.connect(self.edit_colors)
        displayMenu.addAction(editColorsAction)
        displayOptionsAction=QAction("Display Options...",self)
        displayOptionsAction.triggered.connect(self.edit_display_options)
        displayMenu.addAction(displayOptionsAction)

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
        self.inventoryPage=InventoryPage()
        self.tabs.addTab(self.inventoryPage,'Inventory')
        self.notesPage=NotesPage()
        self.notesPage.notes.textChanged.connect(self.on_notes_changed) #typing in Notes changes saved data: sync the model and mark the sheet modified
        self.tabs.addTab(self.notesPage,'Notes')

    def show_content(self):
        for feat in self.c.featurelist: feat.show()
        for ability in self.c.abilitylist: ability.show()
        for equip in self.c.equiplist: equip.show()
        for item in self.c.inventorylist: item.show()
        if len(self.c.spellbookdict['0'])>0: self.spellsPage.spellLVLLayouts['0'].addWidget(QLabel('Cantrips',alignment=Qt.AlignmentFlag.AlignCenter)) #only when the character actually has cantrips
        for level in self.c.spellbookdict: 
            for spell in self.c.spellbookdict[level]: spell.show()
        self.notesPage.notes.setPlainText(self.c.notes) #setPlainText fires textChanged -> on_notes_changed, which syncs the model back: notes are literal text, and setText would reinterpret any markup (stripping tags, decoding &lt;/&gt;) and the sync would persist the damage
    def refresh_displays(self):
        if self.c.filepath is not None: self.setWindowTitle('*'+basename(self.c.filepath))
        self.mainPage.displayNameClass.setText(f"{self.c.name}\n{self.c.class_name}")
        self.mainPage.displayHP.setText(f"HP: {self.c.stats['HP']}/{self.c.cstats['MAXHP']}") #denominator is the current (modified) max
        if self.c.stats['TEMPHP']>0: self.mainPage.displayTempHP.setText(f"{self.c.stats['TEMPHP']:+d}")
        else: self.mainPage.displayTempHP.setText("")
        self.mainPage.displayACSpeed.setText(f"AC: {self.c.cstats['AC']}, Speed: {self.c.cstats['SPEED']}ft") #cstats['AC'] is the full derived AC (Character.recompute_ac)
        self.mainPage.displayStats['Proficiency'].setText(f"Proficiency: {self.c.cstats['PRO']}")
        for stat in ABILITY_SCORES:
            savebonus=statmod(self.c.cstats[stat])
            if stat in self.c.savethrows: savebonus+=self.c.cstats['PRO']
            self.mainPage.displayStats[stat].setText(f"{stat}: {self.c.cstats[stat]} ({statmod(self.c.cstats[stat]):+d}) ({savebonus:+d})")
        for skill in self.c.allskills: #bonuses and training markers are computed by character.update(); display only
            bonus=self.c.cstats[skill[0]+'bonus']
            if '(P)' in skill[0]: text=f'{10+bonus:d}' #a passive renders its true score (10 + modifiers) - the number used at the table - not the modifier component an ordinary skill shows
            else: text=f'{bonus:+d}'
            line=f"{self.c.cstats[skill[0]+'mark']}{skill[0]}: {text}"
            if self.c.skill_display=='flat': line+=f" ({skill[1]})" #the flat list names the ability each skill uses; the grouped view's headers already say it
            self.mainPage.displayStats[skill[0]].setText(line)
        #the spells header: one line carrying the casting-stat sets, each ability score in use shown as
        #its own labeled entry (Save DC, Spell Attack and Spell Damage Bonus are independent and may
        #each list several scores). Every entry folds in proficiency and the flat DC/SAB/SDMB bonuses
        #equipment/features grant; DC is an unsigned target number, Spell Attack and Spell Damage Bonus
        #signed modifiers - and SDMB alone folds NO proficiency: Eclipse's Spell Damage Bonus is the
        #ability modifier plus flat bonuses, nothing else. An empty DC/SAB set shows the placeholder
        #(a cleared stat must reset to '?' instead of leaving the old number standing); an empty SDMB
        #set omits its segment entirely - 5e has no universal Spell Damage Bonus, so a 5e sheet's
        #header keeps the two-segment form.
        dc=self.c.dc_stats
        dcText=', '.join(f"{8+statmod(self.c.cstats[stat])+self.c.cstats['PRO']+self.c.cstats['DC']:d} ({stat})" for stat in dc) if dc else '?'
        sab=self.c.sab_stats
        sabText=', '.join(f"{statmod(self.c.cstats[stat])+self.c.cstats['PRO']+self.c.cstats['SAB']:+d} ({stat})" for stat in sab) if sab else '?'
        header=f'Spell Attack: {sabText} · Save DC: {dcText}'
        sdmb=self.c.sdmb_stats
        if sdmb:
            sdmbText=', '.join(f"{statmod(self.c.cstats[stat])+self.c.cstats['SDMB']:+d} ({stat})" for stat in sdmb)
            header+=f' · Spell Damage Bonus: {sdmbText}'
        self.spellsPage.spellsHeader.setText(header)
        #remove and reconstruct land and profs in case of new ones added during editing
        while self.mainPage.langLayout.count(): 
            item=self.mainPage.langLayout.takeAt(0)
            widget=item.widget()
            if widget is not None: widget.deleteLater()
        self.mainPage.langLayout.addWidget(QLabel('Languages:',alignment=Qt.AlignmentFlag.AlignCenter))
        for lang in self.c.langs: self.mainPage.langLayout.addWidget(plain_label(lang))
        while self.mainPage.profLayout.count():
            item=self.mainPage.profLayout.takeAt(0)
            widget=item.widget()
            if widget is not None: widget.deleteLater()
        self.mainPage.profLayout.addWidget(QLabel('Proficiencies:',alignment=Qt.AlignmentFlag.AlignCenter))
        for prof in self.c.profs: self.mainPage.profLayout.addWidget(plain_label(prof))
        self.mainPage.profLayout.addStretch()
        self.is_clean=False
    def mark_dirty(self):
        #lightweight version of refresh_displays()'s modified marker: set the unsaved flag and the '*' title, without rebuilding any displays
        self.is_clean=False
        if self.c.filepath is not None: self.setWindowTitle('*'+basename(self.c.filepath))
    def mark_clean(self):
        #the inverse of mark_dirty(): the file on disk matches the model again (a
        #successful write - Character.save calls this; a fresh load calls it too).
        #The title is the callers' business: the save path retitles (stripping the
        #'*') on the line before, so mark_clean only flips the flag
        self.is_clean=True
    def on_notes_changed(self):
        self.c.notes=self.notesPage.notes.toPlainText() #keep the model current so save() never needs the GUI
        self.mark_dirty()
    def rest(self,restType):
        self.c.rest(restType)
    def save_as(self):
        #the dialog proposes the folder the sheet already lives in, so re-saving in
        #place (or saving a copy beside it) never requires hunting through the dialog;
        #a never-saved sheet defaults to Py5e's own folder (utilities.app_dir)
        directory=str(app_dir())
        if self.c.filepath is not None:
            parent=os.path.dirname(self.c.filepath)
            if parent!='': directory=parent #a bare relative filename has no folder of its own: keep the app-dir default
        filepath,selectedfilter=QFileDialog.getSaveFileName(self,"Save File",directory,"Py5e Files (*.5e);;All Files (*)")
        if filepath=='': return #canceling the dialog returns an empty path, which would crash save() on open('')
        self._save(filepath) #Character.save marks the sheet clean itself
    def save(self):
        if self.c.filepath is not None: 
            self._save(self.c.filepath) #Character.save marks the sheet clean itself
        else: self.save_as()
    def _save(self,filepath):
        #the one write path, and the one place a failed write is handled: a disk-full,
        #locked-file, or bad-path failure used to reach Qt's slot machinery as an
        #unhandled exception on File > Save, Ctrl+S, and Save and Quit - the ask_to_quit
        #handler is moved here (not copied), so every save path shares it. The sheet
        #stays marked modified (Character.save only cleans after a successful write),
        #so closing still confirms.
        try: self.c.save(filepath)
        except Exception as exc:
            path=write_crash('save failed', self.c.app_version, exc)
            QMessageBox.critical(self,'Save Failed',f'The sheet could not be saved.\n{crash_details(path)}')
    def save_and_quit(self):
        self.save()
        if self.is_clean: self.close() #close only if the save completed: a failed write (or a canceled Save As) keeps the window open, matching the quit prompt's rule
    def ask_to_quit(self):
        #a modified sheet offers Save / Discard / Cancel instead of a bare Yes/Cancel,
        #so closing never silently throws away the session's work
        reply=QMessageBox.question(self,"Unsaved Changes","You have unsaved changes.",QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,QMessageBox.Save)
        if reply==QMessageBox.Save:
            self.save() #a failed write is reported (and the sheet stays dirty) inside _save
            #save() marks the sheet clean on success; a canceled Save As (or any other
            #save that does not complete) leaves it dirty and keeps the window open
            return self.is_clean
        return reply==QMessageBox.Discard
    def closeEvent(self,event): #intercept close events to prompt to exit unless save_and_quit has been called
        closing=self.is_clean or self.ask_to_quit() #prompt only when dirty: a clean sheet closes without asking
        if closing:
            #window-owned popups close with the window: a parentless popup would
            #survive as a visible top-level window and quitOnLastWindowClosed would
            #keep the process alive on the orphan - and parenting alone does not
            #hide a child dialog when the parent closes (verified), so the sweep
            #is explicit
            for dialog in self.findChildren(PopupDialog): dialog.close()
            event.accept()
        else: event.ignore()

    def new_feature(self):
        dialog=FeatureDialog(self.c)
        if dialog.exec()==QDialog.Accepted:
            self.c.featurelist.append(Feature(dialog.get_data(),self.c))
            self.c.featurelist[-1].show()
            self.c.update()
    def new_ability(self):
        dialog=AbilityDialog(self.c)
        if dialog.exec()==QDialog.Accepted:
            self.c.abilitylist.append(Ability(dialog.get_data(),self.c))
            self.c.abilitylist[-1].show()
            self.c.mark_dirty() #nothing derived from cstats changed (the widget painted itself in show()): the addition is saved data, so dirty-mark instead of cascading
    def new_item(self):
        dialog=ItemDialog()
        if dialog.exec()==QDialog.Accepted:
            self.c.inventorylist.append(Item(dialog.get_data(),self.c))
            self.c.inventorylist[-1].show()
            self.c.mark_dirty() #nothing derived from cstats changed: dirty-mark instead of cascading (see new_ability)
    def new_equip(self):
        dialog=EquipDialog(self.c)
        if dialog.exec()==QDialog.Accepted:
            self.c.equiplist.append(Equipment(dialog.get_data(),self.c))
            self.c.equiplist[-1].show()
            #a new item is always unequipped (the dialog never emits the key), so its
            #mods are not in cstats: nothing derived changed - dirty-mark instead of
            #cascading (see new_ability). Toggling it on later does cascade, correctly,
            #because its mods then enter cstats
            self.c.mark_dirty()
    def new_spell(self):
        dialog=SpellDialog(self.c.masterspellsdict)
        if dialog.exec()==QDialog.Accepted:
            temp=Spell(dialog.get_data(),self.c)
            self.c.spellbookdict[str(temp.level)].append(temp)
            self.c.spellbookdict[str(temp.level)][-1].show()
            self.c.mark_dirty() #a spell contributes nothing derived: dirty-mark instead of cascading (see new_ability)
    def edit_character(self):
        dialog=StatsDialog(self.c)
        if dialog.exec()==QDialog.Accepted: dialog.get_data()
    def edit_custom_skills(self):
        dialog=CustomSkillsDialog(self.c)
        if dialog.exec()==QDialog.Accepted: dialog.get_data()
    def set_font(self,fontsize):
        font=QApplication.font()
        font.setPointSize(fontsize)
        QApplication.setFont(font)
        self.adopt_font_on_top_bar()
    def adopt_font_on_top_bar(self):
        #the themed stylesheet pins an explicit font on every widget it polishes
        #(QStyleSheetStyle): the menu bar, its dropdowns, and the tab bar keep
        #their previous font after QApplication.setFont alone. The theme
        #re-application (apply_theme) re-polishes and resets the menu bar's font
        #to its construction-time size, so apply_theme calls this again after the
        #re-polish. Guarded: set_font also runs mid-__init__, before the tabs exist
        font=QApplication.font()
        menu_bar=self.menuBar()
        menu_bar.setFont(font)
        for action in menu_bar.actions():
            menu=action.menu()
            if menu is not None: menu.setFont(font)
        #a font change under the themed stylesheet does not schedule the repaint
        #- or the re-layout the taller titles need - that it normally would, so
        #the titles keep the previous size on screen until a hover repaints them.
        #Invalidate the geometry and repaint the whole bar so the new size shows
        #immediately. (Deliberately no unpolish/polish here: QStyleSheetStyle's
        #unpolish resets the bar's font to its construction-time size, which
        #re-caches the old size in the titles - the opposite of what we want)
        menu_bar.updateGeometry()
        menu_bar.update()
        if hasattr(self,'tabs'): self.tabs.tabBar().setFont(font)
    def refresh_fixed_widths(self):
        #recompute the width-pinned widgets (the square icon buttons and the
        #backpack's quantity field, tagged in gui/common.py) against their
        #current heights - call after a font-size change has landed its final
        #geometry (app font + theme rescale), or the pins keep the heights
        #measured at creation and the buttons go un-square
        for widget in self.findChildren(QWidget):
            factor=widget.property(WIDTH_HEIGHT_FACTOR)
            if factor is not None:
                widget.setFixedWidth(widget.sizeHint().height()*factor)
    def edit_colors(self):
        dialog=ColorDialog(self.c)
        if dialog.exec()==QDialog.Accepted: dialog.get_data()
    def edit_display_options(self):
        dialog=DisplayDialog(self.c)
        if dialog.exec()==QDialog.Accepted: dialog.get_data()
    def edit_remove(self):
        #the text is static: one popup is created on the first click and re-shown
        #thereafter, instead of a new copy stacking up per click
        if self.removedialog is None: self.removedialog=PopupDialog('Remove...','To remove an Ability, Equipment, Feature, Item, or Spell, simply Right-Click that object and select "Delete" from the drop-down menu.',self)
        self.removedialog.show()

class ColorDialog(QDialog5e):
    #edit the sheet's background and font colors (Edit > Colors...). Each row is
    #a swatch button showing the current pick; clicking one opens the standard
    #color picker. The picks are held here and only reach the character in
    #get_data(), so Canceling changes nothing
    def __init__(self,c):
        super().__init__()
        self.c=c
        self.setWindowTitle('Colors')
        self.background=list(c.color) #pending picks, applied only on OK
        self.fontcolor=list(c.fontcolor)
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        self.backgroundButton=QPushButton('Background Color')
        self.fontcolorButton=QPushButton('Font Color')
        self.backgroundButton.clicked.connect(lambda: self.pick('background'))
        self.fontcolorButton.clicked.connect(lambda: self.pick('font'))
        formLayout=QFormLayout()
        formLayout.addRow('Background:',self.backgroundButton)
        formLayout.addRow('Font:',self.fontcolorButton)
        mainLayout.addLayout(formLayout)
        self.add_button_box(mainLayout)
        self._refresh_swatches()
    def _refresh_swatches(self):
        #the swatch shows the pending color itself; its label uses whichever of
        #black/white reads better on top of it. An inline stylesheet, so the
        #swatch overrides the session theme and previews before anything is committed
        self.backgroundButton.setStyleSheet(f"background-color: {rgb2hex(self.background)}; color: {rgb2hex(readable_text(self.background))}")
        self.fontcolorButton.setStyleSheet(f"background-color: {rgb2hex(self.fontcolor)}; color: {rgb2hex(readable_text(self.fontcolor))}")
    def pick(self,which):
        current=self.background if which=='background' else self.fontcolor
        chosen=QColorDialog.getColor(QColor(*current),self,f'Choose {which.capitalize()} Color')
        if chosen.isValid(): #canceling keeps the previous pick
            current[:]=[chosen.red(),chosen.green(),chosen.blue()]
            self._refresh_swatches()
    def verify_data(self):
        self.accept()
    def get_data(self):
        #an OK that changes nothing is a no-op too: no theme re-application, no
        #dirty mark for picks the sheet already had (the DisplayDialog precedent)
        if self.background==self.c.color and self.fontcolor==self.c.fontcolor: return
        self.c.color=list(self.background)
        self.c.fontcolor=list(self.fontcolor)
        apply_theme(self.c) #repaint the session with the new palette
        self.c.mark_dirty() #colors are saved data: the sheet must be saved to keep them

class DisplayDialog(QDialog5e):
    #edit the sheet's display options (Display > Display Options...). The skill
    #display mode and the font size are held here and only reach the character
    #in get_data(), so Canceling changes nothing - the ColorDialog contract. An
    #OK that changes nothing is a no-op too: no rebuild, no theme re-application,
    #no dirty mark for choices the sheet already had.
    def __init__(self,c):
        super().__init__()
        self.c=c
        self.setWindowTitle('Display Options')
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        self.mode=QComboBox()
        self.mode.addItem('Flat - every skill in one list, each naming its ability','flat')
        self.mode.addItem('Grouped - each skill under the ability score it uses','grouped')
        #the sheet's mode always comes from the closed set (the file boundary
        #validates it, and get_data only ever writes those two values), so the
        #combo's entry always matches; the conditional prefill is total regardless
        self.mode.setCurrentIndex(1 if c.skill_display=='grouped' else 0)
        #the font size the sheet renders at: prefilled from the sheet's own
        #fontsize (the value the session actually paints with), not the current
        #app font - a loaded sheet may differ from the app default until it is
        #shown, and the dialog must round-trip what the sheet carries
        #the 1..200 bound is a deliberate UI sanity bound, recorded here so it is not
        #re-flagged as a silent-clamp miss: font size is a display preference, not game data,
        #and the stats spinboxes' uncap (7e1f7c3) does not reach it. The load path carries any
        #int and renders a hand-edited out-of-bound fontsize as written (apply_theme and
        #glyph_paths consume it directly), so the cap only ever binds THIS dialog - accepted
        #residual: editing Display Options on a sheet whose hand-edited fontsize sits outside
        #1..200 rewrites it to the bound. The cap never protected the load path from an absurd
        #fontsize; it only ever clamped the dialog.
        self.fontsize=NoWheelSpinBox(minimum=1,maximum=200)
        self.fontsize.setValue(c.fontsize)
        formLayout=QFormLayout()
        formLayout.addRow('Skill display:',self.mode)
        formLayout.addRow('Font size:',self.fontsize)
        mainLayout.addLayout(formLayout)
        self.add_button_box(mainLayout)
    def verify_data(self):
        self.accept()
    def get_data(self):
        mode=self.mode.currentData()
        if mode!=self.c.skill_display:
            self.c.skill_display=mode
            self.c.gui.mainPage.rebuild_stats_display() #the column's labels are rebuilt from scratch...
            #...so they come up as '?' placeholders and must be repainted here: the
            #refresh (the cascade's terminal step, safe to run on its own - nothing
            #derived from cstats changed, so there is nothing to recompute) fills them
            #from the current model state. No cascade (the font-size ending); the
            #refresh marks the sheet dirty itself, so the mode is saved with the next
            #save
            self.c.gui.refresh_displays()
        fontsize=self.fontsize.value()
        if fontsize==self.c.fontsize: return #nothing changed: no theme work, no dirty mark
        self.c.gui.set_font(fontsize)
        self.c.fontsize=fontsize
        apply_theme(self.c) #rescale the session theme with the new font size: the theme's fixed pixel dimensions (spin buttons, scrollbars, indicators) track fontsize/9 (see apply_theme), and without this they keep the old scale until relaunch - the same re-application the Colors dialog does
        self.c.gui.refresh_fixed_widths() #the font and the theme's scaled paddings have landed the widgets' final heights: recompute the width-pinned icon buttons against them here, after the rescale, or their fixed widths stay at the heights measured at creation and the buttons go un-square
        self.c.mark_dirty() #fontsize is saved data: mark modified. The font change itself repaints every label through QApplication.setFont and the theme rescale - nothing derived from cstats changed, so no cascade

from PySide6.QtGui import QAction, QIcon, QTextDocument
from PySide6.QtWidgets import QMainWindow, QVBoxLayout, QLabel, QWidget, QDialog, QSpinBox, QMenu, QHBoxLayout, QMessageBox, QDialogButtonBox, QScrollArea, QApplication
from PySide6.QtCore import Qt
import sys
from pathlib import Path

def get_logo():
    #frozen EXE: PyInstaller --add-data="data;data" extracts data/ into the _MEIPASS bundle dir
    #running from source: this file lives in gui/, one level below the project root
    if getattr(sys, 'frozen', False): base_path = Path(sys._MEIPASS)
    else: base_path = Path(__file__).parent.parent
    return str(base_path / 'data/logo.png')

def plain_label(text, **kwargs):
    #the one factory for labels showing file- or user-derived sheet text: QLabel
    #defaults to AutoText, which renders markup-like text as rich text (<b>x</b>
    #would display as bold 'x' instead of the literal text). Sheet text is literal;
    #QPushButton renders its text literally and needs no such handling, so only
    #labels go through here. The format survives setText, so widgets updated after
    #construction (the name display, the rebuilt lang/prof labels) stay plain.
    label=QLabel(text,**kwargs)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label

class ContextWidget(QWidget):
    def __init__(self,movable=False):
        super().__init__()
        self.layout=QHBoxLayout()
        self.layout.setContentsMargins(0,0,0,0)
        self.setLayout(self.layout)
        self.movable=movable
        self.entity=None #the model object (Ability/Equipment/Feature/Item/Spell); set by the subclass
        self.guiLocation=None #the layout this widget is inserted into; set by the subclass
        self.dialog=None #the info popup, created on first use; replaced on every re-click (see show_info)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_context_menu)
    def show_context_menu(self,pos):
        context_menu=QMenu(self)
        actionEdit=QAction("Edit",self)
        actionEdit.triggered.connect(self.edit)
        context_menu.addAction(actionEdit)
        actionDelete=QAction("Delete",self)
        actionDelete.triggered.connect(self.delete)
        context_menu.addAction(actionDelete)
        if self.movable:
            actionMoveUp=QAction("Move Up",self)
            actionMoveUp.triggered.connect(self.move_up)
            context_menu.addAction(actionMoveUp)
            actionMoveDown=QAction("Move Down",self)
            actionMoveDown.triggered.connect(self.move_down)
            context_menu.addAction(actionMoveDown)
        context_menu.exec(self.mapToGlobal(pos))
    def delete(self):
        #widget-first teardown, shared by every entity type: detach the widget,
        #then let the model remove itself from its list (and reverse any stat mods).
        #AbilityWidget overrides this because a spell-slot ability owns two widgets.
        self.remove_self()
        if self.entity is not None: self.entity.delete()
    def edit(self):
        pass
    def remove_self(self):
        #detach from the owning layout and schedule for deletion
        if self.guiLocation is not None: self.guiLocation.removeWidget(self)
        self.setParent(None)
        self.deleteLater()
    def show_info(self):
        #one popup per widget: clicking the info button again replaces the open
        #popup instead of stacking a copy (the old window used to stay open,
        #parentless, until every copy was closed by hand)
        if self.dialog is not None: self.dialog.close()
        #parented to this widget: the popup dies with the entity it describes, and
        #is a window descendant, so closing the sheet can find and close it
        self.dialog=PopupDialog(self.entity.name,self.entity.description,self) #descriptions carry real newlines now: no decoding needed
        self.dialog.show()
    def move_list(self):
        #the list this widget's entity lives in, resolved at call time: a Spell's
        #list depends on its current level, which an edit can change under the
        #widget (see SpellWidget.move_list). Only movable widgets need this - the
        #context menu wires the move actions only when movable - so the default
        #raises rather than guessing
        raise NotImplementedError
    def move_up(self):
        if self.move_item(self.entity,self.move_list(),self.guiLocation,up=True): self.entity.c.mark_dirty()
    def move_down(self):
        if self.move_item(self.entity,self.move_list(),self.guiLocation,up=False): self.entity.c.mark_dirty()
    def move_item(self,item,itemlist,layout,up=True):
        #returns True when the item actually moved, False on a boundary no-op, so the
        #callers can skip the refresh and dirty mark a no-op doesn't need. A real move
        #reorders saved data and rebuilds the layout (rebuild_layout below); nothing
        #derived from cstats changes, so the callers mark dirty instead of cascading
        idx=itemlist.index(item)
        if up:
            if idx==0: return False
            else: newidx=idx-1
        else:
            if idx==len(itemlist)-1: return False #already at the bottom
            else: newidx=idx+1
        itemlist.insert(newidx,itemlist.pop(idx))
        self.rebuild_layout(itemlist,layout)
        return True
    def rebuild_layout(self,itemlist,layout):
        #Reflect itemlist order in the layout. A layout may contain widgets that are
        #NOT part of itemlist (a section label, and for spell levels the spell-slot
        #widget inserted at index 0), so preserve those in their original order up
        #front and re-add the entity widgets after them in the new order. A trailing
        #stretch is restored only if the layout already had one.
        item_widgets={id(item.gui) for item in itemlist}
        preserved=[]
        had_stretch=False
        while layout.count()>0:
            li=layout.takeAt(0)
            w=li.widget()
            if w is None:
                had_stretch=True #a spacer/stretch item
                continue
            if id(w) in item_widgets:
                continue #entity widget; re-added below in itemlist order
            preserved.append(w)
        for w in preserved:
            layout.addWidget(w)
        for item in itemlist:
            layout.addWidget(item.gui)
        if had_stretch:
            layout.addStretch()


class NoWheelSpinBox(QSpinBox):
    def wheelEvent(self, event): event.ignore()

#the property tagging a widget whose fixed width is pinned to a multiple of its
#height: the square icon buttons (factor 1: width == height) and the backpack's
#quantity field (factor 5). The fixed pixel width would otherwise stay at
#whatever the widget's height was when it was created, so a font-size change -
#which grows the heights, the font and the theme's scaled paddings all included
 #- leaves them out of proportion. MainWindow.refresh_fixed_widths walks the
#session's widgets by this property and recomputes each width against the
#widget's current sizeHint.
WIDTH_HEIGHT_FACTOR='widthHeightFactor'

def pin_width_to_height(widget, factor=1):
    #pin widget's fixed width to factor x its current height and tag it so a
    #later font-size change keeps the proportion: call once, at creation, once
    #the widget's font and the session theme are in place
    widget.setProperty(WIDTH_HEIGHT_FACTOR, factor)
    widget.setFixedWidth(widget.sizeHint().height() * factor)

class QDialog5e(QDialog):
    #parent is a pass-through for the subclass's callers: the modal entity dialogs
    #stay parentless (exec() blocks, so they can never orphan), while PopupDialog
    #takes a parent so its popups belong to the window (see MainWindow.closeEvent)
    def __init__(self,parent=None):
        super().__init__(parent)
        icon=QIcon(get_logo())
        self.setWindowIcon(icon)
    def validate_name(self,message='No name provided.'):
        #shared name check for the entity dialogs; returns True if the name is usable.
        #The check looks at the STRIPPED text because that is what get_data saves:
        #a name of only spaces used to pass (its raw length is nonzero) and save as
        #'' - an entity with no name at all
        if len(self.name.text().strip())<1:
            QMessageBox.warning(self,'Invalid Name',message)
            return False
        return True
    def validate_bonus_keys(self,mods):
        #shared MODS key check for the Equipment/Feature dialogs: a key that is not a real stat
        #would raise KeyError in enable()/disable() and crash sheet load. Returns True if usable.
        unknown=[mod[0] for mod in mods if mod[0] not in self.c.modKeys]
        if len(unknown)>0:
            QMessageBox.warning(self,'Unknown Bonus Stat','Unknown bonus stat: '+', '.join(unknown)+'. Valid stats: '+', '.join(sorted(self.c.modKeys)))
            return False
        return True
    def add_button_box(self,layout):
        #standard Ok/Cancel box wired to the subclass's verify_data/reject
        buttons=QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.verify_data)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        return buttons

class QMainWindow5e(QMainWindow):
    def __init__(self):
        super().__init__()
        icon=QIcon(get_logo())
        self.setWindowIcon(icon)

class PopupDialog(QDialog5e):
    #the info popup's text can be very long - the longest 5e.tools spell
    #description is ~3900 characters - and a bare label opens the dialog taller
    #than the sheet window itself. The scroll area keeps the popup fully readable
    #when it must scroll, but long text gets the room first: the SPAWN height is
    #the wrapped text's measured height, capped at 85% of the sheet window's
    #current size (the top-level ancestor of the parent widget; a
    #parentless popup, with no window to track, falls back to the screen), so a
    #medium description opens exactly tall enough to show it all and a long one
    #opens at the cap - the scrollbar only engages once the cap is reached. The
    #spawn width is the size hint clamped by the screen-relative formula. The
    #maximum size stays unbounded, so the reader can drag the popup larger to
    #read the rest without scrolling. Short texts stay compact: the size hint
    #wins over the floor, as always.
    def __init__(self,title,text,parent=None,align=Qt.AlignmentFlag.AlignCenter):
        #align defaults to centered - every sheet-derived popup (entity descriptions,
        #the Remove... explainer) wants it; a caller showing a reference document
        #(the formula help) passes AlignLeft so multi-line text reads as a document
        super().__init__(parent)
        self.setWindowTitle(title)
        layout=QVBoxLayout(self)
        label=plain_label(text,alignment=align)
        label.setWordWrap(True)
        scroll=QScrollArea()
        scroll.setWidget(label)
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        available=QApplication.primaryScreen().availableGeometry()
        width=min(700,max(320,available.width()-80))
        window=parent.window() if parent is not None else None
        app_height=window.height() if window is not None else available.height()
        height_cap=int(0.85*app_height)
        #measure the wrapped text at the width the scroll area will actually give
        #it at spawn - the dialog opens at its size hint (clamped by the width
        #cap above), so that, not the width cap, is the wrap width - and floor
        #the scroll area at that height so the dialog opens at the content size,
        #capped, instead of at the word-wrap size hint, which saturates far below
        #real content. The chrome (layout margins, scroll frame) comes from the
        #widgets themselves: the frame eats into the viewport, so the floor covers
        #it or a medium text would scroll by a couple of pixels
        margins=self.layout().contentsMargins()
        frame=scroll.frameWidth()
        spawn_width=min(self.sizeHint().width(),width)
        viewport_width=max(1,spawn_width-margins.left()-margins.right()-2*frame)
        doc=QTextDocument()
        doc.setDefaultFont(label.font())
        doc.setPlainText(text)
        doc.setTextWidth(viewport_width)
        content_height=int(doc.size().height())
        chrome=margins.top()+margins.bottom()
        scroll.setMinimumHeight(max(0,min(content_height+2*frame,height_cap-chrome)))
        self.resize(spawn_width,self.sizeHint().height())
from PySide6.QtWidgets import QVBoxLayout, QPushButton, QDialog, QTextEdit, QFormLayout, QLineEdit
from gui.common import ContextWidget, NoWheelSpinBox, QDialog5e

class Item():
    def __init__(self,itemdict,c):
        self.c=c
        self.quantity=0
        self.name=''
        self.text=''
        self.description=''
        self.load(itemdict)
    def load(self,itemdict):
        #canonical document shape (see sheetfile.py): the legacy colon-delimited line is
        #split into this dict by legacy.py, so the file format never reaches this far
        if 'name' in itemdict: self.name=itemdict['name']
        if 'quantity' in itemdict: self.quantity=int(itemdict['quantity'])
        if 'text' in itemdict:
            self.text=itemdict['text']
            self.description=self.text.strip()
            if len(self.description)==0: self.description='(No Description)'
        else: self.description='(No Description)' #a missing description part keeps the same placeholder the old format always showed, so the info popup never comes up empty
    def show(self):
        self.gui=ItemWidget(self)
    def delete(self):
        self.c.inventorylist.remove(self)
        self.c.mark_dirty() #deletion is saved data: mark modified even when no cascade runs
    def save(self):
        #canonical document shape (see sheetfile.py)
        return {'name':self.name,'quantity':self.quantity,'text':self.text}
    
class ItemWidget(ContextWidget):
    def __init__(self,entity):
        super().__init__(movable=True)
        self.entity=entity
        #the negative range is intentional, not an unguarded spinbox: a negative quantity
        #records a debt or an item owed to the party (e.g. "-2 Healing Potion" = the
        #character owes the party two), so the range is deliberately signed - do not
        #"fix" this by clamping to zero
        self.quantity=NoWheelSpinBox(minimum=-2147483648,maximum=2147483647,value=self.entity.quantity)
        self.quantity.valueChanged.connect(self.change_value)
        self.quantity.setFixedWidth(self.quantity.sizeHint().height()*5)
        self.layout.addWidget(self.quantity)
        self.button=QPushButton(self.entity.name,clicked=self.show_info)
        self.layout.addWidget(self.button)
        self.guiLocation=self.entity.c.gui.inventoryPage.itemLayout
        self.guiLocation.insertWidget(self.guiLocation.count()-1,self)
    def change_value(self,value):
        self.entity.quantity=value
        self.entity.c.mark_dirty() #quantity is saved data: mark the sheet modified on every change
    def edit(self):
        dialog=ItemDialog(self.entity)
        if dialog.exec()==QDialog.Accepted:
            newdict=dialog.get_data()
            self.entity.load(newdict)
            self.quantity.setValue(self.entity.quantity)
            self.button.setText(self.entity.name)
            self.entity.c.mark_dirty() #an item edit changes saved data (name/description may change without the quantity signal firing)
    def move_up(self):
        if self.move(self.entity,self.entity.c.inventorylist,self.guiLocation,up=True): self.entity.c.mark_dirty()
    def move_down(self):
        if self.move(self.entity,self.entity.c.inventorylist,self.guiLocation,up=False): self.entity.c.mark_dirty()

class ItemDialog(QDialog5e):
    def __init__(self,oldItem=None):
        super().__init__()
        self.setWindowTitle('New Item')
        mainLayout=QVBoxLayout()
        self.setLayout(mainLayout)
        formLayout=QFormLayout()
        self.name=QLineEdit()
        #signed range on purpose: a negative quantity records a debt / item owed (see ItemWidget.quantity)
        self.number=NoWheelSpinBox(minimum=-2147483648,maximum=2147483647,value=0)
        self.text=QTextEdit()
        formLayout.addRow('Name:',self.name)
        formLayout.addRow('Quantity:',self.number)
        formLayout.addRow('Description:',self.text)
        mainLayout.addLayout(formLayout)
        self.add_button_box(mainLayout)
        if oldItem is not None:
            self.name.setText(oldItem.name)
            self.number.setValue(oldItem.quantity)
            self.text.setText(oldItem.text) #the saved field, never .description: the display field's '(No Description)' placeholder would round-trip into the sheet on any edit
    def verify_data(self):
        if not self.validate_name(): return
        self.accept()
    def get_data(self):
        #canonical document shape: real newlines in the text, no escaping (the format layer owns that)
        return {'name':self.name.text().strip(),'quantity':self.number.value(),'text':self.text.toPlainText().strip()}
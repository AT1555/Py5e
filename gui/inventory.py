from PySide6.QtWidgets import QWidget, QVBoxLayout, QScrollArea
from PySide6.QtCore import Qt

class InventoryPage(QWidget):
    def __init__(self):
        super().__init__()
        self.bpLayout=QVBoxLayout()
        self.setLayout(self.bpLayout)
        self.bpBody=QWidget()
        self.bpScroll=QScrollArea()
        self.bpScroll.setWidget(self.bpBody)
        self.bpScroll.setWidgetResizable(True)
        self.bpScroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.bpScroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bpLayout.addWidget(self.bpScroll)
        self.itemLayout=QVBoxLayout()
        self.bpBody.setLayout(self.itemLayout)
        #no title label: the tab is already called 'Inventory', and a second one
        #inside the page only spent space at the top of the scroll content
        self.itemLayout.addStretch()
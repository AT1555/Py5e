#Theme-colored arrow glyphs for the spin box and combo box buttons.
#Styling a subcontrol (QSpinBox::up-button, QComboBox::drop-down) makes Qt paint
#it itself and drop the style's native arrow, and that native arrow ignores both
#QPalette and the stylesheet color property - it cannot be recolored for a dark
#sheet. The theme therefore ships its own triangles: small PNGs in the sheet's
#font color, referenced from the stylesheet via url(). The file name embeds the
#color, so every theme version gets its own path (Qt caches stylesheet images by
#path) and each path is written only once.
import os
import tempfile

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPainter, QPolygon, QPixmap


def arrow_paths(text):
    #the sheet's font color [r,g,b] -> {'up': path, 'down': path} for the
    #stylesheet's image rules. Paths use forward slashes: Qt's stylesheet parser
    #treats backslashes as escapes.
    directory=os.path.join(tempfile.gettempdir(),'py5e_theme')
    os.makedirs(directory,exist_ok=True)
    suffix='%02x%02x%02x'%tuple(text)
    paths={}
    for name,points in [('up',[(2,8),(10,8),(6,3)]),('down',[(2,4),(10,4),(6,9)])]:
        path=os.path.join(directory,f'{name}_{suffix}.png')
        if not os.path.exists(path): #one write per color; Qt caches images by path
            image=QPixmap(12,12)
            image.fill(Qt.GlobalColor.transparent)
            painter=QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QColor(*text))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(QPolygon([QPoint(x,y) for x,y in points]))
            painter.end()
            image.save(path)
        paths[name]=path.replace('\\','/')
    return paths
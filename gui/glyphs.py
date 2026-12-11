#Theme-colored glyphs for the subcontrols a stylesheet forces Qt to paint itself:
#the spin box up/down arrows, the combo drop-down arrow, and the checkmark inside
#a styled QCheckBox indicator. Styling a subcontrol (QSpinBox::up-button,
#QComboBox::drop-down, QCheckBox::indicator) makes Qt drop the style's native
#artwork for it, and that native artwork ignores both QPalette and the
#stylesheet color property - it cannot be recolored for a dark font color. The
#theme therefore ships its own glyphs: small PNGs in the sheet's font color,
#referenced from the stylesheet via url(). The file name embeds the color and
#the glyph grid size, so every theme version gets its own path (Qt caches
#stylesheet images by path) and each path is written only once. The PNGs are
#never cleaned up: one set per distinct (font color, size) pair ever used -
#tiny, and bounded by how many color/font-size combos a user actually picks.
import os
import tempfile

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygon, QPolygonF, QPixmap

SIZE=12 #the glyph grid: every glyph is drawn on a SIZE x SIZE pixmap. The
        #checkmark is drawn centered and smaller than the grid, so a 13px
        #checkbox indicator keeps its border visible around it

_cache={} # (font-color tuple, side) -> paths dict: repeat theme applications
          # (the Colors dialog repaints without new colors) skip the directory
          # scan entirely. The dicts are shared, so callers must not mutate them


def glyph_paths(text, scale=1.0):
    #the sheet's font color [r,g,b] -> {'up','down','check': path} for the
    #stylesheet's image rules. Paths use forward slashes: Qt's stylesheet parser
    #treats backslashes as escapes. side (the scaled grid size) rides in the
    #file name along with the color: the same color at two font sizes must not
    #share one cached image.
    side=max(4,round(SIZE*scale)) #the glyph grid scales with the font size
    key=(tuple(text),side)
    if key in _cache: #one filesystem visit per color+size per process
        return _cache[key]
    directory=os.path.join(tempfile.gettempdir(),'py5e_theme')
    os.makedirs(directory,exist_ok=True)
    suffix='%02x%02x%02x_%d'%(*text,side)
    factor=side/SIZE #the grid points are defined on the SIZE x SIZE grid
    paths={}
    for name,points in [('up',[(2,8),(10,8),(6,3)]),('down',[(2,4),(10,4),(6,9)])]:
        path=os.path.join(directory,f'{name}_{suffix}.png')
        if not os.path.exists(path): #one write per color+size; Qt caches images by path
            image=QPixmap(side,side)
            image.fill(Qt.GlobalColor.transparent)
            painter=QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QColor(*text))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(QPolygon([QPoint(round(x*factor),round(y*factor)) for x,y in points]))
            painter.end()
            image.save(path)
        paths[name]=path.replace('\\','/')
    #the checkmark is a stroked polyline, not a filled polygon: a round-capped
    #pen turns the short arm, the vertex, and the long arm into one tick
    path=os.path.join(directory,f'check_{suffix}.png')
    if not os.path.exists(path):
        image=QPixmap(side,side)
        image.fill(Qt.GlobalColor.transparent)
        painter=QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(*text),max(1,round(2*factor)),Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline(QPolygonF([QPointF(round(x*factor),round(y*factor)) for x,y in [(3,6),(5,8),(9,3)]]))
        painter.end()
        image.save(path)
    paths['check']=path.replace('\\','/')
    _cache[key]=paths
    return paths

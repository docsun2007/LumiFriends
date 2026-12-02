"""Small pose-aware overlays using the original drawings and book palette.

These are runtime refinements, not a claim that all source poses have passed
continuous art review. Coordinates below were checked against the supplied
768-pixel canvases; they are attachment points, not inferred skeleton joints.
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap


FACE = {'penguin': (.49, .18, .28, .22), 'otter': (.40, .21, .27, .19),
        'dragon': (.50, .25, .24, .22), 'lumi': (.48, .26, .26, .23)}
# Head decoration / hand attachment positions, per visible source pose.
ANCHORS = {
    'penguin': {'idle': ((.57,.23),(.77,.60)), 'read': ((.56,.26),(.77,.64)),
                'sleep': ((.58,.49),(.60,.71)), 'drag': ((.53,.22),(.78,.53))},
    'otter': {'idle': ((.53,.28),(.60,.46)), 'read': ((.49,.32),(.60,.59)),
              'sleep': ((.59,.66),(.72,.78)), 'drag': ((.51,.21),(.57,.36))},
    'dragon': {'idle': ((.61,.29),(.65,.60)), 'read': ((.59,.30),(.68,.59)),
               'sleep': ((.50,.59),(.57,.76)), 'drag': ((.54,.24),(.73,.52))},
    'lumi': {'idle': ((.61,.33),(.69,.70)), 'read': ((.58,.34),(.69,.61)),
             'sleep': ((.58,.52),(.60,.73)), 'drag': ((.53,.25),(.66,.59))},
}
# Left outer page edge, book spine and right outer page edge in reading poses.
PAGES = {
    'penguin': ((.545,.475),(.704,.514),(.842,.442)),
    'otter': ((.467,.463),(.593,.497),(.704,.446)),
    'dragon': ((.535,.484),(.662,.515),(.759,.469)),
    'lumi': ((.562,.502),(.670,.534),(.772,.491)),
}
_BLINKS = {}


def smooth(value):
    value = max(0., min(1., value))
    return value*value*(3-2*value)


def anchors(role, pose):
    return ANCHORS[role].get(pose, ANCHORS[role]['idle'])


def localized_blink(base, closed, role):
    """Only the face changes; feet, outline and default props remain untouched."""
    key = (base.cacheKey(), closed.cacheKey(), role)
    if key not in _BLINKS:
        if len(_BLINKS) >= 8:
            _BLINKS.clear()
        image = QPixmap(base)
        x,y,w,h = FACE[role]
        path = QPainterPath()
        path.addEllipse(QRectF(x*base.width(), y*base.height(), w*base.width(), h*base.height()))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(path)
        painter.drawPixmap(image.rect(), closed)
        painter.end()
        _BLINKS[key] = image
    return _BLINKS[key]


def page_phase(state, elapsed, egg_id='', reduced=False):
    if reduced:
        return None
    if state == 'read':
        cycle = elapsed % 28
        return (cycle-24)/1.4 if 24 <= cycle <= 25.4 else None
    if egg_id == 'dragon.page_warmth' and 2.1 <= elapsed <= 4.5:
        return .22*math.sin((elapsed-2.1)/2.4*math.pi)
    if egg_id == 'dragon.wing_shelter' and .2 <= elapsed <= 3.5:
        return .15*abs(math.sin((elapsed-.2)*3))
    if egg_id == 'dragon.leaf_bookmark' and 3.6 <= elapsed <= 4.7:
        return smooth((elapsed-3.6)/1.1)
    if egg_id == 'lumi.book_nest' and 0 <= elapsed <= 1.3:
        return smooth(elapsed/1.3)
    return None


def paint_page(painter, rect, role, progress):
    """A restrained moving leaf above the existing book, with a fixed spine."""
    if progress is None:
        return
    left, spine, right = PAGES[role]
    u = smooth(progress)
    point = lambda xy: QPointF(rect.x()+xy[0]*rect.width(), rect.y()+xy[1]*rect.height())
    a, b, c = point(left), point(spine), point(right)
    tip = c*(1-u)+a*u-QPointF(0, math.sin(u*math.pi)*rect.height()*.065)
    width = max(1., rect.width()*.012)
    leaf = QPainterPath(b)
    leaf.quadTo((b+tip)/2-QPointF(0, width), tip)
    leaf.lineTo(tip+QPointF(0, width))
    leaf.quadTo((b+tip)/2+QPointF(0, width*.65), b+QPointF(0, width*.6))
    leaf.closeSubpath()
    gradient = QLinearGradient(b, tip)
    gradient.setColorAt(0, QColor('#b49a6d'))
    gradient.setColorAt(.2, QColor('#e3ceb0'))
    gradient.setColorAt(1, QColor('#fbefd8'))
    painter.save()
    painter.setPen(QPen(QColor(135,105,66,110), max(.4, rect.width()/700)))
    painter.setBrush(gradient)
    painter.drawPath(leaf)
    painter.restore()

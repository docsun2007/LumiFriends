"""Non-activating transparent desktop window and atlas-based painting."""
from functools import lru_cache
import math
from collections import deque
import time

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QBitmap, QBrush, QColor, QCursor, QFont, QGuiApplication, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion)
from PySide6.QtWidgets import QApplication, QWidget

from .behavior import CHARACTERS
from .animation import anchors, localized_blink, page_phase, paint_page, smooth
from .data import BUNDLE
from .weather import RAIN

ALPHA_TABLE = bytes(0 if value < 16 else value for value in range(256))
FLAGS = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
         Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
GESTURES = {'welcome', 'pet', 'stretch', 'yawn', 'wake', 'rest', 'weather', 'drop', 'celebrate', 'bonus'}
HEAD = {'penguin':(.57,.23), 'otter':(.53,.28), 'dragon':(.61,.29), 'lumi':(.61,.33)}
HAND = {'penguin':(.76,.60), 'otter':(.65,.49), 'dragon':(.66,.60), 'lumi':(.71,.70)}


@lru_cache(24)
def bitmap(path):
    # The supplied sheets retain almost-transparent matte speckle around the art.
    # Drop those pixels before the native compositor builds its input region.
    image = QImage(str(path)).convertToFormat(QImage.Format.Format_RGBA8888)
    if image.isNull():
        return QPixmap()
    rgba = image.bits()
    rgba[3::4] = bytes(rgba[3::4]).translate(ALPHA_TABLE)
    return QPixmap.fromImage(image)


def work_area(point=None):
    screen = QGuiApplication.screenAt(point or QCursor.pos()) or QGuiApplication.primaryScreen()
    return screen.availableGeometry()


def constrained(origin, size, area):
    lowx, lowy = area.left(), area.top()
    return QPoint(max(lowx, min(area.right()-size.width()+1, origin.x())),
                  max(lowy, min(area.bottom()-size.height()+1, origin.y())))


def alpha_region(image, logical_size):
    """Keep every painted pixel, including translucent shadows, in logical DIP.

    QWidget.setMask supplies an OS window region, so holes pass through to other
    processes too. WM_NCHITTEST/HTTRANSPARENT only searches the same thread and
    is not sufficient here. Qt builds the monochrome mask and region in C++.
    """
    # MaskInColor marks pixels matching transparent ARGB 0 as transparent.
    # createAlphaMask's default threshold would cut off faint visible artwork.
    mask = image.createMaskFromColor(0, Qt.MaskMode.MaskInColor)
    if image.size() != logical_size:
        # Downsample binary coverage rather than the original alpha: a single
        # alpha=1 source pixel must not disappear through alpha averaging.
        # Qt's mask uses white for holes and black for occupied pixels.
        coverage = mask.convertToFormat(QImage.Format.Format_ARGB32).scaled(
            logical_size, Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        mask = coverage.createMaskFromColor(0xffffffff, Qt.MaskMode.MaskInColor)
    mask.setDevicePixelRatio(1)
    return QRegion(QBitmap.fromImage(mask))


class Pet(QWidget):
    hide_requested = Signal()
    position_changed = Signal()
    weather_requested = Signal()
    interaction = Signal()
    menu_requested = Signal(QPoint)
    chat_requested = Signal()
    opened = Signal()

    def __init__(self, behavior, settings):
        super().__init__(None, FLAGS)
        self.behavior, self.settings = behavior, settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle('Lumi & Friends')
        self.dragging = False
        self.pressed = None
        self.press_at = None
        self.cursor = None
        self.last_cursor_poll = 0
        self.anchored = None
        self.footprints = deque(maxlen=5)
        self.next_step = 0.
        self.last_move = time.monotonic()
        self.facing = 1
        self.body = QRectF()
        self.capsule = QRectF()
        self.focus_text = ''
        self.weather_text = ''
        self.bubble_text = ''
        self.bubble_until = 0.
        self.bubble_rect = QRectF()
        self.bubble_close_rect = QRectF()
        self.click_timer = QTimer(self, singleShot=True)
        self.click_timer.timeout.connect(self.interaction.emit)
        self.theme = ''
        self.low_battery = False
        self.preview_costume = None
        self.last_state = None
        self._idle_visual = None
        self.transition_start = 0.
        self.current_frame = None
        self.current_target = QRectF()
        self.rendered_image = QImage()
        self.input_region = QRegion()
        self._applied_region = None
        self.close_rect = QRectF()
        self.period = 'day'
        self.media = None
        self._wall = time.monotonic()
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.animate)
        self.set_size()

    @property
    def size_dip(self):
        return self.settings['character']['visible_height_dip']

    def set_size(self):
        n = self.size_dip
        old = self.geometry().center()
        self.resize(round(n*1.94), round(n*1.70)+50)
        self.move(constrained(old - self.rect().center(), self.size(), work_area(old)))
        self.anchored = self.pos()
        self.update()

    def set_mode(self):
        flags = FLAGS
        if self.settings['window']['mode'] != 'floating':
            flags |= Qt.WindowType.WindowStaysOnTopHint
        if self.settings['window']['click_through']:
            flags |= Qt.WindowType.WindowTransparentForInput
        if flags != self.windowFlags():
            shown, position = self.isVisible(), self.pos()
            self.setWindowFlags(flags)
            self.move(position)
            if shown:
                self.show()

    def set_visible_policy(self, visible):
        self.behavior.set_visible(visible)
        if visible:
            if not self.isVisible():
                self.show()
                self.opened.emit()
            self.configure_animation()
        else:
            if self.dragging:
                self._cancel_drag()
            self.hide()
            self.timer.stop()
            self.bubble_text = ''

    def configure_animation(self):
        if not self.isVisible() or self.behavior.paused:
            self.timer.stop()
            self.update()
            return
        rate = 16 if self.dragging else 140 if self.behavior.sleep else 83 if self.reduced else 40
        if self.timer.interval() != rate:
            self.timer.setInterval(rate)
        if not self.timer.isActive():
            self.last_move = time.monotonic()
            self.timer.start()

    @property
    def reduced(self):
        return self.settings['behavior']['reduce_motion']

    def closeEvent(self, event):
        event.ignore()
        self.hide_requested.emit()

    def notify(self, text, force=False, duration=4.8):
        if not self.isVisible() or self.behavior.paused or not self.settings['bubble']:
            return
        if not force and (self.behavior.quiet or not text):
            return
        if force or time.monotonic() >= self.bubble_until:
            self.bubble_text = text
            self.bubble_until = time.monotonic() + duration
            self.update()

    def restore_position(self, reset=False):
        saved = None if reset else self.settings.get('position')
        if saved:
            screen = next((s for s in QGuiApplication.screens() if s.name() == saved.get('screen')), None)
            if screen:
                area = screen.availableGeometry()
                p = QPoint(area.left()+round(saved['x']*max(1, area.width()-self.width())),
                           area.top()+round(saved['y']*max(1, area.height()-self.height())))
                self.move(constrained(p, self.size(), area))
                self.anchored = self.pos()
                return
        area = work_area()
        self.move(constrained(QPoint(area.right()-self.width()-20, area.bottom()-self.height()+10),
                              self.size(), area))
        self.anchored = self.pos()

    def save_position(self):
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        a = screen.availableGeometry()
        self.settings['position'] = dict(screen=screen.name(),
            x=(self.x()-a.left())/max(1,a.width()-self.width()),
            y=(self.y()-a.top())/max(1,a.height()-self.height()))

    def mousePressEvent(self, event):
        local = event.position()
        button = event.button()
        if button == Qt.MouseButton.RightButton and self.body.contains(local):
            self.menu_requested.emit(event.globalPosition().toPoint())
            return
        if button != Qt.MouseButton.LeftButton:
            return
        if self.bubble_close_rect.contains(local) and self.bubble_until > time.monotonic():
            self.click_timer.stop()
            self.bubble_text = ''
            self.bubble_until = 0
            self.bubble_rect = self.bubble_close_rect = QRectF()
            self.update()
        elif self.bubble_rect.contains(local) and self.bubble_until > time.monotonic():
            self.click_timer.stop()
            self.chat_requested.emit()
        elif self.close_rect.contains(local):
            self.hide_requested.emit()
        elif self.capsule.contains(local):
            if self.weather_text:
                self.weather_requested.emit()
        elif self.hit_body(local):
            self.press_at = event.globalPosition().toPoint()
            self.pressed = self.press_at - self.pos()
        else:
            event.ignore()

    def hit_body(self, point):
        if not self.current_frame or not self.current_target.contains(point):
            return False
        frame = self.current_frame
        if self.facing < 0:
            px = self.current_target.right()-point.x()
        else:
            px = point.x()-self.current_target.left()
        x = min(frame.width()-1, int(px/self.current_target.width()*frame.width()))
        y = min(frame.height()-1, int((point.y()-self.current_target.top())/self.current_target.height()*frame.height()))
        return frame.pixelColor(x, y).alpha() >= 30

    def mouseMoveEvent(self, event):
        global_pos = event.globalPosition().toPoint()
        if self.pressed is None:
            self.update()
            return
        if not self.dragging and (global_pos-self.press_at).manhattanLength() >= QApplication.startDragDistance():
            self.click_timer.stop()
            self.dragging = True
            self.behavior.start_drag()
            self.configure_animation()
        if self.dragging:
            self.move(global_pos-self.pressed)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.pressed is None:
            return
        if self.dragging:
            self._cancel_drag(event.globalPosition().toPoint())
        elif self.hit_body(event.position()):
            self.click_timer.start(QApplication.doubleClickInterval())
        self.pressed = None

    def _cancel_drag(self, screen_point=None):
        self.dragging = False
        self.pressed = None
        area = work_area(screen_point or self.geometry().center())
        self.move(constrained(self.pos(), self.size(), area))
        self.anchored = self.pos()
        self.behavior.drop()
        self.save_position()
        self.position_changed.emit()
        self.configure_animation()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.hit_body(event.position()) and not self.dragging:
            self.click_timer.stop()
            self.pressed = None
            self.opened_by_user()

    def opened_by_user(self):
        self.chat_requested.emit()

    def animate(self):
        now = time.monotonic()
        dt = min(.1, now-self.last_move)
        self.last_move = now
        activity = self.settings['activity']
        walk = (activity != 'fixed' and self.settings['behavior']['automatic_walk']
                and not self.reduced and not self.low_battery)
        self.behavior.tick(self.period, walk)
        action = self.behavior.action
        if action and action.name in ('walk', 'easter_egg') and not self.reduced:
            move = action.name == 'walk' or (action.egg and action.egg['id'] in
                                            ('penguin.ice_glide', 'lumi.frost_pawprints'))
            elapsed = now-action.start
            egg_id = action.egg['id'] if action.egg else ''
            if egg_id == 'penguin.ice_glide':
                move = 1.8 <= elapsed < 4.8
            elif egg_id == 'lumi.frost_pawprints':
                move = .8 <= elapsed < 4.0
            if move and activity != 'fixed':
                self.walk(dt, action)
                if egg_id == 'lumi.frost_pawprints' and now >= self.next_step:
                    offset = QPoint(self.width()//2-self.facing*(self.size_dip//5),self.height()-21)
                    self.footprints.append((self.pos()+offset,now))
                    self.next_step = now+.40
        elif not action:
            self.footprints.clear()
        if now - self.last_cursor_poll > .16:
            self.last_cursor_poll = now
            self.cursor = self.mapFromGlobal(QCursor.pos())
        weather = self.behavior.environment
        weather_active = bool(weather and weather.available and self.settings['behavior']['weather_accessories_enabled']
                              and (weather.category in RAIN or weather.category == 'snow' or weather.hot or weather.cold))
        moving = bool(action or self.behavior.sleep or self.behavior.focus or weather_active
                      or (self.media and self.media.playing) or now-self.transition_start < .16)
        if moving:
            self._idle_visual = None
            self.update()
            return
        state, frame, _, _, _ = self.sprites(now)
        hovering = bool(self.cursor and self.body.adjusted(-18,-24,18,0).contains(QPointF(self.cursor)))
        visual = (state,frame.cacheKey(),hovering,self.theme,self.weather_text,
                  bool(self.bubble_text and self.bubble_until > now))
        if visual != self._idle_visual:
            self._idle_visual = visual
            self.update()

    def walk(self, dt, action):
        area = work_area(self.geometry().center())
        n = self.size_dip
        origin = self.anchored or self.pos()
        radius = self.settings['behavior']['wander_radius_dip']
        x, y = float(self.x()), self.y()
        horizontal = True
        if action.name == 'walk' and self.settings['activity'] == 'edge':
            screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
            geo = screen.geometry()
            sides = [area.left()-geo.left(), area.top()-geo.top(),
                     geo.right()-area.right(), geo.bottom()-area.bottom()]
            edge = max(range(4), key=sides.__getitem__) if max(sides) > 0 else 3
            horizontal = edge in (1, 3)
            if horizontal:
                y = area.top() if edge == 1 else area.bottom()-self.height()+1
            else:
                x = area.left() if edge == 0 else area.right()-self.width()+1
        elif self.settings['activity'] == 'range' and self.settings['activity_rect']:
            ax, ay, aw, ah = self.settings['activity_rect']
            area = area.intersected(QRect(area.x()+ax, area.y()+ay, aw, ah))
            if area.width() < self.width() or area.height() < self.height():
                return
        elif self.settings['activity'] == 'nearby':
            area = area.intersected(QRect(origin.x()-radius, origin.y()-radius,
                                         self.width()+radius*2, self.height()+radius*2))
        delta = max(1, round(dt * (n*.38 if action.name == 'walk' else n*.25)))
        new = QPoint(round(x) + self.facing*delta if horizontal else round(x),
                     y if horizontal else (y+self.facing*delta))
        target = constrained(new, self.size(), area)
        if target != new:
            self.facing *= -1
        self.move(target)

    def outfit(self):
        return self.preview_costume or self.settings['appearance'].get(self.behavior.character, {})

    def sprites(self, now):
        behavior = self.behavior
        cid = behavior.character
        action = None if behavior.paused else behavior.action
        state = action.name if action else ('read' if behavior.focus and self.settings['focus']['pet_reads_during_focus'] else 'sleep' if behavior.sleep else 'idle')
        phase = max(0, (now-action.start)/(action.end-action.start)) if action and math.isfinite(action.end) else 0.
        t = now - action.start if action else now-self._wall
        pose, family, weight, transform = state, None, 0., [1.,1.,0.,0.]
        wave = math.sin(2*math.pi*t/.85)
        energy = self.media.energy if self.media else 0.
        if state == 'idle':
            pose = 'blink' if behavior.blinks_until > now else 'idle'
            quiet = behavior.quiet or behavior.paused or behavior.focus or self.reduced
            if pose == 'idle' and not behavior.paused:
                family = 'idle'
                weight = math.sin(2*math.pi*(now-self._wall)/(4.3 + list(CHARACTERS).index(cid)*.25))
                if self.reduced:
                    weight *= .3
                e = behavior.environment
                if e and e.windy and not quiet:
                    family, weight = 'wind', math.sin(t*7)
                if not quiet and self.cursor and not self.settings['window']['click_through']:
                    x = self.cursor.x()-self.width()/2
                    y = self.cursor.y()-self.height()/2
                    if abs(x) < self.width()*.65 and abs(y) < self.height()*.6:
                        family, weight = 'look', max(-1, min(1, x/(self.width()*.35))) * self.facing
                if not quiet and self.media and self.media.playing:
                    if self.media.energy:
                        family, weight = 'gesture', min(1, energy)
                        pulse = max(0.,1-(now-self.media.onset_at)/.28)
                        transform[2] = 3*energy*math.sin(t*9)+3*pulse
                        transform[3] = -self.size_dip*.024*pulse
                    elif '跟随播放状态' in self.media.status:
                        transform[2] = math.sin(t*3.5)*3.5
        elif state in ('walk','drag','sleep','read'):
            if state == 'drag':
                transform[2] = 0 if self.reduced else math.sin(t*9)*4
            if state in ('sleep','read') and not self.reduced:
                transform[1] = 1 + .012*math.sin(t*2.1)
        elif state in GESTURES:
            dome = max(0, math.sin(math.pi*min(1., phase)))
            pose = 'idle'
            family, weight = 'gesture', dome * (.35 + .65*abs(wave))
            if state == 'drop':
                transform[:2] = [1+.08*dome, 1-.09*dome]
            if state == 'wake' and phase < .22:
                pose, family = 'sleep', None
            if state == 'yawn' and .21 < phase < .63:
                pose, family = 'blink', None
            environment = behavior.environment
            if state == 'weather' and environment and not self.reduced:
                category = environment.category
                if environment.windy:
                    family, weight = 'wind',wave*dome
                    transform[2] = 3.2*wave*dome
                if category == 'clear' and environment.night is False:
                    if cid == 'lumi' and .24 < phase < .76:
                        pose,family = 'sleep',None
                        transform[2] = -49*math.sin((phase-.24)/.52*math.pi)
                    elif cid == 'dragon':
                        family,weight = 'gesture', .92*dome
                        transform[2] = -4.6*dome
                    elif cid == 'otter':
                        transform[2] = -5.2*dome
                    else:
                        transform[2] = -3*dome
                if category in RAIN:
                    if cid == 'penguin':
                        transform[3] = -self.size_dip*.10*abs(wave)*dome
                    elif cid == 'otter':
                        family,weight = 'look', .28+.43*wave*dome
                        transform[2] = 4.2*dome
                    elif cid == 'dragon':
                        pose,family,weight = 'read','readwing',dome
                    else:
                        family,weight = 'look', .72*dome
                        transform[2] = 4*dome
                if category == 'snow':
                    if cid == 'penguin' and phase < .43:
                        pose,family = 'read',None
                    elif cid == 'lumi':
                        transform[3] = -self.size_dip*.085*dome*abs(wave)
                    else:
                        family,weight = 'gesture', .64*dome
                        transform[2] = 6*dome
                if environment.night and category not in RAIN and category != 'snow':
                    if cid == 'lumi' and .27 < phase < .78:
                        pose,family = 'sleep',None
                    else:
                        family,weight = 'look', -.52*dome
                        transform[2] = -4*dome
            if state == 'celebrate' or state == 'bonus':
                transform[3] = -self.size_dip*.08*abs(wave)*dome
        elif state == 'easter_egg':
            code = action.egg['id'].split('.')[1]
            cues = [cue['at_ms']/1000 for cue in action.egg['sequence']]
            stage = max(i for i,cue in enumerate(cues) if t >= cue) if t >= 0 else 0
            pose = action.egg['primary_pose']
            if code == 'ice_glide':
                if 1 <= stage <= 3:
                    pose = 'board_recline'
                    transform[3] = -1.8*wave
                else:
                    pose, family, weight = 'idle', 'gesture' if stage >= 4 else 'look', .7 if stage < 4 else abs(wave)
            elif code == 'scarf_gust':
                family = 'look' if stage == 0 else 'wind' if stage == 1 else 'gesture'
                weight = -.6 if stage == 0 else wave if stage == 1 else abs(wave)*.72
            elif code == 'paper_boat':
                family = 'gesture' if stage in (1,2,4) else 'look'
                weight = .58*wave
                if stage == 2:
                    transform[1], transform[2] = .95, 8
            elif code == 'star_nap':
                if stage <= 2 or stage >= 4:
                    pose = 'blink' if stage == 2 else 'idle'
                    transform[2] = -3*math.sin(phase*math.tau)
                else:
                    transform[1] = 1+.012*wave
            elif code == 'cup_cloud':
                family, weight = ('look',.3+.30*wave) if stage in (1,3) else ('gesture',.35*wave)
                transform[2] = 6 if stage in (1,2) else 0
            elif code == 'precious_pebble':
                family, weight = ('gesture',.75*wave) if 1 <= stage <= 3 else ('idle',.35)
            elif code == 'floating_break':
                pose = ('sleep' if self.outfit().get('hide_cup') else 'board_recline') if 1 <= stage <= 3 else 'idle'
                transform[2] = 2.3*wave if stage == 3 else 0
                transform[1] = 1 + .018*wave if pose != 'idle' else 1
            elif code == 'rain_on_cup':
                family, weight = ('look', .32) if stage==3 else ('gesture', .50*wave)
            elif code == 'page_warmth':
                if stage >= 5:
                    pose = 'idle'
                transform[2] = 3.4*math.sin(phase*math.pi)
            elif code == 'sleepy_puff':
                pose = 'blink' if stage in (0,1) else 'idle'
                transform[2] = 3*wave if stage <= 3 else 0
                if stage in (1,2):
                    transform[1] = 1.025
            elif code == 'leaf_bookmark':
                pose = 'read' if stage <= 2 else 'blink' if stage == 4 else 'idle'
                transform[2] = 3*wave if stage in (2,3) else 0
            elif code == 'wing_shelter':
                pose = 'read' if stage < 5 else 'idle'
                if 1 <= stage <= 4:
                    family,weight = 'readwing',abs(wave)*.8
            elif code == 'tail_snowflake':
                family = 'wind' if stage == 3 else 'look'
                weight = wave if stage == 3 else -.78 if stage in (1,2) else .16
            elif code == 'little_aurora':
                pose = 'blink' if stage == 3 and abs(wave)>.5 else 'idle'
                family, weight = 'gesture', math.sin(phase*math.pi)*.45
                transform[2] = -6*math.sin(phase*math.pi)
            elif code == 'frost_pawprints':
                if stage not in (1,2):
                    pose, family, weight = 'idle','look',-.63 if stage>=3 else .41
            elif code == 'book_nest':
                pose = 'sleep' if 2<=stage<=3 else 'read' if stage<2 else 'idle'
                transform[1] = 1+.012*wave
        else:
            pose = 'idle'
        if self.reduced:
            if pose == 'board_recline':
                pose = 'sleep'
            transform = [1.,1.,0.,0.]
            if pose == 'walk':
                pose = 'idle'
            weight *= .3
        manifest = CHARACTERS[cid]
        location = None
        parent = BUNDLE/'runtime_art' if (BUNDLE/'runtime_art').exists() else BUNDLE/'implementation'/'runtime_art'
        wear = self.outfit()
        costume = wear.get('scarf','') if cid in ('penguin','lumi') else 'nocup' if cid == 'otter' and wear.get('hide_cup') else ''
        if (cid == 'otter' and action and action.egg and action.egg['id'] == 'otter.precious_pebble'
                and 1 <= t < 4.9):
            costume = 'nocup'
        root = parent/cid/costume
        if family and pose in ('idle','read'):
            steps = 6 if family == 'idle' else 8
            variant = round((max(-1,min(1,weight))+1)/2*steps)
            path = root/f'{family}{variant}.png'
            if path.is_file():
                location = path
        if pose == 'board_recline':
            location = parent/cid/'board_recline.png'
            if not location.is_file():
                location = BUNDLE / manifest['poses']['sleep']['file']
        if not location:
            if pose == 'walk':
                order = (0,1,2,3,4,5,6,7)
                frame_id = order[int(t*10.5) % len(order)]
                visual = manifest['walk']['frames'][frame_id]['file']
                variant = root/f'{frame_id:02d}.png'
            else:
                visual = manifest['poses'].get(pose,manifest['poses']['idle'])['file']
                variant = root/f'{pose}.png'
            location = variant if costume and variant.is_file() else BUNDLE/visual
        frame = bitmap(location)
        self.render_pose, self.render_costume = pose, costume
        if pose == 'blink' and state in ('idle','pet','yawn','easter_egg'):
            idle_path = root/'idle.png' if costume and (root/'idle.png').is_file() else BUNDLE/manifest['poses']['idle']['file']
            frame = localized_blink(bitmap(idle_path), frame, cid)
            self.render_pose = 'idle'
        return state, frame, phase, t, transform

    def paintEvent(self, event):
        now = time.monotonic()
        dpr = self.devicePixelRatioF()
        image = QImage(math.ceil(self.width()*dpr), math.ceil(self.height()*dpr),
                       QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(dpr)
        image.fill(0)
        p = QPainter(image)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        n = self.size_dip
        scale = n/622
        span = scale*768
        footing = self.height()-19
        rect = QRectF((self.width()-span)/2, footing-690*scale, span, span)
        self.body = rect.adjusted(span*.12, span*.09, -span*.12, -span*.11)
        state, frame, phase, t, transform = self.sprites(now)
        state_id = (self.behavior.character, state, self.render_pose, self.render_costume)
        if state_id != self.last_state:
            self.last_frame = getattr(self, 'frame', None)
            self.transition_start = now
            self.last_state = state_id
        self.frame = frame
        self.current_frame = frame_image(frame.cacheKey(), frame)
        self.current_target = rect
        center = QPointF(rect.center().x(), footing)
        p.save()
        p.translate(center)
        p.rotate(transform[2])
        p.scale(self.facing*transform[0], transform[1])
        p.translate(-center)
        p.translate(0, transform[3])
        self.effect(p, rect, state, phase, now, behind=True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(23, 33, 43, 25))
        if state != 'drag':
            p.drawEllipse(QRectF(center.x()-n*.33, footing-5, n*.66, 10))
        fade = min(1, (now-self.transition_start)/.15)
        if getattr(self,'last_frame',None) and fade < 1 and state != 'drag':
            p.setOpacity(1-fade)
            p.drawPixmap(rect, self.last_frame, QRectF(self.last_frame.rect()))
            p.setOpacity(fade)
        p.drawPixmap(rect, frame, QRectF(frame.rect()))
        p.setOpacity(1.)
        action = self.behavior.action
        egg_id = action.egg['id'] if action and action.egg else ''
        if self.render_pose == 'read':
            paint_page(p, rect, self.behavior.character, page_phase(state,t,egg_id,self.reduced))
        self.effect(p, rect, state, phase, now, behind=False)
        p.restore()
        self.paint_labels(p, now, rect)
        p.end()
        self.rendered_image = image
        display = QPainter(self)
        display.drawImage(QPoint(0, 0), image)
        display.end()
        region = alpha_region(image, self.size())
        self.input_region = region
        # An empty QWidget mask means "remove mask" (a full input rectangle).
        # A fully transparent frame instead gets a region outside the widget.
        applied = region if not region.isEmpty() else QRegion(-1, -1, 1, 1)
        if applied != self._applied_region:
            self._applied_region = applied
            # The offscreen test plugin has no native input surface or masks.
            if QGuiApplication.platformName() != 'offscreen':
                self.setMask(applied)

    def prop(self, p, name, x, y, size):
        pic = bitmap(BUNDLE/'assets'/'props'/f'{name}.png')
        p.drawPixmap(QRectF(x-size/2, y-size/2, size,size), pic, QRectF(pic.rect()))

    def effect(self, p, r, state, phase, now, behind):
        cid = self.behavior.character
        e = self.behavior.environment
        n = self.size_dip
        fixed = self.outfit()
        hat = fixed.get('hat', '')
        locked = fixed.get('lock', False)
        mode = self.settings['behavior']
        x = lambda value: r.x()+value*r.width()
        y = lambda value: r.y()+value*r.height()
        (hx,hy),(ax,ay) = anchors(cid,getattr(self,'render_pose','idle'))
        if behind:
            if mode['weather_accessories_enabled'] and e and e.available:
                if e.category in RAIN:
                    self.prop(p,'umbrella',x(ax+.16),y(max(.28,ay-.19)),n*.58)
                elif e.night is True:
                    self.prop(p,'moon',x(.85),y(.17),n*.30)
                elif e.category == 'clear' and e.night is False:
                    self.prop(p,'sun',x(.85),y(.20),n*.29)
                elif e.category in ('cloudy','fog'):
                    p.setOpacity(.30 if e.category == 'fog' else .5)
                    self.prop(p,'rain_cloud',x(.82),y(.23),n*.34)
                    p.setOpacity(1)
            return
        if not locked and not hat:
            if state == 'celebrate' or self.theme == 'party':
                hat = 'party_hat'
            elif state == 'sleep' or self.period == 'night':
                hat = 'sleep_cap'
            elif self.theme == 'autumn':
                hat = 'autumn_leaf'
            elif self.theme == 'winter':
                hat = 'snowflake'
            elif self.theme == 'spring':
                hat = 'spring'
            elif self.theme == 'summer':
                hat = 'sun'
        if hat and hat != 'none':
            if hat == 'growth_star':
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor('#edbd5e'))
                self.star(p,x(hx-.10),y(hy+.21),n*.045)
            elif hat == 'spring':
                self.flower(p,x(hx-.11),y(hy-.10),n*.09)
            else:
                head_y = hy-.15
                self.prop(p,hat,x(hx-.10),y(head_y),n*(.26 if hat.endswith('hat') or hat.endswith('cap') else .14))
        if mode['weather_accessories_enabled'] and e and e.available:
            if e.category in RAIN or e.category == 'snow':
                for i in range(3 if self.reduced else 8):
                    px = x(.69 + (i*37 % 23)/100)
                    py = y(.37+((0 if self.reduced else now*.54)+i*.137)%1*.49)
                    if e.category == 'snow':
                        self.prop(p,'snowflake',px,py,n*.09)
                    else:
                        p.setPen(QPen(QColor('#77a8d0'),max(1,n/115)))
                        p.drawLine(QPointF(px,py),QPointF(px-2,py+n*.035))
            if e.hot:
                self.small_effect(p,'fan',x(ax+.15),y(ay),n*.16, now%1)
            elif e.cold and cid in ('otter','dragon'):
                self.small_effect(p,'breath',x(ax+.08),y(ay-.16),n*.12, now%1)
            if state == 'weather' and e.category in RAIN and cid in ('penguin','otter'):
                self.small_effect(p,'puddle',x(.66),y(.88),n*.23,phase)
            if state == 'weather' and e.category == 'snow':
                if cid == 'penguin':
                    self.small_effect(p,'snowman',x(.86),y(.81),n*.21,phase)
                elif cid in ('otter','lumi'):
                    self.small_effect(p,'snowball',x(.71),y(.72 if cid=='otter' else .85),n*.19,phase)
                else:
                    self.small_effect(p,'breath',x(.73),y(.48),n*.13,phase)
        if state == 'easter_egg':
            effect = self.behavior.action.egg['id'].split('.')[1]
            elapsed = now-self.behavior.action.start
            if self.outfit().get('hide_cup') and effect in ('cup_cloud','rain_on_cup'):
                effect = 'breath' if effect=='cup_cloud' else 'puddle'
            points = {
                'ice_glide':(.52,.87),'paper_boat':(.71,.83),'star_nap':(.67,.65),
                'cup_cloud':(.60,.43),'precious_pebble':(.60,.48),'rain_on_cup':(.60,.43),
                'page_warmth':(.71,.56),'sleepy_puff':(.72,.50),'leaf_bookmark':(.72,.59),
                'little_aurora':(.75,.50),'tail_snowflake':(.32,.73),'book_nest':(.66,.76),
            }
            fx,fy = points.get(effect,(.76,.69))
            if effect == 'paper_boat':
                self.small_effect(p,'puddle',x(.73),y(.84),n*.24,phase)
                if .9 <= elapsed < 6.2:
                    progress = smooth((elapsed-2.3)/1.2)
                    bx = .77*(1-progress)+(.72+.04*max(0,elapsed-3.5)/2)*progress
                    by = .60*(1-progress)+.84*progress
                    self.small_effect(p,'boat_only',x(bx),y(by),n*.20,phase)
                    if elapsed < 3.5:
                        # Redraw the original foreground wing over the held boat.
                        p.save()
                        clip = QPainterPath()
                        clip.addEllipse(QRectF(x(.735),y(.555),r.width()*.080,r.height()*.13))
                        p.setClipPath(clip)
                        p.drawPixmap(r,self.frame,QRectF(self.frame.rect()))
                        p.restore()
            elif effect=='frost_pawprints' and self.footprints and self.facing == 1:
                for loc,start in self.footprints:
                    age = (now-start)/2.8
                    if age < 1:
                        point = loc-self.pos()
                        self.small_effect(p,'pawprint',point.x(),point.y(),n*.095,.10+age*.89)
            else:
                self.small_effect(p,effect,x(fx),y(fy),n*.24,phase)
        elif state in ('rest','bonus','celebrate') or (state == 'yawn' and cid == 'dragon'):
            self.small_effect(p,'breath' if state == 'yawn' else 'stars',x(.74),y(.40),n*.24,phase)

    @staticmethod
    def flower(p,x,y,s):
        p.setPen(Qt.PenStyle.NoPen)
        for a in range(5):
            p.setBrush(QColor('#f4b8b3'))
            da = a*math.tau/5
            p.drawEllipse(QPointF(x+math.cos(da)*s*.28,y+math.sin(da)*s*.28),s*.21,s*.21)
        p.setBrush(QColor('#f5d49a'))
        p.drawEllipse(QPointF(x,y),s*.21,s*.21)

    def small_effect(self, p, kind, x, y, s, phase):
        p.save()
        p.setOpacity(min(1, max(0, min(phase*7,(1-phase)*8))) if kind not in ('fan','breath') else .78)
        p.translate(x,y)
        p.scale(s,s)
        p.setPen(Qt.PenStyle.NoPen)
        if kind in ('ice_glide','puddle','paper_boat','rain_on_cup','boat_only'):
            p.setBrush(QColor(136,195,226,140))
            offset = .55 if kind in ('ice_glide','puddle') else .12
            if kind != 'boat_only':
                p.drawEllipse(QRectF(-.69,offset,1.31,.27))
            p.setPen(QPen(QColor('#d1edf2'),.027))
            for i in range(0 if kind == 'boat_only' else 3):
                p.drawArc(QRectF(-.5+i*.13,offset+.03+i*.015,.8-i*.15,.22),0,180*16)
            p.setPen(Qt.PenStyle.NoPen)
            if kind in ('paper_boat','boat_only'):
                x1 = 0 if kind == 'boat_only' else (phase-.5)*.72
                p.setBrush(QColor('#fdf0ce'))
                p.drawPolygon(QPolygonF([QPointF(x1-.34,.11),QPointF(x1+.36,.11),
                                         QPointF(x1+.17,.28),QPointF(x1-.21,.26)]))
                p.drawPolygon(QPolygonF([QPointF(x1-.14,.10),QPointF(x1,.10),QPointF(x1,-.22)]))
        if kind in ('star_nap','page_warmth','stars','wing_shelter','book_nest','little_aurora'):
            if kind == 'little_aurora':
                gradient = QLinearGradient(-1.4,-1.9,1,-.5)
                gradient.setColorAt(0,QColor(122,107,186,25))
                gradient.setColorAt(.5,QColor(126,217,198,135))
                gradient.setColorAt(1,QColor(172,173,234,40))
                ribbon = QPainterPath(QPointF(-1.45,-1.01))
                ribbon.cubicTo(-.42,-2.25,.05,-.67,.81,-1.9)
                ribbon.cubicTo(.30,-.64,-.58,-1.78,-1.43,-.90)
                p.fillPath(ribbon,QBrush(gradient))
            p.setBrush(QColor('#efc978'))
            for i in range(4):
                xx, yy = -.70+i*.39, -.58-i%2*.27 - phase*.28
                self.star(p,xx,yy,.13 if i%2 else .09)
        if kind in ('cup_cloud','page_warmth','breath'):
            p.setBrush(QColor(210,226,231,150))
            for i in range(5):
                p.drawEllipse(QPointF((i*.12-.24)+phase*.3,-i*.18-phase*.49),
                              .12+i*.035,.071+i*.024)
        if kind == 'sleepy_puff':
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(193,218,226,155),.08))
            p.drawEllipse(QPointF(.12+phase*.41,-.16-phase*.61),.16+phase*.19,.12+phase*.11)
            p.setPen(Qt.PenStyle.NoPen)
        if kind == 'rain_on_cup':
            p.setPen(QPen(QColor('#87b6d4'),.035))
            for i in range(4):
                q = (phase*3+i*.30)%1
                p.drawLine(QPointF(i*.12-.19,-.92+q*.90),QPointF(i*.12-.23,-.82+q*.90))
            p.setPen(Qt.PenStyle.NoPen)
        if kind == 'precious_pebble':
            p.setBrush(QColor('#8ea6a5'))
            p.drawEllipse(QRectF(-.21,-.23-.25*math.sin(phase*math.pi),.36,.24))
            p.setBrush(QColor('#c0d5ce'))
            p.drawEllipse(QRectF(-.16,-.21-.25*math.sin(phase*math.pi),.15,.055))
        if kind in ('snowman','snowball','tail_snowflake','frost_pawprints','pawprint'):
            p.setBrush(QColor('#eaf5fa'))
            if kind == 'snowman':
                p.drawEllipse(QPointF(0,.24),.29,.28)
                if phase > .40:
                    p.drawEllipse(QPointF(0,-.15),.20,.19)
                    p.setBrush(QColor('#516a7a'))
                    for dx in (-.06,.06):
                        p.drawEllipse(QPointF(dx,-.18),.024,.024)
            elif kind=='snowball':
                p.drawEllipse(QPointF(-.15+phase*.50,.19-.48*math.sin(phase*math.pi)),.28,.25)
            elif kind in ('frost_pawprints','pawprint'):
                for i in range(1 if kind=='pawprint' else 3):
                    xx,yy = -.65+i*.44,.44+(.17 if i%2 else 0)
                    p.drawEllipse(QPointF(xx,yy),.13,.095)
                    for toe in (-1,0,1):
                        p.drawEllipse(QPointF(xx+toe*.09,yy-.13),.037,.04)
            else:
                self.prop(p,'snowflake',-.33-phase*.53,-.32+phase*.54,.53)
        if kind == 'leaf_bookmark':
            self.prop(p,'autumn_leaf',-.2-phase*.4,-.55+phase*.8,.65)
        if kind in ('scarf_gust','fan'):
            p.setPen(QPen(QColor(136,177,189,155),.035))
            for i in range(3):
                p.drawArc(QRectF(-1.18+i*.12,-.64+i*.17,1.55,.65),25*16,125*16)
        p.restore()

    @staticmethod
    def star(p,x,y,s):
        p.drawPolygon(QPolygonF([QPointF(x,y-s),QPointF(x+s*.24,y-s*.23),QPointF(x+s,y),
                                 QPointF(x+s*.24,y+s*.23),QPointF(x,y+s),QPointF(x-s*.24,y+s*.23),
                                 QPointF(x-s,y),QPointF(x-s*.24,y-s*.23)]))

    def paint_labels(self,p,now,rect):
        text = self.focus_text if self.settings['focus_capsule'] and self.focus_text else self.weather_text
        p.setFont(QFont('Microsoft YaHei UI', 9))
        self.capsule = QRectF()
        if text and (self.settings['weather_capsule'] or self.focus_text):
            system = (Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignVCenter)
            w = min(self.width()-16,p.fontMetrics().horizontalAdvance(text)+24)
            box = QRectF((self.width()-w)/2,self.height()-21,w,20)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(246,249,253,237))
            p.drawRoundedRect(box,10,10)
            p.setPen(QColor('#25445a'))
            p.drawText(box,system,p.fontMetrics().elidedText(text,Qt.TextElideMode.ElideRight,int(w-12)))
            if not self.focus_text:
                self.capsule = box
        self.close_rect = QRectF()
        if self.cursor and self.body.adjusted(-18,-24,18,0).contains(QPointF(self.cursor)) and not self.dragging:
            box = QRectF(rect.right()-24,max(6,rect.top()+10),21,21)
            self.close_rect = box
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(244,249,249,235))
            p.drawEllipse(box)
            p.setPen(QPen(QColor('#476374'),1.5))
            p.drawLine(box.center()+QPointF(-3,-3),box.center()+QPointF(3,3))
            p.drawLine(box.center()+QPointF(3,-3),box.center()+QPointF(-3,3))
        action = self.behavior.action
        msg = self.bubble_text if self.bubble_until > now else ''
        if action and action.egg and action.manual:
            msg = '彩蛋预览 · ' + action.egg['title']
            if action.egg['id']=='lumi.little_aurora':
                msg += '（幻想）'
        self.bubble_rect = QRectF()
        self.bubble_close_rect = QRectF()
        if msg:
            msg = ' '.join(msg.split())
            metrics = p.fontMetrics()
            dismissible = bool(self.bubble_text and self.bubble_until > now and not (action and action.egg and action.manual))
            extra = 23 if dismissible else 0
            w = min(self.width()-12,metrics.horizontalAdvance(msg)+22+extra)
            available = int(w-16-extra)
            first = ''
            for character in msg:
                if metrics.horizontalAdvance(first+character) > available:
                    break
                first += character
            rest = msg[len(first):]
            msg = first + ('\n' + metrics.elidedText(rest,Qt.TextElideMode.ElideRight,available) if rest else '')
            box = QRectF((self.width()-w)/2,5,w,2*metrics.height()+8 if rest else metrics.height()+10)
            self.bubble_rect = box
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(249,247,235,244))
            p.drawRoundedRect(box,12,12)
            p.setPen(QColor('#3d4d54'))
            p.drawText(box.adjusted(8,3,-8-extra,-3),Qt.AlignmentFlag.AlignCenter,msg)
            if dismissible:
                close = QRectF(box.right()-22,box.center().y()-9,18,18)
                self.bubble_close_rect = close
                p.setPen(QPen(QColor('#677477'),1.3))
                p.drawLine(close.center()+QPointF(-3,-3),close.center()+QPointF(3,3))
                p.drawLine(close.center()+QPointF(3,-3),close.center()+QPointF(-3,3))


IMAGE_CACHE = {}


def frame_image(key, frame):
    if key not in IMAGE_CACHE:
        if len(IMAGE_CACHE) >= 4:
            IMAGE_CACHE.pop(next(iter(IMAGE_CACHE)))
        IMAGE_CACHE[key] = frame.toImage()
    return IMAGE_CACHE[key]

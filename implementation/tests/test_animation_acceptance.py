"""Specific scheduling and original-art rendering contracts; not an art sign-off."""
import os
from dataclasses import replace
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from lumi_friends.animation import FACE, anchors, localized_blink, page_phase, paint_page
from lumi_friends.behavior import AUTO_GAP, Behavior, CHARACTERS, EGGS
from lumi_friends.data import BUNDLE, default_settings
from lumi_friends.pet import Pet, bitmap
from lumi_friends.weather import Environment


class Clock:
    def __init__(self):
        self.value = 2000.
    def __call__(self):
        return self.value


class Certain:
    wanted = ''
    def uniform(self, low, high):
        return low
    def random(self):
        return 0.
    def choice(self, values):
        return next((value for value in values if isinstance(value, dict) and value.get('id') == self.wanted), values[0])
    def choices(self, values, weights):
        return [values[0]]


class AnimationAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def make_behavior(self, role='penguin'):
        clock, rng, found = Clock(), Certain(), []
        behavior = Behavior(role, default_settings(), found.append, rng, clock)
        return behavior, clock, rng, found

    def test_16_natural_rules_preview_completion_and_drag_preemption(self):
        self.assertEqual(len(EGGS), 16)
        for egg_id, egg in EGGS.items():
            with self.subTest(egg=egg_id):
                b, clock, rng, found = self.make_behavior(egg['character_id'])
                rng.wanted = egg_id
                b.visible_start = 0
                b.pet_times.extend([clock.value]*3)
                category = 'rain' if egg_id.endswith(('paper_boat','rain_on_cup')) else 'snow'
                b.environment = Environment(available=True, current=True, category=category,
                                            wind=9, temperature=-5, windy=True, cold=True)
                b.offer(egg['natural_trigger']['events'][0], 'night')
                self.assertIsNotNone(b.pending)
                self.assertEqual(b.pending[0]['id'], egg_id)
                b.tick('night')
                self.assertEqual(found[0]['id'], egg_id)
                self.assertFalse(b.action.manual)
                b.start_drag()
                self.assertEqual(b.action.name, 'drag')
                self.assertIsNone(b.pending)
                b.drop()
                clock.value += .5
                b.tick('day')
                b.focus = True
                self.assertTrue(b.preview(egg_id))
                self.assertTrue(b.action.manual)
                clock.value = b.action.end+.01
                b.tick('day')
                self.assertIsNone(b.action)
                self.assertTrue(b.focus)

    def test_entering_modes_cancels_old_automatic_actions_and_pending_work(self):
        for mode in ('focus', 'sleep', 'quiet', 'menu', 'paused'):
            for action in ('walk', 'weather', 'easter_egg'):
                with self.subTest(mode=mode, action=action):
                    b, clock, _, _ = self.make_behavior()
                    b.play(action, duration=8)
                    b.pending = (EGGS['penguin.paper_boat'], clock.value+10)
                    setattr(b, mode, True)
                    b.tick('day')
                    self.assertIsNone(b.action)
                    self.assertIsNone(b.pending)
        b, clock, _, _ = self.make_behavior()
        b.menu = True
        b.start_drag()
        b.drop()
        self.assertEqual(b.action.name, 'drop', 'A visible menu must not swallow explicit drop feedback')

    def test_same_priority_auto_keeps_current_but_manual_preview_can_replace(self):
        b, _, _, _ = self.make_behavior()
        self.assertTrue(b.play('stretch'))
        original = b.action
        self.assertFalse(b.play('yawn'))
        self.assertIs(b.action, original)
        self.assertTrue(b.preview('penguin.paper_boat'))
        self.assertTrue(b.action.manual)

    def test_no_catchup_after_hidden_or_mode_resume_and_twenty_second_gap(self):
        b, clock, _, _ = self.make_behavior()
        b.set_visible(False)
        clock.value += 7200
        b.set_visible(True)
        b.tick('day')
        self.assertIsNone(b.action)
        self.assertTrue(all(at > clock.value for at in b.next_action.values()))
        b.next_action = {'walk': clock.value-1, 'stretch': clock.value-1, 'yawn': clock.value-1}
        b.last_auto = clock.value
        clock.value += AUTO_GAP-.01
        b.tick('day')
        self.assertIsNone(b.action)
        clock.value += .02
        b.tick('day')
        self.assertIsNotNone(b.action)
        old_end = b.action.end
        clock.value = old_end+.01
        b.tick('day')
        self.assertIsNone(b.action)
        self.assertGreater(b.next_action['walk'], old_end)
        self.assertGreaterEqual(AUTO_GAP, 20)

    def test_hidden_weather_conditions_and_old_interactions_do_not_trigger(self):
        b, clock, _, _ = self.make_behavior('otter')
        b.pet_times.extend([clock.value-11]*3)
        self.assertEqual(b.context('day', 'pet_interaction_completed')['interaction.pet_count_last_10s'], 0)
        for unavailable in (Environment(), Environment(available=True, current=False, category='rain')):
            b.environment = unavailable
            b.offer('weather_became_current', 'day')
            self.assertIsNone(b.pending)

    def test_blink_changes_only_original_face_region_for_all_roles(self):
        for role, manifest in CHARACTERS.items():
            with self.subTest(role=role):
                base = bitmap(BUNDLE/manifest['poses']['idle']['file'])
                closed = bitmap(BUNDLE/manifest['poses']['blink']['file'])
                image = localized_blink(base, closed, role).toImage().convertToFormat(QImage.Format.Format_RGBA8888)
                original = base.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
                before, after = bytes(original.bits()), bytes(image.bits())
                self.assertNotEqual(before, after)
                _, y, _, h = FACE[role]
                row = image.bytesPerLine()
                top, bottom = max(0,int(y*image.height())-2), min(image.height(),int((y+h)*image.height())+2)
                self.assertEqual(before[:top*row], after[:top*row])
                self.assertEqual(before[bottom*row:], after[bottom*row:])

    def test_reading_page_uses_all_original_book_positions_and_reduced_motion(self):
        for role in CHARACTERS:
            image = QImage(768,768,QImage.Format.Format_RGBA8888)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            paint_page(painter, QRectF(0,0,768,768), role, .5)
            painter.end()
            self.assertTrue(any(bytes(image.bits())[3::4]))
            self.assertNotEqual(anchors(role,'read'),anchors(role,'sleep'))
        self.assertIsNone(page_phase('read',23.9))
        self.assertAlmostEqual(page_phase('read',24.7),.5)
        self.assertIsNone(page_phase('read',24.7,reduced=True))
        self.assertIsNotNone(page_phase('easter_egg',3.0,'dragon.page_warmth'))

    def test_unknown_daylight_does_not_draw_sun_or_moon(self):
        b, _, _, _ = self.make_behavior()
        pet = Pet(b,b.settings)
        b.environment = Environment(available=True,current=True,category='clear',night=None)
        props=[]
        pet.prop=lambda painter,name,*args:props.append(name)
        canvas=QImage(400,400,QImage.Format.Format_RGBA8888)
        painter=QPainter(canvas)
        pet.effect(painter,QRectF(0,0,384,384),'idle',0,0,True)
        self.assertNotIn('sun',props)
        self.assertNotIn('moon',props)
        b.environment=replace(b.environment,night=False)
        pet.effect(painter,QRectF(0,0,384,384),'idle',0,0,True)
        self.assertIn('sun',props)
        b.environment=replace(b.environment,night=True)
        pet.effect(painter,QRectF(0,0,384,384),'idle',0,0,True)
        self.assertIn('moon',props)
        painter.end()
        pet.close()


if __name__ == '__main__':
    unittest.main()

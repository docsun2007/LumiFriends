"""Rendered-alpha input shape contracts, separate from native cross-process proof."""
import math
import os
import time
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from lumi_friends.behavior import Behavior
from lumi_friends.data import default_settings
from lumi_friends.pet import Pet, alpha_region
from lumi_friends.weather import Environment


class PetInputRegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_fully_transparent_pixels_are_holes_but_all_visible_alpha_is_kept(self):
        image = QImage(120,80,QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        for x, alpha in ((10,1),(20,25),(30,127),(40,255)):
            image.setPixelColor(x,20,QColor(80,110,140,alpha))
        region = alpha_region(image,image.size())
        for x in (10,20,30,40):
            self.assertTrue(region.contains(QPoint(x,20)))
        for point in (QPoint(0,0),QPoint(15,20),QPoint(30,21),QPoint(119,79)):
            self.assertFalse(region.contains(point))
        image.fill(0)
        self.assertTrue(alpha_region(image,image.size()).isEmpty())

    def test_dpr_coverage_preserves_faint_pixel_and_internal_hole_in_logical_coordinates(self):
        for ratio in (1,1.25,1.5,2):
            with self.subTest(dpr=ratio):
                image=QImage(math.ceil(100*ratio),math.ceil(80*ratio),
                             QImage.Format.Format_ARGB32_Premultiplied)
                image.fill(0)
                p=QPainter(image)
                p.fillRect(QRect(round(20*ratio),round(10*ratio),round(40*ratio),round(40*ratio)),QColor(40,80,120,25))
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
                p.fillRect(QRect(round(30*ratio),round(20*ratio),round(20*ratio),round(20*ratio)),Qt.GlobalColor.transparent)
                p.end()
                image.setPixelColor(round(75*ratio),round(65*ratio),QColor(80,100,120,1))
                image.setDevicePixelRatio(ratio)
                region=alpha_region(image,QSize(100,80))
                self.assertTrue(region.contains(QPoint(25,15)))
                self.assertTrue(region.contains(QPoint(75,65)))
                self.assertFalse(region.contains(QPoint(40,30)))
                self.assertFalse(region.contains(QPoint(90,70)))
                self.assertLessEqual(region.boundingRect().right(),77)
                self.assertLessEqual(region.boundingRect().bottom(),67)

    def test_actual_final_canvas_keeps_weather_shadow_labels_and_bubble_controls(self):
        for role in ('penguin','otter','dragon','lumi'):
            with self.subTest(role=role):
                settings=default_settings()
                behavior=Behavior(role,settings,lambda egg:None)
                behavior.environment=Environment(available=True,current=True,category='rain',night=False)
                pet=Pet(behavior,settings)
                try:
                    pet.bubble_text='气泡与关闭按钮应保留，透明空白应穿透。'
                    pet.bubble_until=time.monotonic()+100
                    pet.weather_text='青岛 · 12 °C · 雨'
                    canvas=QImage(pet.size(),QImage.Format.Format_ARGB32_Premultiplied)
                    canvas.fill(0)
                    pet.render(canvas)
                    rendered=pet.rendered_image
                    region=pet.input_region
                    self.assertFalse(region.contains(QPoint(0,0)))
                    self.assertTrue(region.contains(pet.bubble_rect.center().toPoint()))
                    self.assertTrue(region.contains(pet.bubble_close_rect.center().toPoint()))
                    self.assertTrue(region.contains(pet.capsule.center().toPoint()))
                    seen_body=seen_faint=seen_outside_body=False
                    for y in range(0,rendered.height(),2):
                        for x in range(0,rendered.width(),2):
                            alpha=rendered.pixelColor(x,y).alpha()
                            self.assertEqual(region.contains(QPoint(x,y)),alpha>0)
                            if alpha:
                                seen_faint |= alpha<128
                                seen_body |= pet.hit_body(QPoint(x,y))
                                seen_outside_body |= not pet.body.contains(QPoint(x,y))
                    self.assertTrue(seen_body and seen_faint and seen_outside_body)
                finally:
                    pet.timer.stop()
                    pet.hide()


if __name__=='__main__':
    unittest.main()

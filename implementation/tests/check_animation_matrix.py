"""Deterministic source-Qt recordings, explicitly not native Windows art approval."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from lumi_friends.behavior import Action, Behavior, CHARACTERS, EGGS
from lumi_friends.data import default_settings
from lumi_friends.pet import Pet
from lumi_friends.weather import Environment


class Clock:
    value = 1000.
    def __call__(self):
        return self.value


def rendered(pet, title, elapsed):
    canvas = QImage(640, 420, QImage.Format.Format_RGB888)
    canvas.fill(QColor('#e7ecf0'))
    painter = QPainter(canvas)
    painter.setPen(QColor('#243a47'))
    painter.setFont(QFont('Sans Serif', 12))
    painter.drawText(QRectF(20, 8, 600, 28), Qt.AlignmentFlag.AlignCenter, title)
    painter.setFont(QFont('Sans Serif', 9))
    painter.drawText(QRectF(20, 37, 600, 24), Qt.AlignmentFlag.AlignCenter,
                     f'源码 Qt 确定性采样 · {elapsed:.2f}s · 非原生 Windows 验收')
    pet.render(painter, QPoint((640-pet.width())//2, 76))
    painter.end()
    return canvas


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, default=Path('reports/v1.1.1/animation'))
    parser.add_argument('--fps', type=int, default=20)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    clock = Clock()
    settings = default_settings()
    settings['behavior']['automatic_walk'] = False
    behavior = Behavior('penguin', settings, lambda egg: None, now=clock)
    pet = Pet(behavior, settings)
    pet.timer.stop()
    pet._wall = clock.value
    records = []
    command = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pixel_format', 'rgb24',
               '-video_size', '640x420', '-framerate', str(args.fps), '-i', '-', '-an',
               '-c:v', 'libx264', '-crf', '23', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
               str(args.evidence/'all-16-easter-eggs.mp4')]
    video = subprocess.Popen(command, stdin=subprocess.PIPE)
    try:
        with patch('lumi_friends.pet.time.monotonic', clock):
            for egg_id, egg in EGGS.items():
                behavior.swap(egg['character_id'])
                behavior.preview_at = -10000
                behavior.action = None
                clock.value += 50
                origin = clock.value
                behavior.next_action = {name: float('inf') for name in behavior.next_action}
                behavior.next_idle = float('inf')
                assert behavior.preview(egg_id)
                duration = egg['duration_ms']/1000
                hashes = set()
                for index in range(round((duration+.5)*args.fps)):
                    elapsed = index/args.fps
                    clock.value = origin+elapsed
                    behavior.tick('day', False)
                    frame = rendered(pet, f'{egg_id} · {egg["title"]}', elapsed)
                    raw = bytes(frame.bits())
                    video.stdin.write(raw)
                    if index % max(1,args.fps//4) == 0:
                        visual = frame.copy(0,70,640,350)
                        hashes.add(hashlib.sha256(bytes(visual.bits())).hexdigest())
                    for stage, cue in enumerate(egg['sequence']):
                        if index == round(cue['at_ms']/1000*args.fps):
                            frame.save(str(args.evidence/f'{egg_id}-{stage}.png'))
                assert behavior.action is None
                records.append(dict(id=egg_id, duration_seconds=duration, unique_sampled_frames=len(hashes),
                                    deterministic_render='PASS', natural_art_acceptance='NOT_RUN'))
            weather_rows = [('clear', dict(category='clear', night=False)),
                            ('rain', dict(category='rain', night=False)),
                            ('snow', dict(category='snow', night=False)),
                            ('wind', dict(category='cloudy', night=False, windy=True, wind=10)),
                            ('night', dict(category='clear', night=True)),
                            ('cold', dict(category='cloudy', night=False, cold=True, temperature=0)),
                            ('hot', dict(category='clear', night=False, hot=True, temperature=33))]
            # Actual weather-pose selection and accessory composition; no HTTP data is fabricated.
            for role in CHARACTERS:
                behavior.swap(role)
                behavior.focus = False
                for name, attributes in weather_rows:
                    behavior.action = None
                    behavior.environment = Environment(available=True, current=True, **attributes)
                    clock.value += 30
                    assert behavior.play('weather', duration=4)
                    clock.value += 2
                    rendered(pet, f'{role} · {name} · 注入天气状态', 2)
                    clock.value += .2  # Commit the incoming pose before the evidence frame.
                    rendered(pet,f'{role} · {name} · 注入天气状态',2.2).save(
                        str(args.evidence/f'weather-{role}-{name}.png'))
                behavior.action = None
                behavior.focus = True
                behavior.environment = Environment(available=True, current=True, category='rain', night=False)
                clock.value += 30
                rendered(pet,f'{role} · 雨天专注阅读保持',0)
                clock.value += .2
                state, *_ = pet.sprites(clock.value)
                assert state == 'read'
                rendered(pet,f'{role} · 雨天专注阅读保持',.2).save(
                    str(args.evidence/f'focus-{role}-rain.png'))
                behavior.focus = False
                behavior.environment = Environment()
                # The 80/120/160 DIP pose grid establishes recognizable original art,
                # not motion quality, DPI scaling, or native input-region correctness.
                grid = QImage(640*3, 420*4, QImage.Format.Format_RGB888)
                grid.fill(QColor('#e7ecf0'))
                for column, size in enumerate((80,120,160)):
                    settings['character']['visible_height_dip'] = size
                    pet.set_size()
                    for row, pose in enumerate(('idle','read','sleep','drag')):
                        behavior.action = None
                        behavior.focus, behavior.sleep = pose == 'read', pose == 'sleep'
                        if pose == 'drag':
                            assert behavior.play('drag', duration=10)
                        clock.value += 1
                        rendered(pet,f'{role} · {size} DIP · {pose}',0)
                        clock.value += .2
                        frame = rendered(pet,f'{role} · {size} DIP · {pose}',.2)
                        gp = QPainter(grid)
                        gp.drawImage(column*640,row*420,frame)
                        gp.end()
                grid.save(str(args.evidence/f'sizes-{role}.png'))
                behavior.action = None
                behavior.focus = behavior.sleep = False
            settings['character']['visible_height_dip'] = 160
            pet.set_size()
            # Twenty swaps sample rendered source frames without replacing real UI checks.
            for index in range(20):
                role = list(CHARACTERS)[index%4]
                behavior.swap(role)
                clock.value += 2
                rendered(pet,f'角色切换 {index+1} · {role}',0)
                clock.value += .2
                state, frame, *_ = pet.sprites(clock.value)
                assert not frame.isNull() and behavior.character == role
                assert behavior.environment == Environment()
            contact = QImage(280*7, 290*4, QImage.Format.Format_RGB888)
            contact.fill(QColor('#e7ecf0'))
            cp = QPainter(contact)
            cp.setPen(QColor('#243a47'))
            cp.setFont(QFont('Sans Serif', 10))
            for row, role in enumerate(CHARACTERS):
                for column, (name, _) in enumerate(weather_rows):
                    frame = QImage(str(args.evidence/f'weather-{role}-{name}.png'))
                    cp.drawImage(QRectF(column*280,row*290+25,280,260), frame, QRectF(180,150,280,260))
                    cp.drawText(QRectF(column*280,row*290,280,25), Qt.AlignmentFlag.AlignCenter,
                                f'{role} / {name} (injected)')
            cp.end()
            contact.save(str(args.evidence/'weather-matrix-28.png'))
    finally:
        video.stdin.close()
        assert video.wait() == 0
        pet.close()
    result = dict(status='PASS', qt_platform=app.platformName(), fps=args.fps,
                  source_render_only=True, native_windows_validation=False,
                  weather_combinations=28, focus_reading_combinations=4,
                  size_pose_combinations=48, source_role_swaps=20, eggs=records,
                  remaining_art_work=['纸船抓握仍为原翅局部遮挡，未补全抓握逐帧',
                                      '小龙页角已有局部翻卷，护书翅膀与合书仍未完整拆层',
                                      'Lumi围尾仍以原睡姿和淡化过渡，未完成自然尾部绕身',
                                      '四角色全天气全动作锚点仍需原生连续美术验收'])
    (args.evidence/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(status='PASS', eggs=len(records), weather_combinations=28,
                         focus_reading_combinations=4, size_pose_combinations=48,
                         source_role_swaps=20)))


if __name__ == '__main__':
    main()

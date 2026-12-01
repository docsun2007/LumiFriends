"""Quiet user-controlled notification chime on Windows."""
import math
import os
import struct
import wave

if os.name == 'nt':
    import winsound


class Chime:
    def __init__(self, directory):
        self.path = directory / 'notification.wav'
        self.volume = None

    def play(self, volume):
        if os.name != 'nt' or volume <= 0:
            return
        if self.volume != volume or not self.path.exists():
            samples = []
            for step in range(2200):
                t = step / 16000
                gain = min(1, step/120) * (1-step/2200)**2
                samples.append(round(4600*volume*gain*(math.sin(t*math.tau*640)+.27*math.sin(t*math.tau*960))))
            with wave.open(str(self.path), 'wb') as sound:
                sound.setparams((1,2,16000,0,'NONE','not compressed'))
                sound.writeframes(struct.pack('<2200h',*samples))
            self.volume = volume
        try:
            winsound.PlaySound(str(self.path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except RuntimeError:
            pass

    def stop(self):
        if os.name == 'nt':
            winsound.PlaySound(None, 0)

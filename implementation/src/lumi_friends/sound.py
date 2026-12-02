"""Quiet user-controlled notification chime on Windows."""
import math
import os
import struct
import wave

try:
    import winsound
except ImportError:
    winsound = None


class Chime:
    def __init__(self, directory):
        self.path = directory / 'notification.wav'
        self.volume = None

    def play(self, volume):
        if os.name != 'nt' or winsound is None:
            return
        try:
            volume = float(volume)
            if not math.isfinite(volume):
                volume = 0.
            volume = max(0.,min(1.,volume))
            if volume == 0:
                self.stop()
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
            winsound.PlaySound(str(self.path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except (OSError,RuntimeError,TypeError,ValueError,wave.Error,struct.error):
            pass

    def stop(self):
        if os.name == 'nt' and winsound is not None:
            try:
                winsound.PlaySound(None, 0)
            except (OSError,RuntimeError):
                pass

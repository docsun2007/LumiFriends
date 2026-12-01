"""Copy the license notices included in the exact installed package versions."""
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
import re

PACKAGES = (
    'PySide6-Essentials','shiboken6','psutil','tzdata','PyAudioWPatch',
    'winrt-runtime','winrt-Windows.Media.Control','winrt-Windows.Foundation',
    'winrt-Windows.Storage.Streams','winrt-Windows.Media','typing_extensions',
    'PyInstaller','pyinstaller-hooks-contrib','Pillow',
)
root = Path(__file__).resolve().parents[1]/'licenses'
root.mkdir(exist_ok=True)
for package in PACKAGES:
    try:
        dist = distribution(package)
    except PackageNotFoundError:
        continue
    for path in dist.files or ():
        if not re.search(r'(^|/)(COPYING|LICENSE|NOTICE|AUTHORS)([./_-]|$)|/licenses/',str(path),re.I):
            continue
        source = dist.locate_file(path)
        if source.is_file():
            name = package+'-'+str(path).replace('/','_').replace('\\','_')
            (root/name).write_bytes(source.read_bytes())

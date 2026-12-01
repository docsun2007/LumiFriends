from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

project = Path(SPECPATH).parent
handoff = project.parent
assets = handoff / 'assets'
resources = []
for folder in ('characters','icons','props'):
    for path in sorted((assets/folder).rglob('*')):
        if path.is_file() and not path.name.endswith('_source.png'):
            resources.append((str(path), str(path.parent.relative_to(handoff))))
for name in ('app_defaults','behavior_catalog','character_manifest','easter_eggs',
             'props_manifest','weather_rules','weather_test_fixtures'):
    resources.append((str(handoff/'config'/f'{name}.json'),'config'))
resources.append((str(project/'runtime_art'),'runtime_art'))
resources += collect_data_files('tzdata')
resources += [(str(p), 'licenses') for p in sorted((project/'licenses').glob('*')) if p.is_file()]

a = Analysis(
    [str(project/'src'/'launch_lumi.py')],
    pathex=[str(project/'src')], binaries=[], datas=resources,
    hiddenimports=['winrt.windows.foundation','winrt.windows.media',
                   'winrt.windows.storage.streams','winrt.windows.media.control',
                   'winrt.windows.foundation.collections','winrt.windows.system',
                   'winrt.windows.graphics','winrt.windows.applicationmodel','pyaudiowpatch'],
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['tkinter','PySide6.QtQml','PySide6.QtQuick','PySide6.QtWebEngineCore',
              'PySide6.QtMultimedia','PIL'], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name='LumiFriends', debug=False,
    bootloader_ignore_signals=False, strip=False, upx=False, console=False,
    disable_windowed_traceback=False, icon=str(assets/'icons'/'app.ico'),
    version=str(project/'packaging'/'version_info.txt'),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='LumiFriends')

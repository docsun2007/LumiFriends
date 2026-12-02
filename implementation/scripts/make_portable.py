"""Archive the frozen release without a development interpreter or tooling."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

project = Path(__file__).resolve().parents[1]
root = project/'dist'
source = root/'LumiFriends'
if not (source/'LumiFriends.exe').is_file():
    raise SystemExit('Missing frozen Windows launch entry')
with ZipFile(root/'LumiFriends-Portable-1.1.2-win-x64.zip','w',ZIP_DEFLATED,compresslevel=6) as archive:
    for path in sorted(source.rglob('*')):
        if path.is_file():
            archive.write(path,path.relative_to(root))

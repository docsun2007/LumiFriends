"""Check Windows binary type and complete ZIP contents, then record hashes."""
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile

project = Path(__file__).resolve().parents[1]
dist = project/'dist'
exe = dist/'LumiFriends'/'LumiFriends.exe'
installer = dist/'LumiFriends-Setup-1.1.1.exe'
portable = dist/'LumiFriends-Portable-1.1.1-win-x64.zip'


def pe_machine(path):
    with path.open('rb') as stream:
        assert stream.read(2) == b'MZ', path
        stream.seek(0x3c)
        pointer, = struct.unpack('<I',stream.read(4))
        stream.seek(pointer)
        assert stream.read(4) == b'PE\0\0', path
        machine, = struct.unpack('<H',stream.read(2))
        assert machine == 0x8664, path
        return 'AMD64'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


binaries = {p.name:pe_machine(p) for p in (exe,installer)}
with ZipFile(portable) as archive:
    assert archive.testzip() is None
    names = set(archive.namelist())
    expected = {path.relative_to(dist).as_posix() for path in exe.parent.rglob('*') if path.is_file()}
    assert names == expected
    assert 'LumiFriends/_internal/PySide6/plugins/platforms/qwindows.dll' in names
    assert 'LumiFriends/_internal/python312.dll' in names
    assert hashlib.sha256(archive.read('LumiFriends/LumiFriends.exe')).hexdigest() == sha(exe)
results = dict(machine=binaries, files=len(names), artifacts={
    path.name:dict(bytes=path.stat().st_size,sha256=sha(path)) for path in (exe,portable,installer)
})
(project/'reports'/'distribution.json').write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')
print(json.dumps(results,indent=2))

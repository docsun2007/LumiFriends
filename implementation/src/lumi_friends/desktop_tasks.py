"""Small, local-only desktop tasks. Call create_file only after user confirmation.

No model response is interpreted as a filesystem command. The chat controller may
parse an explicit user request into a draft, then show its filename and contents.
"""
from dataclasses import dataclass
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
import re
import stat

from PySide6.QtCore import QStandardPaths


MAX_CONTENT_BYTES = 64 * 1024
ALLOWED_EXTENSIONS = frozenset(('.txt', '.md', '.csv', '.json'))
_RESERVED = re.compile(r'^(?:CON|PRN|AUX|NUL|CLOCK\$|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])$', re.I)
_INTENT = re.compile(
    r'^\s*(?:(?:请|麻烦|帮我|帮忙|请帮我|能不能|可以)\s*)*'
    r'(?:在|到)?\s*(?:我的)?桌面(?:上)?\s*'
    r'(?:(?:帮我|帮忙|请)\s*)?(?:新建|创建|建立|生成)\s*', re.I)
_CONTENT = re.compile(r'(?:[，,；;]\s*|\s+)(?:文件)?内容\s*(?:是|为|[:：])')
_NAME_PREFIX = re.compile(r'^(?:一[个份]\s*|个\s*)?(?:(?:文件\s*)?(?:名字为|名称为|名为|命名为|叫做|叫)\s*)?')
_QUOTES = {'"': '"', "'": "'", '“': '”', '‘': '’', '`': '`'}
HELP = '请写明文件名，例如：在桌面新建 旅行清单.txt，内容：带上雨伞。支持 txt、md、csv、json 文本文件。'


@dataclass(frozen=True)
class FileDraft:
    filename: str
    content: str = ''


def validate_draft(draft: FileDraft) -> FileDraft:
    """Validate without reading or modifying the filesystem."""
    if not isinstance(draft, FileDraft) or not isinstance(draft.filename, str) or not isinstance(draft.content, str):
        raise ValueError('文件名和内容需要是文字。')
    name = draft.filename
    if not name or name != name.strip() or name.endswith('.') or len(name.encode('utf-16-le')) // 2 > 180:
        raise ValueError('文件名不能为空、过长，或以空格、句点结尾。')
    if any(ord(c) < 32 or ord(c) == 127 or c in '<>:"/\\|?*' for c in name):
        raise ValueError('这里只能新建桌面上的单个文件，请勿在文件名中填写路径或特殊符号。')
    stem = name.split('.', 1)[0].rstrip(' .')
    if _RESERVED.fullmatch(stem) or name in ('.', '..'):
        raise ValueError('这个名称是 Windows 保留名称，请换一个文件名。')
    if Path(name).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError('当前支持新建 .txt、.md、.csv、.json 文本文件。')
    try:
        data = draft.content.encode('utf-8')
    except UnicodeError as error:
        raise ValueError('文件内容包含无法保存的字符。') from error
    if len(data) > MAX_CONTENT_BYTES:
        raise ValueError('文件内容最多为 64 KiB，请缩短内容。')
    if '\x00' in draft.content:
        raise ValueError('这里只支持文字内容，不能包含空字符。')
    return draft


def parse_desktop_request(text: str) -> FileDraft | None:
    """Parse explicit user intent; unrelated conversation returns None.

    Malformed explicit creation requests raise ValueError so callers can show a
    useful example. The result is a preview only and never creates a file.
    """
    if not isinstance(text, str):
        return None
    match = _INTENT.match(text)
    if not match:
        return None
    rest = text[match.end():]
    split = _CONTENT.search(rest)
    if split:
        filename, content = rest[:split.start()].strip(), rest[split.end():]
    else:
        filename, content = rest.strip(), ''
    filename = _NAME_PREFIX.sub('', filename, count=1).strip()
    filename = re.sub(r'\s*(?:的)?文件\s*[。！!]?$','', filename).strip()
    if filename and filename[0] in _QUOTES:
        end = _QUOTES[filename[0]]
        if len(filename) > 1 and filename[-1] == end:
            filename = filename[1:-1]
    if not filename or not Path(filename).suffix:
        raise ValueError(HELP)
    return validate_draft(FileDraft(filename, content))


def desktop_directory() -> Path:
    """Use the operating system's desktop location, including OneDrive redirects."""
    raw = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    if not raw:
        raise OSError('系统没有提供桌面目录，暂时无法创建文件。')
    return Path(raw).absolute()


def _check_directory(directory: Path) -> None:
    # A desktop redirect returned as a normal path is supported. Links/junctions
    # are rejected rather than followed into another filesystem location.
    for current in reversed((directory, *directory.parents)):
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise OSError('桌面目录包含链接或目录联接，不能安全地创建文件。')
        if not stat.S_ISDIR(info.st_mode):
            raise OSError('桌面位置不是可用的文件夹。')


def _open_posix(directory: Path, filename: str) -> int:
    """Walk directory handles without following symlinks, including parent races."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    handle = os.open(directory.anchor, flags)
    try:
        for segment in directory.parts[1:]:
            child = os.open(segment, flags, dir_fd=handle)
            os.close(handle)
            handle = child
        return os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                       0o600, dir_fd=handle)
    finally:
        os.close(handle)


@contextmanager
def _locked_windows_directory(directory: Path):
    """Pin every real directory until writing ends, refusing rename/reparse races.

    OPEN_REPARSE_POINT inspects the directory itself. Omitting FILE_SHARE_DELETE
    prevents its replacement while the next child and final file are opened.
    The first handle pins the drive/share root, so every following path lookup
    traverses only ancestors already checked and held open.
    """
    import ctypes as C
    from ctypes import wintypes as W
    kernel = C.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]
    create.restype = W.HANDLE
    inspect = kernel.GetFileInformationByHandleEx
    inspect.argtypes = [W.HANDLE, C.c_int, W.LPVOID, W.DWORD]
    inspect.restype = W.BOOL
    close = kernel.CloseHandle
    close.argtypes, close.restype = [W.HANDLE], W.BOOL
    class Attributes(C.Structure):
        _fields_ = [('flags', W.DWORD), ('tag', W.DWORD)]
    handles = []
    try:
        for current in reversed((directory, *directory.parents)):
            handle = create(str(current), 0x80, 0x1 | 0x2, None, 3,
                            0x02000000 | 0x00200000, None)
            if handle in (None, C.c_void_p(-1).value):
                raise OSError(C.get_last_error(), '无法安全锁定桌面目录，请稍后重试。')
            handles.append(handle)
            info = Attributes()
            if not inspect(handle, 9, C.byref(info), C.sizeof(info)):
                raise OSError(C.get_last_error(), '无法验证桌面目录。')
            if info.flags & 0x400 or not info.flags & 0x10:
                raise OSError('桌面目录包含链接或目录联接，不能安全地创建文件。')
        yield
    finally:
        for handle in reversed(handles):
            close(handle)


def create_file(draft: FileDraft, directory: Path | None = None) -> Path:
    """Create a confirmed UTF-8 draft exclusively; never replace an existing file.

    directory is an injection point for isolated tests. Product callers should
    omit it to use the OS desktop. No directory is created automatically.
    """
    validate_draft(draft)
    directory = Path(directory).absolute() if directory is not None else desktop_directory()
    _check_directory(directory)
    target = directory / draft.filename
    try:
        with ExitStack() as guard:
            if os.name == 'nt':
                guard.enter_context(_locked_windows_directory(directory))
            if os.name == 'posix' and os.open in os.supports_dir_fd:
                descriptor = _open_posix(directory, draft.filename)
            else:
                descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(draft.content.encode('utf-8'))
                stream.flush()
                os.fsync(stream.fileno())
    except FileExistsError as error:
        raise FileExistsError(f'桌面已有“{draft.filename}”，请换一个名称；已有文件没有被修改。') from error
    return target

"""Observe the native Rich display on Windows without rendering progress ourselves."""
import ctypes
from ctypes import wintypes
import re


class _Coord(ctypes.Structure):
    _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]


class _Info(ctypes.Structure):
    _fields_ = [
        ("size", _Coord), ("cursor", _Coord), ("attributes", wintypes.WORD),
        ("window", wintypes.SMALL_RECT), ("maximum", _Coord),
    ]


class _Screen:
    def __init__(self):
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetStdHandle.argtypes = (wintypes.DWORD,)
        kernel.GetStdHandle.restype = wintypes.HANDLE
        self.handle = kernel.GetStdHandle(-11)
        self.info = kernel.GetConsoleScreenBufferInfo
        self.info.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Info))
        self.info.restype = wintypes.BOOL
        self.read = kernel.ReadConsoleOutputCharacterW
        self.read.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD,
                              _Coord, ctypes.POINTER(wintypes.DWORD))
        self.read.restype = wintypes.BOOL

    def snapshot(self):
        info = _Info()
        if not self.info(self.handle, ctypes.byref(info)):
            raise OSError("No console screen buffer")
        return info

    def rows(self, count):
        """Read at most two frames within the visible viewport. Never log screen text."""
        info = self.snapshot()
        width = info.size.X
        top = max(info.window.Top, info.cursor.Y - count + 1)
        length = width * (info.cursor.Y - top + 1)
        if width <= 0 or length <= 0 or length > 16384 or info.cursor.Y > info.window.Bottom:
            return []
        data = ctypes.create_unicode_buffer(length)
        size = wintypes.DWORD()
        if not self.read(self.handle, data, length, _Coord(0, top), ctypes.byref(size)) or size.value != length:
            return []
        return [data[i:i + width].rstrip() for i in range(0, length, width)]


def visible_size():
    try:
        rect = _Screen().snapshot().window
        width, height = rect.Right - rect.Left + 1, rect.Bottom - rect.Top + 1
        if width > 0 and height > 0:
            return width, height
    except (AttributeError, OSError, ValueError):
        pass
    return None


# Rich Live's own erase-and-rewind sequence. A non-VT console, a partial
# write, an unfamiliar frame or an unrelated log is always passed through.
_ERASE = "\r\x1b[2K"
_UP = "\x1b[1A\x1b[2K"
_STYLE = re.compile(r"\x1b\[[0-9;]*m")


class NativeFrames:
    def __init__(self, read_rows):
        self.read_rows = read_rows
        self.previous = self.last = []

    def reset(self):
        self.previous = self.last = []

    def rewind(self, text):
        if not text.startswith(_ERASE) or "translate " not in text or "Parse PDF " not in text:
            self.reset()
            return ""
        up = text.count(_UP)
        if not 1 <= up <= 20 or not text.startswith(_ERASE + _UP * up):
            self.reset()
            return ""
        body = text[len(_ERASE) + up * len(_UP):]
        frame = [line.rstrip() for line in _STYLE.sub("", body).split("\n")]
        if (len(frame) != up + 1 or not frame[0].startswith("translate ")
                or not frame[1].startswith("Parse PDF ") or not all(frame)):
            self.reset()
            return ""
        older, last = self.previous, self.last
        self.previous, self.last = last, frame
        height = len(frame)
        if len(older) != height or len(last) != height:
            return ""
        # If only the first few rows were left behind, rewind exactly those
        # rows as well. Match the complete current display AND the previous
        # prefix. Never erase intervening log lines, even when counters match.
        visible = self.read_rows(height * 2)
        if visible[-height:] == last:
            before = visible[:-height]
            for n in range(min(len(before), height), 0, -1):
                if before[-n:] == older[:n]:
                    return _ERASE + _UP * n
        return ""


def native_frames():
    try:
        return NativeFrames(_Screen().rows)
    except (AttributeError, OSError, ValueError):
        return None

# coding: utf-8
"""Windows text rasterization with explicit pixel sizes; no disk cache/dependencies."""
import ctypes
from ctypes import wintypes as W
import struct
from collections import OrderedDict
from pathlib import Path
from .browser import Rect, bitmap_slice

_font_family = None
_measure_cache = OrderedDict()


def measure_text(text, size=18, bold=False):
    key=(text,size,bold)
    if key in _measure_cache:
        return _measure_cache[key]
    gdi=ctypes.WinDLL('gdi32',use_last_error=True)
    gdi.CreateCompatibleDC.argtypes=[W.HDC]
    gdi.CreateCompatibleDC.restype=W.HDC
    gdi.CreateFontW.argtypes=[ctypes.c_int]*5+[W.DWORD]*8+[W.LPCWSTR]
    gdi.CreateFontW.restype=W.HANDLE
    gdi.SelectObject.argtypes=[W.HDC,W.HANDLE]
    gdi.SelectObject.restype=W.HANDLE
    gdi.GetTextExtentPoint32W.argtypes=[W.HDC,W.LPCWSTR,ctypes.c_int,ctypes.POINTER(W.SIZE)]
    gdi.DeleteObject.argtypes=[W.HANDLE]
    gdi.DeleteDC.argtypes=[W.HDC]
    dc=gdi.CreateCompatibleDC(None)
    font=gdi.CreateFontW(-int(size),0,0,0,600 if bold else 400,0,0,0,1,0,0,4,0,font_family())
    if not dc or not font:
        if font: gdi.DeleteObject(font)
        if dc: gdi.DeleteDC(dc)
        return len(text)*size*.55
    old=gdi.SelectObject(dc,font)
    try:
        bounds=W.SIZE()
        if not gdi.GetTextExtentPoint32W(dc,str(text),len(str(text)),ctypes.byref(bounds)):
            return len(text)*size*.55
        _measure_cache[key]=bounds.cx
        while len(_measure_cache)>512:
            _measure_cache.popitem(last=False)
        return bounds.cx
    finally:
        gdi.SelectObject(dc,old)
        gdi.DeleteObject(font)
        gdi.DeleteDC(dc)


def font_family():
    """Register bundled OFL Inter for this process, without installing a font."""
    global _font_family
    if _font_family is None:
        directory = Path(__file__).resolve().parent.parent / 'res' / 'fonts'
        gdi = ctypes.WinDLL('gdi32', use_last_error=True)
        gdi.AddFontResourceExW.argtypes = [W.LPCWSTR, W.DWORD, ctypes.c_void_p]
        gdi.AddFontResourceExW.restype = ctypes.c_int
        loaded = [gdi.AddFontResourceExW(str(directory / name), 0x10, None)
                  for name in ('Inter-Regular.ttf', 'Inter-SemiBold.ttf')
                  if (directory / name).is_file()]
        _font_family = 'Inter' if loaded and all(loaded) else 'Segoe UI'
    return _font_family

class Header(ctypes.Structure):
    _fields_ = [('size', W.DWORD), ('width', W.LONG), ('height', W.LONG),
                ('planes', W.WORD), ('bits', W.WORD), ('compression', W.DWORD),
                ('image_size', W.DWORD), ('xppm', W.LONG), ('yppm', W.LONG),
                ('colors', W.DWORD), ('important', W.DWORD)]


def text_bmp(text, width, height, size, color, background, bold=False, center=False, wrap=False):
    """Return an opaque BMP containing antialiased Segoe UI text, at pixel size."""
    gdi = ctypes.WinDLL('gdi32', use_last_error=True)
    user = ctypes.WinDLL('user32', use_last_error=True)
    gdi.CreateCompatibleDC.argtypes = [W.HDC]
    gdi.CreateCompatibleDC.restype = W.HDC
    gdi.DeleteDC.argtypes = [W.HDC]
    gdi.CreateDIBSection.argtypes = [W.HDC, ctypes.c_void_p, W.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), W.HANDLE, W.DWORD]
    gdi.CreateDIBSection.restype = W.HANDLE
    gdi.SelectObject.argtypes = [W.HDC, W.HANDLE]
    gdi.SelectObject.restype = W.HANDLE
    gdi.DeleteObject.argtypes = [W.HANDLE]
    gdi.CreateFontW.argtypes = [ctypes.c_int] * 5 + [W.DWORD] * 8 + [W.LPCWSTR]
    gdi.CreateFontW.restype = W.HANDLE
    gdi.SetBkMode.argtypes = [W.HDC, ctypes.c_int]
    gdi.SetTextColor.argtypes = [W.HDC, W.DWORD]
    user.DrawTextW.argtypes = [W.HDC, W.LPCWSTR, ctypes.c_int, ctypes.POINTER(W.RECT), W.UINT]
    width, height = max(1, int(width)), max(1, int(height))
    info = Header(40, width, height, 1, 32, 0, width * height * 4, 0, 0, 0, 0)
    dc = gdi.CreateCompatibleDC(None)
    if not dc:
        raise OSError('Yazı çizim alanı oluşturulamadı.')
    dib = font = old_dib = old_font = None
    try:
        pixels = ctypes.c_void_p()
        dib = gdi.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(pixels), None, 0)
        if not dib or not pixels.value:
            raise OSError('Yazı bitmap alanı oluşturulamadı.')
        old_dib = gdi.SelectObject(dc, dib)
        fill = bytes((background[2], background[1], background[0], 0)) * (width * height)
        ctypes.memmove(pixels, fill, len(fill))
        font = gdi.CreateFontW(-int(size), 0, 0, 0, 600 if bold else 400,
                               0, 0, 0, 1, 0, 0, 4, 0, font_family())
        if not font:
            raise OSError('Yazı tipi oluşturulamadı.')
        old_font = gdi.SelectObject(dc, font)
        gdi.SetBkMode(dc, 1)
        gdi.SetTextColor(dc, color[0] | color[1] << 8 | color[2] << 16)
        rect = W.RECT(0, 0, width, height)
        flags = (0x10 if wrap else 0x4 | 0x20) | 0x8000 | 0x800 | (1 if center else 0)
        if text:
            user.DrawTextW(dc, str(text), -1, ctypes.byref(rect), flags)
        data = ctypes.string_at(pixels, info.image_size)
        return struct.pack('<2sIHHI', b'BM', 54 + len(data), 0, 0, 54) + bytes(info) + data
    finally:
        if old_font:
            gdi.SelectObject(dc, old_font)
        if old_dib:
            gdi.SelectObject(dc, old_dib)
        if font:
            gdi.DeleteObject(font)
        if dib:
            gdi.DeleteObject(dib)
        gdi.DeleteDC(dc)


class TextPainter:
    def __init__(self):
        self.cache = OrderedDict()
        self.failed = False

    def draw(self, area, text, x, y, width, height, size=20,
             color=(235, 237, 240), background=(39, 40, 43), bold=False, center=False, wrap=False):
        try:
            if not self.failed:
                return self.draw_bitmap(area, text, x, y, width, height, size,
                                        color, background, bold, center, wrap)
        except Exception:
            import traceback
            self.failed = True
            print('[C4DEPO] Yerel fonta geçiliyor:\n' + traceback.format_exc())
        import c4d
        fg = c4d.Vector(*(v / 255.0 for v in color))
        bg = c4d.Vector(*(v / 255.0 for v in background))
        area.DrawSetPen(bg)
        area.DrawRectangle(int(x), int(y), int(x + width - 1), int(y + height - 1))
        area.DrawSetFont(c4d.FONT_BIG_BOLD if bold else c4d.FONT_BIG)
        area.DrawSetTextCol(fg, bg)
        shown = str(text)
        while shown and area.DrawGetTextWidth(shown) > width:
            shown = shown[:-1]
        dx = max(0, (width - area.DrawGetTextWidth(shown)) // 2) if center else 0
        area.DrawText(shown, int(x + dx), int(y + max(0, (height - area.DrawGetFontHeight()) // 2)))

    def draw_bitmap(self, area, text, x, y, width, height, size,
                    color, background, bold, center, wrap=False):
        import c4d
        width, height = max(1, int(width)), max(1, int(height))
        key = (str(text), width, height, size, color, background, bold, center, wrap)
        bitmap = self.cache.get(key)
        if bitmap is None:
            data = bytearray(text_bmp(text, width, height, size, color, background, bold, center, wrap))
            memory = c4d.storage.MemoryFileStruct()
            memory.SetMemoryReadMode(data, len(data))
            bitmap = c4d.bitmaps.BaseBitmap()
            result = bitmap.InitWith(memory)
            if (result[0] if isinstance(result, tuple) else result) != c4d.IMAGERESULT_OK:
                raise RuntimeError('Yazı görseli yüklenemedi.')
            self.cache[key] = bitmap
            while len(self.cache) > 192:
                self.cache.popitem(last=False)
        else:
            self.cache.move_to_end(key)
        destination = Rect(int(x), int(y), width, height)
        clip = getattr(area, '_clip_rect', Rect(0, 0, area.GetWidth(), area.GetHeight()))
        cropped = bitmap_slice(destination, clip, width, height)
        if cropped:
            visible, source = cropped
            area.DrawBitmap(bitmap, visible.x, visible.y, visible.w, visible.h,
                            source.x, source.y, source.w, source.h, c4d.BMP_NORMAL)

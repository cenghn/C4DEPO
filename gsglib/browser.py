# coding: utf-8
"""UI-independent navigation, geometry and scrolling for C4DEPO."""
from dataclasses import dataclass
from pathlib import Path
from collections import Counter, defaultdict
import math
import os
import re

GAP = 12


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    def contains(self, x, y):
        return self.x <= x < self.right and self.y <= y < self.bottom

    def inset(self, amount):
        return Rect(self.x + amount, self.y + amount,
                    max(1, self.w - amount * 2), max(1, self.h - amount * 2))

    def intersect(self, other):
        x, y = max(self.x, other.x), max(self.y, other.y)
        return Rect(x, y, max(0, min(self.right, other.right) - x),
                    max(0, min(self.bottom, other.bottom) - y))


def canonical(path):
    return os.path.normcase(os.path.abspath(str(path)))


def bitmap_slice(destination, clip, source_width, source_height):
    """Physical crop: C4D bitmap calls can escape the user area's clip region."""
    visible = destination.intersect(clip)
    if visible.w <= 0 or visible.h <= 0:
        return None
    sx = round((visible.x - destination.x) * source_width / destination.w)
    sy = round((visible.y - destination.y) * source_height / destination.h)
    sw = max(1, min(source_width - sx, round(visible.w * source_width / destination.w)))
    sh = max(1, min(source_height - sy, round(visible.h * source_height / destination.h)))
    return visible, Rect(sx, sy, sw, sh)


def display_name(record, duplicates=False):
    name = record.get('name', '').strip() or Path(record['path']).stem
    if record.get('frames', 1) > 1:
        name += ' · ' + str(record['frames']) + ' kare'
    if duplicates:
        match = re.search(r'_A(\d+)_', record['path'], re.I)
        name += ' · ' + (match[1] if match else Path(record['path']).parent.name)
    return name


# Header type filter: tab label -> catalog categories it shows. None = everything.
KIND_FILTERS = [('Tümü', None), ('Malzemeler', {'Malzemeler'}), ('Modeller', {'Modeller'}),
                ('HDRI', {'HDRI ve Işıklar'}), ('Dokular', {'Dokular'}), ('Gobolar', {'Gobolar'}),
                ('Bokeh', {'Bokeh'})]


class Navigation:
    def __init__(self):
        self.kind = 'Tümü'
        self.sources = []
        self.source = None
        self.package = None
        self.record = None
        self.index = {}
        self.names = {}
        self.items = []
        self.packages = []
        self.labels = {}

    def rebuild(self, sources, records, names=None):
        previous_source, previous_package = self.source, self.package
        previous_record = self.record.get('path') if self.record else None
        self.sources = list(sources)
        self.names = names or {}
        groups = defaultdict(lambda: defaultdict(list))
        for record in records:
            key = (record['category'], record['package'])
            groups[record['source']][key].append(record)
        self.index = {source: dict(packages) for source, packages in groups.items()}
        source = previous_source if previous_source in self.sources else next(iter(self.sources), None)
        self.select_source(source)
        if previous_source == source and previous_package in self.packages:
            self.select_package(previous_package)
            if previous_record:
                self.record = next((r for r in self.items if r['path'] == previous_record), self.record)

    def select_source(self, source):
        if source is not None and source not in self.sources:
            raise ValueError('Kaynak katalogda bulunamadı.')
        self.source, self.package, self.record = source, None, None
        categories = dict(KIND_FILTERS).get(self.kind)
        self.packages = sorted((k for k in self.index.get(source, {}) if categories is None or k[0] in categories),
                               key=lambda k: (k[1].casefold(), k[0]))
        self.items, self.labels = [], {}

    def select_kind(self, kind):
        if kind not in dict(KIND_FILTERS):
            raise ValueError('Bilinmeyen tür filtresi: ' + str(kind))
        previous = self.package
        self.kind = kind
        self.select_source(self.source)
        if previous in self.packages:
            self.select_package(previous)

    def hidden_by_filter(self):
        """True when the source has packages but the active type filter hides them all."""
        return bool(self.source and not self.packages and self.index.get(self.source))

    def select_package(self, key):
        if key not in self.packages:
            raise ValueError('Paket seçili kaynakta bulunamadı.')
        self.package = key
        self.items = sorted(self.index[self.source][key], key=lambda r: (r['name'].casefold(), r['path']))
        duplicates = Counter(r['name'] for r in self.items)
        self.labels = {r['path']: display_name(r, duplicates[r['name']] > 1) for r in self.items}
        self.record = self.items[0] if self.items else None

    def source_label(self, source):
        return self.names.get(source) or Path(source).name or source

    def package_label(self, key):
        duplicates = sum(1 for k in self.packages if k[1] == key[1]) > 1
        return key[1] + (' · ' + key[0] if duplicates else '')

    def move_selection(self, amount):
        if not self.items:
            return None
        index = next((i for i, r in enumerate(self.items) if r is self.record), 0)
        self.record = self.items[max(0, min(len(self.items) - 1, index + amount))]
        return self.record


class Scroll:
    def __init__(self):
        self.offset = 0

    def clamp(self, content, viewport):
        self.offset = max(0, min(self.offset, max(0, content - viewport)))
        return self.offset

    def move(self, delta, content, viewport):
        self.offset += delta
        return self.clamp(content, viewport)

    def thumb(self, viewport, content):
        self.clamp(content, viewport.h)
        if content <= viewport.h:
            return None
        height = min(viewport.h, max(40, round(viewport.h * viewport.h / content)))
        travel = viewport.h - height
        y = viewport.y + round(travel * self.offset / (content - viewport.h))
        return Rect(viewport.right - 6, y, 6, height)

    def drag(self, delta, viewport, content, original):
        thumb = self.thumb(viewport, content)
        if thumb and viewport.h > thumb.h:
            self.offset = original + delta * (content - viewport.h) / (viewport.h - thumb.h)
            self.clamp(content, viewport.h)


class Layout:
    """One geometry source is shared by painting and hit testing."""
    def __init__(self, width, height, source_count=0):
        self.width, self.height = int(width), int(height)
        side = round(min(380, max(280, 280 + (width - 1280) * 100 / 320)))
        body_height = max(420, height - 172)
        self.header = Rect(12, 12, width - 24, 76)
        self.refresh = Rect(width - 156, 24, 132, 52)
        self.reset = Rect(self.refresh.x - GAP - 132, 24, 132, 52)
        self.status = Rect(12, height - 60, width - 24, 48)
        self.left = Rect(12, 100, side, body_height)
        self.middle = Rect(self.left.right + GAP, 100, width - side * 2 - 48, body_height)
        self.right = Rect(self.middle.right + GAP, 100, side, body_height)
        # The Sources box fits its rows (1-5, 42 px each); more sources scroll inside it.
        # 3 rows give Figma's 264 px; one source leaves 84 px more for the package list.
        rows = max(1, min(5, int(source_count)))
        sources_height = 138 + rows * 42
        self.sources = Rect(self.left.x, self.left.y, side, sources_height)
        self.source_list = Rect(self.sources.x + 13, self.sources.y + 69, side - 26, sources_height - 138)
        self.add_source = Rect(self.sources.x + 13, self.sources.bottom - 57, side - 26, 44)
        self.packages = Rect(self.left.x, self.sources.bottom + GAP, side,
                             self.left.bottom - self.sources.bottom - GAP)
        # The source name under "Paketler" is only shown when it is not obvious (0 or 2+ sources);
        # without it the list starts where the Sources list does (header + 12 px).
        self.package_subtitle = int(source_count) != 1
        top = 99 if self.package_subtitle else 69
        self.package_list = Rect(self.packages.x + 13, self.packages.y + top,
                                 side - 26, max(1, self.packages.h - top - 13))
        self.grid = Rect(self.middle.x + 13, self.middle.y + 61,
                         self.middle.w - 26, self.middle.h - 74)
        self.card_width = (self.grid.w - 18 - GAP * 2) // 3
        self.card_height = self.card_width + 38

    def card(self, index, offset=0):
        return Rect(self.grid.x + (index % 3) * (self.card_width + GAP),
                    self.grid.y + (index // 3) * (self.card_height + GAP) - round(offset),
                    self.card_width, self.card_height)

    def grid_height(self, count):
        return max(0, math.ceil(count / 3) * (self.card_height + GAP) - GAP)

    def visible_indices(self, count, offset):
        first = max(0, int(offset // (self.card_height + GAP)) * 3)
        last = min(count, (int((offset + self.grid.h) // (self.card_height + GAP)) + 1) * 3)
        return range(first, last)


class SourceFormLayout:
    """Figma 09: 'Klasör ekle' has a note row; 'Kaynak konumunu güncelle' does not."""
    def __init__(self,width=488,relink=False):
        self.inner=width-50
        self.title=Rect(25,25,self.inner,34)
        self.description=Rect(25,71,self.inner,26)
        self.name_label=Rect(25,109,self.inner,24)
        self.name=Rect(25,145,self.inner,52)
        self.path_label=Rect(25,209,self.inner,24)
        self.path=Rect(25,245,self.inner,52)
        self.choose=Rect(25,309,self.inner,48)
        self.note=None if relink else Rect(25,369,self.inner,26)
        buttons=369 if relink else 407
        half=(self.inner-12)//2
        self.cancel=Rect(25,buttons,half,48)
        self.accept=Rect(25+half+12,buttons,self.inner-half-12,48)
        self.height=buttons+48+25


class SizeFormLayout:
    """Triplanar size window: same type scale and margins as the source form."""
    def __init__(self,width=488):
        self.inner=width-50
        self.title=Rect(25,25,self.inner,34)
        self.description=Rect(25,71,self.inner,26)
        self.name_label=Rect(25,109,self.inner,24)
        self.name=Rect(25,145,self.inner,52)
        half=(self.inner-12)//2
        self.cancel=Rect(25,221,half,48)
        self.accept=Rect(25+half+12,221,self.inner-half-12,48)
        self.height=221+48+25


class ConfirmLayout:
    """Figma 09 'Kaynağı kaldır?': title, two-line text, item card, two buttons."""
    def __init__(self,width=488):
        self.inner=width-50
        self.title=Rect(25,25,self.inner,34)
        self.description=Rect(25,71,self.inner,52)
        self.card=Rect(25,135,self.inner,89)
        self.name=Rect(39,151,self.inner-28,26)
        self.detail=Rect(39,192,self.inner-28,22)
        half=(self.inner-12)//2
        self.cancel=Rect(25,245,half,48)
        self.accept=Rect(25+half+12,245,self.inner-half-12,48)
        self.height=245+48+23

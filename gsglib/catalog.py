# coding: utf-8
"""Read-only source indexing and small, per-user catalog persistence."""
from pathlib import Path
import json
import os
import re
import threading
import time
import uuid

VERSION = '1.0.7'
IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.tif', '.tiff', '.exr', '.hdr', '.tx'}
MODEL_EXTS = {'.fbx', '.obj', '.abc'}
ROLE_PATTERN = re.compile(
    r'^(.*?)[_. -](base[ _-]?colou?r|albedo|diffuse|colou?r|roughness|rough|'
    r'metalness|metallic|metal|normal(?:-wrinkle)?|norm|nrm|displacement|height|opacity|alpha|bump|ao|'
    r'coatopacity|coatnormal|'
    r'anisotropyrotation|anisotropyangle|anisotropylevel|anisotropy|density|specularlevel|'
    r'scatteringweight|scatteringdistancescale|scatteringcolor|sheencolor|sheenopacity|sheenweight|sheenroughness|'
    r'edgetint|puzzlematte|ambientocclusion|coatroughness|diff)'
    r'(?:(?:[_. -])(?:\d+k|\d{3,5}|opengl|directx|ogl|dx))*$', re.I)
ROLES = {'basecolor': 'base_color', 'basecolour': 'base_color', 'albedo': 'base_color',
         'diffuse': 'base_color', 'color': 'base_color', 'colour': 'base_color',
         'roughness': 'specular_roughness', 'rough': 'specular_roughness',
         'metalness': 'metalness', 'metallic': 'metalness', 'normal': 'normal',
         'nrm': 'normal', 'displacement': 'displacement', 'height': 'displacement',
         'opacity': 'opacity', 'alpha': 'opacity', 'bump': 'bump', 'ao': 'ao',
         'diff': 'base_color', 'metal': 'metalness',
         'anisotropyrotation': 'specular_rotation', 'anisotropyangle': 'specular_rotation',
         'anisotropylevel': 'specular_anisotropy', 'anisotropy': 'specular_anisotropy',
         'specularlevel': 'specular', 'density': 'density',
         'scatteringweight': 'subsurface', 'scatteringdistancescale': 'subsurface_scale',
         'scatteringcolor': 'subsurface_color', 'sheencolor': 'sheen_color',
         'sheenopacity': 'sheen', 'sheenweight': 'sheen', 'sheenroughness': 'sheen_roughness', 'edgetint': 'edge_tint',
         'puzzlematte': 'auxiliary_mask', 'ambientocclusion': 'ao',
         'coatroughness': 'coat_roughness', 'normalwrinkle': 'wrinkle_normal',
         'norm': 'normal', 'coatopacity': 'coat', 'coatnormal': 'coat_normal'}
PREVIEW_PATTERN = re.compile(r'^(.*?)[_. -](preview(?:close|maps|thumb)?|preview_close|thumbnail|thumb|close|maps)$', re.I)
CATEGORIES = ['Malzemeler', 'Modeller', 'HDRI ve Işıklar', 'Dokular', 'Gobolar', 'Bokeh']


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')
        os.replace(str(temporary), str(path))
    finally:
        if temporary.exists():
            temporary.unlink()


def pretty_name(name):
    original = name
    # GSG product codes: GSG_MC012_A007_, GSG_MA032_A001_, GSG_GC002_A001_ …
    name = re.sub(r'^GSG_[A-Z]{2}\d+_A\d+_', '', name, flags=re.I)
    name = re.sub(r'^gsg_(?:mc\d+_)?', '', name, flags=re.I)
    name = re.sub(r'_maps(?:_jpg)?$', '', name, flags=re.I)
    name = name.replace('_', ' ')
    return re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', name).strip() or original.rstrip('_')


def package_name(root, path):
    parts = path.relative_to(root).parts
    if len(parts) <= 1:
        return root.name
    if parts[0].lower() in ('materials', 'models', 'hdris', 'textures', 'gobos', 'bokeh'):
        return pretty_name(parts[1]) if len(parts) > 2 else parts[0]
    return pretty_name(parts[0])


def category_for(path):
    parts = {part.lower() for part in path.parts}
    for folder, category in [('bokeh', 'Bokeh'), ('gobos', 'Gobolar'),
                             ('hdris', 'HDRI ve Işıklar'), ('hdri', 'HDRI ve Işıklar'),
                             ('textures', 'Dokular')]:
        if folder in parts:
            return category
    return 'Dokular'


# Bump when scanning rules change: cached catalogs from older rules are rescanned once.
SCAN_VERSION = 2
FRAME_PATTERN = re.compile(r'^(.*?)[_. -]?(\d{3,5})$')
SMALL_PATTERN = re.compile(r'^(.*?)[_. -](sm|small|low|lowres)$', re.I)


def collapse_images(records):
    """One card per asset:
    - animated gobo frames (name_000, name_001 …) become one gobo with a frame count;
    - an HDRI's reduced copy (name_sm.exr next to name.exr) is not listed, it becomes
      the full HDRI's thumbnail instead of loading the 4K file."""
    by_stem = {(str(Path(r['path']).parent), Path(r['path']).stem.lower()): r
               for r in records if r['kind'] == 'image'}
    sequences, result = {}, []
    for record in records:
        if record['kind'] != 'image':
            result.append(record)
            continue
        path = Path(record['path'])
        small = SMALL_PATTERN.match(path.stem)
        if record['category'] == 'HDRI ve Işıklar' and small:
            full = by_stem.get((str(path.parent), small[1].lower()))
            if full is not None and full is not record:
                full.setdefault('preview', record['path'])
                continue
        frame = FRAME_PATTERN.match(path.stem)
        if record['category'] == 'Gobolar' and frame and frame[1]:
            key = (str(path.parent), frame[1].lower())
            if key in sequences:
                sequences[key]['frames'] += 1
                continue
            record = dict(record, name=pretty_name(frame[1].rstrip('_. -')), frames=1)
            sequences[key] = record
        result.append(record)
    return result


def scan_sources(sources, cancelled=lambda: False):
    records, errors, seen_paths = [], [], set()
    for source in sources:
        if cancelled():
            break
        root = Path(source)
        if not root.is_dir():
            errors.append('Kaynak bulunamadı: ' + str(root))
            continue
        raw_groups = {}
        package_usds = set()
        source_records = []
        previews = {}
        for directory, subdirs, files in os.walk(str(root), followlinks=False,
                                                onerror=lambda e: errors.append(str(e))):
            if cancelled():
                return [], ['Tarama iptal edildi.']
            subdirs[:] = [name for name in subdirs if name not in ('.git', '__pycache__', '$RECYCLE.BIN')]
            folder = Path(directory)
            for filename in sorted(files):
                path = folder / filename
                extension = path.suffix.lower()
                if extension not in IMAGE_EXTS | MODEL_EXTS | {'.usd', '.usda', '.usdc'}:
                    continue
                key = os.path.normcase(str(path.resolve()))
                if key in seen_paths:
                    continue
                seen_paths.add(key)
                package = package_name(root, path)
                common = {'source': str(root), 'package': package}
                preview_match = PREVIEW_PATTERN.match(path.stem)
                if extension in IMAGE_EXTS and preview_match:
                    stem, preview_kind = preview_match.groups()
                    rank = {'preview': 0, 'previewthumb': 1, 'thumbnail': 1, 'thumb': 1,
                            'previewclose': 2, 'preview_close': 2, 'close': 2}.get(preview_kind.lower())
                    if rank is not None:
                        preview_key = (str(folder), stem.lower())
                        if preview_key not in previews or rank < previews[preview_key][0]:
                            previews[preview_key] = (rank, str(path))
                    continue
                if extension in ('.usd', '.usda', '.usdc'):
                    source_records.append(dict(common, name=pretty_name(path.stem), path=str(path),
                                        category='Malzemeler', kind='usd', maps={}))
                    package_usds.add(package)
                    continue
                if extension in MODEL_EXTS:
                    source_records.append(dict(common, name=pretty_name(path.stem), path=str(path),
                                        category='Modeller', kind='model', maps={}))
                    continue
                if any('thumbnail' in part.lower() or part.lower() in ('previews', 'preview') for part in path.parts):
                    continue
                match = ROLE_PATTERN.match(path.stem)
                category = category_for(path)
                if 'models' in {part.lower() for part in path.parts}:
                    # Images accompanying a model are dependencies or previews, not independent assets.
                    continue
                in_materials = any(part.lower() == 'materials' or '_maps' in part.lower() for part in path.parts)
                if match and (in_materials or category == 'Dokular'):
                    stem, role = match.groups()
                    role = ROLES[re.sub(r'[ _-]', '', role.lower())]
                    group_key = (str(folder), stem)
                    group = raw_groups.setdefault(group_key, dict(common, name=pretty_name(stem),
                        path=str(path), stem=stem, category='Malzemeler', kind='maps', maps={}, notes=[]))
                    if role in group['maps']:
                        # Redshift expects OpenGL (Y+) tangent normals: prefer _OGL over _DX.
                        if role == 'normal' and re.search(r'(?i)(ogl|opengl)', path.stem) and \
                                not re.search(r'(?i)(ogl|opengl)', Path(group['maps'][role]).stem):
                            group['maps'][role] = str(path)
                        elif not (role == 'normal' and re.search(r'(?i)(dx|directx)$', path.stem)):
                            group['notes'].append('Birden fazla ' + role + ' dosyası bulundu; ilk dosya kullanılır.')
                    else:
                        group['maps'][role] = str(path)
                    continue
                if category == 'Dokular' and extension in ('.hdr',):
                    category = 'HDRI ve Işıklar'
                source_records.append(dict(common, name=pretty_name(path.stem), path=str(path),
                                    category=category, kind='image', maps={}))
        for group in raw_groups.values():
            group['path'] = group['maps'].get('base_color', group['path'])
            # GSG Materials+Textures layout: USD is the catalog item; image maps are dependencies.
            if group['package'] in package_usds and 'textures' in {p.lower() for p in Path(group['path']).parts}:
                continue
            # Helper-only groups (flakes density, masks, etc.) are not complete materials.
            # Keep them as texture assets, but do not pretend they can be converted to a surface.
            if not set(group['maps']) & {'base_color', 'metalness', 'specular_roughness', 'normal', 'bump'}:
                group['category'] = 'Dokular'
                group['kind'] = 'auxiliary'
            source_records.append(group)
        source_records = collapse_images(source_records)
        for record in source_records:
            path = Path(record['path'])
            stem = record.get('stem', path.stem).lower()
            preview = previews.get((str(path.parent), stem))
            if preview:
                record['preview'] = preview[1]
            # MaterialX image nodes belong to the USD. Do not list unknown suffixes twice.
            if record['kind'] == 'image' and record['package'] in package_usds and 'textures' in {p.lower() for p in path.parts}:
                continue
            records.append(record)
    return sorted(records, key=lambda r: (r['category'], r['package'].casefold(), r['name'].casefold())), errors


class Catalog:
    def __init__(self, storage):
        self.storage = Path(storage)
        self.sources = []
        self.source_names = {}
        self.records = []
        self.errors = []
        self.running = False
        self.result = None
        self.worker = None
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        try:
            config = json.loads((self.storage / 'sources.json').read_text(encoding='utf8'))
            if not isinstance(config, dict) or not isinstance(config.get('sources', []), list):
                raise ValueError('Kaynak ayarları geçersiz.')
            self.sources = list(dict.fromkeys(str(Path(p)) for p in config.get('sources', [])))
            names = config.get('names', {})
            if not isinstance(names, dict):
                names = {}
            self.source_names = {str(k): str(v) for k, v in names.items()
                                 if str(k) in self.sources and isinstance(v, str)}
        except (OSError, ValueError, TypeError):
            # Only folders the user added are sources; nothing is added automatically.
            self.sources = []
            self.source_names = {}
        try:
            cached = json.loads((self.storage / 'catalog.json').read_text(encoding='utf8'))
            if not isinstance(cached, dict):
                raise ValueError('Katalog geçersiz.')
            # Only a change in scanning rules (SCAN_VERSION) or sources forces a rescan;
            # a new plugin version alone reuses the catalog.
            if cached.get('scan') == SCAN_VERSION and cached.get('sources') == self.sources:
                records = cached.get('records', [])
                if not isinstance(records, list) or any(not isinstance(r, dict) or
                    not all(isinstance(r.get(k), str) for k in ('source', 'package', 'category', 'name', 'path', 'kind'))
                    for r in records):
                    raise ValueError('Katalog kayıtları geçersiz.')
                self.records = records
        except (OSError, ValueError, TypeError):
            pass

    def save_sources(self):
        atomic_json(self.storage / 'sources.json', {'sources': self.sources,
                    'names': {p: self.source_names[p] for p in self.sources if p in self.source_names}})

    def reset(self):
        """Forget every source and the scanned catalog. Files on disk are untouched."""
        if self.running:
            raise ValueError('Tarama sürerken sıfırlanamaz.')
        self.sources = []
        self.source_names = {}
        self.records = []
        self.errors = []
        self.save_sources()
        atomic_json(self.storage / 'catalog.json', {'version': VERSION, 'scan': SCAN_VERSION, 'sources': [],
                    'records': [], 'indexed_at': time.time()})

    def start(self):
        if self.running:
            return
        self.cancelled.clear()
        self.running = True
        sources = self.sources[:]
        def run():
            try:
                records, errors = scan_sources(sources, self.cancelled.is_set)
                with self.lock:
                    self.result = records, errors
            except Exception as error:
                with self.lock:
                    self.result = None, [str(error)]
        self.worker = threading.Thread(target=run, name='GSG catalog scan', daemon=True)
        self.worker.start()

    def poll(self):
        with self.lock:
            result = self.result
            self.result = None
        if result is None:
            return False
        records, self.errors = result
        try:
            if records is not None:
                self.records = records
                atomic_json(self.storage / 'catalog.json', {'version': VERSION, 'scan': SCAN_VERSION,
                    'sources': self.sources, 'records': records, 'indexed_at': time.time()})
        finally:
            self.running = False
        return True

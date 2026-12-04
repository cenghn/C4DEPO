# coding: utf-8
from pathlib import Path
import hashlib
import os
import re
import time
import c4d

from . import converter

def redshift_preview_scene():
    """Redshift's own material preview sphere: the same scene, studio HDRI and
    lights the node editor thumbnail uses. It is only loaded, never saved."""
    root = Path(c4d.storage.GeGetStartupPath())
    candidates = [root / 'Redshift' / 'res' / 'materialpreview' / 'sphere.c4d',
                  root / 'plugins' / 'Redshift' / 'res' / 'materialpreview' / 'sphere.c4d']
    return next((p for p in candidates if p.is_file()), candidates[0])


PREVIEW_SCENE = redshift_preview_scene()
# MAT_PREVIEW for a custom scene; 'Object' is the sphere in Redshift's scene.
PREVIEW_TARGET = 'MAT_PREVIEW'
REDSHIFT_PREVIEW_TARGET = 'Object'
PREVIEW_SIZE = 512
IGNORED_MAPS = {'ao', 'auxiliary_mask', 'density', 'wrinkle_normal', 'coat_normal'}
SRGB_MAPS = {'base_color', 'subsurface_color', 'sheen_color', 'coat_color', 'specular_color'}


def material_data(record):
    if record['kind'] == 'usd':
        return converter.parse_gsg(record['path'])
    maps = dict(record.get('maps', {}))
    if record['kind'] == 'image':
        maps = {'base_color': record['path']}
    if not maps:
        raise converter.ImportProblem('Bu varlıktan malzeme oluşturulamıyor.')
    notes = list(record.get('notes', []))
    # Maps a PBR surface does not use: baked AO (the renderer computes occlusion),
    # ID/puzzle masks, flake density helpers and secondary wrinkle normals.
    ignored = sorted(set(maps) & IGNORED_MAPS)
    for channel in ignored:
        maps.pop(channel)
    if ignored:
        notes.append('Kullanılmayan yardımcı haritalar: ' + ', '.join(ignored) + '.')
    # Edge tint of a metalness workflow is the specular (edge) colour in both
    # Standard Surface and OpenPBR, which the converter maps to refl/specular colour.
    if 'edge_tint' in maps:
        maps.setdefault('specular_color', maps.pop('edge_tint'))
    # A height map used for bump: only when no normal map exists (one bump input).
    if 'bump' in maps:
        if 'normal' in maps:
            maps.pop('bump')
            notes.append('Normal haritası olduğu için bump haritası kullanılmadı.')
        else:
            maps['height_bump'] = maps.pop('bump')
    unsupported = set(maps) - {'base_color', 'metalness', 'specular_roughness', 'normal', 'height_bump',
                               'displacement', 'specular_anisotropy', 'specular_rotation', 'specular', 'opacity',
                               'specular_color', 'subsurface', 'subsurface_scale', 'subsurface_color',
                               'sheen', 'sheen_color', 'sheen_roughness',
                               'coat', 'coat_color', 'coat_roughness', 'coat_IOR',
                               'coat_anisotropy', 'coat_rotation'}
    if unsupported:
        raise converter.ImportProblem('Bu sürüm bu ek haritaları henüz desteklemiyor: ' + ', '.join(sorted(unsupported)))
    # Missing channels keep the RS defaults. Do not invent metalness from a name.
    images, direct = {}, {}
    for channel, filename in maps.items():
        if not Path(filename).is_file():
            raise converter.ImportProblem('Doku bulunamadı: ' + filename)
        name = 'image_' + channel
        images[name] = {'path': filename, 'space': 'srgb_texture' if channel in SRGB_MAPS else 'data'}
        if channel == 'subsurface_scale':
            # A "scattering distance scale" map is an RGB per-channel distance,
            # i.e. the subsurface radius colour, not the single float scale.
            direct['subsurface_radius'] = name
        elif channel not in ('normal', 'displacement', 'height_bump'):
            direct[channel] = name
    if 'subsurface' in maps and 'subsurface_color' not in maps and 'base_color' in maps:
        # Without a scattering colour Redshift uses its default, which washes out
        # the base colour wherever subsurface weight is high.
        direct['subsurface_color'] = 'image_base_color'
    return {'name': record['name'], 'source': record['path'], 'variant': 'mevcut dosyalar',
            'images': images, 'direct': direct, 'values': {'base': 1.0, 'specular': 1.0, 'specular_IOR': 1.5},
            'normal_scale': 1.0 if 'normal' in maps else None,
            'height_bump': 'image_height_bump' if 'height_bump' in maps else None,
            'displacement': {'image': 'image_displacement', 'scale': 1.0, 'midpoint': 0.5}
                if 'displacement' in maps else None,
            'notes': notes + (['Ham height haritası: ölçek 1 cm, orta değer 0.5 olarak oluşturuldu; Displacement düğümünden düzenlenebilir.']
                if 'displacement' in maps else [])}


def format_size(cm):
    return ('%g' % round(float(cm), 2)) + ' cm'


RS_TEXTURE_DATATYPE = 1036765  # Redshift file/texture custom datatype (same as the dome tex0)
RS_CAMERA = 1057516


def light_role(record):
    """What an image asset becomes in the scene, by its catalog category."""
    if record['category'] == 'Gobolar':
        return 'gobo'
    if record['category'] == 'Bokeh':
        return 'bokeh'
    if record['category'] == 'HDRI ve Işıklar':
        # GSG "Area Light Maps" are textures for an area light, not environments.
        return 'area' if 'area light' in record['path'].lower() else 'dome'
    return None


def action_label(record):
    if record is None:
        return 'Malzemeyi ekle'
    return {'gobo': 'Gobo ışığı ekle', 'bokeh': 'Kameraya bokeh ata',
            'area': 'Alan ışığı ekle', 'dome': 'Sahneye ekle'}.get(
        light_role(record), 'Sahneye ekle' if record['category'] == 'Modeller' else 'Malzemeyi ekle')


def texture_id(parameter, sub):
    return c4d.DescID(c4d.DescLevel(parameter, RS_TEXTURE_DATATYPE, c4d.Orslight),
                      c4d.DescLevel(sub, c4d.DTYPE_LONG if sub != c4d.REDSHIFT_FILE_PATH else c4d.DTYPE_STRING, 0))


def set_light_texture(light, record):
    path = record['path']
    light[texture_id(c4d.REDSHIFT_LIGHT_PHYSICAL_TEXTURE, c4d.REDSHIFT_FILE_PATH)] = path
    frames = int(record.get('frames', 1))
    if frames > 1:
        # Animated gobo: play the numbered frames in a loop, starting at the first file's number.
        first = int(re.search(r'(\d+)$', Path(path).stem)[1])
        light[texture_id(c4d.REDSHIFT_LIGHT_PHYSICAL_TEXTURE, c4d.REDSHIFT_FILE_ANIMATION_MODE)] = \
            c4d.REDSHIFT_FILE_ANIMATION_MODE_LOOP
        light[texture_id(c4d.REDSHIFT_LIGHT_PHYSICAL_TEXTURE, c4d.REDSHIFT_FILE_ANIMATION_FRAME_START)] = first
        light[texture_id(c4d.REDSHIFT_LIGHT_PHYSICAL_TEXTURE, c4d.REDSHIFT_FILE_ANIMATION_FRAME_END)] = first + frames - 1


def add_light(doc, record, light_type):
    """Assign to the selected Redshift light of the same type, or create a new one."""
    target = doc.GetActiveObject()
    reuse = (target is not None and target.GetType() == c4d.Orslight and
             target[c4d.REDSHIFT_LIGHT_TYPE] == light_type)
    c4d.StopAllThreads()
    doc.StartUndo()
    try:
        if reuse:
            doc.AddUndo(c4d.UNDOTYPE_CHANGE, target)
            light = target
        else:
            light = c4d.BaseObject(c4d.Orslight)
            if light is None:
                raise RuntimeError('Redshift ışık nesnesi kullanılamıyor.')
            light.SetName(record['name'])
            light[c4d.REDSHIFT_LIGHT_TYPE] = light_type
        set_light_texture(light, record)
        if not reuse:
            doc.InsertObject(light)
            doc.AddUndo(c4d.UNDOTYPE_NEWOBJ, light)
            doc.SetActiveObject(light)
    finally:
        doc.EndUndo()
    c4d.EventAdd()
    return reuse


def set_bokeh(doc, record):
    """RS Camera ids verified in C4D 2027.1: Bokeh (8002), Diaphragm (1300: 0 Circular,
    1 Bladed, 2 Image) and Image (8003, a Redshift texture like the light textures)."""
    bd = doc.GetActiveBaseDraw()
    camera = bd.GetSceneCamera(doc) if bd else None
    if camera is None or camera.GetType() != RS_CAMERA:
        raise RuntimeError('Bokeh için sahnede etkin bir RS Camera gerekir. Kamerayı oluşturup görünümde etkinleştirin.')
    image_id = c4d.DescID(c4d.DescLevel(c4d.RSCAMERAOBJECT_APERTURE_IMAGE, RS_TEXTURE_DATATYPE, RS_CAMERA),
                          c4d.DescLevel(c4d.REDSHIFT_FILE_PATH, c4d.DTYPE_STRING, 0))
    c4d.StopAllThreads()
    doc.StartUndo()
    try:
        doc.AddUndo(c4d.UNDOTYPE_CHANGE, camera)
        camera[c4d.RSCAMERAOBJECT_BOKEH_ENABLED] = True
        camera[c4d.RSCAMERAOBJECT_APERTURE_SHAPE] = c4d.RSCAMERAOBJECT_APERTURE_SHAPE_IMAGE
        camera[image_id] = record['path']
    finally:
        doc.EndUndo()
    c4d.EventAdd()
    return camera.GetName()


def add_to_document(record, options=None):
    doc = c4d.documents.GetActiveDocument()
    if doc is None:
        raise RuntimeError('Önce bir C4D belgesi açın.')
    role = light_role(record)
    if role in ('gobo', 'area'):
        if not Path(record['path']).is_file():
            raise RuntimeError('Doku dosyası bulunamadı: ' + record['path'])
        kind = c4d.REDSHIFT_LIGHT_TYPE_PHYSICAL_SPOT if role == 'gobo' else c4d.REDSHIFT_LIGHT_TYPE_PHYSICAL_AREA
        reused = add_light(doc, record, kind)
        what = 'Gobo' if role == 'gobo' else 'Alan ışığı dokusu'
        frames = int(record.get('frames', 1))
        return (what + (' seçili ışığa atandı: ' if reused else ' yeni Redshift ışığıyla eklendi: ') + record['name'] +
                (' · ' + str(frames) + ' kare döngüde oynar' if frames > 1 else ''))
    if role == 'bokeh':
        if not Path(record['path']).is_file():
            raise RuntimeError('Bokeh görüntüsü bulunamadı: ' + record['path'])
        return 'Bokeh görüntüsü kameraya atandı: ' + set_bokeh(doc, record) + ' · ' + record['name']
    if record['kind'] == 'model':
        c4d.StopAllThreads()
        if not c4d.documents.MergeDocument(doc, record['path'],
                c4d.SCENEFILTER_OBJECTS | c4d.SCENEFILTER_MATERIALS):
            raise RuntimeError('Model C4D tarafından içe aktarılamadı.')
        c4d.EventAdd()
        return 'Model sahneye eklendi.'
    if record['category'] == 'HDRI ve Işıklar':
        if not Path(record['path']).is_file():
            raise RuntimeError('HDRI dosyası bulunamadı.')
        dome = c4d.BaseObject(c4d.Orslight)
        if dome is None:
            raise RuntimeError('Redshift ışık nesnesi kullanılamıyor.')
        dome.SetName(record['name'])
        dome[c4d.REDSHIFT_LIGHT_TYPE] = c4d.REDSHIFT_LIGHT_TYPE_DOME
        texture_id = c4d.DescID(
            c4d.DescLevel(c4d.REDSHIFT_LIGHT_DOME_TEX0, 1036765, c4d.Orslight),
            c4d.DescLevel(c4d.REDSHIFT_FILE_PATH, c4d.DTYPE_STRING, 0))
        dome[texture_id] = record['path']
        c4d.StopAllThreads()
        doc.StartUndo()
        try:
            doc.InsertObject(dome)
            doc.AddUndo(c4d.UNDOTYPE_NEWOBJ, dome)
        finally:
            doc.EndUndo()
        c4d.EventAdd()
        return 'HDRI, yeni Redshift Dome Light olarak sahneye eklendi.'
    c4d.StopAllThreads()
    data = material_data(record)
    _, report = converter.build_material(data, doc, options)
    projection = ('Triplanar ' + format_size(report['triplanar_size'])) if report['triplanar'] else 'UV'
    fallback = ('\nOpenPBR yerine Redshift Standard kullanıldı (OpenPBR\'da karşılığı yok: ' +
                ', '.join(report['fallback']) + ').') if report.get('fallback') else ''
    return ('Malzeme Yöneticisi’ne eklendi: ' + report['name'] + ' · ' + report['model'] + ' · ' + projection +
            fallback +
            '\nBağlı kanallar: ' + ', '.join(report['connected']) +
            '\nDosyalar kopyalanmadı. Nesneye atama yapılmadı.' +
            ('\nKabartma için nesnenin Redshift displacement/tessellation ayarlarını etkinleştirin.'
             if data.get('displacement') else '') +
            ('\n' + '\n'.join(report['notes']) if report.get('notes') else ''))


def source_preview(record):
    """Find a real source image. Never present it as a rendered material preview."""
    if record['kind'] == 'image':
        return record['path']
    if record.get('maps'):
        return record['maps'].get('base_color')
    if record['kind'] != 'usd':
        return None
    try:
        path = Path(record['path'])
        if path.stat().st_size > 16 * 1024 * 1024:
            return None
        text = path.read_text(encoding='utf-8-sig')
        match = re.search(r'string texture_variant\s*=\s*"([^"]+)"', text)
        if not match:
            return None
        variants = converter.named_block(text, r'variantSet\s+"texture_variant"\s*=')
        variant = converter.named_block(variants, r'"' + re.escape(match[1]) + r'"\s*(?=\{)')
        image = converter.named_block(variant, r'over\s+"image_base_color"')
        match = re.search(r'asset inputs:file\s*=\s*@([^@]+)@', image)
        candidate = (path.parent / match[1]).resolve() if match else None
        return str(candidate) if candidate and candidate.is_file() else None
    except (OSError, UnicodeError, ValueError):
        return None


def ready_preview(record):
    filename = record.get('preview')
    return filename if filename and Path(filename).is_file() else None


def preview_key(record, scene_path=None, options=None):
    scene = Path(scene_path) if scene_path else PREVIEW_SCENE
    if not scene.is_file():
        raise ValueError('Önizleme sahnesi bulunamadı. Sahne bu konumda kayıtlı olmalıdır: ' + str(scene))
    data = material_data(record)
    # Key by the model actually built (OpenPBR may fall back to Standard).
    options, _ = converter.effective_options(data, options)
    # Each model/projection combination is its own render.
    parts = [converter.VERSION, data['source'], str(Path(data['source']).stat().st_mtime_ns),
             'rs-sphere-v4-512', str(scene), str(scene.stat().st_mtime_ns), PREVIEW_TARGET,
             repr(sorted(data['direct'].items())), options['model'],
             'tri-%g' % options['triplanar_size'] if options['triplanar'] else 'uv']
    for name, image in sorted(data['images'].items()):
        stat = Path(image['path']).stat()
        parts.extend([name, image['path'], str(stat.st_mtime_ns), str(stat.st_size)])
    return hashlib.sha256('|'.join(parts).encode('utf8')).hexdigest()


def cached_preview(record, cache, scene_path=None, options=None):
    if record['category'] != 'Malzemeler':
        return None
    try:
        path = Path(cache) / (preview_key(record, scene_path, options) + '.png')
        return str(path) if path.is_file() else None
    except (OSError, ValueError):
        return None


def trim_cache(cache, maximum=200 * 1024 * 1024):
    # Only our SHA-named PNG files, directly inside this plugin's cache directory.
    files = [p for p in Path(cache).glob('*.png') if re.fullmatch(r'[0-9a-f]{64}\.png', p.name)]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    total = 0
    for path in files:
        total += path.stat().st_size
        if total > maximum:
            path.unlink()


def render_preview(record, cache, scene_path=None, options=None):
    scene = Path(scene_path) if scene_path else PREVIEW_SCENE
    if record['category'] != 'Malzemeler':
        raise RuntimeError('Küre önizlemesi yalnızca malzemeler içindir.')
    data = material_data(record)
    destination = Path(cache) / (preview_key(record, scene, options) + '.png')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not scene.is_file():
        raise RuntimeError('Önizleme sahnesi bulunamadı: ' + str(scene))
    c4d.StopAllThreads()
    doc = c4d.documents.LoadDocument(str(scene),
        c4d.SCENEFILTER_OBJECTS | c4d.SCENEFILTER_MATERIALS)
    if doc is None:
        raise RuntimeError('Önizleme C4D dosyası yüklenemedi.')
    # Never InsertBaseDocument or SaveDocument: the template stays unchanged on disk.
    doc.SetDocumentPath(str(scene.parent))
    targets = []
    def visit(obj):
        while obj:
            if obj.GetName() == PREVIEW_TARGET:
                targets.append(obj)
            visit(obj.GetDown())
            obj = obj.GetNext()
    visit(doc.GetFirstObject())
    if not targets:
        # Redshift's preview scenes keep the shaded mesh as a top-level 'Object'.
        obj = doc.GetFirstObject()
        while obj:
            if obj.GetName() == REDSHIFT_PREVIEW_TARGET:
                targets.append(obj)
            obj = obj.GetNext()
    if len(targets) != 1:
        raise RuntimeError('Önizleme sahnesinde tam bir adet önizleme nesnesi bulunmalı. Bulunan: ' + str(len(targets)))
    if doc.GetActiveBaseDraw().GetSceneCamera(doc) is None:
        raise RuntimeError('Önizleme sahnesinde aktif render kamerası yok: ' + str(scene))
    material, _ = converter.build_material(data, doc, options)
    target = targets[0]
    # The preview root can be a group; replace material overrides below it, too.
    tags = [tag for tag in target.GetTags() if tag.CheckType(c4d.Ttexture)]
    if tags:
        for tag in tags:
            tag.SetMaterial(material)
    else:
        tag = c4d.TextureTag()
        tag.SetMaterial(material)
        tag[c4d.TEXTURETAG_PROJECTION] = c4d.TEXTURETAG_PROJECTION_UVW
        target.InsertTag(tag)
    def replace_child_materials(obj):
        while obj:
            for child_tag in obj.GetTags():
                if child_tag.CheckType(c4d.Ttexture):
                    child_tag.SetMaterial(material)
            replace_child_materials(obj.GetDown())
            obj = obj.GetNext()
    replace_child_materials(target.GetDown())
    render = doc.GetActiveRenderData()
    if render[c4d.RDATA_RENDERENGINE] != 1036219:
        raise RuntimeError('Önizleme sahnesinin render motoru Redshift değil: ' + str(scene))
    width = max(1.0, float(render[c4d.RDATA_XRES]))
    height = max(1.0, float(render[c4d.RDATA_YRES]))
    # Redshift's scene is 150 px; render at the panel size so it stays sharp.
    factor = PREVIEW_SIZE / max(width, height)
    render[c4d.RDATA_XRES] = max(1, round(width * factor))
    render[c4d.RDATA_YRES] = max(1, round(height * factor))
    render[c4d.RDATA_FRAMESEQUENCE] = c4d.RDATA_FRAMESEQUENCE_CURRENTFRAME
    render[c4d.RDATA_SAVEIMAGE] = False
    render[c4d.RDATA_MULTIPASS_SAVEIMAGE] = False
    settings = render.GetDataInstance().GetClone(c4d.COPYFLAGS_NONE)
    bitmap = c4d.bitmaps.AllocateRenderBitmap(settings)
    if bitmap is None:
        raise RuntimeError('Önizleme belleği ayrılamadı.')
    c4d.StopAllThreads()
    result = c4d.documents.RenderDocument(doc, settings, bitmap,
        c4d.RENDERFLAGS_AUTO_SETUP | c4d.RENDERFLAGS_OCIO_BAKE_RENDERING)
    if result != c4d.RENDERRESULT_OK:
        raise RuntimeError('Redshift önizlemesi tamamlanamadı. Hata kodu: ' + str(result))
    if bitmap.Save(str(destination), c4d.FILTER_PNG, None, c4d.SAVEBIT_NONE) != c4d.IMAGERESULT_OK:
        raise RuntimeError('Önizleme önbelleğe kaydedilemedi.')
    trim_cache(cache)
    return str(destination)

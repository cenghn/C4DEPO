"""GSG ASCII USD/MaterialX -> Redshift material translation core.

Prototype 0.1: a deliberately limited, explicit GSG material translator.
Never executes source USD content or copies texture files.
"""
from pathlib import Path
import re
import traceback

VERSION = '0.7.0'
RS_SPACE = 'com.redshift3d.redshift4c4d.class.nodespace'
RS = 'com.redshift3d.redshift4c4d.nodes.core.'

# Parameter names verified against the installed Redshift StandardMaterial
# resource: Redshift/res/core/Data/Strings/en-US/rscore.json.
THIN_WALLED_PORT = 'refr_thin_walled'
SHEEN_PORTS = {'sheen': 'sheen_weight', 'sheen_color': 'sheen_color',
               'sheen_roughness': 'sheen_roughness'}
COAT_PORTS = {'coat': 'coat_weight', 'coat_color': 'coat_color',
              'coat_roughness': 'coat_roughness', 'coat_IOR': 'coat_ior',
              'coat_anisotropy': 'coat_aniso', 'coat_rotation': 'coat_aniso_rotation'}
# Standard Surface transmission -> RS Standard refraction. The IOR is shared with
# reflection (specular_IOR -> refl_ior) in both models. transmission_depth is
# converted to centimetres separately.
TRANSMISSION_PORTS = {'transmission': 'refr_weight', 'transmission_color': 'refr_color',
                      'transmission_extra_roughness': 'refr_roughness',
                      'transmission_scatter': 'ss_scatter_color',
                      'transmission_scatter_anisotropy': 'ss_phase'}
EMISSION_PORTS = {'emission': 'emission_weight', 'emission_color': 'emission_color'}
# Both models use nanometres for thin film thickness; 0 disables the layer.
THIN_FILM_PORTS = {'thin_film_thickness': 'thinfilm_thickness', 'thin_film_IOR': 'thinfilm_ior'}
EXTRA_PORTS = {**TRANSMISSION_PORTS, **EMISSION_PORTS, **THIN_FILM_PORTS}

# MaterialX Standard Surface -> RS OpenPBR Material (port names from the installed
# rscore.json "OpenPBRMaterial" block). Follows the OpenPBR specification's
# Standard Surface mapping. Unit or meaning changes are handled in build_material:
#   subsurface_radius (colour) -> subsurface_radius_scale, subsurface_scale -> subsurface_radius,
#   thin_film_thickness nm -> um, opacity colour -> float.
OPENPBR_PORTS = {
    'base': 'base_weight', 'base_color': 'base_color', 'diffuse_roughness': 'base_diffuse_roughness',
    'metalness': 'base_metalness',
    'specular': 'specular_weight', 'specular_color': 'specular_color', 'specular_IOR': 'specular_ior',
    'specular_roughness': 'specular_roughness', 'specular_anisotropy': 'specular_roughness_anisotropy',
    'transmission': 'transmission_weight', 'transmission_color': 'transmission_color',
    'transmission_scatter': 'transmission_scatter',
    'transmission_scatter_anisotropy': 'transmission_scatter_anisotropy',
    'subsurface': 'subsurface_weight', 'subsurface_color': 'subsurface_color',
    'subsurface_radius': 'subsurface_radius_scale', 'subsurface_scale': 'subsurface_radius',
    'subsurface_anisotropy': 'subsurface_scatter_anisotropy',
    'sheen': 'fuzz_weight', 'sheen_color': 'fuzz_color', 'sheen_roughness': 'fuzz_roughness',
    'coat': 'coat_weight', 'coat_color': 'coat_color', 'coat_roughness': 'coat_roughness',
    'coat_IOR': 'coat_ior', 'coat_anisotropy': 'coat_roughness_anisotropy',
    'thin_film_IOR': 'thin_film_ior', 'opacity': 'geometry_opacity'}
# Standard Surface inputs that have no faithful OpenPBR counterpart. Never dropped
# silently: such a material is built with Redshift Standard instead, which supports
# them, and the reason is reported. Rotation is an angle in Standard Surface but
# OpenPBR wants a tangent vector; emission/extra roughness have other units/meaning.
OPENPBR_REFUSED = {'specular_rotation': 'anisotropi yönü', 'coat_rotation': 'coat anisotropi yönü',
                   'transmission_extra_roughness': 'cam ek pürüzlülüğü', 'emission': 'ışık yayma'}

MODELS = {'standard': 'Redshift Standard', 'openpbr': 'OpenPBR'}
DEFAULT_OPTIONS = {'model': 'standard', 'triplanar': False, 'triplanar_size': 100.0}


def normalize_options(options):
    result = dict(DEFAULT_OPTIONS)
    result.update(options or {})
    if result['model'] not in MODELS:
        result['model'] = 'standard'
    result['triplanar'] = bool(result['triplanar'])
    size = float(result['triplanar_size'])
    result['triplanar_size'] = size if 0.01 <= size <= 100000 else DEFAULT_OPTIONS['triplanar_size']
    return result


def openpbr_blockers(data):
    """Readable reasons OpenPBR cannot represent this source faithfully (empty = fine)."""
    values, direct = data['values'], data['direct']
    reasons = [label for key, label in OPENPBR_REFUSED.items()
               if values.get(key, 0) not in (0, 0.0, (0.0, 0.0, 0.0)) or key in direct]
    if 'thin_film_thickness' in direct:
        reasons.append('dokulu ince film')
    return reasons


def effective_options(data, options):
    """The options actually used: OpenPBR falls back to Redshift Standard when needed."""
    options = normalize_options(options)
    reasons = openpbr_blockers(data) if options['model'] == 'openpbr' else []
    if reasons:
        options = dict(options, model='standard')
    return options, reasons


class ImportProblem(ValueError):
    pass


def block_at(text, opening):
    """Read a braced USDA scope, ignoring braces inside strings and comments."""
    depth = 0
    quoted = escaped = comment = False
    for index in range(opening, len(text)):
        char = text[index]
        if comment:
            if char == '\n':
                comment = False
            continue
        if quoted:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
            continue
        if char == '#':
            comment = True
        elif char == '"':
            quoted = True
        elif char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return text[opening + 1:index]
    raise ImportProblem('USD kapsam parantezleri tamamlanmamis.')


def named_block(text, pattern):
    match = re.search(pattern, text)
    if not match:
        raise ImportProblem('Beklenen GSG USD yapisi bulunamadi: ' + pattern)
    return block_at(text, text.index('{', match.end()))


def parse_gsg(path):
    path = Path(path).resolve()
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ImportProblem('Bu prototip en fazla 16 MB USD okur.')
    try:
        text = path.read_text(encoding='utf-8-sig')
    except UnicodeError:
        raise ImportProblem('Bu surum yalnizca metin USDA icerigini destekler; binary USDC desteklenmiyor.')
    if not text.startswith('#usda 1.0'):
        raise ImportProblem('Metin USDA 1.0 basligi bulunamadi.')
    name_match = re.search(r'defaultPrim\s*=\s*"([^"]+)"', text)
    variant_match = re.search(r'string texture_variant\s*=\s*"([^"]+)"', text)
    if not name_match or not variant_match:
        raise ImportProblem('GSG defaultPrim veya texture_variant bulunamadi.')
    name, variant = name_match[1], variant_match[1]
    source = named_block(text, r'class\s+"__mtl_src__"')
    surface = named_block(source, r'def Shader\s+"standard_surface"')
    if 'ND_standard_surface_surfaceshader' not in surface:
        raise ImportProblem('Yalniz MaterialX Standard Surface destekleniyor.')
    if not re.search(r'outputs:mtlx:surface\.connect\s*=\s*</__mtl_src__/' + re.escape(name) + r'/standard_surface\.outputs:surface>', source):
        raise ImportProblem('Beklenmeyen MaterialX yuzey cikisi.')
    allowed_ids = {'ND_standard_surface_surfaceshader', 'ND_image_color3',
                   'ND_image_float', 'ND_image_vector3', 'ND_normalmap_float', 'ND_normalmap',
                   'ND_displacement_float', 'ND_subtract_float'}
    ids = set(re.findall(r'info:id\s*=\s*"([^"]+)"', source))
    unsupported = ids - allowed_ids
    if unsupported:
        raise ImportProblem('Bu ilk surum bu dugumleri henuz desteklemiyor: ' + ', '.join(sorted(unsupported)))
    variants = named_block(text, r'variantSet\s+"texture_variant"\s*=')
    selected = named_block(variants, r'"' + re.escape(variant) + r'"\s*(?=\{)')
    images = {}
    for match in re.finditer(r'def Shader\s+"(image_[^"]+)"', source):
        node_name = match[1]
        shader = block_at(source, source.index('{', match.end()))
        binding = named_block(selected, r'over\s+"' + re.escape(node_name) + r'"')
        file_match = re.search(r'asset inputs:file\s*=\s*@([^@]+)@', binding)
        if not file_match:
            raise ImportProblem('Doku yolu yok: ' + node_name)
        file_path = (path.parent / file_match[1]).resolve()
        if not file_path.is_file():
            raise ImportProblem('Doku bulunamadi: ' + str(file_path))
        space = re.search(r'colorSpace\s*=\s*"([^"]+)"', shader)
        images[node_name] = {'path': str(file_path), 'space': space[1] if space else 'data'}
    # Interface defaults precede shader definitions. No evaluation of source expressions.
    interface = source.split('def Shader', 1)[0]
    values = {}
    for match in re.finditer(r'\b(float|color3f|bool) inputs:(\w+)\s*=\s*(\([^)]*\)|true\b|false\b|[-+\d.eE]+)', interface):
        kind, key, literal = match.groups()
        if kind == 'color3f':
            value = tuple(float(part.strip()) for part in literal.strip('()').split(','))
            if len(value) != 3:
                raise ImportProblem('Gecersiz renk: ' + key)
        elif kind == 'bool':
            if literal.lower() not in ('true', 'false', '0', '1'):
                raise ImportProblem('Geçersiz bool: ' + key)
            value = literal.lower() in ('true', '1')
        else:
            value = float(literal)
        values[key] = value
    direct = {}
    for match in re.finditer(r'inputs:(\w+)\.connect\s*=\s*<([^>]+)>', surface):
        key, target = match.groups()
        if '/image_' in target:
            node = target.rsplit('/', 1)[1].split('.outputs:')[0]
            if node not in images:
                raise ImportProblem('Bagli doku dugumu bulunamadi: ' + node)
            direct[key] = node
        elif '/normalmap_' not in target and not target.endswith('.inputs:' + key):
            raise ImportProblem('Desteklenmeyen baglanti: ' + target)
    mapped = {'base_color', 'metalness', 'specular_roughness', 'specular_color', 'specular',
              'specular_anisotropy', 'specular_rotation', 'opacity', 'subsurface',
              'subsurface_scale', 'subsurface_color', 'subsurface_radius',
              'sheen', 'sheen_color', 'sheen_roughness'} | set(COAT_PORTS) | set(EXTRA_PORTS)
    bad_maps = set(direct) - mapped
    if bad_maps:
        raise ImportProblem('Bu ilk surum bu doku kanallarini desteklemiyor: ' + ', '.join(sorted(bad_maps)))
    # Dispersion uses a different parameterisation in RS (Abbe number); not translated yet.
    if values.get('transmission_dispersion', 0) != 0 or 'transmission_dispersion' in direct:
        raise ImportProblem('Bu sürüm etkin transmission_dispersion özelliğini henüz desteklemiyor.')
    if 'transmission_depth' in direct:
        raise ImportProblem('Dokulu transmission_depth henüz desteklenmiyor.')
    transmission_depth_cm = 0.0
    if values.get('transmission_depth', 0):
        unit = re.search(r'metersPerUnit\s*=\s*([-+\d.eE]+)', text)
        if not unit:
            raise ImportProblem('transmission_depth için USD uzunluk birimi eksik.')
        transmission_depth_cm = float(values['transmission_depth']) * float(unit[1]) * 100.0
    if values.get('coat', 0) or 'coat' in direct:
        for key in ('coat_affect_color', 'coat_affect_roughness'):
            if values.get(key, 0):
                raise ImportProblem('Coat katmanında bu ek ayar henüz desteklenmiyor: ' + key)
    normal_scale = None
    if 'image_normal' in images:
        normal_shader = named_block(source, r'def Shader\s+"normalmap_normal"')
        if 'image_normal.outputs:out' not in normal_shader:
            raise ImportProblem('Beklenmeyen normal haritasi baglantisi.')
        scale = re.search(r'float inputs:scale\s*=\s*([-+\d.eE]+)', normal_shader)
        normal_scale = float(scale[1]) if scale else 1.0
    displacement = None
    if 'image_displacement' in images:
        shader = named_block(source, r'def Shader\s+"displacement"')
        if 'ND_displacement_float' not in shader or 'outputs:mtlx:displacement.connect' not in source:
            raise ImportProblem('Beklenmeyen displacement yapısı.')
        midpoint = 0.0
        if 'displacement_midpoint.outputs:out' in shader:
            subtract = named_block(source, r'def Shader\s+"displacement_midpoint"')
            if 'ND_subtract_float' not in subtract or 'image_displacement.outputs:out' not in subtract:
                raise ImportProblem('Beklenmeyen displacement orta değer bağlantısı.')
            mid = re.search(r'float inputs:in2\s*=\s*([-+\d.eE]+)', subtract)
            if not mid:
                raise ImportProblem('Displacement orta değeri okunamadı.')
            midpoint = float(mid[1])
        elif 'image_displacement.outputs:out' not in shader:
            raise ImportProblem('Displacement doku bağlantısı okunamadı.')
        scale = re.search(r'float inputs:scale\s*=\s*([-+\d.eE]+)', shader)
        unit = re.search(r'metersPerUnit\s*=\s*([-+\d.eE]+)', text)
        if not scale or not unit:
            raise ImportProblem('Displacement ölçeği veya USD uzunluk birimi eksik.')
        displacement = {'image': 'image_displacement', 'midpoint': midpoint,
                        'scale': float(scale[1]) * float(unit[1]) * 100.0}
    return {'name': name, 'variant': variant, 'source': str(path), 'images': images,
            'values': values, 'direct': direct, 'normal_scale': normal_scale,
            'displacement': displacement, 'transmission_depth_cm': transmission_depth_cm}


def port(node, name, output=False):
    result = (node.GetOutputs() if output else node.GetInputs()).FindChild(name)
    if result.IsNullValue():
        raise ImportProblem('Redshift giris/cikisi bulunamadi: ' + name)
    return result


def compatible_port(node, candidates, output=False):
    """Resolve known spelling variants from the loaded Redshift node definition."""
    children = list((node.GetOutputs() if output else node.GetInputs()).GetChildren())
    def normalized(value):
        return re.sub(r'[^a-z0-9]', '', value.lower())
    wanted = {normalized(name) for name in candidates}
    for child in children:
        suffix = str(child.GetId()).rsplit('.', 1)[-1]
        if normalized(suffix) in wanted:
            return child
    if output and len(children) == 1:
        return children[0]
    raise ImportProblem('Redshift giriş/çıkışı bulunamadı: ' + ', '.join(candidates))


def surface_port(node, prefix, name):
    """Exact Redshift port id first; tolerate capitalisation differences in the id."""
    found = (node.GetInputs()).FindChild(prefix + name)
    return found if not found.IsNullValue() else compatible_port(node, [name])


def build_material(data, doc, options=None, insert=True):
    options, fallback = effective_options(data, options)
    build = build_openpbr if options['model'] == 'openpbr' else build_standard
    material, report = build(data, doc, options, insert)
    report['fallback'] = fallback
    return material, report


def add_triplanar(graph, terminal, options):
    """One RS UV Context Projection in Tri-Planar mode on the Output's UV Context:
    every texture sampler, the normal/bump map and displacement share it."""
    import maxon
    context = graph.AddChild('', maxon.Id(RS + 'uvcontextprojection'))
    context.SetValue('net.maxon.node.base.name', 'Triplanar')
    compatible_port(context, ['proj_type']).SetPortValue(TRIPLANAR_ENUM['proj_type'])
    compatible_port(context, ['proj_space']).SetPortValue(TRIPLANAR_ENUM['proj_space'])
    compatible_port(context, ['coord_physical_size']).SetPortValue(True)
    compatible_port(context, ['coord_uniform_size']).SetPortValue(True)
    size = float(options['triplanar_size'])
    for axis in ('coord_size_x', 'coord_size_y', 'coord_size_z'):
        compatible_port(context, [axis]).SetPortValue(size)
    compatible_port(context, ['outcontext', 'out_context'], True).Connect(
        compatible_port(terminal, ['uvcontext', 'uv_context', 'rs_uv_context']))


# RS UV Context Projection enums, verified on the live node in C4D 2027.1 (2026-12-03):
# proj_type 2 = "Tri-Planar"; proj_space 1 = "Object" (node default is 2 = Reference Object).
# Object space keeps the texture attached when the object moves.
TRIPLANAR_ENUM = {'proj_type': 2, 'proj_space': 1}


def insert_material(doc, material):
    import c4d
    # Insert only after a complete graph succeeds. One undo removes the imported material.
    doc.StartUndo()
    try:
        doc.InsertMaterial(material)
        doc.AddUndo(c4d.UNDOTYPE_NEWOBJ, material)
        doc.SetActiveMaterial(material)
    finally:
        doc.EndUndo()
    material.Message(c4d.MSG_UPDATE)
    c4d.EventAdd()


def add_textures(graph, data):
    import maxon
    image_nodes = {}
    for name, info in data['images'].items():
        texture = graph.AddChild('', maxon.Id(RS + 'texturesampler'))
        texture.SetValue('net.maxon.node.base.name', name)
        bundle = port(texture, RS + 'texturesampler.tex0')
        bundle.FindChild('path').SetPortValue(maxon.Url(info['path']))
        color_port = bundle.FindChild('colorspace')
        if color_port.IsNullValue():
            raise ImportProblem('Texture renk uzayi girisi bulunamadi.')
        color_port.SetPortValue('sRGB' if info['space'] == 'srgb_texture' else 'Raw')
        image_nodes[name] = texture
    return image_nodes


def add_normal_and_displacement(graph, terminal, data, image_nodes, bump_target, connected):
    import maxon
    if data['normal_scale'] is not None:
        bump = graph.AddChild('', maxon.Id(RS + 'bumpmap'))
        port(bump, RS + 'bumpmap.inputtype').SetPortValue(1)
        port(bump, RS + 'bumpmap.scale').SetPortValue(data['normal_scale'])
        port(image_nodes['image_normal'], RS + 'texturesampler.outcolor', True).Connect(
            port(bump, RS + 'bumpmap.input'))
        port(bump, RS + 'bumpmap.out', True).Connect(bump_target)
        connected.append('normal')
    elif data.get('height_bump'):
        # Grey-scale bump map: Bump Map node in Height Field mode (input type 0).
        bump = graph.AddChild('', maxon.Id(RS + 'bumpmap'))
        port(bump, RS + 'bumpmap.inputtype').SetPortValue(0)
        port(image_nodes[data['height_bump']], RS + 'texturesampler.outcolor', True).Connect(
            port(bump, RS + 'bumpmap.input'))
        port(bump, RS + 'bumpmap.out', True).Connect(bump_target)
        connected.append('bump')
    displacement = data.get('displacement')
    if displacement:
        disp = graph.AddChild('', maxon.Id(RS + 'displacement'))
        compatible_port(disp, ['scale']).SetPortValue(displacement['scale'])
        compatible_port(disp, ['map_encoding', 'mapencoding', 'encoding']).SetPortValue(1)
        compatible_port(disp, ['oldrange_min', 'oldrangemin']).SetPortValue(0.0)
        compatible_port(disp, ['oldrange_max', 'oldrangemax']).SetPortValue(1.0)
        compatible_port(disp, ['newrange_min', 'newrangemin']).SetPortValue(-displacement['midpoint'])
        compatible_port(disp, ['newrange_max', 'newrangemax']).SetPortValue(1.0 - displacement['midpoint'])
        port(image_nodes[displacement['image']], RS + 'texturesampler.outcolor', True).Connect(
            compatible_port(disp, ['texmap', 'tex_map', 'input']))
        compatible_port(disp, ['out', 'outdisplacement'], True).Connect(
            compatible_port(terminal, ['displacement']))
        connected.append('displacement')


def new_graph(data):
    import c4d
    import maxon
    material = c4d.BaseMaterial(c4d.Mmaterial)
    material.SetName(data['name'])
    graph = material.GetNodeMaterialReference().CreateEmptyGraph(maxon.Id(RS_SPACE))
    if graph.IsNullValue():
        raise ImportProblem('Redshift dugum alani kullanilamiyor.')
    return material, graph


def report_for(data, connected, image_nodes, options):
    return {'name': data['name'], 'source': data['source'], 'variant': data['variant'],
            'connected': connected, 'texture_count': len(image_nodes), 'copied_files': 0,
            'notes': data.get('notes', []), 'model': MODELS[options['model']],
            'triplanar': options['triplanar'], 'triplanar_size': options['triplanar_size']}


def build_openpbr(data, doc, options, insert=True):
    import maxon
    material, graph = new_graph(data)
    connected = []
    prefix = RS + 'openpbrmaterial.'
    values, direct = data['values'], data['direct']
    with graph.BeginTransaction() as transaction:
        terminal = graph.AddChild('', maxon.Id('com.redshift3d.redshift4c4d.node.output'))
        surface = graph.AddChild('', maxon.Id(RS + 'openpbrmaterial'))
        compatible_port(surface, ['outcolor'], True).Connect(
            port(terminal, 'com.redshift3d.redshift4c4d.node.output.surface'))
        for source, destination in OPENPBR_PORTS.items():
            if source not in values or source in direct:
                continue
            value = values[source]
            if source == 'opacity':
                # OpenPBR opacity is a single coverage value.
                value = sum(value) / 3.0 if isinstance(value, tuple) else float(value)
            elif isinstance(value, tuple):
                value = maxon.Color(*value)
            surface_port(surface, prefix, destination).SetPortValue(value)
        thickness = float(values.get('thin_film_thickness', 0) or 0)
        if thickness:
            surface_port(surface, prefix, 'thin_film_weight').SetPortValue(1.0)
            surface_port(surface, prefix, 'thin_film_thickness').SetPortValue(thickness / 1000.0)
        if data.get('transmission_depth_cm'):
            surface_port(surface, prefix, 'transmission_depth').SetPortValue(float(data['transmission_depth_cm']))
        if 'thin_walled' in values:
            surface_port(surface, prefix, 'geometry_thin_walled').SetPortValue(bool(values['thin_walled']))
        image_nodes = add_textures(graph, data)
        for channel, image_name in direct.items():
            output = port(image_nodes[image_name], RS + 'texturesampler.outcolor', True)
            output.Connect(surface_port(surface, prefix, OPENPBR_PORTS[channel]))
            connected.append(channel)
        add_normal_and_displacement(graph, terminal, data, image_nodes,
                                    surface_port(surface, prefix, 'geometry_normal'), connected)
        if options['triplanar']:
            add_triplanar(graph, terminal, options)
        transaction.Commit()
    if insert:
        insert_material(doc, material)
    return material, report_for(data, connected, image_nodes, options)


def build_standard(data, doc, options, insert=True):
    import maxon
    material, graph = new_graph(data)
    connected = []
    with graph.BeginTransaction() as transaction:
        terminal = graph.AddChild('', maxon.Id('com.redshift3d.redshift4c4d.node.output'))
        surface = graph.AddChild('', maxon.Id(RS + 'standardmaterial'))
        port(surface, RS + 'standardmaterial.outcolor', True).Connect(
            port(terminal, 'com.redshift3d.redshift4c4d.node.output.surface'))
        scalar_map = {'base': 'base_color_weight', 'base_color': 'base_color', 'metalness': 'metalness',
                      'diffuse_roughness': 'diffuse_roughness', 'specular': 'refl_weight',
                      'specular_color': 'refl_color', 'specular_roughness': 'refl_roughness',
                      'specular_IOR': 'refl_ior', 'specular_anisotropy': 'refl_aniso',
                      'specular_rotation': 'refl_aniso_rotation', 'opacity': 'opacity_color',
                      'subsurface': 'ms_amount', 'subsurface_color': 'ms_color',
                      'subsurface_radius': 'ms_radius', 'subsurface_scale': 'ms_radius_scale',
                      'subsurface_anisotropy': 'ms_phase'}
        scalar_map.update(SHEEN_PORTS)
        scalar_map.update(COAT_PORTS)
        scalar_map.update(EXTRA_PORTS)
        for source, destination in scalar_map.items():
            if source not in data['values'] or source in data['direct']:
                continue
            value = data['values'][source]
            if isinstance(value, tuple):
                value = maxon.Color(*value)
            port(surface, RS + 'standardmaterial.' + destination).SetPortValue(value)
        if data.get('transmission_depth_cm'):
            port(surface, RS + 'standardmaterial.ss_depth').SetPortValue(float(data['transmission_depth_cm']))
        if 'thin_walled' in data['values']:
            port(surface, RS + 'standardmaterial.' + THIN_WALLED_PORT).SetPortValue(bool(data['values']['thin_walled']))
        image_nodes = add_textures(graph, data)
        map_ports = {'base_color': 'base_color', 'metalness': 'metalness',
                     'specular_roughness': 'refl_roughness', 'specular_color': 'refl_color',
                     'specular': 'refl_weight', 'specular_anisotropy': 'refl_aniso',
                     'specular_rotation': 'refl_aniso_rotation', 'opacity': 'opacity_color',
                     'subsurface': 'ms_amount', 'subsurface_color': 'ms_color',
                     'subsurface_radius': 'ms_radius', 'subsurface_scale': 'ms_radius_scale'}
        map_ports.update(SHEEN_PORTS)
        map_ports.update(COAT_PORTS)
        map_ports.update(EXTRA_PORTS)
        for channel, image_name in data['direct'].items():
            port(image_nodes[image_name], RS + 'texturesampler.outcolor', True).Connect(
                port(surface, RS + 'standardmaterial.' + map_ports[channel]))
            connected.append(channel)
        add_normal_and_displacement(graph, terminal, data, image_nodes,
                                    port(surface, RS + 'standardmaterial.bump_input'), connected)
        if options['triplanar']:
            add_triplanar(graph, terminal, options)
        transaction.Commit()
    if insert:
        insert_material(doc, material)
    return material, report_for(data, connected, image_nodes, options)


def import_file(path, doc=None):
    import c4d
    if doc is None:
        doc = c4d.documents.GetActiveDocument()
    if doc is None:
        raise ImportProblem('Acik Cinema 4D belgesi yok.')
    return build_material(parse_gsg(path), doc)


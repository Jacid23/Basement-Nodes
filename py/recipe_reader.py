"""Read embedded generation settings for the BasementUI Metadata Viewer."""

import json
import os
import re
import shutil
import subprocess
from collections import deque
from pathlib import Path

import folder_paths
from PIL import Image

from .safe_paths import child_path

IMAGE_FORMATS = {
    '.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP',
    '.gif': 'GIF', '.bmp': 'BMP', '.tif': 'TIFF', '.tiff': 'TIFF', '.avif': 'AVIF',
}

PARAMETER_KEYS = {
    "Steps": "steps", "Sampler": "sampler", "Schedule type": "scheduler", "CFG scale": "cfg", "Seed": "seed",
    "Model": "model", "Base model": "base_model", "VAE": "vae", "CLIP": "clip", "Text encoder": "txt_encoder",
    "Lora": "loras", "Original size": "original_size_bytes", "Size": "size",
}


def _json(value):
    if isinstance(value, str) and value.lstrip().startswith(('{', '[')):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def _get(record, *names):
    if not isinstance(record, dict):
        return None
    lowered = {key.lower(): value for key, value in record.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value is not None and value != '':
            return value
    return None


def _text(value):
    if isinstance(value, dict):
        return _text(_get(value, 'x-default', 'value', 'name', 'model'))
    if isinstance(value, list):
        return '; '.join(filter(None, (_text(item) for item in value)))
    return '' if value is None else str(value)


def _filename(value):
    return _text(value).replace('\\', '/').rsplit('/', 1)[-1]


def _loras(value):
    value = _json(value)
    if isinstance(value, dict) and '__value__' in value:
        value = _json(value['__value__'])
    if isinstance(value, str):
        matches = re.findall(r'<(?:lora|lyco|lycoris):([^:>]+):([^:>]+)(?::[^>]*)?>', value, re.I)
        return '; '.join(f'{_filename(name)} x{weight}' for name, weight in matches) if matches else value
    if isinstance(value, dict):
        value = [value]
    result = []
    for item in value or []:
        if not isinstance(item, dict) or any(str(item.get(key, True)).lower() == 'false' for key in ('active', 'on', 'enabled')):
            continue
        name = _filename(_get(item, 'name', 'lora', 'lora_name', 'model'))
        weight = _get(item, 'strength', 'strength_model', 'weight', 'model_weight')
        clip = _get(item, 'clipStrength', 'strength_clip', 'clip_strength')
        if str(weight) in ('0', '0.0') and (clip is None or str(clip) in ('0', '0.0')):
            continue
        if name:
            result.append(name + (f' x{weight}' if weight is not None else '') + (f' (CLIP {clip})' if clip is not None and clip != weight else ''))
    return '; '.join(result)


def _comfy_fields(nodes, *, settings=False):
    if not isinstance(nodes, dict):
        return {}
    nodes = {str(key): node for key, node in nodes.items() if isinstance(node, dict) and isinstance(node.get('inputs'), dict)}

    def linked(value):
        return isinstance(value, list) and len(value) == 2 and isinstance(value[0], (str, int)) and str(value[0]) in nodes and isinstance(value[1], int)

    def upstream(start):
        queue, seen = deque(start), {}
        while queue:
            key = queue.popleft()
            if key in seen:
                continue
            seen[key] = nodes[key]
            queue.extend(str(value[0]) for value in nodes[key]['inputs'].values() if linked(value))
        return seen

    def resolve(value, names):
        if not linked(value):
            return value if isinstance(value, (str, int, float)) else None
        for node in upstream([str(value[0])]).values():
            for name in names:
                candidate = node['inputs'].get(name)
                if isinstance(candidate, (str, int, float)) and candidate != '':
                    return candidate
        return None

    sinks = [key for key, node in nodes.items() if re.search(r'save|previewimage', node.get('class_type', ''), re.I)]
    branch = upstream(sinks) if sinks else nodes
    image_branch = branch
    samplers = [key for key in branch if re.search('sampler', nodes[key].get('class_type', ''), re.I)]
    sampler = next((key for key in samplers if any(name in nodes[key]['inputs'] for name in ('positive', 'guider'))), None)
    if sampler is None:
        return {}
    inputs = nodes[sampler]['inputs']
    branch = upstream([sampler])
    fields = {}
    mappings = {
        'seed': ('seed', ('seed', 'noise_seed', 'value')),
        'steps': ('steps', ('steps', 'steps_total', 'num_inference_steps', 'value')),
        'cfg': ('cfg', ('cfg', 'cfg_scale', 'guidance', 'value')),
        'sampler': ('sampler_name', ('sampler_name', 'sampler', 'value')),
        'scheduler': ('scheduler', ('scheduler', 'schedule_type', 'value')),
        'prompt': ('positive', ('text_0', 'populated_text', 'text', 'prompt', 'positive_prompt', 'multiline_text', 'value')),
        'negative': ('negative', ('text_0', 'text', 'prompt', 'negative_prompt', 'multiline_text', 'value')),
        'model': ('model', ('unet_name', 'diffusion_model_name', 'ckpt_name', 'checkpoint_name', 'model_name')),
    }
    for name in ('denoise', 'add_noise', 'start_at_step', 'end_at_step', 'return_with_leftover_noise'):
        mappings[name] = (name, (name, 'value'))
    # Advanced samplers keep their parameters on connected noise/guider/sigma nodes.
    guider = nodes.get(str(inputs.get('guider', [None])[0]), {}).get('inputs', {}) if linked(inputs.get('guider')) else {}
    for output, (source, terminals) in mappings.items():
        value = inputs.get(source, guider.get(source))
        if output == 'seed' and value is None:
            value = inputs.get('noise_seed')
        if value is None:
            socket = {'seed': 'noise', 'steps': 'sigmas', 'scheduler': 'sigmas', 'cfg': 'guider', 'sampler': 'sampler'}.get(output)
            value = inputs.get(socket)
        resolved = resolve(value, terminals)
        if resolved is not None:
            fields[output] = resolved
    loras, entries = [], []
    for node in branch.values():
        data = node['inputs']
        for output, names in {
            'vae': ('vae_name',), 'clip': ('clip_name', 'clip_name1'),
            'txt_encoder': ('t5_name', 'text_encoder_name', 'txt_encoder'),
        }.items():
            if output not in fields:
                value = _get(data, *names)
                if isinstance(value, str):
                    fields[output] = value
        if str(_get(data, 'clip_type', 'type')).lower() == 'krea2' and fields.get('clip'):
            if not settings:
                fields['txt_encoder'], fields['clip'] = fields['clip'], 'Not used'
            fields['base_model'] = 'Krea2'
        if node.get('class_type') == 'BasementLoader':
            fields['clip_type'] = data.get('clip_type')
        if re.search('lora|lycoris', node.get('class_type', ''), re.I):
            if data.get('lora_name'):
                loras.append(_loras(dict(data, name=data['lora_name'])))
            if 'loras' in data and not linked(data['loras']):
                loras.append(_loras(data['loras']))
            loras.extend(_loras(value) for key, value in data.items() if re.fullmatch(r'lora_\d+', key))
            stack = _json(data.get('loras', []))
            if isinstance(stack, dict):
                stack = _json(stack.get('__value__', []))
            stack = stack if isinstance(stack, list) and not linked(stack) else []
            if data.get('lora_name'):
                stack = [dict(data, name=data['lora_name'])]
            stack = stack + [value for key, value in data.items() if re.fullmatch(r'lora_\d+', key) and isinstance(value, dict)]
            group = []
            for entry in stack:
                if not isinstance(entry, dict) or not _loras(entry):
                    continue
                strength = _get(entry, 'strength', 'strength_model', 'weight', 'model_weight')
                clip = _get(entry, 'clipStrength', 'strength_clip', 'clip_strength')
                group.append({'name': _text(_get(entry, 'name', 'lora', 'lora_name', 'model')),
                              'strength': float(strength if strength is not None else 1),
                              'clipStrength': float(clip if clip is not None else strength if strength is not None else 1), 'active': True})
            entries[0:0] = group
    # The decoding VAE is downstream of the sampler, unlike model/CLIP inputs.
    for node in image_branch.values():
        if node.get('class_type') in ('VAEDecode', 'VAEDecodeTiled'):
            vae = resolve(node['inputs'].get('vae'), ('vae_name',))
            if vae is not None:
                fields['vae'] = vae
                break
    fields['loras'] = '; '.join(filter(None, reversed(loras)))
    if settings:
        fields['lora_entries'] = entries
    return fields


def _invoke_fields(data):
    if not isinstance(data, dict):
        return {}
    fields = {}
    for output, names in {
        'prompt': ('positive_prompt', 'prompt'), 'negative': ('negative_prompt',),
        'model': ('model',), 'vae': ('vae', 'vae_model'),
        'clip': ('clip_embed_model', 'clip'), 'txt_encoder': ('t5_encoder', 'text_encoder', 't5_encoder_model'),
        'steps': ('steps',), 'seed': ('seed',), 'cfg': ('cfg_scale', 'guidance', 'cfg'),
        'sampler': ('sampler', 'scheduler'), 'scheduler': ('sigma_schedule', 'scheduler'),
        'base_model': ('base_model',),
    }.items():
        value = _get(data, *names)
        if value is not None:
            fields[output] = value
    model = data.get('model')
    if isinstance(model, dict) and model.get('base'):
        fields['base_model'] = model['base']
    if 'loras' in data:
        fields['loras'] = _loras(data['loras'])
    return fields


def normalize_metadata(record, width, height):
    """Keep the kit's source-specific rules; missing fields stay unknown."""
    fields = {}
    # Parameters are also what Basement's normalized PNG/WebP/JPEG files embed.
    for name in ('PNG:Parameters', 'Parameters', 'ExifIFD:UserComment', 'EXIF:UserComment', 'IFD0:ImageDescription', 'PNG:Comment'):
        value = _get(record, name)
        if isinstance(value, str) and re.search(r'(?:^|\n)\s*Steps:', value):
            settings = next(line.strip() for line in reversed(value.splitlines()) if line.strip().startswith('Steps:'))
            pairs = dict(part.split(':', 1) for part in re.split(r',\s*(?=[A-Za-z][A-Za-z0-9 _-]*:)', settings) if ':' in part)
            fields.update({PARAMETER_KEYS[key.strip()]: text.strip() for key, text in pairs.items() if key.strip() in PARAMETER_KEYS})
            for key, text in pairs.items():
                if re.fullmatch(r'Module \d+', key, re.I):
                    output = 'txt_encoder' if re.search('qwen|t5|text.encoder', text, re.I) else 'vae' if re.search('vae|(?:^|[/_ -])ae(?:[._ -]|$)', text, re.I) else 'clip' if re.search('clip', text, re.I) else None
                    if output:
                        fields.setdefault(output, text.strip())
            # Everything before the settings line can include multiline positive and negative prompts.
            body = value.rsplit(settings, 1)[0]
            positive, marker, negative = body.partition('Negative prompt:')
            if positive.strip():
                fields['prompt'] = positive.strip()
            if marker:
                fields['negative'] = negative.strip()
            break
    graph = _json(_get(record, 'PNG:Invokeai_graph', 'invokeai_graph'))
    if isinstance(graph, dict):
        for key, node in graph.get('nodes', {}).items():
            if not isinstance(node, dict):
                continue
            parsed = _invoke_fields(node) if node.get('type') == 'core_metadata' or 'model_loader' in node.get('type', '') else {}
            if str(key).startswith('positive_prompt:'):
                parsed['prompt'] = node.get('value')
            if str(key).startswith('seed:'):
                parsed['seed'] = node.get('value')
            if str(key).startswith('lora_selector:'):
                parsed['loras'] = _loras({'model': node.get('lora'), 'weight': node.get('weight')})
                parsed['loras'] = '; '.join(filter(None, (fields.get('loras'), parsed['loras'])))
            fields.update({key: value for key, value in parsed.items() if value is not None})
    invoke = _json(_get(record, 'PNG:Invokeai_metadata', 'invokeai_metadata'))
    fields.update({key: value for key, value in _invoke_fields(invoke).items() if key not in fields})
    comfy = _json(_get(record, 'PNG:Prompt', 'prompt'))
    fields.update({key: value for key, value in _comfy_fields(comfy).items() if key not in fields})

    # SD WebUI JSON may sit inside a PNG description, JPEG comment, or XMP.
    queue = deque(record.values())
    while queue:
        value = _json(queue.popleft())
        if isinstance(value, dict):
            positive = _get(value, 'positive_prompt', 'positivePrompt')
            if positive and (str(value.get('source', '')).lower().replace(' ', '') == 'sdwebui' or _get(value, 'cfgscale', 'cfg_scale', 'ss_steps') is not None):
                parsed = _invoke_fields(value)
                parsed['prompt'] = positive
                for output, aliases in {'negative': ('negativePrompt',), 'cfg': ('cfgscale',), 'steps': ('ss_steps',), 'model': ('model_name', 'sd_model_name')}.items():
                    item = _get(value, *aliases)
                    if item is not None:
                        parsed[output] = item
                fields.update(parsed)
                break
            queue.extend(value.values())
        elif isinstance(value, list):
            queue.extend(value)

    for output, names in {
        'prompt': ('XMP-exif:UserComment', 'XMP-dc:Description', 'IFD0:ImageDescription', 'IFD0:XPComment'),
        'model': ('XMP-dc:Title', 'IFD0:XPTitle'), 'seed': ('XMP-dc:Rights', 'IFD0:Copyright'),
        'cfg': ('XMP-dc:Creator', 'IFD0:Artist'), 'steps': ('XMP-xmp:CreatorTool', 'ExifIFD:LensModel'),
    }.items():
        text = _text(_get(record, *names))
        if output == 'steps' and not re.fullmatch(r'(?:steps_)?\d+', text):
            continue
        if text and output not in fields:
            fields[output] = re.sub(r'^(seed|cfg|steps)_', '', text, flags=re.I)
    if 'loras' not in fields:
        slots = [_text(_get(record, *keys)) for keys in [('XMP-tiff:Make', 'IFD0:Make'), ('XMP-tiff:Model', 'IFD0:Model'), ('XMP-exifEX:LensMake', 'ExifIFD:LensMake'), ('XMP-exifEX:LensModel', 'ExifIFD:LensModel')]]
        keywords = _get(record, 'IPTC:Keywords') or []
        slots.extend(_text(item) for item in (keywords if isinstance(keywords, list) else [keywords]))
        found = '; '.join(value for value in slots if re.search(r'\s+x[-+\d.]', value))
        if found:
            fields['loras'] = found
    if 'loras' not in fields and fields.get('prompt'):
        matches = re.findall(r'<(?:lora|lyco|lycoris):[^>]+>', str(fields['prompt']), re.I)
        fields['loras'] = _loras(' '.join(matches))
    if fields.get('prompt'):
        fields['prompt'] = re.sub(r'<(?:lora|lyco|lycoris):[^>]+>', '', _text(fields['prompt']), flags=re.I).strip()
    for name in ('model', 'vae', 'clip', 'txt_encoder'):
        if name in fields:
            fields[name] = _filename(fields[name])
    sampler = _text(fields.get('sampler'))
    match = re.fullmatch(r'(.+?)\s+(karras|normal|exponential|sgm_uniform|simple|beta|ddim_uniform)', sampler, re.I)
    if match and not fields.get('scheduler'):
        fields['sampler'], fields['scheduler'] = match.groups()
    tags = _get(record, 'XMP-dc:Subject', 'IPTC:Keywords', 'PNG:Keywords') or []
    tags = tags if isinstance(tags, list) else [tags]
    tags = [tag for tag in tags if not re.search(r'\s+x[-+\d.]', _text(tag))]
    fields['tags'] = '; '.join(_text(tag) for tag in tags) or 'N/A'
    fields.update(width=width, height=height)
    return fields, tags


def read_recipe(path):
    source = Path(path)
    expected = IMAGE_FORMATS.get(source.suffix.lower())
    if not expected:
        raise ValueError('Choose a supported image.')
    with Image.open(source, formats=(expected,)) as image:
        width, height = image.size
        record = {key: value for key, value in image.info.items() if isinstance(value, (str, int, float))}
    installed = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'ExifTool' / 'ExifTool.exe'
    exiftool = shutil.which('exiftool') or (str(installed) if installed.is_file() else None)
    if exiftool:
        result = subprocess.run([exiftool, '-j', '-G1', '-s', '-struct', path], capture_output=True, timeout=30,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if result.returncode:
            raise ValueError('ExifTool could not read this image.')
        record.update(json.loads(result.stdout.decode('utf-8'))[0])
    fields, tags = normalize_metadata(record, width, height)
    settings = _comfy_fields(_json(_get(record, 'PNG:Prompt', 'prompt')), settings=True)
    fields = {key: _text(value) for key, value in fields.items()}
    for key in ('prompt', 'negative', 'model', 'base_model', 'vae', 'clip', 'txt_encoder', 'loras', 'steps', 'cfg', 'sampler', 'scheduler', 'seed'):
        fields.setdefault(key, 'N/A')
        if not fields[key]:
            fields[key] = 'N/A'
    meta = {'name': source.stem, 'base': source.stem, 'category': ' / '.join(map(str, tags)) or 'Uncategorized',
            'tags': tags, 'fields': fields, 'settings': settings, 'files': {source.suffix.lstrip('.'): source.name}}
    return meta, json.dumps(record, ensure_ascii=False, indent=2)


def _metadata_source(image):
    if not isinstance(image, str) or not image:
        raise ValueError('Choose an existing image.')
    name, root = folder_paths.annotated_filepath(image.replace('\\', '/'))
    if root is None or root == folder_paths.get_input_directory():
        kind, root = 'input', folder_paths.get_input_directory()
    elif root == folder_paths.get_output_directory():
        kind = 'output'
    elif root == folder_paths.get_temp_directory():
        kind = 'temp'
    else:
        raise ValueError('Choose an image in ComfyUI input, output or temp.')
    try:
        path = child_path(root, name)
        expected = IMAGE_FORMATS.get(path.suffix.lower())
        if not expected or not path.is_file():
            raise ValueError
        with Image.open(path, formats=(expected,)) as picture:
            picture.verify()
    except (OSError, ValueError, RuntimeError, SyntaxError, KeyError, Image.DecompressionBombError):
        raise ValueError('Choose an existing, supported image in ComfyUI input, output or temp.') from None
    preview = {'filename': os.path.basename(name), 'subfolder': os.path.dirname(name), 'type': kind}
    return path, preview


def resolve_metadata_image(image):
    """Resolve a ComfyUI image selection for the metadata viewer node."""
    path, _ = _metadata_source(image)
    return path


def viewer_image(image):
    """Return the viewer's recipe and browser preview for one existing ComfyUI image."""
    path, preview = _metadata_source(image)
    meta, _ = read_recipe(path)
    return {'items': [meta], 'preview': {'images': [preview]}}

"""Load the included Phoenix catalog and its exact indexed model matches."""
import csv
from pathlib import Path

from plant_model_manager import scan_index, proposals

ROOT = Path(__file__).resolve().parent / 'Phoenix_3D_Assets'


def bundled_candidates():
    return scan_index((ROOT / 'GLB').glob('*.glb'), [ROOT / 'plant_model_index.csv'])


def bundled_catalog(validate, image_data):
    with (ROOT / 'Phoenix_Water_Wise_Plants.csv').open(encoding='utf-8-sig', newline='') as stream:
        rows = [validate(row) for row in csv.DictReader(stream)]
    matched = proposals(rows, bundled_candidates())
    for row in rows:
        match = matched.get(row['name'].strip().casefold())
        if match and match.get('top'):
            row['image'] = image_data(match['top'])
    return rows


def bundled_associations(catalog):
    matches = proposals(catalog, bundled_candidates())
    return {
        'models': {key: record['path'] for key, record in matches.items() if record},
        'top_images': {key: record['top'] for key, record in matches.items() if record and record.get('top')},
    }


def prelinked_database():
    """Portable, already-linked default catalog, independent of user settings."""
    rows = {}
    with (ROOT/'default_plant_models.csv').open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            model = ROOT/row['model_file']
            top = ROOT/row['top_file']
            if model.is_file():
                rows[row['name'].strip().casefold()] = {
                    'model': str(model.resolve()),
                    'top': str(top.resolve()) if top.is_file() else '',
                    'approximate': row['association_type'] != 'indexed match',
                }
    return rows


def resolve_saved_path(path):
    """Resolve portable paths against the installed program, not working dir."""
    if not path or not isinstance(path, str):
        return ''
    p = Path(path)
    if not p.is_absolute():
        p = ROOT.parent / p
    return str(p)


def portable_path(path):
    if not path:
        return ''
    p = Path(path)
    try:
        return (Path(ROOT.name) / p.resolve().relative_to(ROOT.resolve())).as_posix()
    except ValueError:
        return str(p)


def effective_associations(data, catalog=()):
    """Overlay valid saved custom links over defaults; never write on startup."""
    from copy import deepcopy
    data = deepcopy(data)
    defaults = prelinked_database()
    if catalog:
        discovered = bundled_associations(catalog)
        for key, model in discovered['models'].items():
            defaults.setdefault(key, {'model': model,
                'top': discovered['top_images'].get(key, ''), 'approximate': False})
    models = data.setdefault('models', {})
    tops = data.setdefault('top_images', {})
    disabled = set(data.get('disabled_models', []))
    approximate = []
    for key in list(models):
        models[key] = resolve_saved_path(models[key])
    for key in list(tops):
        tops[key] = resolve_saved_path(tops[key])
    for key, entry in defaults.items():
        if key in disabled:
            continue
        current = models.get(key, '')
        # Prefer current installation when an old copy of the same bundled model
        # is still present. Other valid external/custom files take precedence.
        same_old_pack = (current and Path(current).name == Path(entry['model']).name
                         and ROOT.name in Path(current).parts)
        if not current or not Path(current).is_file() or same_old_pack:
            models[key] = entry['model']
        if models[key] == entry['model']:
            current_top = tops.get(key, '')
            same_old_top = (current_top and Path(current_top).name == Path(entry['top']).name
                            and ROOT.name in Path(current_top).parts)
            if not current_top or not Path(current_top).is_file() or same_old_top:
                if entry['top']:
                    tops[key] = entry['top']
            if entry['approximate']:
                approximate.append(key)
    data['approximate_models'] = approximate
    return data


def linked_top_images(data):
    """Resolve explicit or automatically indexed top art, respecting removals."""
    from plant_model_manager import find_top
    disabled=set(data.get('disabled_models', ()))
    keys=set(data.get('models', {})) | set(data.get('top_images', {}))
    result={}
    for key in keys-disabled:
        path=data.get('top_images', {}).get(key)
        if not path or not Path(path).is_file():
            model=data.get('models', {}).get(key)
            path=find_top(model) if model and Path(model).is_file() else ''
        if path and Path(path).is_file():
            result[key]=path
    return result


def plant_with_top(plant, paths, read_image):
    """Return a display record; never change user's original embedded artwork."""
    path=paths.get(plant['name'].strip().casefold())
    if not path:
        return plant
    try:
        return {**plant, 'image':read_image(path)}
    except (OSError, ValueError, TypeError):
        return plant

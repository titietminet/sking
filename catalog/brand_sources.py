"""Public French shop data for Fischer and Dynafit."""
import json
import re
from urllib.parse import urljoin, urlsplit

FISCHER_ORIGIN = 'https://www.fischersports.com'
DYNAFIT_ORIGIN = 'https://www.dynafit.com'
DYNAFIT_REF = re.compile(r'08-\d{10}')


def nuxt_values(content):
    match = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', content, re.S)
    return json.loads(match[1]) if match else []


def resolve(values, index, depth=2):
    if type(index) is not int or not 0 <= index < len(values):
        return None
    value = values[index]
    if depth and isinstance(value, dict):
        return {key: resolve(values, ref, depth - 1) for key, ref in value.items()}
    if depth and isinstance(value, list):
        return [resolve(values, ref, depth - 1) for ref in value]
    return value


def list_values(value):
    if isinstance(value, str) and value.startswith('['):
        return json.loads(value)
    return [value] if value else []


def fischer_product(content, main, kind):
    sku = str(main.get('sku') or '')
    values = nuxt_values(content)
    matches = (
        row for row in values if isinstance(row, dict) and 'extensions' in row and 'available' in row
        and resolve(values, row.get('productNumber'), 0) == sku
    )
    row = next(matches, None)
    if row is None:
        raise ValueError('Missing Fischer product record')
    fields = resolve(values, row.get('customFields'), 1) or {}
    fields = {key.removeprefix('PIM_PRODUCT_CUSTOM_FIELD_'): value for key, value in fields.items()}
    extensions = resolve(values, row.get('extensions'), 5)
    product_type = extensions.get('fisType') or {}
    if not product_type.get('isSki' if kind == 'ski' else 'isBinding') or product_type.get('isBrake'):
        return None

    specs = []
    for label, key in [('Best for', 'activity'), ('Ability', 'productfinderSkillLevel'), ('Age', 'AgeGroup'),
                       ('Gender', 'Gender'), ('Ski category', 'produktart'), ('Series', 'productline'),
                       ('Technology', 'technology')]:
        specs.extend((label, str(value)) for value in list_values(fields.get(key)))
    if product_type.get('isSet') is True:
        specs.append(('Includes binding', 'Yes'))
    elif kind == 'ski' and re.search(r'\bplate\b', main['name'], re.I):
        specs.append(('Binding interface', 'Plate'))
    elif kind == 'ski' and product_type.get('isSet') is False and 'Sans reliure' in content:
        specs.extend([('Open/System', 'Flat'), ('Binding option on product page', 'Sans reliure')])

    variant_attrs = {}
    shape = re.fullmatch(r'(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\s*mm', fields.get('Sidecut') or '')
    if shape:
        variant_attrs.update({'Dimensions': fields['Sidecut'], 'Sidecut waist (mm)': shape[2]})
    if fields.get('radius'):
        variant_attrs['Radius (m)'] = fields['radius']
    length = fields.get('PDSkiLengthId') or ''
    size_by_id = {}
    for value in values:
        if not isinstance(value, dict) or not {'id', 'translated', 'combinable'} <= value.keys():
            continue
        translation = resolve(values, value['translated'], 1) or {}
        size = translation.get('name') or ''
        if re.fullmatch(r'\d+(?:[.,]\d+)?\s*cm', size):
            size_by_id[resolve(values, value['id'], 0)] = size
    variants = []
    parent = (extensions.get('parentProduct') or {}).get('productNumber') or sku
    for entry in (extensions.get('variantMap') or {}).get('variants') or []:
        if not isinstance(entry, list) or len(entry) != 3:
            continue
        _, option_ids, path = entry
        if not isinstance(path, str) or not re.fullmatch(r'[-.\w]+/\d{13}', path):
            continue
        variant_sku = path.rsplit('/', 1)[-1]
        sizes = [size_by_id[key] for key in option_ids or [] if key in size_by_id]
        size = sizes[0] if len(sizes) == 1 else ''
        attrs = {'Variant source URL': urljoin(FISCHER_ORIGIN, '/fr_fr/' + path)}
        if variant_sku == sku:
            size = length or size
            attrs.update(variant_attrs)
        variants.append(fischer_variant(variant_sku, kind, size, attrs, main['name']))
    if not any(v['key'] == sku for v in variants):
        variants.append(fischer_variant(sku, kind, length, variant_attrs, main['name']))
    return {'ref': parent, 'specs': sorted(set(specs)), 'variants': variants}


def fischer_variant(sku, kind, size, attrs, name):
    length = re.fullmatch(r'(\d+(?:[.,]\d+)?)\s*cm', size) if kind == 'ski' else None
    brake = re.search(r'\bBRAKE\s+(\d{2,3})\b', name, re.I) if kind == 'binding' and 'W/O BRAKE' not in name.upper() else None
    return {'key': sku, 'ref': sku, 'gtin': sku if re.fullmatch(r'\d{13}', sku) else None,
            'size': size or None, 'length': float(length[1].replace(',', '.')) if length else None,
            'brake': float(brake[1]) if brake else None, 'attributes': attrs}


def dynafit_variants(content, ref):
    variants = {}
    values = nuxt_values(content)
    for row in values:
        if not isinstance(row, dict) or not {'sku', 'size', 'price', 'quantity', 'isOutOfStock', 'isMissingPrice'} <= row.keys():
            continue
        sku = resolve(values, row['sku'], 0)
        if not isinstance(sku, str) or not re.fullmatch(re.escape(ref) + r'_\d+', sku):
            continue
        variants[sku] = {key: resolve(values, row.get(key)) for key in
                         ('size', 'color', 'price', 'quantity', 'isOutOfStock', 'isMissingPrice')}
    return variants


def dynafit_product(content, main, url, kind):
    ref = urlsplit(url).path.rsplit('-', 2)[-2:]
    ref = '-'.join(ref)
    if not DYNAFIT_REF.fullmatch(ref) or not str(main.get('sku', '')).startswith(ref + '_'):
        raise ValueError('Unexpected Dynafit manufacturer reference')
    variants = []
    for sku, data in dynafit_variants(content, ref).items():
        size = str(data['size'] or '')
        length = re.fullmatch(r'(\d{3})', size) if kind == 'ski' else None
        variants.append({'key': sku, 'ref': sku, 'size': size or None, 'color': data['color'],
                         'length': float(length[1]) if length else None, 'attributes': {}})
    return {'ref': ref, 'specs': [('Ski category' if kind == 'ski' else 'Category - bindings', 'Touring')],
            'variants': variants}

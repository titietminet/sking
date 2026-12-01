#!/usr/bin/env python3
"""Import manufacturer catalogues into SQLite using Python's standard library."""

import argparse
import concurrent.futures
import fcntl
import gzip
import hashlib
import html
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from brand_sources import FISCHER_ORIGIN, DYNAFIT_ORIGIN, fischer_product, dynafit_product

ROOT = Path(__file__).resolve().parent
USER_AGENT = 'SkingCatalog/1.0 (+https://sking.titouan-rault.fr)'
SOURCES = {
    'rossignol': ('sfcc', 'Rossignol', 'https://www.rossignol.com', '/us-en/sports/alpine-ski/skis'),
    'dynastar': ('sfcc', 'Dynastar', 'https://www.dynastar-lange.com', '/us-en/skis'),
    'look': ('look', 'LOOK', 'https://www.look-bindings.com', '/en-us/products'),
    'k2': ('mdv', 'K2', 'https://k2snow.com', '/sitemap.xml'),
    'volkl': ('mdv', 'Völkl', 'https://volkl.com', '/sitemap.xml'),
    'line': ('mdv', 'LINE', 'https://lineskis.com', '/sitemap.xml'),
    'marker': ('mdv', 'Marker', 'https://markerbindings.com', '/sitemap.xml'),
    'salomon-skis': ('salomon_ski', 'Salomon', 'https://www.salomon.com', '/en-us/c/sports/alpine-skiing/skis'),
    'salomon-bindings': ('salomon_binding', 'Salomon', 'https://www.salomon.com', '/en-us/c/sports/alpine-skiing/bindings'),
    'rossignol-archives': ('sfcc_sitemap', 'Rossignol', 'https://www.rossignol.com', '/gb-en/sitemap-product_en_GB_0.xml'),
    'dynastar-archives': ('sfcc_sitemap', 'Dynastar', 'https://www.dynastar-lange.com', '/gb-en/sitemap_0.xml'),
    'fischer-skis': ('fischer_ski', 'Fischer', FISCHER_ORIGIN, '/fr_fr/ski-alpin/skis/'),
    'fischer-bindings': ('fischer_binding', 'Fischer', FISCHER_ORIGIN, '/fr_fr/ski-alpin/fixations/'),
    'dynafit-skis': ('dynafit_ski', 'Dynafit', DYNAFIT_ORIGIN, '/fr-fr/equipements/skis'),
    'dynafit-bindings': ('dynafit_binding', 'Dynafit', DYNAFIT_ORIGIN, '/fr-fr/equipements/fixations'),
}
WRITE_LOCK = threading.Lock()
HOST_LOCKS = {}
HOST_LAST_REQUEST = {}
HOST_LOCK_GUARD = threading.Lock()


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def clean(value):
    return ' '.join(html.unescape('' if value is None else str(value)).split())


class Element:
    def __init__(self, tag='', attrs=()):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []

    def text(self):
        return clean(' '.join(c.text() if isinstance(c, Element) else c for c in self.children))

    def find(self, tag=None, cls=None):
        for child in self.children:
            if isinstance(child, Element):
                if (tag is None or child.tag == tag) and (cls is None or cls in child.attrs.get('class', '').split()):
                    yield child
                yield from child.find(tag, cls)


class Document(HTMLParser):
    VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}

    def __init__(self, content):
        super().__init__(convert_charrefs=True)
        self.root = Element()
        self.stack = [self.root]
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        node = Element(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def walk_json(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_json(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_json(child)


def jsonld(content):
    return [json.loads(text) for attrs, text in re.findall(r'<script\b([^>]*)>(.*?)</script>', content, re.S | re.I)
            if 'application/ld+json' in attrs]


def nuxt_product(content):
    match = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', content, re.S)
    if not match:
        return {}
    values = json.loads(match.group(1))

    def dereference(index, ancestors=frozenset()):
        if index < 0 or index in ancestors:
            return None
        value = values[index]
        visited = ancestors | {index}
        if isinstance(value, dict):
            return {key: dereference(ref, visited) for key, ref in value.items()}
        if isinstance(value, list):
            if value and isinstance(value[0], str):
                return dereference(value[1], visited) if len(value) == 2 else None
            return [dereference(ref, visited) for ref in value]
        return value

    for index, value in enumerate(values):
        if isinstance(value, dict) and 'display_title' in value and 'details' in value:
            return dereference(index)
    return {}


def salomon_product(content, reference=None):
    chunks = []
    for match in re.finditer(r'self\.__next_f\.push\((.*?)\)</script>', content, re.S):
        packet = json.loads(match.group(1))
        if len(packet) > 1 and isinstance(packet[1], str):
            chunks.append(packet[1])
    stream = ''.join(chunks)
    decoder = json.JSONDecoder()
    for match in re.finditer(r'(?:^|\n)[0-9a-f]+:', stream):
        try:
            record, _ = decoder.raw_decode(stream[match.end():])
        except ValueError:
            continue
        for node in walk_json(record):
            if 'firstArticleSizeId' in node and 'articleCode' in node and (reference is None or node['articleCode'] == reference):
                return node
    return {}


class Fetcher:
    def __init__(self, origin, cache, refresh, cached_only=False):
        self.origin = origin
        self.cache = cache
        self.refresh = refresh
        self.cached_only = cached_only
        self.delay = 1
        self.rules = []
        self.discovery_errors = []
        self.forbidden_urls = set()
        self.listing_pages = {}

    def get(self, url):
        if urllib.parse.urlsplit(url).netloc != urllib.parse.urlsplit(self.origin).netloc:
            raise ValueError('Cross-domain request refused: ' + url)
        parsed = urllib.parse.urlsplit(url)
        path = parsed.path + ('?' + parsed.query if parsed.query else '')
        matches = [(len(pattern), allow) for pattern, allow in self.rules if re.match(pattern, path)]
        if matches and not max(matches)[1]:
            raise ValueError('Disallowed by robots.txt: ' + url)
        cache_file = self.cache / (hashlib.sha256(url.encode()).hexdigest() + '.html.gz')
        if cache_file.exists() and not self.refresh:
            return gzip.decompress(cache_file.read_bytes()).decode()
        if url in self.forbidden_urls and not self.refresh:
            raise urllib.error.HTTPError(url, 403, 'Forbidden', None, None)
        if self.cached_only:
            raise ValueError('No local snapshot available: ' + url)
        with HOST_LOCK_GUARD:
            host_lock = HOST_LOCKS.setdefault(self.origin, threading.Lock())
        with host_lock:
            elapsed = time.monotonic() - HOST_LAST_REQUEST.get(self.origin, 0)
            time.sleep(max(0, self.delay - elapsed))
            HOST_LAST_REQUEST[self.origin] = time.monotonic()
        request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,application/xml'})
        with urllib.request.urlopen(request, timeout=40) as response:
            content = response.read().decode('utf-8')
        self.cache.mkdir(parents=True, exist_ok=True)
        cache_file.write_bytes(gzip.compress(content.encode()))
        return content

    def load_robots(self):
        try:
            text = self.get(self.origin + '/robots.txt')
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return
            raise
        relevant = False
        for line in text.splitlines():
            key, separator, value = line.split('#', 1)[0].strip().partition(':')
            if not separator:
                continue
            key, value = key.lower().strip(), value.strip()
            if key == 'user-agent':
                relevant = value == '*' or value.lower() == 'skingcatalog'
            elif relevant and key == 'crawl-delay':
                self.delay = max(self.delay, float(value))
            elif relevant and key in ('allow', 'disallow') and value:
                expression = re.escape(value).replace(r'\*', '.*')
                expression = expression[:-2] + '$' if expression.endswith(r'\$') else expression
                self.rules.append(('^' + expression, key == 'allow'))


def collect_urls(fetcher, source):
    adapter, brand, origin, path = source
    content = fetcher.get(origin + path)
    if adapter.startswith('fischer_'):
        urls = set()
        for page in range(1, 21):
            links = {origin + href for href in re.findall(
                r'href="(/fr_fr/[^/"?#]+/(?:[A-Z][A-Z0-9]{4,8}|[0-9]{13}))"', content)}
            if not links - urls:
                break
            urls.update(links)
            if len(links) < 24:
                break
            content = fetcher.get(f'{origin}{path}?p={page + 1}')
        return sorted(urls)
    if adapter.startswith('dynafit_'):
        return sorted({node['url'].split('?', 1)[0] for node in walk_json(jsonld(content))
                       if node.get('@type') == 'Product' and re.fullmatch(
                           re.escape(origin) + r'/fr-fr/[^/?#]+-08-\d{10}(?:\?[^#]*)?', node.get('url', ''))})
    if adapter == 'sfcc_sitemap':
        pattern = r'-RA[A-Z0-9]+\.html$' if brand == 'Rossignol' else r'-(?:DA|DR)[A-Z0-9]+\.html$'
        return sorted({node.text for node in ET.fromstring(content).iter()
                       if node.tag.endswith('}loc') and '/gb-en/' in node.text and re.search(pattern, node.text)})
    if adapter == 'mdv':
        urls = [e.text for e in ET.fromstring(content).iter() if e.tag.endswith('}loc')]
        urls = [u for u in urls if '/en-us/p/' in u]
        if brand == 'Marker':
            return sorted(set(u for u in urls if (
                ('binding' in urllib.parse.urlsplit(u).path or 'alpinist' in u)
                and not u.endswith('-brakes')
                and not any(word in u for word in ['crampon', 'plate', 'screw', 'leash', 'bag']))
                or re.search(r'/p/(?:comp-|race-junior-|11-tp-|free-ten-)', urllib.parse.urlsplit(u).path)))
        return sorted(set(u for u in urls if re.search(r'-skis?(?:-|$)', u) and 'boot' not in u and 'pole' not in u))
    if adapter.startswith('salomon'):
        pages = {origin + path: content}
        subcategories = {urllib.parse.urljoin(origin, html.unescape(u)) for u in re.findall(r'href="([^"]+)"', content)
                         if u.startswith(path + '/') and '?' not in u}
        for url in sorted(subcategories):
            try:
                pages[url] = fetcher.get(url)
            except (ValueError, urllib.error.URLError, TimeoutError) as error:
                fetcher.discovery_errors.append((url, str(error)))
                if isinstance(error, urllib.error.HTTPError) and error.code in (403, 429):
                    break
        fetcher.listing_pages = pages
        return sorted({urllib.parse.urljoin(origin, item['url'])
                       for page in pages.values() for node in walk_json(jsonld(page)) if node.get('@type') == 'ItemList'
                       for item in node.get('itemListElement', []) if item.get('url')})
    if adapter == 'look':
        return sorted(set(origin + html.unescape(u) for u in re.findall(r'href="(/en-us/product/[^"?#]+)"', content)))

    urls = set()
    visited = set()
    while True:
        document = Document(content).root
        for tile in document.find(cls='product-tile'):
            for link in tile.find('a', cls='link'):
                href = link.attrs.get('href', '')
                if re.search(r'-[A-Z0-9]+\.html$', href):
                    urls.add(urllib.parse.urljoin(origin, html.unescape(href)))
        more = next((node.attrs['data-url'] for node in document.find('button')
                     if 'Search-UpdateGrid' in node.attrs.get('data-url', '')), None)
        if not more:
            break
        more = urllib.parse.urljoin(origin, html.unescape(more))
        if more in visited:
            raise ValueError('Pagination repeated the same next-page URL')
        visited.add(more)
        content = fetcher.get(more)
    if not urls:
        raise ValueError('Catalogue structure changed: no product URLs found')
    return sorted(urls)


def salomon_listing_products(pages, kind):
    products = {}
    for catalogue_url, content in pages.items():
        document = Document(content).root
        names = {}
        images = {}
        for link in document.find('a'):
            path = urllib.parse.urlsplit(link.attrs.get('href', '')).path
            name = link.attrs.get('aria-label') or link.text()
            if '/product/' in path and name:
                names[path] = clean(name)
            if '/product/' in path:
                image = next(link.find('img'), None)
                if image and image.attrs.get('src'):
                    images[path] = urllib.parse.urljoin(catalogue_url, image.attrs['src'])
        for node in walk_json(jsonld(content)):
            if node.get('@type') != 'ItemList':
                continue
            for entry in node.get('itemListElement', []):
                path = urllib.parse.urlsplit(entry.get('url', '')).path
                name = names.get(path) or names.get(path.rsplit('/', 1)[0])
                reference = path.rsplit('/', 1)[-1]
                if name and re.fullmatch(r'L\d{8}\+', reference):
                    url = urllib.parse.urljoin(catalogue_url, entry['url'])
                    product = {'brand': 'Salomon', 'kind': kind, 'ref': reference, 'name': name,
                               'season': None, 'image': images.get(path) or images.get(path.rsplit('/', 1)[0]), 'variants': [],
                               'source_kind': 'catalogue_listing',
                               'specs': [('Catalogue category', 'Alpine skis' if kind == 'ski' else 'Alpine ski bindings')]}
                    products[url] = (product, catalogue_url, content)
    return products


def specifications(document, include_tables=False):
    specs = set()
    for row in document.find('tr') if include_tables else []:
        cells = [cell.text() for cell in row.children if isinstance(cell, Element) and cell.tag in ('th', 'td')]
        if len(cells) >= 2 and cells[0] and any(cells[1:]):
            specs.add((cells[0], ' | '.join(cells[1:])))
    for dl in document.find('dl'):
        label = None
        for child in dl.children:
            if isinstance(child, Element) and child.tag == 'dt':
                label = child.text()
            elif isinstance(child, Element) and child.tag == 'dd' and label and child.text():
                specs.add((label, child.text()))
    for row in document.find(cls='attribute'):
        label = next(row.find(cls='label'), None)
        value = next(row.find(cls='value'), None)
        if label and value and label.text() and value.text():
            specs.add((label.text(), value.text()))
    for row in document.find(cls='tech-specs-row'):
        label = next(row.find(cls='tech-specs-label'), None)
        value = next(row.find(cls='tech-specs-value'), None)
        if label and value and value.text():
            specs.add((label.text(), value.text()))
    for row in document.find(cls='product-dimensions__row'):
        cells = [cell.text() for cell in row.find(cls='product-dimensions__table-cell')]
        if not cells:
            cells = [cell.text() for cell in row.find(cls='product-dimensions__table-heading')]
        if len(cells) >= 2:
            specs.add((cells[0], ' | '.join(cells[1:])))
    return specs


def parse_product(content, url, source):
    adapter, brand, _, _ = source
    document = Document(content).root
    structured = jsonld(content)
    data = next((node for node in walk_json(structured)
                 if str(node.get('@type', '')).lower() in ('product', 'productgroup')), None)
    if adapter.startswith(('fischer_', 'dynafit_')):
        if not data or not data.get('name'):
            raise ValueError('Missing structured product')
        kind = adapter.rsplit('_', 1)[-1]
        parsed = (fischer_product(content, data, kind) if adapter.startswith('fischer_')
                  else dynafit_product(content, data, url, kind))
        if parsed is None:
            return None
        image = data.get('image')
        if isinstance(image, list):
            image = image[0] if image else None
        if isinstance(image, dict):
            image = image.get('url')
        return dict(parsed, brand=brand, kind=kind, name=clean(data['name']),
                    source_kind='product_page', season=None, image=image)
    nuxt = nuxt_product(content) if adapter == 'mdv' else {}
    if adapter == 'look':
        heading = next(document.find('h1'), None)
        main = next(document.find('main'), document)
        ref = re.search(r'\bReference\s+([A-Z0-9]+)', main.text())
        if not heading or not ref:
            raise ValueError('Missing LOOK name or manufacturer reference')
        if not re.match(r'^(?:PIVOT|SPX|NX|PX|TEAM\s+4|KID\s+4|XPRESS|SUPERLITE|ST\s|HM\s)', heading.text(), re.I):
            return None
        data = {'name': heading.text(), 'sku': ref.group(1)}
    if not data or not data.get('name'):
        raise ValueError('No structured product found')
    if re.search(r'\b(?:straps?|crampons?|poles?|goggles|screws?|protections?|bags?|helmets?|boots?)\b', data['name'], re.I):
        return None
    if re.search(r'\b(?:flat brakes|brake kit|brake set)\b|^(?:Superlite\s+)?BRAKE\b', data['name'], re.I):
        return None
    kind = 'binding' if brand in ('LOOK', 'Marker') or adapter == 'salomon_binding' else 'ski'
    ref = data.get('productGroupID') or (nuxt.get('bcProduct') or {}).get('sku') or data.get('mpn') or data.get('sku')
    regional_product = (nuxt.get('bc_products') or {}).get('us') or {}
    if not ref and regional_product.get('sku'):
        ref = regional_product['sku']
    if not ref and nuxt:
        references = {p['sku'] for p in nuxt.get('bc_products', {}).values() if isinstance(p, dict) and p.get('sku')}
        if len(references) == 1:
            ref = references.pop()
    if adapter.startswith('sfcc'):
        ref_match = re.search(r'-([A-Z0-9]+)\.html$', url)
        ref = ref_match.group(1) if ref_match else ref
    if not ref:
        raise ValueError('Missing manufacturer reference')
    image = data.get('image')
    if isinstance(image, list):
        image = image[0] if image else None
    if isinstance(image, dict):
        image = image.get('url')
    if not image:
        image = next((node.attrs.get('content') for node in document.find('meta')
                      if node.attrs.get('property') == 'og:image'), None)
    if not image and adapter == 'look':
        candidates = [node.attrs['data-src'] for node in document.find('img')
                      if node.attrs.get('data-src') and clean(node.attrs.get('alt')).casefold() == ('bindings ' + clean(data['name'])).casefold()]
        image = next((url for url in candidates if re.search(r'\.(?:jpg|png|webp)(?:\?|$)', url, re.I)),
                     candidates[0] if candidates else None)
    specs = specifications(document)
    fields = (nuxt.get('bcProduct') or {}).get('customFields', [])
    product_types = [field['value'].lower() for field in fields if field.get('name') == 'Product Type']
    if product_types and not any(value in ('skis', 'bindings', 'ski bindings', 'ski binding') for value in product_types):
        return None
    if brand == 'Marker' and 'binding' not in data['name'].lower() and not any('binding' in value for value in product_types):
        return None
    for field in fields:
        if field.get('name') and field.get('value') and not field['name'].startswith('contentstack_'):
            specs.add((clean(field['name']), clean(field['value'])))
    details = nuxt.get('details') or {}
    for field in details.get('best_for_image', []):
        if field.get('title'):
            specs.add(('Best for', clean(field['title'])))
    table = details.get('specifications_table')
    if isinstance(table, str) and table:
        specs.update(specifications(Document(table).root, include_tables=True))
    for node in walk_json(structured):
        if node.get('@type') == 'BreadcrumbList':
            for item in node.get('itemListElement', []):
                entry = item.get('item', {})
                if isinstance(entry, dict) and entry.get('name'):
                    specs.add(('Catalogue category', clean(entry['name'])))
    variants = []
    for variant in data.get('hasVariant', []):
        name = variant.get('name', '')
        size = variant.get('size')
        size = size.get('name') if isinstance(size, dict) else size
        length = re.search(r'(?:Size|Length):\s*(\d+(?:\.\d+)?)\s*(?:cm)?', name, re.I) if kind == 'ski' else None
        brake = re.search(r'Brake Width:\s*(\d+(?:\.\d+)?)\s*MM', name, re.I)
        variants.append({'key': str(variant.get('sku') or variant.get('gtin13') or name),
                         'ref': variant.get('sku'), 'gtin': variant.get('gtin13') or variant.get('gtin'),
                         'size': clean(size) or (length.group(1) if length else None),
                         'length': float(length.group(1)) if length else None,
                         'brake': float(brake.group(1)) if brake else None, 'color': variant.get('color'),
                         'attributes': {'name': name}})
    if adapter.startswith('sfcc'):
        for node in document.find('input'):
            if node.attrs.get('name') == 'product-size' and node.attrs.get('value'):
                size = node.attrs['value']
                variants.append({'key': 'size:' + size, 'size': size,
                                 'length': float(size) if re.fullmatch(r'\d+(?:\.\d+)?', size) else None,
                                 'attributes': {}})
        for link in document.find('a'):
            params = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape(link.attrs.get('href', ''))).query)
            if params.get('variantId') and params.get('size'):
                if not params['variantId'][0].startswith(str(ref)):
                    continue
                size = params['size'][0]
                variants.append({'key': params['variantId'][0], 'ref': params['variantId'][0], 'size': size,
                                 'length': float(size) if re.fullmatch(r'\d+(?:\.\d+)?', size) else None,
                                 'attributes': {}})
        size_row = next(document.find(cls='product-dimensions__row--sizes'), None)
        if size_row:
            sizes = [cell.text() for cell in size_row.find(cls='product-dimensions__table-heading')][1:]
            dimensions = {size: {} for size in sizes}
            for row in document.find(cls='product-dimensions__row'):
                cells = [cell.text() for cell in row.find(cls='product-dimensions__table-cell')]
                if len(cells) == len(sizes) + 1:
                    for size, value in zip(sizes, cells[1:]):
                        dimensions[size][cells[0]] = value
            for variant in variants:
                variant['attributes'].update(dimensions.get(variant.get('size'), {}))
    if adapter == 'mdv':
        variants = []
        for variant in (nuxt.get('bcProduct') or {}).get('variants', []):
            options = {option['option_display_name']: ' / '.join(value['label'] for value in option.get('values', []))
                       for option in variant.get('option_values', [])}
            size = options.get('Size') or options.get('Length')
            length = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:cm)?', size or '', re.I)
            brake = re.fullmatch(r'(\d+(?:\.\d+)?)\s*MM', options.get('Brake Width') or (size if kind == 'binding' else '') or '', re.I)
            variants.append({'key': str(variant['sku']), 'ref': variant['sku'], 'gtin': variant.get('upc'),
                             'size': size, 'length': float(length.group(1)) if kind == 'ski' and length else None,
                             'brake': float(brake.group(1)) if brake else None, 'color': options.get('Color'),
                             'attributes': options})
        if not variants:
            for option in regional_product.get('options', []):
                label = option.get('display_name', '')
                for value in option.get('option_values', []):
                    text = clean(value.get('label'))
                    specs.add((label + ' option', text))
                    length = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:cm)?', text, re.I)
                    if kind == 'ski' and label.lower() in ('size', 'length') and length:
                        variants.append({'key': 'size:' + text, 'size': text, 'length': float(length.group(1)),
                                         'attributes': {label: text}})
        for region, regional in (nuxt.get('bc_products') or {}).items():
            if isinstance(regional, dict) and regional.get('sku') and regional['sku'] != ref:
                specs.add(('Regional manufacturer reference (' + region + ')', regional['sku']))
    if adapter.startswith('salomon'):
        salomon = salomon_product(content, str(ref))
        for node in walk_json(salomon.get('details', {})):
            if node.get('name') and isinstance(node.get('default'), (str, int, float)) and node['default'] != '$undefined':
                specs.add((clean(node['name']), clean(node['default'])))
        for table in document.find('table'):
            if table.attrs.get('aria-label') == 'Dimensions':
                specs.update(specifications(table, include_tables=True))
        for variant in salomon.get('sizes', []):
            size = variant.get('name', '')
            length = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:cm)?', size, re.I)
            brake = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:mm)?', size, re.I)
            dimensions = next((entry for entry in ((salomon.get('details') or {}).get('skiDetails') or {}).get('sizes', [])
                               if entry.get('size', {}).get('default') == size), {})
            attributes = {value['name']: value['default'] for value in dimensions.values()
                          if isinstance(value, dict) and value.get('name') and value.get('default')}
            variants.append({'key': variant['id'], 'ref': variant['id'], 'gtin': variant.get('ean'),
                             'size': size, 'length': float(length.group(1)) if kind == 'ski' and length else None,
                             'brake': float(brake.group(1)) if kind == 'binding' and brake else None,
                             'color': data.get('color'), 'attributes': attributes})
    seasons = [value for label, value in specs if label.lower() in ('season', 'saison', 'model year', 'year', 'production year')]
    title = clean(nuxt.get('display_title') or data['name'])
    if not seasons:
        year = re.search(r'\b20\d{2}(?:/\d{2,4})?\b', title)
        if year:
            seasons.append(year.group())
    return {'brand': brand, 'kind': kind, 'ref': str(ref), 'name': title,
            'source_kind': 'product_page',
            'season': seasons[0] if len(set(seasons)) == 1 else None,
            'image': image, 'specs': sorted(specs), 'variants': variants}


def save_product(connection, product, url, content, collected_at, evidence_url=None):
    evidence_url = evidence_url or url
    with WRITE_LOCK, connection:
        connection.execute('''INSERT INTO products(brand,kind,manufacturer_ref,name,season,source_url,image_url,collected_at)
            VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(brand,kind,manufacturer_ref) DO UPDATE SET
            name=excluded.name,season=COALESCE(excluded.season,products.season),
            image_url=COALESCE(excluded.image_url,products.image_url),collected_at=excluded.collected_at''',
            (product['brand'], product['kind'], product['ref'], product['name'], product['season'], url, product['image'], collected_at))
        product_id = connection.execute('SELECT id FROM products WHERE brand=? AND kind=? AND manufacturer_ref=?',
                                        (product['brand'], product['kind'], product['ref'])).fetchone()[0]
        connection.execute('DELETE FROM specifications WHERE product_id=?', (product_id,))
        connection.executemany('INSERT INTO specifications VALUES(?,?,?,?)',
                               [(product_id, label, value, evidence_url) for label, value in product['specs']])
        connection.execute('DELETE FROM variants WHERE product_id=?', (product_id,))
        for variant in {v['key']: v for v in product['variants']}.values():
            connection.execute('''INSERT INTO variants(product_id,variant_key,manufacturer_ref,gtin,size_label,length_cm,brake_width_mm,color,attributes_json)
                VALUES(?,?,?,?,?,?,?,?,?)''',
                (product_id, variant['key'], variant.get('ref'), variant.get('gtin'), variant.get('size'),
                 variant.get('length'), variant.get('brake'), variant.get('color'), json.dumps(variant.get('attributes', {}), ensure_ascii=False)))
        connection.execute('''INSERT INTO observations VALUES(?,?,?,?,?)
            ON CONFLICT(product_id,source_url,content_sha256) DO UPDATE SET parsed_json=excluded.parsed_json''',
                           (product_id, evidence_url, collected_at, hashlib.sha256(content.encode()).hexdigest(), json.dumps(product, ensure_ascii=False)))


def import_source(key, database, limit, refresh, cached_only=False):
    source = SOURCES[key]
    connection = sqlite3.connect(database, timeout=30)
    connection.execute('PRAGMA foreign_keys=ON')
    with connection:
        run_id = connection.execute('INSERT INTO import_runs(started_at,source) VALUES(?,?)', (now(), key)).lastrowid
    imported = skipped = errors = 0
    fetcher = Fetcher(source[2], database.parent / 'cache', refresh, cached_only)
    fetcher.forbidden_urls = {row[0] for row in connection.execute(
        "SELECT DISTINCT source_url FROM import_errors WHERE error='HTTP Error 403: Forbidden'")}
    try:
        fetcher.load_robots()
        urls = collect_urls(fetcher, source)
        listing_products = salomon_listing_products(fetcher.listing_pages, 'binding' if source[0] == 'salomon_binding' else 'ski')
        urls.sort(key=lambda url: not (fetcher.cache / (hashlib.sha256(url.encode()).hexdigest() + '.html.gz')).exists())
        with connection:
            connection.execute('UPDATE import_runs SET discovered=? WHERE id=?', (len(urls), run_id))
            for url, message in fetcher.discovery_errors:
                connection.execute('INSERT INTO import_errors(run_id,source_url,error,occurred_at) VALUES(?,?,?,?)',
                                   (run_id, url, message, now()))
        errors = len(fetcher.discovery_errors)
        print(f'{key}: {len(urls)} URLs discovered', flush=True)
        for url in urls[:limit] if limit else urls:
            try:
                content = fetcher.get(url)
                product = parse_product(content, url, source)
                if product is None:
                    with WRITE_LOCK, connection:
                        connection.execute('DELETE FROM products WHERE source_url=?', (url,))
                    skipped += 1
                    continue
                cache_file = fetcher.cache / (hashlib.sha256(url.encode()).hexdigest() + '.html.gz')
                collected_at = datetime.fromtimestamp(cache_file.stat().st_mtime, timezone.utc).isoformat(timespec='seconds')
                save_product(connection, product, url, content, collected_at)
                imported += 1
                print(f'{key}: {imported} imported — {product["name"]}', flush=True)
            except (ValueError, KeyError, TypeError, urllib.error.URLError, TimeoutError, sqlite3.Error) as error:
                errors += 1
                if url in listing_products:
                    product, evidence_url, listing_content = listing_products[url]
                    full_page = connection.execute('''SELECT 1 FROM observations o JOIN products p ON p.id=o.product_id
                        WHERE p.brand=? AND p.kind=? AND p.manufacturer_ref=?
                        AND (json_extract(o.parsed_json,'$.source_kind')='product_page' OR o.source_url LIKE '%/product/%') LIMIT 1''',
                        (product['brand'], product['kind'], product['ref'])).fetchone()
                    if not full_page:
                        cache_file = fetcher.cache / (hashlib.sha256(evidence_url.encode()).hexdigest() + '.html.gz')
                        collected_at = datetime.fromtimestamp(cache_file.stat().st_mtime, timezone.utc).isoformat(timespec='seconds')
                        save_product(connection, product, url, listing_content, collected_at, evidence_url)
                        imported += 1
                with WRITE_LOCK, connection:
                    connection.execute('INSERT INTO import_errors(run_id,source_url,error,occurred_at) VALUES(?,?,?,?)',
                                       (run_id, url, str(error), now()))
                print(f'{key}: ERROR {url}: {error}', flush=True)
                if isinstance(error, urllib.error.HTTPError):
                    if error.code == 429:
                        break
        status = 'partial' if errors or (limit and len(urls) > limit) else 'complete'
    except Exception as error:
        errors += 1
        status = 'failed'
        with WRITE_LOCK, connection:
            connection.execute('INSERT INTO import_errors(run_id,source_url,error,occurred_at) VALUES(?,?,?,?)',
                               (run_id, source[2] + source[3], str(error), now()))
        print(f'{key}: FAILED {error}', flush=True)
    with WRITE_LOCK, connection:
        connection.execute('UPDATE import_runs SET finished_at=?,imported=?,skipped=?,errors=?,status=? WHERE id=?',
                           (now(), imported, skipped, errors, status, run_id))
    connection.close()
    return {'source': key, 'imported': imported, 'skipped': skipped, 'errors': errors, 'status': status}


def export_catalog(database):
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        products = []
        for row in connection.execute('SELECT * FROM products ORDER BY brand,kind,name'):
            product = dict(row)
            full_page = connection.execute("SELECT 1 FROM observations WHERE product_id=? AND json_extract(parsed_json,'$.source_kind')='product_page' LIMIT 1", (row['id'],)).fetchone()
            product['source_kind'] = 'product_page' if full_page else 'catalogue_listing'
            product['retrieved_source_urls'] = [entry[0] for entry in connection.execute(
                'SELECT DISTINCT source_url FROM observations WHERE product_id=? ORDER BY source_url', (row['id'],))]
            product['published_seasons'] = [s[0] for s in connection.execute(
                "SELECT DISTINCT season FROM catalog_history WHERE brand=? AND kind=? AND manufacturer_ref=? AND season IS NOT NULL ORDER BY season",
                (row['brand'], row['kind'], row['manufacturer_ref']))]
            product['published_seasons'] = sorted(set(product['published_seasons'] + [s[0] for s in connection.execute(
                'SELECT season FROM product_seasons WHERE product_id=?', (row['id'],))]))
            product['season_evidence'] = [dict(s) for s in connection.execute(
                'SELECT season,source_url,evidence,checked_at FROM product_seasons WHERE product_id=?', (row['id'],))]
            product['offers'] = [dict(o) for o in connection.execute(
                'SELECT * FROM offers WHERE product_id=? ORDER BY currency,price_minor', (row['id'],))]
            profile = connection.execute('SELECT profile_json,missing_json FROM recommendation_profiles WHERE product_id=?', (row['id'],)).fetchone()
            product['recommendation'] = {'attributes': json.loads(profile[0]), 'missing': json.loads(profile[1])} if profile else None
            product['variants'] = []
            for variant in connection.execute('SELECT * FROM variants WHERE product_id=?', (row['id'],)):
                entry = dict(variant)
                entry['attributes'] = json.loads(entry.pop('attributes_json'))
                product['variants'].append(entry)
            product['specifications'] = [dict(s) for s in connection.execute('SELECT label,value,source_url FROM specifications WHERE product_id=?', (row['id'],))]
            products.append(product)
        payload = {'exported_at': now(), 'coverage': [dict(r) for r in connection.execute('SELECT * FROM catalog_coverage')], 'products': products}
    target = database.with_suffix('.json')
    temporary = target.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(target)
    print(f'Export: {target} ({len(products)} manufacturer references)', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=ROOT / 'data' / 'catalog.sqlite3')
    parser.add_argument('--sources', nargs='+', choices=SOURCES, default=list(SOURCES))
    parser.add_argument('--limit', type=int, help='Limit pages per source for a smoke import')
    parser.add_argument('--refresh', action='store_true', help='Download again instead of replaying local snapshots')
    parser.add_argument('--export-only', action='store_true')
    parser.add_argument('--cached-only', action='store_true', help='Reparse downloaded pages without network access')
    args = parser.parse_args()
    if args.limit is not None and args.limit <= 0:
        parser.error('--limit must be positive')
    args.database.parent.mkdir(parents=True, exist_ok=True)
    lock_file = (args.database.parent / '.import.lock').open('w')
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        parser.error('An import is already running for this database')
    with sqlite3.connect(args.database) as connection:
        connection.executescript((ROOT / 'schema.sql').read_text())
        connection.execute("UPDATE import_runs SET status='interrupted',finished_at=? WHERE status='running'", (now(),))
    if not args.export_only:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(args.sources)) as pool:
            futures = [pool.submit(import_source, key, args.database, args.limit, args.refresh, args.cached_only) for key in dict.fromkeys(args.sources)]
            for future in concurrent.futures.as_completed(futures):
                print(json.dumps(future.result()), flush=True)
    export_catalog(args.database)


if __name__ == '__main__':
    main()

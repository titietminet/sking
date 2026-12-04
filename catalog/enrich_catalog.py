#!/usr/bin/env python3
"""Extract evidenced seasons, offers and recommendation inputs. No estimated prices."""
import argparse
import fcntl
import gzip
import hashlib
import json
import re
import sqlite3
import urllib.parse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from brand_sources import dynafit_variants, fischer_product
from import_catalog import ROOT, Fetcher, Document, jsonld, nuxt_product, walk_json, now, export_catalog


def season(value):
    value = str(value).strip()
    match = re.search(r'(?:20)?(\d{2})\s*[/–-]\s*(?:20)?(\d{2})', value)
    if not match and re.fullmatch(r'\d{4}', value) and not value.startswith('20'):
        match = re.match(r'(\d{2})(\d{2})', value)
    if match and int(match[2]) == int(match[1]) + 1:
        return f'20{match[1]}/20{match[2]}'
    if re.fullmatch(r'20\d{2}', value):
        year = int(value)
        return f'{year-1}/{year}'  # Manufacturer model year is the winter ending year.
    return None


def money(value):
    try:
        amount = Decimal(str(value))
        return int((amount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)) if amount.is_finite() and amount > 0 else None
    except (InvalidOperation, ValueError):
        return None


def status(value):
    return {'InStock': 'in_stock', 'LimitedAvailability': 'in_stock', 'OutOfStock': 'out_of_stock',
            'SoldOut': 'out_of_stock', 'Discontinued': 'out_of_stock', 'PreOrder': 'preorder',
            'PreSale': 'preorder'}.get(str(value).rsplit('/', 1)[-1], 'unknown')


def market(url, currency):
    if urllib.parse.urlsplit(url).path.lower().startswith(('/fr-fr/', '/fr_fr/')):
        return 'FR'
    return {'EUR': 'EU', 'USD': 'US', 'GBP': 'GB', 'CAD': 'CA'}.get(currency, 'unknown')


def storefront_offers(main, product, source_url):
    shop = product['offer_format']
    parsed = urllib.parse.urlsplit(source_url)
    main_url = urllib.parse.urlsplit(main.get('url', ''))
    if (parsed.netloc, parsed.path) != (main_url.netloc, main_url.path):
        return []
    if shop == 'black-crows':
        if not re.match(r'^' + re.escape(product['manufacturer_ref']) + '-', str(main.get('sku', ''))):
            return []
        entries = [(o.get('sku'), o) for o in main.get('offers', [])]
    else:
        entries = [(v.get('sku'), v.get('offers', {})) for v in main.get('hasVariant', [])]
    known_keys = {variant['variant_key'] for variant in product['variants']}
    result = []
    for key, raw in entries:
        url = urllib.parse.urlsplit(raw.get('url', ''))
        query = urllib.parse.parse_qs(url.query)
        ids = query.get('variant', [])
        if (key not in known_keys or (url.scheme, url.netloc, url.path) != (parsed.scheme, parsed.netloc, parsed.path)
                or len(ids) != 1 or not ids[0].isdigit() or raw.get('priceCurrency') != 'EUR'):
            continue
        price = money(raw.get('price'))
        if price:
            query = {'country': 'FR', 'variant': ids[0]} if shop == 'black-crows' else {'variant': ids[0]}
            result.append(dict(variant_key=key, source_url=url._replace(query=urllib.parse.urlencode(query), fragment='').geturl(),
                               currency='EUR', market='FR', price_minor=price, availability=status(raw.get('availability')),
                               price_kind='sale'))
    return result


def extract(content, product, source_url):
    """Restrict extraction to the main product; never read recommendation tile offers."""
    nodes = list(walk_json(jsonld(content)))
    main = next((n for n in nodes if str(n.get('@type', '')).lower() in ('product', 'productgroup')), {})
    offers, seasons = [], []
    if product.get('offer_format') in ('black-crows', 'burton'):
        if product['offer_format'] == 'black-crows' and not re.search(r'Shopify\.country\s*=\s*"FR"', content):
            return [], []
        return storefront_offers(main, product, source_url), []
    if product['brand'] == 'Dynafit':
        for key, variant in dynafit_variants(content, product['manufacturer_ref']).items():
            if variant['isMissingPrice'] is not False:
                continue
            prices = variant['price']
            if not isinstance(prices, dict):
                continue
            raw = prices.get('discounted') or prices.get('regular') or ''
            if not isinstance(raw, str):
                continue
            price = re.fullmatch(r'([\d ]+,\d{2})\s*€', ' '.join(raw.split()))
            if not price:
                continue
            quantity = variant['quantity']
            stock = variant['isOutOfStock']
            availability = 'unknown'
            if stock is True:
                availability = 'out_of_stock'
            elif stock is False and type(quantity) is int and quantity > 0:
                availability = 'in_stock'
            offers.append(dict(variant_key=key, source_url=source_url, currency='EUR',
                               price_minor=money(price[1].replace(' ', '').replace(',', '.')), availability=availability,
                               price_kind='sale', market='FR'))
        return [offer for offer in offers if offer['price_minor'] is not None], []
    if product['brand'] == 'Fischer':
        expected = urllib.parse.urlsplit(source_url).path.rsplit('/', 1)[-1]
        if expected not in (str(main.get('sku') or ''), product['manufacturer_ref']):
            return [], []
    def add_season(raw, evidence):
        normalized = season(raw)
        if normalized:
            seasons.append((normalized, evidence))
    if '/p/' in source_url:  # MDV's own product title and production-year field.
        nuxt = nuxt_product(content)
        bc = nuxt.get('bcProduct') or {}
        for field in bc.get('customFields', []):
            if field.get('name', '').lower() == 'production year':
                add_season(field['value'], 'Production Year: ' + field['value'])
        title = nuxt.get('display_title', '')
        year = re.search(r'\b20\d{2}\b', title)
        if year:
            add_season(year[0], 'display_title: ' + title)
        for region, regional in nuxt.get('bc_products', {}).items():
            if not isinstance(regional, dict):
                continue
            name = regional.get('name', '')
            suffix = re.search(r'[-–]\s*(\d{4})\s*$', name)
            if suffix:
                add_season(suffix[1], f'bc_products.{region}.name: {name}')
    # SFCC encodes the actual product's season in its analytics item_category5.
    decoded = content.replace('\\x7b', '{').replace('\\x7d', '}').replace('\\"', '"').replace('\\/', '/').replace("\\'", "'")
    decoded = re.sub(r'\\([^"\\/bfnrtu])', r'\1', decoded)
    selected_sizes = {}
    for block in re.findall(r'\{[^{}]*"item_id"[^{}]*\}', decoded):
        try:
            item = json.loads(block)
        except ValueError:
            continue
        if product['manufacturer_ref'] not in (item.get('item_id'), item.get('item_sku')):
            continue
        add_season(item.get('item_category5', ''), 'item_category5: ' + item.get('item_category5', ''))
        size = str(item.get('item_size_id') or item.get('item_variant') or '')
        if item.get('item_sku') and re.fullmatch(r'\d+(?:\.\d+)?', size):
            selected_sizes[item['item_sku']] = 'size:' + size

    def add_offers(node, key):
        raw = node.get('offers', [])
        for offer in raw if isinstance(raw, list) else [raw]:
            price = money(offer.get('price'))
            currency = offer.get('priceCurrency', '')
            if not price or not re.fullmatch('[A-Z]{3}', currency):
                continue
            # Source document URL retains the locale used to observe stock/price.
            offers.append(dict(variant_key=key, source_url=source_url, currency=currency,
                               price_minor=price, availability=status(offer.get('availability')),
                               price_kind='sale', market=market(source_url, currency)))
    variants = main.get('hasVariant', [])
    if variants:
        for variant in variants:
            key = str(variant.get('sku') or variant.get('gtin13') or '')
            if key:
                add_offers(variant, key)
    else:
        # An SFCC page offer describes the selected SKU, never every length.
        key = str(main.get('sku') or '')
        key = selected_sizes.get(key, key)
        if key == product['manufacturer_ref'] and product['brand'] != 'Fischer':
            key = ''
        add_offers(main, key)
    if product['brand'] == 'LOOK':
        document = Document(content).root
        price = next(document.find(cls='product-price__amount'), None)
        if price:
            match = re.search(r'([\d.,]+)', price.text().replace(' ', ''))
            currency = 'EUR' if '€' in price.text() else 'USD' if '$' in price.text() else ''
            amount = money(match[1].replace(',', '.')) if match else None
            if currency and amount:
                offers.append(dict(variant_key='', source_url=source_url, currency=currency,
                                   price_minor=amount, availability='unknown', price_kind='list', market=market(source_url, currency)))
    return offers, sorted(set(seasons))


def number(value):
    match = re.fullmatch(r'\s*(\d+(?:[.,]\d+)?)\s*(?:mm|cm|m|g|kg)?\s*', str(value), re.I)
    return float(match[1].replace(',', '.')) if match else None


def profile(product, specs, variants):
    """Normalize only explicit manufacturer facts; retain field-level evidence."""
    data, evidence = {}, {}
    def save(key, value, label, raw, url):
        if value is not None:
            data[key] = value
            evidence[key] = {'label': label, 'value': raw, 'source_url': url}
    labels = {
        'waist_mm': ['waist', 'waist width', 'waist dimensions', 'sidecut waist (mm)'],
        'radius_m': ['radius', 'ski radius', 'sidecut radius avg (m)'],
        'mounting_system': ['open/system', 'binding interface', 'marker binding interface'],
        'included_binding': ['ski binding', 'binding included', 'includes binding', 'included marker binding'],
        'practice_raw': ['best for', 'ski category', 'category - bindings', 'catalogue category'],
        'ability_raw': ['ability', 'level of practice'],
        'audience_raw': ['age', 'gender'],
        'boot_compatibility_raw': ['boot type', 'boots compatibility', 'bindings sole norm capability', 'bindings norm'],
    }
    for key, names in labels.items():
        matching = [s for s in specs if s['label'].lower() in names]
        if not matching:
            continue
        s = matching[0]
        if key in ('waist_mm', 'radius_m'):
            # A table of values must be associated with lengths, not averaged.
            for candidate in matching:
                if number(candidate['value']) is not None:
                    save(key, number(candidate['value']), candidate['label'], candidate['value'], candidate['source_url'])
                    break
        else:
            data[key] = list(dict.fromkeys(s['value'] for s in matching))
            evidence[key] = [dict(s) for s in matching]
    for s in specs:
        if s['label'].lower() in ('din/iso', 'din/iso range', 'din scale', 'bindings boot sole range'):
            match = re.fullmatch(r'(?:DIN\s*)?(\d+(?:[.,]\d+)?)(?:\s*mm)?\s*[-–/]\s*(\d+(?:[.,]\d+)?)(?:\s*mm)?', s['value'], re.I)
            if match:
                prefix = 'bsl_mm' if s['label'].lower() == 'bindings boot sole range' else 'din'
                save(prefix + '_min', float(match[1].replace(',', '.')), s['label'], s['value'], s['source_url'])
                save(prefix + '_max', float(match[2].replace(',', '.')), s['label'], s['value'], s['source_url'])
        if 'waist_mm' not in data and s['label'].lower() in ('dimensions', 'dimensions (mm)', 'shape'):
            match = re.fullmatch(r'(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)(?:\s*mm)?', s['value'])
            if match:
                save('waist_mm', float(match[2]), s['label'], s['value'], s['source_url'])
    boot_text = ' ; '.join(data.get('boot_compatibility_raw', []))
    data['boot_norms'] = sorted(set(f'ISO {m[1]}' + (f' {m[2].upper()}' if m[2] else '')
                                    for m in re.finditer(r'ISO\s*(5355|23223|9523)(?:\s+([AC])\b)?', boot_text, re.I)))
    data['variants'] = []
    for v in variants:
        entry = {'variant_key': v['variant_key'], 'length_cm': v['length_cm'], 'brake_width_mm': v['brake_width_mm'],
                 'manufacturer_ref': v['manufacturer_ref'], 'gtin': v['gtin']}
        attrs = json.loads(v['attributes_json'])
        for label, raw in attrs.items():
            key = {'sidecut waist (mm)': 'waist_mm', 'radius (m)': 'radius_m'}.get(label.lower())
            if key and number(raw) is not None:
                entry[key] = number(raw)
        for s in specs:
            if number(s['label']) == v['length_cm'] and v['length_cm'] is not None:
                match = re.search(r'(\d+(?:\.\d+)?)\s*mm\s*-\s*(\d+(?:\.\d+)?)\s*mm\s*-\s*(\d+(?:\.\d+)?)\s*mm', s['value'])
                if match:
                    entry['waist_mm'] = float(match[2])
                    entry['waist_evidence'] = dict(s)
        data['variants'].append(entry)
    required = ['practice_raw', 'ability_raw', 'mounting_system'] if product['kind'] == 'ski' else [
        'din_min', 'din_max', 'boot_compatibility_raw', 'mounting_system', 'bsl_mm_min', 'bsl_mm_max']
    missing = [key for key in required if key not in data]
    if product['kind'] == 'ski':
        if not any(v['length_cm'] for v in variants):
            missing.append('length_cm')
        if not data.get('waist_mm') and not any(v.get('waist_mm') for v in data['variants']):
            missing.append('waist_mm')
    elif not any(v['brake_width_mm'] for v in variants):
        missing.append('brake_width_mm')
    data['evidence'] = evidence
    # These records are inputs for a future validator, never a certified pair.
    data['pair_validation'] = 'required'
    return data, missing


def enrich(database, french=False, refresh=False, brands=None):
    with sqlite3.connect(database) as c:
        c.row_factory = sqlite3.Row
        c.executescript((ROOT / 'schema.sql').read_text())
        products = [dict(p) for p in c.execute('SELECT * FROM products') if not brands or p['brand'] in brands]
    def collect(p):
        results, errors, exact_dimensions = [], [], {}
        with sqlite3.connect(database) as c:
            urls = [r[0] for r in c.execute('''SELECT source_url FROM observations WHERE product_id=?
                UNION SELECT source_url FROM offers WHERE product_id=?
                UNION SELECT source_url FROM product_seasons WHERE product_id=?''', (p['id'], p['id'], p['id']))]
            if p['brand'] == 'Fischer':
                variant_urls = [url for (url,) in c.execute(
                    """SELECT json_extract(attributes_json,'$."Variant source URL"') FROM variants
                       WHERE product_id=? AND json_extract(attributes_json,'$."Variant source URL"') IS NOT NULL""",
                    (p['id'],))]
                if variant_urls:
                    urls = variant_urls
        if french and p['brand'] in ('Rossignol', 'Dynastar', 'LOOK', 'Salomon'):
            fr = re.sub(r'/(?:us-en|gb-en|en-us)/', '/fr-fr/' if p['brand'] != 'LOOK' else '/fr-fr/', p['source_url'])
            urls.append(fr)
        for url in dict.fromkeys(urls):
            cache_file = database.parent / 'cache' / (hashlib.sha256(url.encode()).hexdigest() + '.html.gz')
            if cache_file.exists() and not refresh:
                content = gzip.decompress(cache_file.read_bytes()).decode()
                checked = datetime.fromtimestamp(cache_file.stat().st_mtime, timezone.utc).isoformat(timespec='seconds')
            elif french and urllib.parse.urlsplit(url).path.startswith(('/fr-fr/', '/fr_fr/')):
                try:
                    origin = urllib.parse.urlsplit(url)
                    f = Fetcher(f'{origin.scheme}://{origin.netloc}', database.parent / 'cache', refresh)
                    f.load_robots()
                    content = f.get(url)
                    checked = now()
                except Exception as e:
                    errors.append((url, str(e), now()))
                    continue
            else:
                continue
            try:
                offers, seasons = extract(content, p, url)
                if p['brand'] == 'Fischer' and offers:
                    main = next((node for node in walk_json(jsonld(content)) if node.get('@type') == 'Product'), {})
                    fitted = fischer_product(content, main, p['kind'])
                    if fitted and fitted['ref'] == p['manufacturer_ref']:
                        exact_dimensions.update({v['key']: v['attributes'] for v in fitted['variants'] if v['key'] == main.get('sku')})
                results.append((url, checked, offers, seasons))
            except (ValueError, TypeError, KeyError) as e:
                errors.append((url, str(e), now()))
        return p, results, errors, exact_dimensions
    with ThreadPoolExecutor(max_workers=6) as pool, sqlite3.connect(database) as c:
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        for i, (p, results, errors, exact_dimensions) in enumerate(pool.map(collect, products), 1):
            with c:
                for url, checked, offers, seasons in results:
                    c.execute('DELETE FROM offers WHERE product_id=? AND source_url=?', (p['id'], url))
                    for o in offers:
                        c.execute('INSERT OR REPLACE INTO offers VALUES(?,?,?,?,?,?,?,?,?,?)',
                                  (p['id'], o['variant_key'], url, p['brand'], o['market'], o['currency'], o['price_minor'], o['availability'], o['price_kind'], checked))
                    for normalized, evidence in seasons:
                        c.execute('INSERT OR REPLACE INTO product_seasons VALUES(?,?,?,?,?)', (p['id'], normalized, url, evidence, checked))
                    c.execute('DELETE FROM enrichment_errors WHERE source_url=?', (url,))
                for error in errors:
                    c.execute('INSERT OR REPLACE INTO enrichment_errors VALUES(?,?,?)', error)
                for key, attributes in exact_dimensions.items():
                    c.execute('''UPDATE variants SET attributes_json=json_patch(attributes_json, ?)
                                 WHERE product_id=? AND variant_key=?''',
                              (json.dumps(attributes, ensure_ascii=False), p['id'], key))
                latest_season = c.execute('SELECT MAX(season) FROM product_seasons WHERE product_id=?', (p['id'],)).fetchone()[0]
                if latest_season:
                    c.execute('UPDATE products SET season=? WHERE id=?', (latest_season, p['id']))
                specs = [dict(s) for s in c.execute('SELECT label,value,source_url FROM specifications WHERE product_id=?', (p['id'],))]
                variants = [dict(v) for v in c.execute('SELECT * FROM variants WHERE product_id=?', (p['id'],))]
                if p['kind'] == 'binding':
                    for variant in variants:
                        attrs = json.loads(variant['attributes_json'])
                        raw = attrs.get('Brake Width') or attrs.get('Size') or variant['size_label'] or ''
                        match = re.fullmatch(r'(\d+(?:\.\d+)?)\s*mm', raw, re.I)
                        if match and not variant['brake_width_mm']:
                            variant['brake_width_mm'] = float(match[1])
                            c.execute('UPDATE variants SET brake_width_mm=? WHERE id=?', (variant['brake_width_mm'], variant['id']))
                data, missing = profile(p, specs, variants)
                c.execute('INSERT OR REPLACE INTO recommendation_profiles VALUES(?,?,?,?)', (p['id'], json.dumps(data, ensure_ascii=False), json.dumps(missing), now()))
                if i % 25 == 0:
                    print(f'{i}/{len(products)} enriched', flush=True)
        print('Available EUR products:', c.execute('SELECT COUNT(*) FROM sale_catalog').fetchone()[0], flush=True)
        print('Products with seasons:', c.execute('SELECT COUNT(DISTINCT product_id) FROM product_seasons').fetchone()[0], flush=True)
    export_catalog(database)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=ROOT / 'data/catalog.sqlite3')
    parser.add_argument('--french', action='store_true', help='Also fetch French manufacturer pages for EUR offers')
    parser.add_argument('--refresh', action='store_true', help='Refresh French pages instead of using snapshots')
    parser.add_argument('--brands', nargs='+', help='Only enrich these exact catalogue brand names')
    args = parser.parse_args()
    with (args.database.parent / '.import.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        enrich(args.database, args.french, args.refresh, args.brands)


if __name__ == '__main__':
    main()

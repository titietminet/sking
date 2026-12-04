"""Recheck known EUR offers and publish a shared snapshot atomically."""
import concurrent.futures
import json
import gzip
import hashlib
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from enrich_catalog import extract
from import_catalog import ROOT, Fetcher

SEED = ROOT / 'data/catalog.json'
EXPANSION = ROOT / 'data/equipment.json'
LIVE = Path('/catalog-live/catalog.json')


def refresh():
    catalogue = json.loads(SEED.read_text())
    expansion = json.loads(EXPANSION.read_text())
    products = {p['id']: p for p in catalogue['products']}
    products.update((p['id'], p) for p in expansion['products'])
    catalogue['products'] = list(products.values())
    try:
        previous = json.loads(LIVE.read_text())
    except FileNotFoundError:
        previous = catalogue

    def offer_key(offer):
        return (offer['source_url'], offer['variant_key'], offer['currency'], offer['price_kind'])

    prior = {p['id']: p for p in previous['products']}
    jobs = defaultdict(lambda: defaultdict(list))
    for product in catalogue['products']:
        known = {offer_key(o): o for o in product.get('offers', [])}
        old = prior.get(product['id'])
        if old and old['manufacturer_ref'] == product['manufacturer_ref']:
            for offer in old['offers']:
                key = offer_key(offer)
                if key not in known or offer['checked_at'] > known[key]['checked_at']:
                    known[key] = offer
        product['offers'] = list(known.values())
        urls = {o['source_url'] for o in product['offers'] if o['currency'] == 'EUR' and o['price_kind'] == 'sale'}
        if product.get('offer_format'):
            urls = {product['source_url']}
        for url in sorted(urls):
            host = urlsplit(url)
            jobs[f'{host.scheme}://{host.netloc}'][url].append(product)

    cache = LIVE.parent / 'cache'
    lock = threading.Lock()
    last_published = 0.0
    pending = True

    def publish(force=False):
        nonlocal last_published, pending
        if pending and (force or time.monotonic() - last_published >= 15):
            temporary = LIVE.with_suffix('.tmp')
            temporary.write_text(json.dumps(catalogue, ensure_ascii=False))
            temporary.replace(LIVE)
            pending = False
            last_published = time.monotonic()

    publish(force=True)

    def collect(origin, urls):
        nonlocal pending
        fetcher = Fetcher(origin, cache, True)
        fetcher.load_robots()
        count = 0
        def priority(item):
            url, products = item
            # Restore common recreational combinations first after a long outage.
            if any(word in url for word in ('squire-', 'griffon-', 'blaze-', 'mantra-')):
                return 0
            if any(o['availability'] == 'in_stock' and o['source_url'] == url
                   for product in products for o in product['offers']):
                return 1
            return 2

        for url, products in sorted(urls.items(), key=priority):
            try:
                cache_file = cache / (hashlib.sha256(url.encode()).hexdigest() + '.html.gz')
                # Resume a recent interrupted crawl, preserving its original observation date.
                if cache_file.is_file() and time.time() - cache_file.stat().st_mtime < 3 * 3600:
                    content = gzip.decompress(cache_file.read_bytes()).decode()
                else:
                    content = fetcher.get(url)
                checked_at = datetime.fromtimestamp(cache_file.stat().st_mtime, timezone.utc).isoformat()
                for product in products:
                    offers, _ = extract(content, product, url)
                    with lock:
                        current = {offer_key(o): o for o in product['offers']}
                        keys = {key for key, offer in current.items() if offer['variant_key']}
                        verified = {offer_key(o): dict(o, seller=product['brand'], checked_at=checked_at)
                                    for o in offers if o['currency'] == 'EUR'
                                    and (offer_key(o) in keys or product.get('offer_format'))}
                        if verified:
                            for key, offer in verified.items():
                                if key not in current or checked_at >= current[key]['checked_at']:
                                    current[key] = offer
                            product['offers'] = list(current.values())
                            pending = True
                            count += 1
                            publish()
            except Exception as error:
                print(f'{url}: {error}', flush=True)
                if getattr(error, 'code', None) == 429:
                    break
        return count

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(collect, origin, urls): origin for origin, urls in jobs.items()}
        for future in concurrent.futures.as_completed(futures):
            origin = futures[future]
            try:
                print(f'{origin}: {future.result()} fiches actualisées', flush=True)
            except Exception as error:
                print(f'{origin}: {error}', flush=True)
    publish(force=True)


if __name__ == '__main__':
    while True:
        try:
            refresh()
        except Exception as error:
            print(f'Actualisation interrompue: {error}', flush=True)
        time.sleep(48 * 3600)

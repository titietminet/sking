import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from enrich_catalog import ROOT, extract, money, profile, season
from recommendation_data import load_candidates
from unittest.mock import patch
from import_catalog import parse_product


class EnrichmentTests(unittest.TestCase):
    def test_selected_ski_offer_maps_only_to_published_size(self):
        data = {'@type': 'Product', 'sku': 'RA123174', 'name': 'Ski', 'offers': {
            'price': '400', 'priceCurrency': 'EUR', 'availability': 'https://schema.org/InStock'}}
        content = '<script type="application/ld+json">' + json.dumps(data) + '</script>'
        content += '<script>{"item_id":"RA123","item_sku":"RA123174","item_size_id":"174","item_category5":"Fall Winter 26/27"}</script>'
        offers, _ = extract(content, {'brand': 'Rossignol', 'season': None, 'manufacturer_ref': 'RA123'}, 'https://example.com/fr-fr/ski')
        self.assertEqual([o['variant_key'] for o in offers], ['size:174'])

    def test_binding_size_in_millimetres_is_a_brake_width(self):
        data = {'@type': 'ProductGroup', 'productGroupID': '7424V1', 'name': 'Marker Squire 11 Bindings'}
        content = '<script type="application/ld+json">' + json.dumps(data) + '</script>'
        nuxt = {'bcProduct': {'variants': [{'sku': '7424V1.MA', 'option_values': [
            {'option_display_name': 'Size', 'values': [{'label': '90MM'}]}]}]}}
        with patch('import_catalog.nuxt_product', return_value=nuxt):
            product = parse_product(content, 'https://example.com/p/squire', ('mdv', 'Marker', 'https://example.com', '/'))
        self.assertEqual(product['variants'][0]['brake'], 90)

    def test_seasons_and_analytics_belong_to_the_product(self):
        product = {'brand': 'Rossignol', 'season': None, 'manufacturer_ref': 'RA123'}
        # SFCC escapes JS apostrophes, JSON quotes, and braces.
        content = r'''<script>{\"item_id\":\"RA123\",\"item_name\":\"Men\'s M\-Free skis\",\"item_category5\":\"Fall Winter 25\/26\"}</script>
        <script>{"item_id":"OTHER","item_category5":"Fall Winter 27/28"}</script>'''
        offers, seasons = extract(content, product, 'https://example.com/fr-fr/ski')
        self.assertEqual(seasons, [('2025/2026', 'item_category5: Fall Winter 25/26')])
        self.assertEqual(offers, [])
        self.assertEqual(season('2526'), '2025/2026')
        self.assertEqual(season('2026'), '2025/2026')
        self.assertIsNone(season('2528'))

    def test_stock_and_price_stay_attached_to_the_exact_variant(self):
        content = '<script type="application/ld+json">' + json.dumps({
            '@type': 'ProductGroup', 'hasVariant': [
                {'sku': 'SKI170', 'offers': {'price': '499.95', 'priceCurrency': 'EUR', 'availability': 'https://schema.org/InStock'}},
                {'sku': 'SKI177', 'offers': {'price': '450', 'priceCurrency': 'EUR', 'availability': 'https://schema.org/OutOfStock'}},
            ]}) + '</script>'
        offers, _ = extract(content, {'brand': 'K2', 'season': None, 'manufacturer_ref': 'SKI'}, 'https://example.com/fr-fr/ski')
        self.assertEqual([(o['variant_key'], o['price_minor'], o['availability']) for o in offers],
                         [('SKI170', 49995, 'in_stock'), ('SKI177', 45000, 'out_of_stock')])
        self.assertIsNone(money(None))
        self.assertIsNone(money('NaN'))
        self.assertIsNone(money(0))

    def test_unknown_compatibility_stays_missing(self):
        data, missing = profile({'kind': 'binding'}, [], [])
        self.assertIn('boot_compatibility_raw', missing)
        self.assertNotIn('din_min', data)
        specs = [{'label': 'Din/ISO Range', 'value': 'DIN 4 - 13', 'source_url': 'https://example.com'},
                 {'label': 'Bindings Boot Sole Range', 'value': '240 mm - 370 mm', 'source_url': 'https://example.com'}]
        data, _ = profile({'kind': 'binding'}, specs, [])
        self.assertEqual((data['din_min'], data['din_max']), (4, 13))
        self.assertEqual((data['bsl_mm_min'], data['bsl_mm_max']), (240, 370))

    def test_sale_view_and_recommendations_exclude_stale_or_wrong_size_offers(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'test.sqlite3'
            with sqlite3.connect(database) as c:
                c.executescript((ROOT / 'schema.sql').read_text())
                now = datetime.now(timezone.utc).isoformat()
                old = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
                for i in range(1, 6):
                    c.execute('INSERT INTO products VALUES(?,?,?,?,?,?,?,?,?)', (i, 'Brand', 'ski', str(i), 'Ski', '2025/2026', f'https://example.com/{i}', None, now))
                    c.execute('INSERT INTO variants(product_id,variant_key,length_cm,attributes_json) VALUES(?,?,?,?)', (i, '170', 170, '{}'))
                    c.execute('INSERT INTO recommendation_profiles VALUES(?,?,?,?)', (i, '{"variants":[]}', '[]', now))
                for i, key, currency, availability, checked in [
                    (1, '170', 'EUR', 'in_stock', now), (2, '170', 'EUR', 'in_stock', old),
                    (3, '170', 'USD', 'in_stock', now), (4, '170', 'EUR', 'out_of_stock', now),
                    (5, '177', 'EUR', 'in_stock', now)]:
                    c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,?,?,?,?)', (i, key, 'https://example.com', 'Brand', 'EU', currency, 50000, availability, 'sale', checked))
                self.assertEqual([r[0] for r in c.execute('SELECT id FROM sale_catalog ORDER BY id')], [1, 5])
            self.assertEqual([p['product_id'] for p in load_candidates(database)], [1])


if __name__ == '__main__':
    unittest.main()

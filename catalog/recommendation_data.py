"""Read real, purchasable variants for a future recommendation engine.

No DIN setting or pair compatibility is inferred here. A caller must validate
mounting systems, boot standards/inserts, brake clearance and release settings.
"""
import json
import sqlite3
from pathlib import Path


def load_candidates(database: Path):
    with sqlite3.connect(database) as c:
        c.row_factory = sqlite3.Row
        rows = c.execute('''
            SELECT p.id AS product_id,p.brand,p.kind,p.name,p.season,
                   v.variant_key,v.manufacturer_ref,v.gtin,v.length_cm,v.brake_width_mm,
                   o.price_minor,o.currency,o.source_url,o.checked_at,
                   r.profile_json,r.missing_json
            FROM sale_catalog p
            JOIN variants v ON v.product_id=p.id
            JOIN offers o ON o.product_id=p.id
                AND (o.variant_key=v.variant_key OR o.variant_key=v.manufacturer_ref)
            JOIN recommendation_profiles r ON r.product_id=p.id
            WHERE o.availability='in_stock' AND o.price_kind='sale'
              AND o.currency='EUR' AND o.market IN ('FR','EU')
              AND julianday(o.checked_at)>=julianday('now','-7 days')
            ORDER BY p.id,v.variant_key,o.price_minor
        ''')
        candidates = {}
        for row in rows:
            item = dict(row)
            key = (item['product_id'], item['variant_key'])
            if key in candidates:  # Cheapest eligible offer for this exact variant.
                continue
            item['profile'] = json.loads(item.pop('profile_json'))
            item['missing'] = json.loads(item.pop('missing_json'))
            technical_variant = next((v for v in item['profile']['variants'] if v['variant_key'] == item['variant_key']), {})
            item['waist_mm'] = technical_variant.get('waist_mm', item['profile'].get('waist_mm'))
            item['waist_scope'] = 'variant' if technical_variant.get('waist_mm') else 'manufacturer_reference'
            if not item['season']:
                item['missing'].append('season')
            if item['kind'] == 'ski' and not item['length_cm']:
                item['missing'].append('length_cm')
            if item['kind'] == 'ski' and not item['waist_mm']:
                item['missing'].append('waist_mm')
            if item['kind'] == 'binding' and not item['brake_width_mm']:
                item['missing'].append('brake_width_mm')
            item['missing'] = sorted(set(item['missing']))
            item['requires_pair_validation'] = True
            candidates[key] = item
        return list(candidates.values())

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from service.engine import RecommendationEngine
from service.test_recommendations import PROFILE


class EquipmentSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = RecommendationEngine()
        cls.products = cls.engine.products()
        cls.observed_at = datetime(2026, 12, 4, 18, tzinfo=timezone.utc)
        for product in cls.products:
            for offer in product['offers']:
                offer['checked_at'] = cls.observed_at.isoformat()

    def query(self, **kwargs):
        profile = dict(PROFILE, budget=1050)
        profile.update(kwargs)
        with patch.object(self.engine, 'products', return_value=self.products):
            return self.engine.recommend(profile, self.observed_at)

    def test_legacy_profile_and_optional_boot_suggestions(self):
        result = self.query()
        self.assertEqual(result['discipline'], 'alpin')
        self.assertTrue(result['recommendations'])
        self.assertEqual(result['boot_suggestions'], [])
        self.assertTrue(self.query(inclure_chaussures=True)['boot_suggestions'])
        self.assertEqual(result['engine'], 'explainable')

    def test_touring_duo_only_prices_the_complete_manufacturer_pack(self):
        result = self.query(discipline='randonnee', inclure_chaussures=True)
        main = result['recommendations'][0]
        self.assertEqual(main['price_scope'], 'pack')
        self.assertIn('peaux', main['included_equipment'])
        self.assertEqual(main['total_price_minor'], main['ski']['price_minor'])
        self.assertTrue(result['boot_suggestions'])
        self.assertTrue(result['technical_options'])
        self.assertTrue(all(o['total_price_minor'] is None for o in result['technical_options']))
        incompatible = self.query(discipline='randonnee', inserts_tech='no')
        self.assertEqual(incompatible['recommendations'], [])
        self.assertIn('inserts', incompatible['message'])
        singles = self.query(discipline='randonnee', mode='ski_only')
        self.assertTrue(singles['recommendations'])
        self.assertTrue(all(o['price_scope'] == 'ski_only' for o in singles['recommendations']))

    def test_snowboard_duo_uses_pointure_and_both_offers_in_the_total(self):
        result = self.query(discipline='snowboard', pointure_eu=45, inclure_chaussures=True)
        self.assertTrue(result['recommendations'])
        for option in result['recommendations']:
            self.assertGreaterEqual(option['waist_mm'], 261)
            self.assertEqual(option['binding']['size_label'], 'L')
            self.assertEqual(option['total_price_minor'], option['ski']['price_minor'] + option['binding']['price_minor'])
        self.assertTrue(result['boot_suggestions'])

    def test_snowboard_without_pointure_has_no_priced_duo(self):
        result = self.query(discipline='snowboard')
        self.assertEqual(result['recommendations'], [])
        self.assertIn('pointure', result['message'])
        self.assertTrue(result['technical_options'])
        self.assertTrue(all(o['total_price_minor'] is None for o in result['technical_options']))

    def test_snowboard_never_borrows_a_stock_or_weight_range_from_another_size(self):
        result = self.query(discipline='snowboard', poids_kg=42, pointure_eu=47, mode='ski_only')
        self.assertEqual(result['recommendations'], [])
        products = {p['id']: p for p in self.products}
        for option in result['technical_options']:
            item = option['ski']
            spec = products[item['product_id']]['equipment']['variants'][item['size_label']]
            self.assertGreaterEqual(spec['waist_mm'], 267)
            low, high = spec['rider_kg']
            self.assertGreaterEqual(42, low)
            if high is not None:
                self.assertLessEqual(42, high)

    def test_expired_snowboard_offers_leave_a_technical_selection(self):
        profile = dict(PROFILE, discipline='snowboard', pointure_eu=43)
        response = self.engine.recommend(profile, self.observed_at + timedelta(days=8))
        self.assertFalse(response['recommendations'])
        self.assertTrue(response['technical_options'])
        self.assertTrue(all(o['ski']['offer_url'] is None for o in response['technical_options']))

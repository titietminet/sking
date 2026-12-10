import copy
import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from service.engine import RecommendationEngine, budget_choices, dimensions, levels, practices
from service.learning import FEATURE_COUNT, FEATURE_VERSION, PreferenceLearner


def product(kind):
    binding = kind == 'binding'
    key = 'brake90' if binding else 'length174'
    facts = [('Age', 'Adult'), ('Ability', 'Intermediate'), ("Recom. Skier's Weight", '30 - 110 kg')] if binding else [
        ('Age', 'Adult'), ('Ability', 'Intermediate'), ('Best For', 'All Mountain'), ('Open/System', 'Open')]
    technical = {'boot_norms': ['ISO 23223 A'], 'bsl_mm_min': 240, 'bsl_mm_max': 370,
                 'din_min': 3, 'din_max': 11} if binding else {'variants': [{'variant_key': key, 'waist_mm': 86}]}
    return {'id': 2 if binding else 1, 'kind': kind, 'name': 'Squire 11' if binding else 'Test Ski',
            'brand': 'Marker' if binding else 'Test', 'manufacturer_ref': '7424V1' if binding else 'TEST',
            'image_url': None, 'specifications': [{'label': k, 'value': v, 'source_url': 'https://example.com'} for k, v in facts],
            'recommendation': {'attributes': technical},
            'variants': [{'variant_key': key, 'manufacturer_ref': key, 'length_cm': None if binding else 174,
                          'brake_width_mm': 90 if binding else None, 'attributes': {}, 'color': None}],
            'offers': [{'variant_key': key, 'price_minor': 18000 if binding else 40000, 'currency': 'EUR', 'market': 'FR',
                        'availability': 'in_stock', 'price_kind': 'sale', 'source_url': 'https://example.com/offer',
                        'checked_at': datetime.now(timezone.utc).isoformat()}]}


PROFILE = dict(adulte=True, taille_cm=178, poids_kg=75, niveau=2, style='all_mountain', budget=900,
               rythme='equilibre', norme_semelle='gripwalk', semelle_mm=305, din=6)


class EngineTests(unittest.TestCase):
    def test_budget_comparison_requires_real_savings_and_measurable_upgrade(self):
        def choice(price, fit, gap):
            return {'total_price_minor': price, 'score': fit * 100,
                    '_fit': fit, '_length_gap': gap, '_width_gap': 5}

        result = budget_choices([
            choice(90000, .72, 5), choice(96000, .78, 3),
            choice(81000, .69, 6), choice(60000, .40, 8),
            choice(93000, .81, 5),  # Higher score alone is insufficient.
        ], 90000)
        self.assertEqual([(o['tier'], o['budget_delta_minor']) for o in result],
                         [('budget', 0), ('upgrade', 6000), ('value', -9000)])
        self.assertEqual(budget_choices([choice(95000, .79, 1)], 90000), [])

    def test_budget_prefers_comparable_choice_within_15_percent_of_target(self):
        def choice(price, fit):
            return {'total_price_minor': price, 'score': fit * 100,
                    '_fit': fit, '_length_gap': 2, '_width_gap': 5}

        cheap = choice(50000, .90)
        target_floor = choice(76500, .83)
        result = budget_choices([cheap, target_floor, choice(76499, .88), choice(90000, .60)], 90000)
        self.assertEqual([(o['tier'], o['total_price_minor']) for o in result],
                         [('budget', 76500), ('value', 50000)])
        self.assertFalse(result[0]['below_budget_target'])
        fallback = budget_choices([cheap, choice(90000, .60)], 90000)[0]
        self.assertEqual(fallback['total_price_minor'], 50000)
        self.assertTrue(fallback['below_budget_target'])
        self.assertFalse(budget_choices([cheap], None)[0]['below_budget_target'])

    def test_equivalent_equipment_uses_the_lowest_offer_before_budget_ranking(self):
        setup = {'score': 85, '_fit': .85, '_length_gap': 2, '_width_gap': 1, '_setup': ('same setup',)}
        choices = [dict(setup, id='red', total_price_minor=82000), dict(setup, id='blue', total_price_minor=64000)]
        result = budget_choices(choices, 90000)
        self.assertEqual([o['id'] for o in result], ['blue'])

    def test_off_piste_does_not_inherit_the_piste_breadcrumb(self):
        p = product('ski')
        p['specifications'] = [{'label': 'Best For', 'value': 'Hors-piste'},
                               {'label': 'Catalogue category', 'value': 'Piste'}]
        self.assertEqual(practices(p), {'freeride'})
        p['specifications'][0]['value'] = 'Ski de randonnée'
        self.assertEqual(practices(p), set())

    def test_levels_cover_the_published_interval_and_skier_weight_is_enforced(self):
        ski = product('ski')
        ski['specifications'] += [{'label': 'Ability', 'value': 'Débutant / Confirmé'},
                                  {'label': 'Skier Weight Max', 'value': '70 kg'}]
        self.assertEqual(levels(ski), {1, 2, 3})
        self.assertEqual(self.run_engine(ski=ski)['recommendations'], [])
        self.assertTrue(self.run_engine(ski=ski, profile=dict(PROFILE, poids_kg=70))['recommendations'])

    def test_piste_turn_preference_uses_the_radius_of_the_offered_length(self):
        short = product('ski')
        short['variants'][0]['length_cm'] = 168
        short['specifications'] += [{'label': 'Best For', 'value': 'Piste'}]
        short['recommendation']['attributes']['variants'][0]['radius_m'] = 13
        long = copy.deepcopy(short)
        long.update(id=3, name='Long-radius ski')
        long['recommendation']['attributes']['variants'][0]['radius_m'] = 19
        for preference, expected in [('virages_courts', 13), ('grandes_courbes', 19)]:
            with self.subTest(preference=preference):
                result = self.run_engine(ski=short, extra_bindings=[long],
                                         profile=dict(PROFILE, style='piste', mode='ski_only', priorite=preference))
                leading = result['recommendations'][0]
                self.assertEqual(leading['radius_m'], expected)
                self.assertTrue(any(f'{expected} m' in v for v in leading['reasons']))

    def test_volkl_uses_the_published_central_radius_for_the_exact_length(self):
        ski = product('ski')
        ski['brand'] = 'Völkl'
        variant = ski['variants'][0]
        row = ski['recommendation']['attributes']['variants'][0]
        row['waist_evidence'] = {'label': '174 cm', 'value': '(R1) 23 m, (R2) -, (R3) 16 m, (R4) 19 m | 124 mm - 86 mm - 115 mm'}
        self.assertEqual(dimensions(ski, variant), (86, 16))
        self.assertEqual(dimensions(ski, dict(variant, length_cm=170)), (86, None))
        row['waist_evidence']['value'] = '124 mm - 86 mm - 115 mm | -16.7 m- | 1980 g'
        self.assertEqual(dimensions(ski, variant), (86, 16.7))

    def run_engine(self, ski=None, binding=None, profile=None, learner=None, extra_bindings=()):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'catalog.json'
            path.write_text(json.dumps({'products': [ski or product('ski'), binding or product('binding'), *extra_bindings]}))
            return RecommendationEngine(path, learner).recommend(profile or PROFILE)

    def test_real_variant_prices_are_summed_and_explained(self):
        r = self.run_engine()['recommendations'][0]
        self.assertEqual(r['total_price_minor'], 58000)
        self.assertEqual(r['binding']['brake_width_mm'], 90)
        self.assertEqual(r['status'], 'preselection')
        self.assertTrue(any('atelier' in v for v in r['warnings']))

    def test_binding_terrain_and_reviewed_level_change_the_best_duo(self):
        squire = product('binding')
        squire['specifications'].append({'label': 'Category - Bindings', 'value': 'Freeride'})
        griffon = product('binding')
        griffon.update(id=3, manufacturer_ref='7522A1', name='Griffon 13 MN')
        griffon['offers'][0]['price_minor'] = 24000
        for spec in griffon['specifications']:
            if spec['label'] == 'Ability':
                spec['value'] = 'Expert'
        griffon['specifications'].append({'label': 'Best For', 'value': 'All Mountain'})
        for changes, expected in [
            ({}, '7424V1'),
            ({'niveau': 3}, '7522A1'),
            ({'niveau': 3, 'budget': 590}, '7424V1'),
        ]:
            with self.subTest(changes=changes):
                result = self.run_engine(binding=squire, extra_bindings=[griffon], profile=dict(PROFILE, **changes))
                self.assertEqual(result['recommendations'][0]['binding']['manufacturer_ref'], expected)

    def test_whole_duo_must_fit_budget(self):
        result = self.run_engine(profile=dict(PROFILE, budget=500))
        self.assertEqual(result['recommendations'], [])
        self.assertIn('580,00 €', result['message'])

    def test_piste_excludes_freeride_binding_even_when_cheaper(self):
        ski = product('ski')
        ski['specifications'].append({'label': 'Best For', 'value': 'Piste'})
        freeride = product('binding')
        freeride['specifications'].append({'label': 'Category - Bindings', 'value': 'Freeride'})
        all_mountain = product('binding')
        all_mountain.update(id=3, manufacturer_ref='6520T1')
        all_mountain['specifications'].append({'label': 'Category - Bindings', 'value': 'All Mountain'})
        all_mountain['offers'][0]['price_minor'] = 20000
        profile = dict(PROFILE, style='piste')
        self.assertEqual(self.run_engine(ski=ski, binding=freeride, profile=profile)["recommendations"], [])
        result = self.run_engine(ski=ski, binding=freeride, profile=profile, extra_bindings=[all_mountain])
        self.assertEqual(result['recommendations'][0]['binding']['manufacturer_ref'], '6520T1')

    def test_reviewed_pack_uses_one_price_and_checks_boot(self):
        ski = product('ski')
        ski.update(brand='Völkl', manufacturer_ref='V2611028')
        key = 'V2611028.010.168'
        ski['variants'][0].update(variant_key=key, length_cm=168, attributes={'Binding': 'VMOTION 11'})
        ski['recommendation']['attributes']['variants'] = [{'variant_key': key, 'waist_mm': 76}]
        ski['offers'][0].update(variant_key=key, price_minor=52000)
        ski['specifications'].append({'label': 'Best For', 'value': 'Piste'})
        profile = dict(PROFILE, style='piste', budget=650)
        result = self.run_engine(ski=ski, profile=profile)['recommendations'][0]
        self.assertEqual((result['price_scope'], result['total_price_minor']), ('pack', 52000))
        self.assertIsNone(result['binding']['price_minor'])
        self.assertEqual(self.run_engine(ski=ski, profile=dict(profile, semelle_mm=250))['recommendations'], [])

    def test_verified_pack_competes_with_same_ski_unbundled(self):
        ski = product('ski')
        ski.update(brand='Völkl', manufacturer_ref='V2611028')
        variant = ski['variants'][0]
        variant.update(length_cm=168, attributes={'Binding': 'No Binding'})
        pack = dict(variant, variant_key='V2611028.010.168', manufacturer_ref=None, attributes={'Binding': 'VMOTION 11'})
        ski['variants'].append(pack)
        ski['recommendation']['attributes']['variants'].append({'variant_key': pack['variant_key'], 'waist_mm': 86})
        # Use a 76 mm waist and an 80 mm brake for both configurations.
        for spec in ski['recommendation']['attributes']['variants']:
            spec['waist_mm'] = 76
        ski['offers'].append(dict(ski['offers'][0], variant_key=pack['variant_key'], price_minor=52000))
        binding = product('binding')
        binding['variants'][0]['brake_width_mm'] = 80
        profile = dict(PROFILE, taille_cm=174, style='all_mountain', budget=600)
        result = self.run_engine(ski=ski, binding=binding, profile=profile)
        self.assertEqual(result['coverage']['eligible_options'], 2)
        self.assertEqual(result['recommendations'][0]['price_scope'], 'pack')

    def test_mixed_offer_compares_only_same_length_and_keeps_unverified_pack_separate(self):
        ski = product('ski')
        ski.update(brand='K2', manufacturer_ref='KS250954')
        flat = ski['variants'][0]
        flat.update(variant_key='KS250954003', manufacturer_ref='KS250954003', length_cm=169, attributes={'Binding': 'No Binding'})
        ski['offers'][0].update(variant_key=flat['variant_key'], price_minor=38000)
        pack = dict(flat, variant_key='KS250994003', manufacturer_ref='KS250994003', attributes={'Binding': 'M3 11 Compact'})
        sku_offer = dict(ski['offers'][0], variant_key=pack['variant_key'], price_minor=50000)
        ski['variants'].append(pack)
        ski['offers'].append(sku_offer)
        binding = product('binding')
        binding['variants'][0]['brake_width_mm'] = 100
        result = self.run_engine(ski=ski, binding=binding)['recommendations'][0]
        self.assertEqual(result['price_scope'], 'duo')
        self.assertEqual(result['total_price_minor'], 56000)
        self.assertEqual(result['pack_alternative']['price_minor'], 50000)
        self.assertFalse(result['pack_alternative']['compatibility_checked'])
        self.assertTrue(any('75 kg' in reason for reason in result['reasons']))
        self.assertTrue(any('stabilité' in compromise for compromise in result['tradeoffs']))
        pack['length_cm'] = 159
        result = self.run_engine(ski=ski, binding=binding)['recommendations'][0]
        self.assertIsNone(result['pack_alternative'])

    def test_explicit_ski_only_ignores_shoes_and_never_claims_duo_price(self):
        r = self.run_engine(profile=dict(PROFILE, mode='ski_only', budget=450, semelle_mm=390))
        self.assertEqual(r['mode'], 'ski_only')
        self.assertIsNone(r['recommendations'][0]['binding'])
        self.assertEqual(r['recommendations'][0]['total_price_minor'], 40000)

    def test_shine_pack_under_500_without_shoe_details(self):
        ski = product('ski')
        ski.update(brand='Völkl', manufacturer_ref='V2511056.505')
        key = 'V2511056.505.165'
        ski['variants'][0].update(variant_key=key, length_cm=165, attributes={'Binding': 'VMOT 10'})
        ski['recommendation']['attributes']['variants'] = [{'variant_key': key, 'waist_mm': 72}]
        ski['offers'][0].update(variant_key=key, price_minor=40000)
        ski['specifications'].append({'label': 'Best For', 'value': 'Piste'})
        profile = dict(PROFILE, style='piste', budget=490, norme_semelle='unknown', semelle_mm=None, din=None)
        selected = self.run_engine(ski=ski, profile=profile)['recommendations'][0]
        self.assertEqual((selected['price_scope'], selected['total_price_minor']), ('pack', 40000))
        self.assertTrue(selected['shoe_check_pending'])
        self.assertEqual(self.run_engine(ski=ski, profile=dict(profile, mode='ski_only'))['recommendations'], [])

    def test_missing_optional_fields_keep_the_duo_and_leave_checks_pending(self):
        r = self.run_engine(profile=dict(PROFILE, budget=None, norme_semelle='unknown', semelle_mm=None, din=None))
        self.assertEqual(r['mode'], 'duo')
        self.assertIsNone(r['budget_minor'])
        self.assertEqual(r['upgrade_limit_minor'], 0)
        selected = r['recommendations'][0]
        self.assertTrue(selected['shoe_check_pending'])
        self.assertIsNotNone(selected['binding'])
        self.assertIsNone(selected['budget_delta_minor'])
        self.assertIn({'label': 'Norme des chaussures', 'status': 'pending'}, selected['checks'])
        self.assertIn({'label': 'Longueur de semelle', 'status': 'pending'}, selected['checks'])
        self.assertFalse(any(o['tier'] == 'upgrade' for o in r['recommendations']))

    def test_invalid_boot_norm_bsl_and_din_never_pass(self):
        for changes in [dict(norme_semelle='alpine', semelle_mm=None), dict(semelle_mm=390, norme_semelle='unknown'),
                        dict(din=1, norme_semelle='unknown', semelle_mm=None), dict(din=18)]:
            with self.subTest(changes=changes):
                self.assertEqual(self.run_engine(profile=dict(PROFILE, **changes))['recommendations'], [])

    def test_unknown_din_is_pending_and_never_calculated(self):
        r = self.run_engine(profile=dict(PROFILE, din=None))['recommendations'][0]
        self.assertTrue(any(c['status'] == 'pending' and 'DIN' in c['label'] for c in r['checks']))
        self.assertNotIn('din_setting', r)

    def test_narrow_or_excessively_wide_brakes_are_rejected(self):
        for width in (85, 110):
            p = product('binding'); p['variants'][0]['brake_width_mm'] = width
            self.assertEqual(self.run_engine(binding=p)['recommendations'], [])

    def test_stock_is_not_transferred_between_variants(self):
        p = product('ski'); p['offers'][0]['variant_key'] = 'length182'
        self.assertEqual(self.run_engine(ski=p)['recommendations'], [])

    def test_stale_future_unknown_and_foreign_offers_are_rejected(self):
        for changes in [dict(checked_at=(datetime.now(timezone.utc)-timedelta(days=8)).isoformat()),
                        dict(checked_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()),
                        dict(availability='unknown'), dict(currency='USD'), dict(market='US')]:
            p = product('binding'); p['offers'][0].update(changes)
            self.assertEqual(self.run_engine(binding=p)['recommendations'], [])

    def test_missing_safety_data_and_manufacturer_weight_limit_are_rejected(self):
        for key in ('boot_norms', 'bsl_mm_min', 'din_min'):
            p = product('binding'); p['recommendation']['attributes'].pop(key)
            self.assertEqual(self.run_engine(binding=p)['recommendations'], [])
        self.assertEqual(self.run_engine(profile=dict(PROFILE, poids_kg=130))['recommendations'], [])

    def test_strict_manufacturer_weight_limit_is_not_rounded_up(self):
        p = product('binding')
        p['specifications'] = [s for s in p['specifications'] if s['label'] != "Recom. Skier's Weight"]
        p['specifications'].append({'label': "Recom. Skier's Weight", 'value': '< 120 kg'})
        self.assertEqual(self.run_engine(binding=p, profile=dict(PROFILE, poids_kg=120))['recommendations'], [])

    def test_proprietary_packs_and_undocumented_mounts_are_not_paired(self):
        for values in [('Includes Binding', 'Yes'), ('Open/System', 'KONECT')]:
            p = product('ski'); p['specifications'] = [s for s in p['specifications'] if s['label'] != 'Open/System']
            p['specifications'].append({'label': values[0], 'value': values[1]})
            self.assertEqual(self.run_engine(ski=p)['recommendations'], [])

    def test_junior_and_inappropriate_level_are_rejected(self):
        p = product('ski'); p['name'] = 'Test Junior Ski'
        self.assertEqual(self.run_engine(ski=p)['recommendations'], [])
        self.assertEqual(self.run_engine(profile=dict(PROFILE, niveau=1))['recommendations'], [])

    def test_reference_width_is_not_assumed_to_describe_another_length(self):
        p = product('ski'); p['recommendation']['attributes'] = {'waist_mm': 86, 'variants': []}
        self.assertEqual(self.run_engine(ski=p)['recommendations'], [])

    def test_maximal_learned_score_cannot_bypass_compatibility(self):
        class Learner:
            active = True
            def predict(self, features): return 1
            def status(self): return {'active': True}
        self.assertEqual(self.run_engine(profile=dict(PROFILE, din=18), learner=Learner())['recommendations'], [])


class LearningTests(unittest.TestCase):
    def test_no_feedback_no_model(self):
        with tempfile.TemporaryDirectory() as directory:
            learner = PreferenceLearner(directory)
            self.assertEqual(learner.train()['reason'], 'insufficient_real_feedback')
            self.assertFalse(learner.active)
            self.assertFalse(learner.model_path.exists())

    def test_signed_feedback_duplicate_and_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            learner = PreferenceLearner(directory)
            token = learner.token('one', [0.] * FEATURE_COUNT, 'group')
            with self.assertRaises(ValueError): learner.feedback(token[:-1] + ('0' if token[-1] != '0' else '1'), 1)
            self.assertEqual(learner.status()['feedback_count'], 0)
            learner.feedback(token, 1)
            with self.assertRaises(ValueError): learner.feedback(token, 1)
            self.assertEqual(PreferenceLearner(directory).status()['feedback_count'], 1)

    def test_single_profile_cannot_train_model(self):
        with tempfile.TemporaryDirectory() as directory:
            learner = PreferenceLearner(directory)
            for i in range(6): learner.feedback(learner.token(str(i), [0.] * FEATURE_COUNT, 'same'), i % 2)
            with self.assertRaises(ValueError): learner.feedback(learner.token('extra', [0.] * FEATURE_COUNT, 'same'), 1)
            self.assertEqual(learner.train()['reason'], 'insufficient_real_feedback')

    def test_model_promotion_requires_independent_improvement(self):
        # Artificial fixtures live ONLY inside this temporary test directory.
        # They are never added to the live feedback database or deployed model.
        try: import sklearn  # noqa: F401
        except ImportError: self.skipTest('Full ML evaluation runs in the Python image')
        for predictable in (True, False):
            with tempfile.TemporaryDirectory() as directory:
                learner = PreferenceLearner(directory)
                with learner.connection() as c:
                    for i in range(250):
                        x, y = i % 2, (i // 2) % 2
                        features = [x, y] + [0.] * (FEATURE_COUNT - 3) + [.5] if predictable else [0.] * (FEATURE_COUNT - 1) + [.5]
                        c.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?)', (str(i), f'profile-{i//5}', json.dumps(features), x ^ y, FEATURE_VERSION, time.time()+i))
                result = learner.train()
                self.assertEqual(result['promoted'], predictable)
                self.assertEqual(result['metrics']['training_groups'], 40)
                self.assertEqual(result['metrics']['validation_groups'], 10)
                self.assertEqual(PreferenceLearner(directory).active, predictable)

    # vérifie que la liste des recommendations n'est pas vide
    # et que le prix du premier équipement recommandé est bien de 580 €
    def test_exact_budget_is_accepted(self):
        result = self.run_engine(
            profile=dict(PROFILE, budget=580)
        )

        self.assertTrue(result['recommendations'])

        self.assertEqual(
            result['recommendations'][0]['total_price_minor'],
            58000
        )

    #test de valeur limite:
    def test_budget_one_euro_below_price(self):
        result = self.run_engine(
            profile=dict(PROFILE, budget=579)
        )

        self.assertEqual(result['recommendations'], [])

if __name__ == '__main__':
    unittest.main()

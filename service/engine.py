"""Catalogue-based preselection. Compatibility gates always precede learned ranking."""
import hashlib
import json
import math
import os
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .learning import LEARNED_WEIGHT

ROOT = Path(__file__).resolve().parents[1]
POLICY_VERSION = 'catalogue-v9'
MAX_OFFER_AGE_DAYS = 7
PREFERRED_BUDGET_MARGIN_PERCENT = 15
COMPARABLE_FIT_MARGIN = .12
BOOT_LABELS = {'alpine': 'ISO 5355 A', 'gripwalk': 'ISO 23223 A', 'touring': 'ISO 9523'}
# Explicitly reviewed alpine bindings. No rail, race or pin binding is inferred
# compatible from a matching brake width. References identify manufacturer models.
ALPINE_BINDINGS = {
    '7522A1', '7520A1', '7525A1', '7624Y1', '7924Y1', '7625Z1',
    '7224V1', '7424Z1', '7424V1', '6520T1', '6720S',
}
# The exact Griffon 13 MN product overview specifies advanced to expert, even
# though its structured Ability tags start at Expert.
# https://markerbindings.com/en-us/p/griffon-13-mn-bindings-7522a1
REVIEWED_BINDING_LEVELS = {('Marker', '7522A1'): {3, 4}, ('Marker', '6720S'): {2, 3}}
EXPERT_BINDINGS_NEED_DIN = {('Marker', ref) for ref in ('7624Y1', '7924Y1', '7625Z1')}
WIDTHS = {'piste': (65, 90, 76), 'all_mountain': (75, 105, 88), 'freeride': (90, 120, 103)}
OFFSETS = {'piste': (-14, -10, -7, -5), 'all_mountain': (-10, -5, 0, 3), 'freeride': (-5, 0, 2, 5)}
WAIST_PREFERENCES = {'all_mountain': {'piste': -7, 'neige_souple': 7},
                     'freeride': {'neige_variable': -5, 'neige_profonde': 6}}
TURN_PREFERENCES = {'virages_courts': 13.5, 'grandes_courbes': 19}
# Reviewed manufacturer offer variants. Pandora's product-level Shape is
# 125–85–115. K2 explicitly lists the flat version; its rail packs use other SKUs.
# https://lineskis.com/en-us/p/pandora-85-skis-ln261767
# https://k2snow.com/en-us/p/mindbender-90-mens-skis-ks261793
REVIEWED_FLAT_SKIS = {'LN261767': (5, 85), 'KS261793': (4, 90), 'KS250954': (4, 92), 'KS250973': (3, 92)}
# K2 describes the Reckoner 92 as approachable and intended for varied terrain.
# Our selection treats it as a progression ski for intermediate/advanced adults.
# https://k2snow.com/en-us/p/reckoner-92-mens-skis-2026
# https://k2snow.com/en-us/p/reckoner-92-womens-skis-2026
REVIEWED_SKI_LEVELS = {('K2', 'KS250954'): {2, 3}, ('K2', 'KS250973'): {2, 3}}
# Völkl identifies vMotion 1 GW and Marker 6662U1.VA on the exact pack.
# The vMotion 1 rail range and binding DIN are published in the Völkl workbook.
# https://volkl.com/en-us/p/peregrine-xt-skis-v2611028
# https://www.eoc-japan.com/catalog/2025_26/25_26_Volkl.pdf
# Each entry pins the retail variant prefix AND the binding option.
REVIEWED_PACKS = {
    'V2611028': ('V2611028.010.', 'vmotion 11', 'Marker vMotion 11 GW', '6662U1.VA', 11, 110, ('piste', 'all_mountain')),
    # https://volkl.com/en-ca/p/racetiger-src-skis-v2611010
    'V2611010': ('V2611010.010.', 'vmotion 11 gw', 'Marker vMotion 11 GW', '6662U1.VA', 11, 110, ('piste',)),
    # https://volkl.com/en-us/p/shine-72-skis-v2511056
    # https://markercertification.com/downloads/MKR_TecManual_1920.pdf
    'V2511056.505': ('V2511056.505.', 'vmot 10', 'Marker vMotion 10 Lady GW', 'VMOTION 10 LADY BLACK', 10, 105, ('piste',)),
}


def norm(value):
    value = unicodedata.normalize('NFKD', str(value).lower())
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(c for c in value if not unicodedata.combining(c))).strip()


def specs(product, *labels):
    return [s['value'] for s in product['specifications'] if s['label'].lower() in labels]


def target_length(profile):
    # Adjustable starting policy, not a clinically/experimentally validated ideal.
    weight_adjustment = max(-3, min(3, (profile['poids_kg'] - (profile['taille_cm'] - 100)) * .12))
    pace_adjustment = {'tranquille': -2, 'equilibre': 0, 'sportif': 2}[profile['rythme']]
    return round(profile['taille_cm'] + OFFSETS[profile['style']][profile['niveau'] - 1] + weight_adjustment + pace_adjustment, 1)


def levels(product):
    raw = set(norm(' '.join(specs(product, 'ability', 'level of practice'))).split())
    explicit = {i for i, names in enumerate([{'beginner', 'debutant'}, {'intermediate', 'intermediaire'},
                                            {'advanced', 'confirme', 'avance'}, {'expert', 'professional'}], 1)
                if raw & names}
    return set(range(min(explicit), max(explicit) + 1)) if explicit else set()


def binding_fit(product, profile, ability):
    uses = practices(product)
    style = profile['style']
    if style in uses:
        terrain = 1
    elif style == 'piste' and 'all_mountain' in uses:
        terrain = .85
    elif style == 'all_mountain' and 'freeride' in uses:
        terrain = .7
    elif style == 'freeride' and 'all_mountain' in uses:
        terrain = .7
    else:
        terrain = .5
    level = 1 if profile['niveau'] in ability else .65
    return .65 * terrain + .35 * level, terrain


def practices(product):
    def classified(entries):
        raw = norm(' '.join(entries))
        raw = re.sub(r'\b(?:off piste|hors piste)\b', 'freeride', raw)
        patterns = {'piste': r'\b(?:piste|groomers?|carving)\b',
                    'all_mountain': r'\b(?:all mountain|allmountain|all terrain|tout terrain|polyvalent)\b',
                    'freeride': r'\b(?:freeride|powder|big mountain|poudreuse)\b'}
        return {style for style, pattern in patterns.items() if re.search(pattern, raw)}

    primary = specs(product, 'ski category', 'best for', 'best for ski', 'category - bindings')
    result = classified(primary)
    if not result and not re.search(r'\b(?:touring|randonnee|freestyle|race|competition|park)\b', norm(' '.join(primary))):
        result = classified(specs(product, 'catalogue category'))
    if {'piste', 'freeride'} <= result:
        result.add('all_mountain')
    return result


def adult_recreational(product):
    name = norm(product['name'])
    age = ' '.join(specs(product, 'age')).lower()
    if re.search(r'\b(jr|junior|juniors|juvy|kid|kids|youth|fis|r22|competition|racing|worldcup|world cup|wc)\b', name):
        return False
    if any(word in age for word in ('youth', 'junior', 'child')):
        return False
    practice = norm(' '.join(specs(product, 'ski category', 'category - bindings')))
    if re.search(r'\b(?:touring|randonnee|race competition|fis)\b', practice):
        return False
    if re.search(r'\b(tour|touring|escaper|rise|alpinist|kingpin|cruise)\b', name):
        return False
    return True


def mounting(product, variant):
    values = [v.lower() for v in specs(product, 'open/system', 'binding interface', 'marker binding interface', 'binding plate premounted')]
    option = variant.get('attributes', {}).get('Binding', '').lower()
    included = [v.lower() for v in specs(product, 'binding included', 'includes binding')]
    named = specs(product, 'ski binding', 'included marker binding')
    if reviewed_flat_width(product, variant) and option in ('', 'no binding', 'flat (none)'):
        return 'flat'
    # A variant option outranks a mixed flat/system product's global flags.
    if re.search(r'\b(flat|none)\b', option):
        if any(v not in ('no', 'open', 'flat', 'none') for v in values):
            return 'unknown'  # Contradictory rail/plate data needs manual review.
        return 'flat'
    if option and option not in ('no', 'none', 'no binding'):
        return 'included'
    if 'yes' in included or named:
        return 'included'
    if any(v in ('open', 'flat') for v in values):
        return 'flat'
    if 'no' in included and 'no' in [v.lower() for v in specs(product, 'binding plate premounted')]:
        return 'flat'
    return 'unknown'


def available_offers(product, timestamp):
    result = []
    for o in product.get('offers', []):
        try:
            age = (timestamp - datetime.fromisoformat(o['checked_at'])).total_seconds()
        except (ValueError, TypeError):
            continue
        if (o['price_kind'] == 'sale' and o['availability'] == 'in_stock' and o['currency'] == 'EUR'
                and o['market'] in ('FR', 'EU') and isinstance(o['price_minor'], int) and o['price_minor'] > 0
                and 0 <= age <= MAX_OFFER_AGE_DAYS * 86400):
            result.append(o)
    return result


def offered_variants(product, timestamp):
    by_key = {}
    for offer in sorted(available_offers(product, timestamp), key=lambda o: (o['price_minor'], o['source_url'])):
        by_key.setdefault(offer['variant_key'], offer)
    for variant in product['variants']:
        keys = {variant['variant_key'], variant.get('manufacturer_ref')} - {None, ''}
        offers = [by_key[key] for key in keys if key in by_key]
        if offers:
            yield variant, min(offers, key=lambda o: (o['price_minor'], o['source_url']))


def dimensions(product, variant):
    technical = (product.get('recommendation') or {}).get('attributes', {})
    row = next((v for v in technical.get('variants', []) if v['variant_key'] == variant['variant_key']), {})
    # A reference-width for a different length is not a per-length measurement.
    waist = row.get('waist_mm')
    if not waist:
        raw = variant.get('attributes', {}).get('Sidecut Waist (mm)', '')
        if re.fullmatch(r'\d+(?:\.\d+)?', raw):
            waist = float(raw)
    radius = row.get('radius_m')
    evidence = row.get('waist_evidence') or {}
    if radius is None and product['brand'] == 'Völkl':
        length = re.fullmatch(r'(\d+(?:\.\d+)?)\s*cm', evidence.get('label', ''))
        if length and float(length[1]) == variant['length_cm']:
            value = evidence.get('value', '')
            # Völkl publishes either a single radius or a central R3 in the same size row.
            match = re.search(r'\(R3\)\s*(\d+(?:\.\d+)?)\s*m\b', value)
            if not match:
                match = next((found for cell in value.split('|')
                              if (found := re.fullmatch(r'\s*-?\s*(\d+(?:\.\d+)?)\s*m\s*-?\s*', cell))), None)
            if match:
                radius = float(match[1])
    return waist or reviewed_flat_width(product, variant), radius


def reviewed_flat_width(product, variant):
    reference = product['manufacturer_ref']
    reviewed = REVIEWED_FLAT_SKIS.get(reference)
    if reviewed:
        count, waist = reviewed
        if variant['variant_key'] in {f'{reference}{i:03}' for i in range(1, count + 1)}:
            return waist
    return None


def binding_matches(technical, profile):
    length = profile['semelle_mm']
    low, high = technical.get('bsl_mm_min'), technical.get('bsl_mm_max')
    din_min, din_max = technical.get('din_min'), technical.get('din_max')
    din = profile['din']
    norm = profile['norme_semelle']
    return (bool(technical.get('boot_norms')) and (norm == 'unknown' or BOOT_LABELS.get(norm) in technical['boot_norms'])
            and low is not None and high is not None and low <= high
            and (length is None or low <= length <= high)
            and din_min is not None and din_max is not None and din_min < din_max
            and (din is None or din_min <= din <= din_max))


def piste_binding(product):
    category = {norm(v) for v in specs(product, 'category - bindings')}
    uses = practices(product)
    return 'piste' in uses or ('all_mountain' in uses and 'freeride' not in category)


def reviewed_pack(product, variant, profile):
    record = REVIEWED_PACKS.get(product['manufacturer_ref'])
    if product['brand'] != 'Völkl' or not record:
        return None
    prefix, option, name, reference, din_max, weight_max, styles = record
    if (variant['variant_key'] != f"{prefix}{variant['length_cm']:g}"
            or norm(variant.get('attributes', {}).get('Binding')) != option
            or profile['style'] not in styles or not 30 <= profile['poids_kg'] <= weight_max):
        return None
    data = {'boot_norms': ['ISO 5355 A', 'ISO 23223 A'], 'bsl_mm_min': 260, 'bsl_mm_max': 388,
            'din_min': 3, 'din_max': din_max, 'name': name, 'reference': reference, 'brake': 80}
    if binding_matches(data, profile):
        return data
    return None


def pack_alternative(product, offers, length, profile):
    """Use an in-stock offer of the same ski and length, never the base price."""
    choices = []
    for variant, offer in offers:
        option = variant.get('attributes', {}).get('Binding', '')
        if variant['length_cm'] != length or not option or mounting(product, variant) != 'included':
            continue
        verified = reviewed_pack(product, variant, profile)
        # K2 confirms this exact option. The pressure/release setup and sole
        # travel for this retail variant still need shop confirmation.
        documented_k2 = (product['brand'] == 'K2' and product['manufacturer_ref'] == 'KS250954'
                         and re.fullmatch(r'KS25099400[1-3]', variant['variant_key'])
                         and norm(option) == 'm3 11 compact')
        if not verified and not documented_k2:
            continue
        choices.append({'binding_name': verified['name'] if verified else 'Marker M3 11 Compact QuikClik',
                        'price_minor': offer['price_minor'], 'offer_url': offer['source_url'],
                        'length_cm': length, 'compatibility_checked': bool(verified and profile['semelle_mm'] is not None
                                                                           and profile['norme_semelle'] != 'unknown')})
    return min(choices, key=lambda choice: (not choice['compatibility_checked'], choice['price_minor']), default=None)


def fr_number(value):
    return f'{value:g}'.replace('.', ',')


def explain_ski(profile, length, waist, target, ability, radius=None):
    gap = length - target
    narrow = waist <= {'piste': 80, 'all_mountain': 90, 'freeride': 100}[profile['style']]
    compromise = 'Moins de portance en poudreuse.' if narrow else 'Changements de carre moins vifs sur piste.'
    if gap <= -2:
        length_note = 'facilite les virages courts'
        compromise = 'Moins de stabilité à grande vitesse.'
    elif gap >= 2:
        length_note = 'favorise la stabilité en grandes courbes'
        compromise = 'Plus d’effort dans les virages courts.'
    else:
        length_note = 'offre un équilibre entre maniabilité et stabilité'
    width_note = 'pour rester maniable en neige variable' if profile['style'] == 'freeride' else 'pour tourner facilement sur piste'
    if not narrow:
        width_note = 'pour mieux flotter en neige souple'
    if profile['niveau'] > max(ability):
        compromise = 'Ce ski accessible peut limiter une pratique sportive.'
    reasons = [
        f'Pour vos {fr_number(profile["taille_cm"])} cm et {fr_number(profile["poids_kg"])} kg, {length:g} cm {length_note}.',
        f'{waist:g} mm sous le pied {width_note}.',
    ]
    turn = profile.get('priorite')
    if profile['style'] == 'piste' and radius is not None and turn in TURN_PREFERENCES:
        behavior = 'favorise les virages courts' if radius <= 15 else 'favorise les grandes courbes' if radius >= 18 else 'convient aux virages moyens'
        reasons.append(f'Le rayon de {fr_number(radius)} m {behavior}.')
    return reasons, [compromise]


def weight_range(product):
    minimum = specs(product, 'skier weight min')
    maximum = specs(product, 'skier weight max')
    bounds = [re.fullmatch(r'\s*(\d+(?:[.,]\d+)?)\s*kg\s*', values[0], re.I) if values else None
              for values in (minimum, maximum)]
    if any(bounds):
        low = float(bounds[0][1].replace(',', '.')) if bounds[0] else 0
        high = float(bounds[1][1].replace(',', '.')) if bounds[1] else math.inf
        return low, high
    values = specs(product, "recom. skier's weight")
    if not values:
        return None
    raw = values[0].lower().replace(',', '.')
    match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*kg\s*', raw)
    if match:
        return float(match[1]), float(match[2])
    match = re.fullmatch(r'\s*(?:max\.?|<)\s*(\d+(?:\.\d+)?)\s*kg\s*', raw)
    if match:
        maximum = float(match[1])
        return 0, math.nextafter(maximum, -math.inf) if '<' in raw else maximum
    match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*\+\s*kg\s*', raw)
    return (float(match[1]), math.inf) if match else None


def budget_choices(options, budget):
    """Prefer an option near the target price when its fit is comparable."""
    # Identical equipment can be sold at different prices under different colour SKUs.
    by_setup = {}
    for option in sorted(options, key=lambda o: (o['total_price_minor'], -o['score'])):
        key = option.get('_setup')
        if key is not None:
            by_setup.setdefault(key, option)
    options = [option for option in options if option.get('_setup') is None or by_setup[option['_setup']] is option]
    within = [option for option in options if budget is None or option['total_price_minor'] <= budget]
    if not within:
        return []
    preferred_min = budget - budget * PREFERRED_BUDGET_MARGIN_PERCENT // 100 if budget is not None else None
    anchor = max(within, key=lambda option: (option['score'], -option['total_price_minor']))
    if preferred_min is not None:
        near_budget = [option for option in within if option['total_price_minor'] >= preferred_min
                       and option['_fit'] >= anchor['_fit'] - COMPARABLE_FIT_MARGIN]
        anchor = max(near_budget, key=lambda option: (option['score'], -option['total_price_minor']), default=anchor)
    economy = [o for o in within if o['total_price_minor'] <= anchor['total_price_minor'] * .95
               and o['_fit'] >= anchor['_fit'] - COMPARABLE_FIT_MARGIN
               and o['_fit'] * anchor['total_price_minor'] > anchor['_fit'] * o['total_price_minor']]
    cheaper = max(economy, key=lambda o: (o['_fit'] + .35 * (1 - o['total_price_minor'] / (budget or anchor['total_price_minor'])),
                                         -o['total_price_minor']), default=None)
    upgrades = []
    for option in options:
        if budget is None or option['total_price_minor'] <= budget or option['_fit'] < anchor['_fit'] + .035:
            continue
        gains = []
        length_gain = anchor['_length_gap'] - option['_length_gap']
        width_gain = anchor['_width_gap'] - option['_width_gap']
        if length_gain >= 1:
            gains.append('Longueur plus proche de votre repère.')
        if width_gain >= 3:
            gains.append('Largeur mieux adaptée à votre terrain.')
        if option.get('_turn_fit', 0) - anchor.get('_turn_fit', 0) >= .25:
            gains.append('Rayon plus proche de votre préférence de virage.')
        if option.get('_binding_terrain', 0) >= .85 and option['_binding_terrain'] - anchor.get('_binding_terrain', 0) >= .3 - 1e-9:
            gains.append('Fixation mieux adaptée à votre terrain.')
        if gains:
            upgrades.append((option, gains))
    upgrade, gains = max(upgrades, key=lambda pair: (
        (pair[0]['_fit'] - anchor['_fit']) / (pair[0]['total_price_minor'] - anchor['total_price_minor']),
        pair[0]['score']), default=(None, []))
    selected = []
    for tier, option, explanation in (
        ('budget', anchor, []),
        ('upgrade', upgrade, gains),
        ('value', cheaper, []),
    ):
        if option is not None:
            if tier != 'budget' and 'ski' in option:
                length_delta = option['ski']['length_cm'] - anchor['ski']['length_cm']
                waist_delta = option['waist_mm'] - anchor['waist_mm']
                explanation = list(explanation)
                if length_delta:
                    benefit = 'plus de stabilité' if length_delta > 0 else 'des virages plus faciles'
                    explanation.append(f'{abs(length_delta):g} cm de {"plus" if length_delta > 0 else "moins"} pour {benefit}.')
                if waist_delta:
                    benefit = 'mieux flotter en poudreuse' if waist_delta > 0 else 'tourner plus vite sur piste'
                    explanation.append(f'{abs(waist_delta):g} mm de {"plus" if waist_delta > 0 else "moins"} sous le pied pour {benefit}.')
                if not length_delta and not waist_delta:
                    explanation.append('Même longueur et même largeur que le choix principal.')
                if option['price_scope'] != anchor['price_scope']:
                    explanation.append('Fixation incluse.' if option['price_scope'] == 'pack' else 'Fixation vendue séparément.')
                elif option.get('binding') and anchor.get('binding') and option['binding']['manufacturer_ref'] != anchor['binding']['manufacturer_ref']:
                    explanation.append(f'Fixation {option["binding"]["name"]}.')
            selected.append(dict(option, tier=tier, budget_delta_minor=option['total_price_minor'] - budget if budget is not None else None,
                                 below_budget_target=(tier == 'budget' and preferred_min is not None
                                                      and option['total_price_minor'] < preferred_min),
                                 comparison_delta_minor=option['total_price_minor'] - anchor['total_price_minor'],
                                 comparison=explanation))
    return selected


def public_item(product, variant, offer=None):
    return {'product_id': product['id'], 'name': product['name'], 'brand': product['brand'],
            'manufacturer_ref': product['manufacturer_ref'], 'variant_key': variant['variant_key'],
            'length_cm': variant['length_cm'], 'brake_width_mm': variant['brake_width_mm'], 'size_label': variant.get('size_label'),
            'color': variant.get('color'), 'price_minor': offer['price_minor'] if offer else None,
            'offer_url': offer['source_url'] if offer else None, 'checked_at': offer['checked_at'] if offer else None,
            'catalogue_url': f"/catalogue/{product['id']}", 'image_url': product.get('image_url')}


class RecommendationEngine:
    def __init__(self, catalog_path=None, learner=None):
        self.path = Path(catalog_path or ROOT / 'catalog/data/catalog.json')
        live = os.environ.get('SKING_LIVE_CATALOG') if catalog_path is None else None
        self.live = Path(live) if live else None
        self.expansion = self.path.with_name('equipment.json') if catalog_path is None else None
        self.learner = learner
        self.learning_enabled = os.environ.get('SKING_LEARN_FROM_FEEDBACK') == '1'
        self._mtime = None
        self._products = []

    def products(self):
        path = self.live if self.live and self.live.is_file() else self.path
        expansion = self.expansion if self.expansion and self.expansion.is_file() else None
        mtime = (path, path.stat().st_ino, path.stat().st_mtime_ns,
                 expansion.stat().st_mtime_ns if expansion else None)
        if mtime != self._mtime:
            products = json.loads(path.read_text())['products']
            if expansion:
                supplemental = json.loads(expansion.read_text())
                by_id = {p['id']: p for p in products}
                for product in supplemental['products']:
                    live_product = by_id.get(product['id'], product)
                    by_id[product['id']] = dict(product, offers=live_product['offers'])
                for product in by_id.values():
                    review = supplemental['reviews'].get(f"{product['brand']}:{product['manufacturer_ref']}")
                    if review:
                        product.update(review)
                products = list(by_id.values())
            self._products, self._mtime = products, mtime
        return self._products

    def recommend(self, profile, timestamp=None):
        from .equipment import boot_suggestions, recommend_discipline, technical_alpine

        timestamp = timestamp or datetime.now(timezone.utc)
        products = self.products()
        discipline = profile.get('discipline', 'alpin')
        if discipline != 'alpin':
            return recommend_discipline(products, profile, timestamp)
        target = target_length(profile)
        requested_budget = profile.get('budget')
        budget = round(requested_budget * 100) if requested_budget is not None else None
        allowance = min(budget // 10, 10000) if budget is not None else 0
        max_price = budget + allowance if budget is not None else math.inf
        low, high, preferred_waist = WIDTHS[profile['style']]
        style = profile['style']
        priority = profile.get('priorite', 'equilibre')
        preferred_waist += (profile['niveau'] - 2) * (-1 if style == 'piste' else 1.5)
        preferred_waist += WAIST_PREFERENCES.get(style, {}).get(priority, 0)
        turn_target = TURN_PREFERENCES.get(priority) if style == 'piste' else None
        turn_weight = .10 if turn_target is not None else 0
        rejected = Counter()
        bindings = []
        mode = profile.get('mode', 'duo')
        duo_requested = mode == 'duo'
        boot_norm = BOOT_LABELS.get(profile['norme_semelle'])
        boot_length = profile['semelle_mm']
        for p in products if duo_requested else ():
            if p['kind'] != 'binding' or p['brand'] != 'Marker' or p['manufacturer_ref'] not in ALPINE_BINDINGS:
                continue
            a = (p.get('recommendation') or {}).get('attributes', {})
            if not adult_recreational(p):
                continue
            if profile['style'] == 'piste' and not piste_binding(p):
                continue
            reference = (p['brand'], p['manufacturer_ref'])
            binding_levels = REVIEWED_BINDING_LEVELS.get(reference, levels(p))
            if not binding_levels or profile['niveau'] < min(binding_levels):
                continue
            # This exact 11.0 TP listing publishes Alpine and GripWalk
            # in Ski Boot rather than in the structured ISO field.
            if reference == ('Marker', '6720S') and {'Alpine', 'GripWalk'} <= set(specs(p, 'ski boot')):
                a = dict(a, boot_norms=['ISO 5355 A', 'ISO 23223 A'])
            if not binding_matches(a, profile):
                continue
            if profile['din'] is None and reference in EXPERT_BINDINGS_NEED_DIN:
                continue
            weights = weight_range(p)
            if weights is None or not weights[0] <= profile['poids_kg'] <= weights[1]:
                continue
            for variant, offer in offered_variants(p, timestamp):
                if variant['brake_width_mm']:
                    bindings.append((p, variant, offer, a, binding_fit(p, profile, binding_levels)))
        options = []
        cheapest = None
        for p in products:
            if p['kind'] != 'ski' or p.get('discipline', 'alpin') != 'alpin':
                continue
            if not adult_recreational(p):
                rejected['public_ou_pratique_specialisee'] += 1
                continue
            skier_weights = weight_range(p)
            if skier_weights and not skier_weights[0] <= profile['poids_kg'] <= skier_weights[1]:
                rejected['poids_hors_plage'] += 1
                continue
            ability = REVIEWED_SKI_LEVELS.get((p['brand'], p['manufacturer_ref']), levels(p))
            if not ability or profile['niveau'] < min(ability):
                rejected['niveau_absent_ou_trop_exigeant'] += 1
                continue
            if profile['style'] not in practices(p):
                rejected['pratique_non_documentee'] += 1
                continue
            offers = list(offered_variants(p, timestamp))
            for variant, offer in offers:
                length = variant['length_cm']
                waist, radius = dimensions(p, variant)
                if not length or not waist or not low <= waist <= high or abs(length - target) > 8:
                    rejected['dimensions_hors_selection'] += 1
                    continue
                mount = mounting(p, variant)
                alternate_pack = pack_alternative(p, offers, length, profile) if mount == 'flat' else None
                matches = []
                if duo_requested and mount == 'flat':
                    for bp, bv, bo, ba, fit in bindings:
                        clearance = bv['brake_width_mm'] - waist
                        # Conservative preselection envelope; actual deployment
                        # and clearance behind the mounting point need shop tests.
                        if not 0 <= clearance <= 10:
                            continue
                        total = offer['price_minor'] + bo['price_minor']
                        matches.append((bp, bv, bo, ba, total, clearance, fit, False))
                if duo_requested and mount == 'included':
                    pack = reviewed_pack(p, variant, profile)
                    if pack and 0 <= pack['brake'] - waist <= 10:
                        binding = dict(p, brand='Marker', name=pack['name'], manufacturer_ref=pack['reference'], image_url=None)
                        binding_variant = dict(variant, length_cm=None, brake_width_mm=pack['brake'])
                        binding_offer = dict(offer, price_minor=None)
                        fit = (1, 1)
                        matches.append((binding, binding_variant, binding_offer, pack, offer['price_minor'], pack['brake']-waist, fit, True))
                if duo_requested and not matches:
                    rejected['association_non_documentee_ou_budget'] += 1
                    continue
                if not duo_requested:
                    if mount != 'flat':
                        rejected['ski_nu_non_documente'] += 1
                        continue
                    matches = [(None, None, None, None, offer['price_minor'], 0, (0, 0), False)]
                length_fit = max(0, 1 - abs(length - target) / 9)
                width_fit = max(0, 1 - abs(waist - preferred_waist) / 22)
                ability_fit = 1 - .25 * min(abs(profile['niveau'] - level) for level in ability)
                turn_fit = (max(0, 1 - abs(radius - turn_target) / 8)
                            if radius is not None and turn_target is not None else .65)
                ski_fit = ((.44 - turn_weight) * length_fit + .25 * width_fit
                           + .31 * ability_fit + turn_weight * turn_fit)
                for bp, bv, bo, ba, total, clearance, fit, included in matches:
                    cheapest = total if cheapest is None else min(cheapest, total)
                    if total > max_price:
                        rejected['budget'] += 1
                        continue
                    fixation_fit, fixation_terrain = fit
                    economy = max(0, 1 - total / budget) if budget is not None else 0
                    brake_fit = 1 - clearance / 15 if bp else 0
                    fit_score = .80 * ski_fit + .17 * fixation_fit + .03 * brake_fit if bp else ski_fit
                    base = .97 * fit_score + .03 * economy
                    features = [length_fit, width_fit, ability_fit, turn_fit, fixation_fit, fixation_terrain,
                                brake_fit, economy, profile['niveau'] / 4, style == 'piste', style == 'freeride',
                                profile['rythme'] == 'sportif', profile['rythme'] == 'tranquille', bool(bp), base]
                    learned = self.learner.predict(features) if self.learner and self.learning_enabled else None
                    score = base if learned is None else (1 - LEARNED_WEIGHT) * base + LEARNED_WEIGHT * learned
                    checks = [{'label': 'Variante disponible et prix daté', 'status': 'pass'}]
                    if skier_weights:
                        checks.append({'label': 'Poids dans la plage publiée pour le ski', 'status': 'pass'})
                    warnings = []
                    if bp:
                        checks += [{'label': f"Norme {boot_norm} acceptée" if boot_norm else 'Norme des chaussures',
                                    'status': 'pass' if boot_norm else 'pending'},
                                   {'label': f"Semelle {boot_length:g} mm dans la plage fabricant" if boot_length is not None else 'Longueur de semelle',
                                    'status': 'pass' if boot_length is not None else 'pending'},
                                   {'label': f"Frein {bv['brake_width_mm']:g} mm pour patin {waist:g} mm : présélection dimensionnelle", 'status': 'pass'},
                                   {'label': 'Rail et fixation appariés par le fabricant' if included else 'Ski nu et fixation alpine retenus', 'status': 'pass'},
                                   {'label': 'Plage DIN contenant votre valeur d’atelier' if profile['din'] is not None else 'Valeur DIN à déterminer en atelier',
                                    'status': 'pass' if profile['din'] is not None else 'pending'}]
                        if profile['din'] is None:
                            warnings.append(f"DIN personnel inconnu : faire confirmer la plage {ba['din_min']:g}–{ba['din_max']:g} avant l’achat.")
                        warnings.append('Montage, débattement du frein et essai de déclenchement à faire contrôler en atelier avec vos chaussures.')
                    else:
                        checks.append({'label': 'Ski vendu sans fixation', 'status': 'pass'})
                    sid = f"{p['id']}:{variant['variant_key']}" + (f":{bp['id']}:{bv['variant_key']}" if bp else ':ski')
                    reasons, tradeoffs = explain_ski(profile, length, waist, target, ability, radius)
                    if included:
                        reasons.append('Fixation assortie et incluse par le fabricant.')
                    elif bp and fixation_terrain >= .85:
                        reasons.append('Fixation adaptée à votre terrain.')
                    options.append({'id': sid, 'ski': public_item(p, variant, offer),
                                    'binding': public_item(bp, bv, bo) if bp else None,
                                    'waist_mm': waist, 'radius_m': radius, 'total_price_minor': total,
                                    'currency': 'EUR', 'price_scope': 'pack' if included else 'duo' if bp else 'ski_only',
                                    'status': 'preselection', 'score': round(score * 100, 1),
                                    '_fit': fit_score, '_binding_terrain': fixation_terrain, '_turn_fit': turn_fit,
                                    '_setup': (p['id'], length, waist, radius, included,
                                               (bp['brand'], bp['manufacturer_ref'], bv['brake_width_mm']) if bp else None),
                                    '_length_gap': abs(length - target), '_width_gap': abs(waist - preferred_waist),
                                    'reasons': reasons, 'tradeoffs': tradeoffs, 'pack_alternative': alternate_pack,
                                    'checks': checks, 'warnings': warnings, '_features': features,
                                    'boot_systems': ba['boot_norms'] if ba else [],
                                    'shoe_check_pending': bool(bp and (not boot_norm or boot_length is None))})
        options.sort(key=lambda x: (-x['score'], x['total_price_minor'], x['id']))
        selected = budget_choices(options, budget)
        grouped_profile = dict(profile, taille_cm=round(profile['taille_cm']/5)*5,
                               poids_kg=round(profile['poids_kg']/5)*5,
                               budget=round(requested_budget/100)*100 if requested_budget is not None else None,
                               semelle_mm=round(profile['semelle_mm']/10)*10 if profile['semelle_mm'] else None)
        group = hashlib.sha256(json.dumps(grouped_profile, sort_keys=True).encode()).hexdigest()
        for option in selected:
            if self.learner and self.learning_enabled:
                option['feedback_token'] = self.learner.token(option['id'], option['_features'], group)
            for key in ('_features', '_fit', '_length_gap', '_width_gap', '_binding_terrain', '_turn_fit', '_setup'):
                option.pop(key)
        message = ''
        if not any(available_offers(p, timestamp) for p in products):
            message = 'Nous actualisons les prix et les stocks. Les recommandations reprendront dès que des offres auront été vérifiées.'
        elif not selected and budget is not None and cheapest is not None and cheapest > budget:
            price = f'{cheapest / 100:.2f}'.replace('.', ',')
            equipment = 'Le duo' if duo_requested else 'Le ski'
            message = f'{equipment} répondant à vos critères le moins cher est à {price} €, hors montage et livraison.'
        elif not selected:
            equipment = 'Aucun duo documenté' if duo_requested else 'Aucun ski vendu seul'
            budget_note = ' à ce budget' if budget is not None else ''
            message = f'{equipment} en stock ne correspond à votre profil{budget_note}.'
        return {'policy_version': POLICY_VERSION,
                'engine': 'hybrid' if self.learner and self.learning_enabled and self.learner.active else 'explainable',
                'discipline': discipline, 'technical_options': technical_alpine(products, profile, target, selected, timestamp),
                'boot_suggestions': boot_suggestions(products, profile, selected),
                'target_length_cm': target, 'length_window_cm': [round(target-8, 1), round(target+8, 1)],
                'recommendations': selected, 'message': message,
                'upgrade_limit_minor': allowance,
                'budget_minor': budget,
                'mode': mode,
                'notice': 'Présélection indicative pour adultes ; le repère de longueur et le classement ne constituent pas une validation en atelier.',
                'learning': self.learner.status() if self.learner and self.learning_enabled else {'active': False},
                'coverage': {'catalogue_products': len(products), 'eligible_options': len(options), 'excluded': dict(rejected)}}

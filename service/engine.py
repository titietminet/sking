"""Catalogue-based preselection. Compatibility gates always precede learned ranking."""
import hashlib
import json
import math
import os
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY_VERSION = 'catalogue-v5'
MAX_OFFER_AGE_DAYS = 7
STYLE_LABELS = {'piste': 'piste', 'all_mountain': 'polyvalent', 'freeride': 'freeride'}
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
OFFSETS = {'piste': (-12, -7, -5, 0), 'all_mountain': (-10, -5, 0, 3), 'freeride': (-5, 0, 2, 5)}
# Reviewed manufacturer offer variants. Pandora's product-level Shape is
# 125–85–115. K2 explicitly lists the flat version; its rail packs use other SKUs.
# https://lineskis.com/en-us/p/pandora-85-skis-ln261767
# https://k2snow.com/en-us/p/mindbender-90-mens-skis-ks261793
REVIEWED_FLAT_SKIS = {'LN261767': (5, 85), 'KS261793': (4, 90), 'KS250954': (4, 92)}
# K2 describes the Reckoner 92 as approachable and intended for varied terrain.
# Our selection treats it as a progression ski for intermediate/advanced adults.
# https://k2snow.com/en-us/p/reckoner-92-mens-skis-2026
REVIEWED_SKI_LEVELS = {('K2', 'KS250954'): {2, 3}}
# Völkl identifies vMotion 1 GW and Marker 6662U1.VA on the exact pack.
# The vMotion 1 rail range and binding DIN are published in the Völkl workbook.
# https://volkl.com/en-us/p/peregrine-xt-skis-v2611028
# https://www.eoc-japan.com/catalog/2025_26/25_26_Volkl.pdf
# Each entry pins the retail variant prefix AND the binding option.
REVIEWED_PACKS = {
    'V2611028': ('V2611028.010.', 'vmotion 11', 'Marker vMotion 11 GW', '6662U1.VA', 11, 110, ('piste', 'all_mountain')),
    # https://volkl.com/en-ca/p/racetiger-src-skis-v2611010
    'V2611010': ('V2611010.010.', 'vmotion 11 gw', 'Marker vMotion 11 GW', '6662U1.VA', 11, 110, ('piste',)),
}


def norm(value):
    return re.sub(r'[^a-z0-9]+', ' ', str(value).lower()).strip()


def specs(product, *labels):
    return [s['value'] for s in product['specifications'] if s['label'].lower() in labels]


def target_length(profile):
    # Adjustable starting policy, not a clinically/experimentally validated ideal.
    weight_adjustment = max(-3, min(3, (profile['poids_kg'] - (profile['taille_cm'] - 100)) * .12))
    pace_adjustment = {'tranquille': -2, 'equilibre': 0, 'sportif': 2}[profile['rythme']]
    return round(profile['taille_cm'] + OFFSETS[profile['style']][profile['niveau'] - 1] + weight_adjustment + pace_adjustment, 1)


def levels(product):
    raw = ' '.join(specs(product, 'ability', 'level of practice')).lower()
    return {i for i, names in enumerate([('beginner', 'débutant'), ('intermediate', 'intermédiaire'),
                                        ('advanced', 'confirmé'), ('expert', 'professional')], 1)
            if any(name in raw for name in names)}


def binding_fit(product, profile, ability):
    uses = practices(product)
    style = profile['style']
    if style in uses:
        terrain, note = 1, f'Fixation documentée pour le terrain {STYLE_LABELS[style]}.'
    elif style == 'piste' and 'all_mountain' in uses:
        terrain, note = .85, 'Fixation polyvalente pour une pratique incluant la piste.'
    elif style in ('piste', 'all_mountain') and 'freeride' in uses:
        terrain = .5 if style == 'piste' else .7
        note = 'Fixation orientée freeride selon le fabricant.'
    else:
        terrain, note = .5, 'Pratique de la fixation peu documentée pour ce terrain.'
    level = 1 if profile['niveau'] in ability else .65
    return .65 * terrain + .35 * level, terrain, note


def practices(product):
    raw = ' '.join(specs(product, 'ski category', 'best for', 'best for ski',
                         'catalogue category', 'category - bindings')).lower()
    result = set()
    for style, words in {'piste': ('piste', 'groomer', 'carving'),
                         'all_mountain': ('all mountain', 'all-mountain', 'allmountain'),
                         'freeride': ('freeride', 'powder', 'big mountain')}.items():
        if any(word in raw for word in words):
            result.add(style)
    if {'piste', 'freeride'} <= result:
        result.add('all_mountain')
    return result


def adult_recreational(product):
    name = norm(product['name'])
    age = ' '.join(specs(product, 'age')).lower()
    if re.search(r'\b(jr|junior|juniors|kid|kids|youth|fis|r22|competition|racing|wc)\b', name):
        return False
    if any(word in age for word in ('youth', 'junior', 'child')):
        return False
    practice = ' '.join(specs(product, 'ski category', 'category - bindings')).lower()
    if any(word in practice for word in ('touring', 'race competition', 'fis')):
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
    for variant in product['variants']:
        keys = {variant['variant_key'], variant.get('manufacturer_ref')} - {None, ''}
        offers = [o for o in available_offers(product, timestamp) if o['variant_key'] in keys]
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
    return waist or reviewed_flat_width(product, variant), row.get('radius_m')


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
    return (BOOT_LABELS.get(profile['norme_semelle']) in technical.get('boot_norms', [])
            and length is not None and low is not None and high is not None and low <= length <= high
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
                        'length_cm': length, 'compatibility_checked': bool(verified)})
    return min(choices, key=lambda choice: (not choice['compatibility_checked'], choice['price_minor']), default=None)


def fr_number(value):
    return f'{value:g}'.replace('.', ',')


def explain_ski(profile, length, waist, target, ability, radius):
    pace = {'tranquille': 'un rythme tranquille', 'equilibre': 'un rythme équilibré', 'sportif': 'un rythme sportif'}
    level = ('débutant', 'intermédiaire', 'confirmé', 'expert')[profile['niveau'] - 1]
    reasons = [f'Avec votre gabarit ({profile["taille_cm"]:g} cm, {profile["poids_kg"]:g} kg), votre niveau {level} '
               f'et {pace[profile["rythme"]]}, le repère est de {fr_number(target)} cm.']
    tradeoffs = []
    gap = length - target
    if gap <= -2:
        reasons.append(f'À {length:g} cm, le ski est plus court que votre repère. Il devrait être plus facile à faire pivoter dans les virages serrés.')
        tradeoffs.append('La longueur plus courte peut réduire la stabilité à vitesse élevée.')
    elif gap >= 2:
        reasons.append(f'À {length:g} cm, la longueur favorise la stabilité en grands virages.')
        tradeoffs.append('Plus long que votre repère, ce ski peut demander davantage d’effort dans les virages serrés.')
    else:
        reasons.append(f'À {length:g} cm, la longueur est proche de votre repère de maniabilité et de stabilité.')
    terrain = {
        'piste': ('un patin étroit facilite le passage d’une carre à l’autre sur neige damée',
                  'ce patin offre un peu plus de surface pour la neige remuée'),
        'all_mountain': ('ce patin privilégie des changements de carre rapides sur piste',
                         'ce patin apporte de la surface pour la neige souple tout en restant polyvalent'),
        'freeride': ('ce patin privilégie la maniabilité en neige variable',
                     'ce patin plus large favorise la portance en neige souple'),
    }
    narrow = waist <= {'piste': 80, 'all_mountain': 90, 'freeride': 100}[profile['style']]
    reasons.append(f'{waist:g} mm sous le pied. Pour votre pratique {STYLE_LABELS[profile["style"]]}, {terrain[profile["style"]][not narrow]}.')
    tradeoffs.append('Moins de portance en neige profonde qu’avec un patin plus large.' if narrow
                     else 'Un patin plus large peut rendre les changements de carre moins rapides sur neige ferme.')
    if profile['niveau'] > max(ability):
        tradeoffs.append('Votre niveau dépasse la plage retenue pour ce modèle. Il peut offrir moins de potentiel pour skier de façon engagée.')
    if radius is not None and radius <= 14 and profile['style'] == 'piste':
        reasons.append(f'Le rayon publié de {fr_number(radius)} m oriente ce ski vers les virages courts.')
    return reasons, tradeoffs


def weight_range(product):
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
    """Choose distinct comparisons around the best option within the budget."""
    within = [option for option in options if option['total_price_minor'] <= budget]
    if not within:
        return []
    anchor = max(within, key=lambda option: (option['score'], -option['total_price_minor']))
    economy = [o for o in within if o['total_price_minor'] <= anchor['total_price_minor'] * .95
               and o['_fit'] >= anchor['_fit'] - .12
               and o['_fit'] * anchor['total_price_minor'] > anchor['_fit'] * o['total_price_minor']]
    cheaper = max(economy, key=lambda o: (o['_fit'] + .35 * (1 - o['total_price_minor'] / budget),
                                         -o['total_price_minor']), default=None)
    upgrades = []
    for option in options:
        if option['total_price_minor'] <= budget or option['_fit'] < anchor['_fit'] + .035:
            continue
        gains = []
        length_gain = anchor['_length_gap'] - option['_length_gap']
        width_gain = anchor['_width_gap'] - option['_width_gap']
        if length_gain >= 1:
            gains.append(f'Longueur plus proche du repère de {length_gain:.1f} cm'.replace('.', ','))
        if width_gain >= 3:
            gains.append(f'Patin plus proche de la largeur recherchée de {width_gain:g} mm')
        if option.get('_binding_terrain', 0) >= .85 and option['_binding_terrain'] - anchor.get('_binding_terrain', 0) >= .3 - 1e-9:
            gains.append('Fixation dont l’usage annoncé correspond mieux au terrain choisi.')
        if gains:
            upgrades.append((option, gains))
    upgrade, gains = max(upgrades, key=lambda pair: (
        (pair[0]['_fit'] - anchor['_fit']) / (pair[0]['total_price_minor'] - anchor['total_price_minor']),
        pair[0]['score']), default=(None, []))
    selected = []
    for tier, option, explanation in (
        ('budget', anchor, ['Meilleure adéquation dans votre budget.']),
        ('upgrade', upgrade, gains),
        ('value', cheaper, ['Économie par rapport au choix dans le budget, avec une adéquation proche.']),
    ):
        if option is not None:
            if tier != 'budget' and 'ski' in option:
                length_delta = option['ski']['length_cm'] - anchor['ski']['length_cm']
                waist_delta = option['waist_mm'] - anchor['waist_mm']
                explanation = list(explanation)
                if length_delta:
                    benefit = ('plus de stabilité en grandes courbes, avec moins d’aisance en virages serrés' if length_delta > 0
                               else 'plus de facilité en virages serrés, avec moins de stabilité à vitesse élevée')
                    explanation.append(f'{abs(length_delta):g} cm de {"plus" if length_delta > 0 else "moins"} en longueur'
                                       f' par rapport au choix principal. Cela peut apporter {benefit}.')
                if waist_delta:
                    benefit = ('plus de portance en neige souple, avec moins de vivacité de carre à carre'
                               if waist_delta > 0 else 'un passage de carre à carre plus vif, avec moins de portance en neige souple')
                    explanation.append(f'{abs(waist_delta):g} mm de {"plus" if waist_delta > 0 else "moins"} au patin. '
                                       f'Attendez-vous à {benefit}.')
                if not length_delta and not waist_delta:
                    explanation.append('Même longueur et même largeur au patin que le choix principal.')
                if option['price_scope'] != anchor['price_scope']:
                    explanation.append('Fixation incluse dans le pack fabricant.' if option['price_scope'] == 'pack'
                                       else 'Choix de la fixation séparé du ski, avec montage à prévoir.')
                elif option.get('binding') and anchor.get('binding') and option['binding']['manufacturer_ref'] != anchor['binding']['manufacturer_ref']:
                    explanation.append(f'Ce duo utilise la {option["binding"]["name"]} à la place de la {anchor["binding"]["name"]}.')
            selected.append(dict(option, tier=tier, budget_delta_minor=option['total_price_minor'] - budget,
                                 comparison_delta_minor=option['total_price_minor'] - anchor['total_price_minor'],
                                 comparison=explanation))
    return selected


def public_item(product, variant, offer):
    return {'product_id': product['id'], 'name': product['name'], 'brand': product['brand'],
            'manufacturer_ref': product['manufacturer_ref'], 'variant_key': variant['variant_key'],
            'length_cm': variant['length_cm'], 'brake_width_mm': variant['brake_width_mm'],
            'color': variant.get('color'), 'price_minor': offer['price_minor'],
            'offer_url': offer['source_url'], 'checked_at': offer['checked_at'],
            'catalogue_url': f"/catalogue/{product['id']}", 'image_url': product.get('image_url')}


class RecommendationEngine:
    def __init__(self, catalog_path=None, learner=None):
        self.path = Path(catalog_path or ROOT / 'catalog/data/catalog.json')
        live = os.environ.get('SKING_LIVE_CATALOG') if catalog_path is None else None
        self.live = Path(live) if live else None
        self.learner = learner
        self._mtime = None
        self._products = []

    def products(self):
        path = self.live if self.live and self.live.is_file() else self.path
        mtime = (path, path.stat().st_mtime_ns)
        if mtime != self._mtime:
            products = json.loads(path.read_text())['products']
            self._products, self._mtime = products, mtime
        return self._products

    def recommend(self, profile, timestamp=None):
        timestamp = timestamp or datetime.now(timezone.utc)
        products = self.products()
        target = target_length(profile)
        budget = round(profile['budget'] * 100)
        max_price = budget + min(budget // 10, 10000)
        low, high, preferred_waist = WIDTHS[profile['style']]
        # The desired width varies with pace/ability within the style's envelope.
        preferred_waist += (profile['niveau'] - 2) * 1.5
        rejected = Counter()
        bindings = []
        complete_boot = profile['norme_semelle'] in BOOT_LABELS and profile['semelle_mm'] is not None
        for p in products:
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
            if p['kind'] != 'ski':
                continue
            if not adult_recreational(p):
                rejected['public_ou_pratique_specialisee'] += 1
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
                if complete_boot and mount == 'flat':
                    for bp, bv, bo, ba, fit in bindings:
                        clearance = bv['brake_width_mm'] - waist
                        # Conservative preselection envelope; actual deployment
                        # and clearance behind the mounting point need shop tests.
                        if not 0 <= clearance <= 10:
                            continue
                        total = offer['price_minor'] + bo['price_minor']
                        matches.append((bp, bv, bo, ba, total, clearance, fit, False))
                if complete_boot and mount == 'included':
                    pack = reviewed_pack(p, variant, profile)
                    if pack and 0 <= pack['brake'] - waist <= 10:
                        binding = dict(p, brand='Marker', name=pack['name'], manufacturer_ref=pack['reference'], image_url=None)
                        binding_variant = dict(variant, length_cm=None, brake_width_mm=pack['brake'])
                        binding_offer = dict(offer, price_minor=None)
                        fit = (1, 1, 'Fixation vMotion appariée au ski et incluse dans le pack fabricant.')
                        matches.append((binding, binding_variant, binding_offer, pack, offer['price_minor'], pack['brake']-waist, fit, True))
                if complete_boot and not matches:
                    rejected['association_non_documentee_ou_budget'] += 1
                    continue
                if not complete_boot and mount == 'included':
                    # An identified pack needs its own exact binding specifications.
                    rejected['pack_a_documenter'] += 1
                    continue
                if not complete_boot:
                    matches = [(None, None, None, None, offer['price_minor'], 0, (0, 0, ''), False)]
                for bp, bv, bo, ba, total, clearance, fit, included in matches:
                    cheapest = total if cheapest is None else min(cheapest, total)
                    if total > max_price:
                        rejected['budget'] += 1
                        continue
                    length_fit = max(0, 1 - abs(length - target) / 9)
                    width_fit = max(0, 1 - abs(waist - preferred_waist) / 22)
                    ability_fit = 1 if profile['niveau'] in ability else .7
                    fixation_fit, fixation_terrain, fixation_note = fit
                    economy = max(0, 1 - total / budget)
                    brake_fit = 1 - clearance / 15 if bp else 0
                    if bp and profile['din'] is not None:
                        margin = min(profile['din'] - ba['din_min'], ba['din_max'] - profile['din']) / max(.5, (ba['din_max'] - ba['din_min']) / 2)
                        brake_fit = .7 * brake_fit + .3 * margin
                    base = (.44 * length_fit + .22 * width_fit + .12 * ability_fit
                            + .05 * economy + .05 * brake_fit + .12 * (fixation_fit if bp else ability_fit))
                    profile_fit = (ability_fit + fixation_fit) / 2 if bp else ability_fit
                    features = [length_fit, width_fit, profile_fit, economy, brake_fit,
                                profile['niveau'] / 4, profile['style'] == 'piste', profile['style'] == 'freeride',
                                profile['rythme'] == 'sportif', profile['rythme'] == 'tranquille', bool(bp), base]
                    learned = self.learner.predict(features) if self.learner else None
                    score = base if learned is None else .92 * base + .08 * learned
                    checks = [{'label': 'Variante disponible et prix daté', 'status': 'pass'}]
                    warnings = []
                    if bp:
                        checks += [{'label': f"Norme {BOOT_LABELS[profile['norme_semelle']]} publiée pour la fixation", 'status': 'pass'},
                                   {'label': f"Semelle {profile['semelle_mm']:g} mm dans la plage fabricant", 'status': 'pass'},
                                   {'label': f"Frein {bv['brake_width_mm']:g} mm pour patin {waist:g} mm : présélection dimensionnelle", 'status': 'pass'},
                                   {'label': 'Rail et fixation appariés par le fabricant' if included else 'Ski nu et fixation alpine retenus', 'status': 'pass'},
                                   {'label': 'Plage DIN contenant votre valeur d’atelier' if profile['din'] is not None else 'Valeur DIN à déterminer en atelier',
                                    'status': 'pass' if profile['din'] is not None else 'pending'}]
                        if profile['din'] is None:
                            warnings.append(f"DIN personnel inconnu : faire confirmer la plage {ba['din_min']:g}–{ba['din_max']:g} avant l’achat.")
                        warnings.append('Montage, débattement du frein et essai de déclenchement à faire contrôler en atelier avec vos chaussures.')
                    else:
                        warnings.append('Ski seul : indiquez la norme et la longueur de semelle de vos chaussures pour rechercher une fixation.')
                        checks.append({'label': 'Chaussures à renseigner avant de rechercher un duo', 'status': 'pending'})
                    sid = f"{p['id']}:{variant['variant_key']}" + (f":{bp['id']}:{bv['variant_key']}" if bp else ':ski')
                    reasons, tradeoffs = explain_ski(profile, length, waist, target, ability, radius)
                    if bp:
                        reasons.append(f'{fixation_note} Votre semelle de {profile["semelle_mm"]:g} mm entre dans sa plage publiée.')
                    if included:
                        tradeoffs.append('Le rail du pack limite le choix d’une autre fixation. Confirmez le montage avec le vendeur.')
                    options.append({'id': sid, 'ski': public_item(p, variant, offer),
                                    'binding': public_item(bp, bv, bo) if bp else None,
                                    'waist_mm': waist, 'radius_m': radius, 'total_price_minor': total,
                                    'currency': 'EUR', 'price_scope': 'pack' if included else 'duo' if bp else 'ski_only',
                                    'status': 'preselection', 'score': round(score * 100, 1),
                                    '_fit': base - .05 * economy, '_binding_terrain': fixation_terrain,
                                    '_length_gap': abs(length - target), '_width_gap': abs(waist - preferred_waist),
                                    'reasons': reasons, 'tradeoffs': tradeoffs, 'pack_alternative': alternate_pack,
                                    'checks': checks, 'warnings': warnings, '_features': features})
        options.sort(key=lambda x: (-x['score'], x['total_price_minor'], x['id']))
        selected = budget_choices(options, budget)
        grouped_profile = dict(profile, taille_cm=round(profile['taille_cm']/5)*5,
                               poids_kg=round(profile['poids_kg']/5)*5, budget=round(profile['budget']/100)*100,
                               semelle_mm=round(profile['semelle_mm']/10)*10 if profile['semelle_mm'] else None)
        group = hashlib.sha256(json.dumps(grouped_profile, sort_keys=True).encode()).hexdigest()
        for option in selected:
            if self.learner:
                option['feedback_token'] = self.learner.token(option['id'], option['_features'], group)
            for key in ('_features', '_fit', '_length_gap', '_width_gap', '_binding_terrain'):
                option.pop(key)
        message = ''
        if not any(available_offers(p, timestamp) for p in products):
            message = 'Nous actualisons les prix et les stocks. Les recommandations reprendront dès que des offres auront été vérifiées.'
        elif not selected and cheapest is not None and cheapest > budget:
            price = f'{cheapest / 100:.2f}'.replace('.', ',')
            equipment = 'Le duo' if complete_boot else 'Le ski'
            message = f'{equipment} répondant à vos critères le moins cher est à {price} €, hors montage et livraison.'
        elif not selected:
            message = ('Aucun duo suffisamment documenté ne respecte ce profil et ce budget. Consultez le catalogue ou demandez une sélection en magasin.' if complete_boot else
                       'Aucune variante suffisamment documentée ne correspond à ce profil et ce budget. Aucun critère n’a été assoupli automatiquement.')
        return {'policy_version': POLICY_VERSION, 'engine': 'hybrid' if self.learner and self.learner.active else 'explainable',
                'target_length_cm': target, 'length_window_cm': [round(target-8, 1), round(target+8, 1)],
                'recommendations': selected, 'message': message,
                'upgrade_limit_minor': max_price - budget,
                'mode': 'duo' if complete_boot else 'ski_only',
                'notice': 'Présélection indicative pour adultes ; le repère de longueur et le classement ne constituent pas une validation en atelier.',
                'learning': self.learner.status() if self.learner else {'active': False},
                'coverage': {'catalogue_products': len(products), 'eligible_options': len(options), 'excluded': dict(rejected)}}

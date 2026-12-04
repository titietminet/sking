"""Deterministic selection for touring, snowboards and optional boots."""
from .engine import (BOOT_LABELS, POLICY_VERSION, REVIEWED_SKI_LEVELS, WIDTHS,
                     adult_recreational, budget_choices, dimensions, levels,
                     mounting, offered_variants, practices, public_item, reviewed_pack, weight_range)

TOURING_WAISTS = {'montee': 83, 'equilibre': 91, 'descente': 103}
BOARD_MOUNTS = {'channel': 'The Channel', '2x4': 'inserts 2 × 4'}
# Jones publishes these suggested minima by EU boot size. Allow 2 mm across
# brands for different shapes and leave actual boot overhang for fitment.
BOARD_WIDTHS = ((44, 259), (44.5, 261), (45, 263), (45.5, 265), (46, 267),
                (47, 269), (47.5, 271), (48, 273), (48.5, 275), (49, 278))


def technical(product):
    return product.get('equipment') or {}


def fit(gap, tolerance):
    return max(0, 1 - abs(gap) / tolerance)


def item_by_model(product):
    return public_item(product, dict(variant_key='', length_cm=None, brake_width_mm=None))


def boot_suggestions(products, profile, selections):
    if not profile.get('inclure_chaussures'):
        return []
    discipline = profile.get('discipline', 'alpin')
    selected = selections[0] if selections else {}
    accepted = set(selected.get('boot_systems', []))
    if not accepted and discipline == 'alpin':
        norm = BOOT_LABELS.get(profile.get('norme_semelle'))
        accepted = {norm} if norm else {'ISO 5355 A', 'ISO 23223 A'}
    if not accepted and discipline != 'alpin':
        accepted = {'pin'} if discipline == 'randonnee' else {'softboot'}
    size = profile.get('pointure_eu') if discipline == 'snowboard' else None
    eligible = []
    for product in products:
        data = technical(product)
        if (product['kind'] != 'boot' or product.get('discipline') != discipline
                or not accepted.intersection(data.get('boot_systems', [])) or not data.get('levels')):
            continue
        size_range = data.get('size_eu')
        if size and size_range and not size_range[0] <= size <= size_range[1]:
            continue
        gap = min(abs(profile['niveau'] - level) for level in data['levels'])
        if gap <= 1:
            eligible.append((gap, bool(size and not size_range), product))
    eligible.sort(key=lambda row: (row[0], row[1], row[2]['brand'], row[2]['name']))
    distinct = {}
    for _, _, product in eligible:
        distinct.setdefault(product['brand'], product)
    alternatives = [product for _, _, product in eligible if distinct[product['brand']] is not product]
    return [dict(item_by_model(p), reason=technical(p)['description'])
            for p in (list(distinct.values()) + alternatives)[:3]]


def shortlist(options, limit=3):
    by_product, by_brand = {}, {}
    for option in sorted(options, key=lambda x: (-x['score'], x['ski']['name'], x['id'])):
        by_product.setdefault(option['ski']['product_id'], option)
    for option in by_product.values():
        by_brand.setdefault(option['ski']['brand'], option)
    remaining = [option for option in by_product.values() if by_brand[option['ski']['brand']] is not option]
    return (list(by_brand.values()) + remaining)[:limit]


def make_option(product, variant, spec, score, reasons, checks, warnings, *, offer=None, binding=None,
                total=None, scope='ski_only', systems=()):
    ski = public_item(product, variant, offer)
    binding_key = f":{binding['product_id']}:{binding['variant_key']}" if binding else ''
    return {'id': f"{product['id']}:{variant['variant_key']}{binding_key}", 'ski': ski,
            'binding': binding, 'waist_mm': spec['waist_mm'], 'radius_m': spec.get('radius_m'),
            'total_price_minor': total, 'currency': 'EUR', 'price_scope': scope,
            'score': round(score * 100, 1), 'status': 'preselection' if total is not None else 'technical',
            'reasons': reasons, 'tradeoffs': [], 'checks': checks, 'warnings': warnings,
            'boot_systems': list(systems), 'shoe_check_pending': bool(binding or scope == 'pack')}


def technical_alpine(products, profile, target, selected, timestamp):
    low, high, width = WIDTHS[profile['style']]
    featured = {option['ski']['product_id'] for option in selected}
    options = []
    for product in products:
        data = technical(product)
        if product['kind'] != 'ski' or product.get('discipline', 'alpin') != 'alpin' or product['id'] in featured:
            continue
        if data:
            if profile['style'] not in data.get('styles', []) or profile['niveau'] not in data.get('levels', []):
                continue
        else:
            # Use older detailed records as a fallback when a verified price expires.
            if selected or not adult_recreational(product) or profile['style'] not in practices(product):
                continue
            ability = REVIEWED_SKI_LEVELS.get((product['brand'], product['manufacturer_ref']), levels(product))
            weights = weight_range(product)
            if profile['niveau'] not in ability or (weights and not weights[0] <= profile['poids_kg'] <= weights[1]):
                continue
        offers = {v['variant_key']: o for v, o in offered_variants(product, timestamp)}
        for variant in product['variants']:
            length = variant['length_cm']
            if length is None or abs(length - target) > 8:
                continue
            mode = profile.get('mode', 'duo')
            pack = None
            if data:
                spec = data.get('variants', {}).get(variant['size_label'], {})
                reasons = [data['description']]
            else:
                mount = mounting(product, variant)
                if mode == 'duo' and mount == 'included':
                    pack = reviewed_pack(product, variant, profile)
                if mount != 'flat' and not pack:
                    continue
                waist, radius = dimensions(product, variant)
                spec = {'waist_mm': waist, 'radius_m': radius}
                reasons = ['Longueur et patin dans les repères de votre profil.']
            waist = spec.get('waist_mm')
            if not waist or not low <= waist <= high:
                continue
            score = .65 * fit(length - target, 9) + .35 * fit(waist - width, 22)
            warnings = ['Faites vérifier la fixation en atelier avec vos chaussures.'] if mode == 'duo' else []
            option = make_option(product, variant, spec, score, reasons, [], warnings,
                                 offer=offers.get(variant['variant_key']), scope='pack' if pack else 'ski_only')
            if pack:
                option['included_equipment'] = f"Fixation incluse : {pack['name']}"
            options.append(option)
    return shortlist(options)


def board_binding_options(bindings, board, profile, timestamp):
    pointure = profile.get('pointure_eu')
    for product in bindings:
        data = technical(product)
        if board.get('mount') not in data.get('mounts', []) or profile['niveau'] not in data.get('levels', []):
            continue
        suitability = (1 if profile['style'] in data.get('styles', []) else .65)
        suitability -= .12 * abs(profile['niveau'] - data.get('preferred_level', profile['niveau']))
        offers = {v['variant_key']: o for v, o in offered_variants(product, timestamp)}
        # Without a known boot size, show the model only and leave its price out of the total.
        if pointure is None:
            yield item_by_model(product), None, suitability
            continue
        matches = []
        for variant in product['variants']:
            size = data.get('sizes_eu', {}).get(variant['size_label'])
            if size and size[0] <= pointure <= size[1]:
                offer = offers.get(variant['variant_key'])
                center = abs(pointure - sum(size) / 2)
                matches.append((center, offer is None, variant['variant_key'], variant, offer))
        if matches:
            _, _, _, variant, offer = min(matches)
            yield public_item(product, variant, offer), offer, suitability


def board_candidates(product, variants, bindings, profile, timestamp):
    data = technical(product)
    pointure = profile.get('pointure_eu')
    for variant, offer in variants:
        spec = data.get('variants', {}).get(variant['size_label'])
        if not spec or not variant['length_cm']:
            continue
        low, high = spec['rider_kg']
        weight = profile['poids_kg']
        if weight < low or (high is not None and weight > high):
            continue
        waist = spec['waist_mm']
        # The waist is a proxy. Boots, stance angles and the actual width underfoot
        # still need to be checked together, even when the pointure is entered.
        width_floor = max((minimum for size, minimum in BOARD_WIDTHS if pointure and pointure >= size), default=0)
        if waist < width_floor - 2:
            continue
        offset = {'freestyle': -21, 'all_mountain': -19, 'piste': -18, 'freeride': -15}[profile['style']]
        pace = {'tranquille': -2, 'equilibre': 0, 'sportif': 2}[profile.get('rythme', 'equilibre')]
        target = profile['taille_cm'] + offset + pace + data.get('length_adjustment_cm', 0)
        length_gap = abs(variant['length_cm'] - target)
        weight_fit = fit(weight - (low + high) / 2, (high - low) / 2 + 5) if high is not None else .75
        width_gap = abs(waist - max(width_floor, 245 + (pointure - 39) * 3.2)) if pointure else max(0, waist - 254)
        width_fit = fit(width_gap, 32)
        score = .5 * weight_fit + .3 * fit(length_gap, 20) + .2 * width_fit
        weight_label = f'{low}–{high} kg' if high is not None else f'{low} kg et plus'
        reasons = [data['description'], f'Le fabricant conseille {weight_label} pour cette taille.']
        checks = [{'label': 'Poids dans la plage fabricant de cette taille', 'status': 'pass'}]
        if pointure:
            reasons.append(f'Patin de {waist:g} mm retenu pour une pointure EU {pointure:g}.')
        warnings = ['Vérifiez le débordement des boots avec votre stance et vos angles de fixation.']
        if not pointure:
            warnings.insert(0, 'Indiquez votre pointure de boots pour affiner la largeur et la taille des fixations.')
        if profile.get('mode', 'duo') == 'ski_only':
            total = offer['price_minor'] if offer else None
            option = make_option(product, variant, spec, score, reasons, checks, warnings, offer=offer, total=total)
            yield option, length_gap, width_gap, 0
            continue
        pairs = list(board_binding_options(bindings, data, profile, timestamp))
        for binding, binding_offer, suitability in pairs or [(None, None, 0)]:
            total = offer['price_minor'] + binding_offer['price_minor'] if offer and binding_offer else None
            pair_checks = checks + ([{'label': f"Disque compatible avec {BOARD_MOUNTS[data['mount']]}", 'status': 'pass'}] if binding else [])
            pair_warnings = warnings if binding else [*warnings, 'Aucune fixation de la couverture actuelle ne correspond à cette taille.']
            option = make_option(product, variant, spec, .86 * score + .14 * suitability, reasons, pair_checks, pair_warnings, offer=offer,
                                 binding=binding, total=total, scope='duo' if binding else 'ski_only', systems=('softboot',))
            yield option, length_gap, width_gap, suitability


def touring_candidates(product, variants, profile, target):
    data = technical(product)
    has_pack = bool(data.get('pack'))
    want_duo = profile.get('mode', 'duo') == 'duo'
    if has_pack and (not want_duo or profile.get('inserts_tech') == 'no'):
        return
    focus = profile.get('priorite_rando', 'equilibre')
    width = TOURING_WAISTS[focus]
    for variant, offer in variants:
        spec = data.get('variants', {}).get(variant['size_label'])
        if not spec or not variant['length_cm'] or abs(variant['length_cm'] - target) > 10:
            continue
        length_gap = abs(variant['length_cm'] - target)
        waist = spec['waist_mm']
        width_gap = abs(waist - width)
        if width_gap > (28 if focus == 'equilibre' else 24):
            continue
        mass = spec.get('grams_per_ski')  # Packed weight never substitutes for ski-only weight.
        mass_fit = fit(mass - 1000, 1000) if mass else .45
        mass_weight = .2 if focus == 'montee' else 0
        score = .48 * fit(length_gap, 11) + (.52 - mass_weight) * fit(width_gap, 29) + mass_weight * mass_fit
        reasons = [data['description'], f'Patin de {waist:g} mm pour votre priorité en randonnée.']
        if mass:
            reasons.append(f'{mass:g} g par ski à cette longueur.')
        if want_duo and not has_pack:
            reasons.insert(0, 'Ski seul à comparer. Fixation à choisir en atelier.')
        checks = [{'label': 'Fixation et peaux fournies dans le pack fabricant', 'status': 'pass'}] if has_pack else []
        warnings = ['Faites vérifier les inserts, la longueur de semelle et le réglage de la fixation en atelier.'] if has_pack else ['Prévoyez des peaux adaptées à la longueur et au patin.']
        total = offer['price_minor'] if offer and (has_pack or not want_duo) else None
        option = make_option(product, variant, spec, score, reasons, checks, warnings, offer=offer, total=total,
                             scope='pack' if has_pack else 'ski_only', systems=('pin',))
        if has_pack:
            option['included_equipment'] = data['pack']
        yield option, length_gap, width_gap, 1 if has_pack else 0


def recommend_discipline(products, profile, timestamp):
    discipline = profile['discipline']
    snowboard = discipline == 'snowboard'
    kind = 'snowboard' if snowboard else 'ski'
    mode = profile.get('mode', 'duo')
    requested_budget = profile.get('budget')
    budget = round(requested_budget * 100) if requested_budget is not None else None
    allowance = min(budget // 10, 10000) if budget is not None else 0
    target = None
    if not snowboard:
        offset = {'montee': -11, 'equilibre': -7, 'descente': -3}[profile.get('priorite_rando', 'equilibre')]
        weight_adjustment = max(-3, min(3, (profile['poids_kg'] - (profile['taille_cm'] - 100)) * .12))
        target = round(profile['taille_cm'] + offset + (profile['niveau'] - 2) * 2 + weight_adjustment, 1)
    bindings = [p for p in products if p['kind'] == 'binding' and p.get('discipline') == 'snowboard'] if snowboard else []
    priced, unpriced = [], []
    for product in products:
        data = technical(product)
        if product['kind'] != kind or product.get('discipline') != discipline or profile['niveau'] not in data.get('levels', []):
            continue
        if snowboard and profile['style'] not in data.get('styles', []):
            continue
        offers = {v['variant_key']: o for v, o in offered_variants(product, timestamp)}
        variants = ((v, offers.get(v['variant_key'])) for v in product['variants'])
        candidates = (board_candidates(product, variants, bindings, profile, timestamp) if snowboard
                      else touring_candidates(product, variants, profile, target))
        for option, length_gap, width_gap, binding_fit in candidates:
            if option['total_price_minor'] is None:
                unpriced.append(option)
                continue
            priced.append(dict(option, _fit=option['score'] / 100, _length_gap=length_gap, _width_gap=width_gap,
                               _binding_terrain=binding_fit, _setup=(product['id'], option['ski']['size_label'],
                               option['binding']['product_id'] if option['binding'] else None)))
    within_allowance = [o for o in priced if budget is None or o['total_price_minor'] <= budget + allowance]
    selected = budget_choices(within_allowance, budget)
    for option in selected:
        for key in ('_fit', '_length_gap', '_width_gap', '_binding_terrain', '_setup'):
            option.pop(key)
    shown = {option['ski']['product_id'] for option in selected}
    options = shortlist([option for option in unpriced if option['ski']['product_id'] not in shown])
    message = ''
    if not selected:
        if priced and budget is not None:
            cheapest = min(o['total_price_minor'] for o in priced) / 100
            message = f'La première offre qui correspond à vos critères est à {cheapest:.2f} €.'.replace('.', ',', 1)
        elif snowboard and mode == 'duo' and options and profile.get('pointure_eu') is None:
            message = 'Indiquez votre pointure de boots pour obtenir une taille de fixation et vérifier le prix du duo.'
        elif not snowboard and profile.get('inserts_tech') == 'no' and mode == 'duo':
            message = 'Les packs proposés utilisent des fixations à inserts. Consultez les skis seuls ou ajoutez des chaussures à essayer.'
        elif options:
            message = 'Prix total et disponibilité à confirmer auprès du vendeur.'
        else:
            message = 'Aucun modèle documenté ne correspond à ce profil. Essayez un autre terrain ou consultez le catalogue.'
    return {'policy_version': POLICY_VERSION, 'engine': 'explainable', 'discipline': discipline,
            'recommendations': selected, 'technical_options': options,
            'boot_suggestions': boot_suggestions(products, profile, selected or options),
            'message': message, 'target_length_cm': target, 'budget_minor': budget, 'mode': mode,
            'upgrade_limit_minor': allowance, 'learning': {'active': False},
            'notice': 'Présélection indicative pour adultes. Vérifiez le matériel et le montage avec un professionnel.',
            'coverage': {'catalogue_products': len(products), 'eligible_options': len(within_allowance), 'excluded': {}}}

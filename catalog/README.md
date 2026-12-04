# Catalogue local du matériel

La base SQLite `data/catalog.sqlite3` conserve les références fabricant collectées
et leur provenance. L’interface affiche les fiches fabricant et permet de
filtrer les offres en stock. Une offre vérifiée doit porter sur une variante
précise, être en EUR sur le marché FR ou EU et avoir été relevée en stock
depuis moins de sept jours. Un ancien millésime encore disponible reste éligible.

`data/equipment.json` complète l’export SQLite avec des fiches sourcées de
randonnée, de snowboard, de chaussures et de marques alpines supplémentaires.
Le catalogue et le moteur chargent ces fiches en complément de `catalog.json`.
Les champs `equipment` documentent les critères utilisés par la sélection.
Les fiches provenant uniquement d’un listing restent consultables. Elles
attendent des dimensions et critères fabricant détaillés avant d’être classées.
Le service de mise à jour relit les offres issues des fiches françaises
Burton, Black Crows et Dynafit par variante.

L'importeur utilise Python 3.10 ou plus récent et sa bibliothèque standard.
Il couvre les catalogues publics accessibles de Rossignol, Dynastar, LOOK, K2,
Völkl, LINE, Marker, Salomon, Fischer et Dynafit. La couverture exacte se consulte dans la vue
`catalog_coverage` et les tables `import_runs` et `import_errors`.
Les références historiques présentes dans les catalogues et plans de site sont
également recherchées. La saison est enregistrée lorsqu'elle est explicitement
publiée dans les caractéristiques ou l'intitulé du fabricant.
Les plans de site européens de Rossignol et Dynastar apportent des références
supplémentaires aux catalogues américains. Les URL de provenance permettent de
retrouver le marché consulté.

## Import et actualisation

Depuis le dossier `sking` du projet, lancer la commande suivante pour importer
les catalogues et produire l'export JSON.

```bash
python3 catalog/import_catalog.py
python3 catalog/enrich_catalog.py --french
```

Les pages téléchargées sont conservées dans `data/cache/` pour permettre la
reprise et la vérification des extractions. La commande suivante les actualise.

```bash
python3 catalog/import_catalog.py --refresh
python3 catalog/enrich_catalog.py --french --refresh
```

Pour relire les pages déjà téléchargées sans accès réseau, utiliser l'option
suivante. Les pages absentes du cache apparaissent dans le journal d'import.

```bash
python3 catalog/import_catalog.py --cached-only
python3 catalog/enrich_catalog.py
```

Un import ciblé ou un essai limité se lance ainsi.

```bash
python3 catalog/import_catalog.py --sources rossignol look
python3 catalog/import_catalog.py --sources marker --limit 2
python3 catalog/import_catalog.py --sources fischer-skis fischer-bindings dynafit-skis dynafit-bindings
python3 catalog/enrich_catalog.py --french --brands Fischer Dynafit
```

## Données et limites

- `products` contient une ligne par marque, type et référence fabricant. Les
  couleurs, systèmes et collections peuvent avoir des références distinctes
  pour un même nom commercial.
- `variants` conserve les tailles, longueurs, largeurs de frein, couleurs,
  références et GTIN lorsqu'ils sont publiés. Les identifiants inconnus restent
  vides. Un modèle comportant plusieurs longueurs reste un seul produit.
- `specifications` conserve les libellés, unités et valeurs du fabricant. Les
  tableaux de dimensions conservent leur ordre de colonnes, avec les longueurs
  dans la ligne correspondante. Un poids par ski et un poids par paire conservent
  chacun leur libellé d'origine.
- `observations` conserve les extractions successives et l'empreinte des pages.
  Les imports répétés mettent à jour les références existantes.
  La vue `catalog_history` expose les noms, saisons et caractéristiques des
  différentes fiches collectées pour une référence, y compris lorsqu'elle est
  reconduite sur plusieurs saisons. L'export JSON contient `published_seasons`.
- `source_kind` dans les observations et l'export JSON indique `product_page`
  pour une fiche produit récupérée et `catalogue_listing` pour une référence
  identifiée dans un catalogue public dont la fiche détaillée est inaccessible.
  Les caractéristiques techniques absentes de ces références restent vides.
  `products.source_url` pointe vers la fiche du produit. Les sources effectivement
  récupérées se retrouvent dans `observations.source_url` et dans
  `retrieved_source_urls` de l'export JSON.
- `product_seasons` associe les saisons normalisées (`2025/2026`) aux produits,
  avec URL, texte justificatif et date. Les sources sont les champs fabricant,
  titres, noms des références régionales et métadonnées `item_category5` liées
  à la référence exacte. Les suggestions d'autres produits sur la page sont
  ignorées. Un millésime `2026` désigne l'hiver `2025/2026`. Les saisons réellement
  publiées peuvent différer entre marchés ou entre reconductions d'une référence.
  Elles sont toutes conservées. `products.season` contient la plus récente
  trouvée pour cette référence. Une saison inconnue reste vide.
- `offers` stocke les prix en centimes entiers, devise, marché, vendeur, URL,
  stock, date d'observation et clé de variante. Les prix ne sont ni estimés ni
  convertis depuis une autre devise. `price_kind=list` distingue les tarifs
  conseillés des offres de vente. La recherche affiche le prix minimum des
  seules offres disponibles en EUR, avec filtre de budget et tri par prix.
  Les pages françaises de Rossignol et Dynastar complètent les pages US/GB.
  Les pages MDV publient aussi des offres européennes en données structurées.
  Une offre portant sur un SKU sélectionné ne s'applique pas aux autres tailles.
  Les fiches Fischer sont vérifiées par variante et les offres Dynafit sont lues
  dans les données de leur boutique française, par taille et couleur.
  Les équipements Dynafit de randonnée restent consultables dans le catalogue.
- `recommendation_profiles` expose les longueurs, patins, rayons, freins, plages
  DIN et longueurs de semelle lorsqu'ils sont publiés, avec preuves par champ.
  Pratiques, niveaux, systèmes de montage, fixations incluses et compatibilités
  de semelles sont conservés avec les libellés fabricant. `missing_json` rend
  explicites les informations à compléter. Les valeurs inconnues restent nulles
  ou absentes, jamais compatibles par défaut.
- `enrichment_errors` indique les fiches inaccessibles. Les refus HTTP ne sont
  pas assimilés à un arrêt de commercialisation. Les prix/stock déjà observés
  expirent après sept jours s'ils ne peuvent pas être actualisés.

La couverture correspond aux pages récupérables des catalogues consultés.
Les modèles manquants, marques supplémentaires et anciennes collections
nécessitent d'autres sources ou flux fabricants. Lors de la collecte du 18 novembre
2026, les accès publics essayés pour Atomic, Head, Black Crows, Armada et Faction
ont renvoyé HTTP 429. Certaines pages Salomon ont renvoyé HTTP 403. Ces accès
limitent la couverture initiale et pourront être réessayés ultérieurement.
Le catalogue reste partiel. En particulier, les références Salomon accessibles
uniquement par listing et les fiches LOOK sans offre marchand ne permettent pas
de prouver prix de vente et disponibilité en EUR. Elles restent consultables
sur leurs fiches fabricant.

## Préparer les recommandations

`catalog/recommendation_data.py` fournit `load_candidates(database)` pour lire
les variantes réellement achetables avec leur meilleur prix EUR et les champs
techniques disponibles. Le lecteur exige que l'offre vise la variante exacte,
exclut les offres périmées et n'attribue jamais le stock d'une longueur à une
autre. Il retourne aussi les champs manquants et `requires_pair_validation`.
Le moteur de `service/engine.py` exploite désormais le snapshot JSON de cette
base avec des contraintes supplémentaires. Il exige notamment un patin documenté
pour la longueur et des compatibilités publiées pour la fixation. Le lecteur
SQLite ci-dessus reste un outil d’inspection des données disponibles, pas une
validation de couple. Voir le README du dépôt pour le moteur et l’apprentissage
sur des avis volontaires.

Avant de recommander un ensemble, il faudra valider le montage (ski nu, plaque,
rail ou système propriétaire), le contenu du pack pour éviter de compter deux
fois une fixation, les normes et inserts des chaussures, la plage de semelle,
la largeur de frein acceptée par le fabricant et les critères de déclenchement.
La plage DIN publiée n'est pas un réglage individuel. Aucun couple ski–fixation
n'est déclaré validé automatiquement par cet enrichissement.

```bash
python3 -m unittest discover -s catalog -p 'test_*.py' -v
```

## Consulter la base

La vue `/catalogue` permet de rechercher les références, de filtrer
par discipline, équipement, marque, saison et prix maximum, puis de consulter les prix et
leurs dates par variante. Le filtre « Saison non publiée » expose explicitement
les éventuelles données manquantes.
Elle utilise `data/catalog.json` côté serveur. Après une actualisation du
catalogue, reconstruire l'application depuis la racine du projet pour mettre
la version en ligne à jour.

```bash
docker compose up -d --build --wait
```

Le Compose versionné lance aussi le service Python sur un réseau interne,
sans port public. Il utilise le même snapshot JSON que le catalogue. Aucun
modèle synthétique n’est entraîné pendant la construction. Le frontend attend
que ce service soit sain avant de démarrer.

Ouvrir `data/catalog.sqlite3` dans un client SQLite, puis exécuter ces requêtes.

```sql
SELECT * FROM catalog_coverage;
SELECT brand, kind, COUNT(*) FROM sale_catalog GROUP BY brand, kind;
SELECT p.name, o.variant_key, o.price_minor / 100.0 AS price, o.currency,
       o.availability, o.checked_at, o.source_url
FROM offers o JOIN products p ON p.id=o.product_id;

SELECT p.brand, p.name, p.manufacturer_ref, s.label, s.value
FROM products p
JOIN specifications s ON s.product_id = p.id
WHERE p.kind = 'binding' AND s.label LIKE '%DIN%';

SELECT p.name, v.length_cm, v.brake_width_mm, v.gtin
FROM products p
JOIN variants v ON v.product_id = p.id
WHERE p.brand = 'Marker';
```

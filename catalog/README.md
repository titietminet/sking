# Catalogue local de skis et fixations

La base SQLite `data/catalog.sqlite3` contient les références fabricant réellement
collectées. `data/catalog.json` fournit les mêmes produits avec leurs variantes et
caractéristiques pour faciliter leur exploitation dans une application.

L'importeur utilise Python 3.10 ou plus récent et sa bibliothèque standard.
Il couvre les catalogues publics accessibles de Rossignol, Dynastar, LOOK, K2,
Völkl, LINE, Marker et Salomon. La couverture exacte se consulte dans la vue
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
```

Les pages téléchargées sont conservées dans `data/cache/` pour permettre la
reprise et la vérification des extractions. La commande suivante les actualise.

```bash
python3 catalog/import_catalog.py --refresh
```

Pour relire les pages déjà téléchargées sans accès réseau, utiliser l'option
suivante. Les pages absentes du cache apparaissent dans le journal d'import.

```bash
python3 catalog/import_catalog.py --cached-only
```

Un import ciblé ou un essai limité se lance ainsi.

```bash
python3 catalog/import_catalog.py --sources rossignol look
python3 catalog/import_catalog.py --sources marker --limit 2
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
- Les prix et stocks, les réglages de déclenchement et les compatibilités
  calculées restent à implémenter. Les données de compatibilité publiées sont
  conservées comme caractéristiques lorsqu'elles sont disponibles.

La couverture correspond aux pages récupérables des catalogues consultés.
Les modèles manquants, marques supplémentaires et anciennes collections
nécessitent d'autres sources ou flux fabricants. Lors de la collecte du 18 novembre
2026, les accès publics essayés pour Atomic, Head, Black Crows, Armada et Faction
ont renvoyé HTTP 429. Certaines pages Salomon ont renvoyé HTTP 403. Ces accès
limitent la couverture initiale et pourront être réessayés ultérieurement.
La base n'est pas encore reliée
au moteur de recommandation du prototype.

## Consulter la base

La vue `/catalogue` de l'application permet de rechercher les références, de
filtrer par équipement, marque et saison, et de consulter les fiches produit.
Elle utilise `data/catalog.json` côté serveur. Après une actualisation du
catalogue, reconstruire l'application depuis la racine du projet pour mettre
la version en ligne à jour.

```bash
docker compose up -d --build --wait
```

Ouvrir `data/catalog.sqlite3` dans un client SQLite, puis exécuter ces requêtes.

```sql
SELECT * FROM catalog_coverage;

SELECT p.brand, p.name, p.manufacturer_ref, s.label, s.value
FROM products p
JOIN specifications s ON s.product_id = p.id
WHERE p.kind = 'binding' AND s.label LIKE '%DIN%';

SELECT p.name, v.length_cm, v.brake_width_mm, v.gtin
FROM products p
JOIN variants v ON v.product_id = p.id
WHERE p.brand = 'Marker';
```

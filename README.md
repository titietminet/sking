# sking

Catalogue de skis alpins, de matériel de randonnée et de snowboards avec
présélection expliquée à partir d’un profil adulte. Next.js sert l’interface et
FastAPI classe les variantes documentées. Le catalogue reste consultable quand
une référence n’a pas d’offre récente.

## Démarrer avec Docker

```bash
docker compose up -d --build --wait
```

Le réseau Traefik externe `proxy` doit exister. Le frontend utilise l’entrypoint
`https`, TLS et l’hôte `sking.titouan-rault.fr`. Le service Python reste sur un
réseau interne. Le volume `recommendation_state` conserve les avis volontaires,
la clé de signature et les éventuels modèles entre les déploiements. Ne pas
supprimer ce volume lors d’une mise à jour.

## Développement local

Python 3.11/3.12 et Node.js 22 sont recommandés.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r service/requirements.txt
python -m uvicorn service.api:app --reload --port 8000
```

Dans un autre terminal :

```bash
npm ci
npm run dev
```

Sous Windows, utiliser WSL2 pour ces commandes et les verrous de fichiers. Ouvrir
[localhost:3000](http://localhost:3000). `RECOMMENDER_API_URL` permet de changer
l’URL de l’API, par défaut `http://127.0.0.1:8000`.

## Ce que vérifie la sélection

- Ski alpin. Les critères documentés incluent le terrain, la longueur, le
  patin, la norme de semelle et la largeur du frein.
- Randonnée. La longueur, le patin et le poids par ski publié sont classés selon
  la priorité montée, équilibre ou descente. En duo, seuls les packs avec
  fixation et peaux documentées donnent lieu à un total vérifié. Les skis
  vendus seuls peuvent aussi apparaître parmi les modèles à comparer.
- Snowboard. La plage de poids du fabricant est vérifiée par taille. La
  pointure affine le choix du patin et permet de proposer une fixation dans
  sa plage fabricant, à condition que le montage soit documenté. La longueur
  indicative sert à départager les tailles admissibles. Vérifier le
  débordement des boots avec les angles réels du rider.
- Chaussures et boots. En option pour chacune des trois disciplines. Les modèles
  sont des pistes à essayer, affichées hors budget. Le volume du pied, le
  maintien et le montage doivent être vérifiés avec le matériel retenu.

Les prix et stocks vérifiés concernent une variante exacte. Avec une fiche
technique exploitable et une offre absente ou incomplète, le modèle apparaît
dans « Modèles à comparer » sans total estimé pour l’ensemble.

### Règles des offres alpines

1. Références réelles, variante exacte, prix EUR et stock observé depuis moins
   de sept jours. Le stock d’une taille ne s’applique jamais à une autre.
2. Profil adulte, pratique documentée, niveau minimal fabricant, longueur et
   patin dans les enveloppes définies par notre politique initiale.
3. Un duo associe un ski nu et une fixation alpine revue, ou un pack fabricant
   identifié par sa variante et son rail. La présélection vérifie la norme et la
   longueur de semelle, le poids fabricant, le frein et le total de l’offre.
4. Si une valeur DIN d’atelier est fournie, elle doit appartenir à la plage
   publiée de la fixation. Les Marker Jester retenues exigent une valeur déjà
   établie en atelier. L’application ne déduit aucun réglage DIN.

Les packs ou rails propriétaires sans spécifications de fixation suffisantes,
les juniors, le matériel de compétition et les fixations à inserts ne sont pas
associés automatiquement. Pour la piste, une fixation classée freeride sans
usage piste documenté est écartée. Un montage inconnu n’est jamais assimilé à un ski nu.
Les packs fabricant sont vérifiés par variante et opèrent avec un prix unique.
Pour un ski vendu nu ou avec fixation, les variantes partagent le même
classement quand leurs compatibilités sont documentées. Si une offre de pack
existe à la même longueur mais que ses données sont incomplètes, elle apparaît
à part et précise la vérification à faire avec l’atelier. Quand le budget bloque à lui seul le résultat, le
formulaire indique le prix du duo ou du ski admissible le moins cher.
Sans norme ou longueur de semelle, le duo reste une présélection avec les
chaussures à vérifier en atelier. Le mode skis seuls affiche le prix du ski nu.
Le système ne relâche pas automatiquement ses
contraintes pour remplir trois cartes. Certains profils n’ont donc aucun résultat
avec la couverture actuelle. Les données manquantes peuvent limiter fortement
la sélection, notamment pour les débutants et les packs de piste.

Le total exclut livraison et montage. Les résultats restent une présélection,
pas une certification du montage ni une garantie de stock. Le frein est filtré
dans une enveloppe conservatrice entre le patin et patin + 10 mm ; sa mesure
effective, le débattement, le montage et les essais de déclenchement nécessitent
une vérification en atelier avec les chaussures. La norme seule ne suffit pas
à établir tous ces points.

Le budget cible sert de plafond pour le choix principal. À adéquation comparable,
la recherche privilégie les choix situés jusqu’à 15 % sous ce plafond. Les offres
équivalentes en équipement et dimensions sont comparées à leur prix le plus bas.
Une option économique
peut apparaître si elle coûte au moins 5 % de moins, garde une adéquation proche
et offre une meilleure adéquation estimée par euro. L’alternative au-dessus
est limitée à 10 % du budget, au plus 100 €. Elle exige une amélioration
mesurable de la longueur, du patin ou de l’usage de la fixation et un gain
d’adéquation global. Les trois
places sont indépendantes et une alternative peut manquer.

Les explications utilisent le gabarit, le terrain, le niveau et le rythme du
profil pour situer la longueur et le patin. Les alternatives affichent leurs
écarts de longueur, de patin et de prix par rapport au choix principal, ainsi que
le changement de fixation lorsqu’il est pertinent. Ces effets sont des tendances
de comportement, selon le [guide Salomon](https://www.salomon.com/en-us/sg/a/how-to-choose-the-right-type-of-skis).

## Classement et avis

Le [guide fabricant Salomon](https://www.salomon.com/en-us/sg/a/how-to-choose-ski-bindings)
présente les critères de pratique, de semelle et de frein utilisés en présélection.
Le classement des duos tient compte du terrain et du niveau annoncés pour la
fixation, en plus de l’adéquation du ski, du frein et du prix total. La Griffon
13 MN inclut le niveau confirmé d’après le descriptif de sa fiche Marker,
même si son champ structuré commence à Expert. Les autres références gardent
leur propre niveau fabricant.

Le classement initial donne la priorité à l’adéquation technique. Le repère de
longueur varie avec la taille, le poids, le niveau, le terrain et le rythme.
La préférence facultative affine la largeur recherchée en polyvalent et freeride.
Sur piste, elle utilise le rayon publié de la longueur proposée. Les catégories
de pratique techniques priment sur la navigation du catalogue. Le poids du
skieur est filtré lorsqu’une plage fabricant est publiée. Une valeur DIN fournie
sert uniquement au contrôle de la plage de la fixation.
Les coefficients et enveloppes sont
visibles dans `service/engine.py`, versionnés par `POLICY_VERSION`. Ils sont une
politique de départ explicite, pas un optimum démontré par des essais terrain.
Le score n’est pas une probabilité d’adéquation ou de sécurité.

Le classement par défaut repose sur les caractéristiques documentées et ne
dépend d’aucun vote. L’interface de sélection ne sollicite plus d’avis. Pour
les installations qui utilisent l’API historique de feedback, la variable
`SKING_LEARN_FROM_FEEDBACK=1` réactive l’entraînement et l’ajustement du
classement alpin. Les autres disciplines utilisent toujours leurs règles
techniques. Le modèle historique est implémenté dans `service/learning.py`.

- Aucun entraînement automatique ne génère de faux skieurs ou faux avis.
- L’API d’avis historique exige un consentement explicite. Seuls les critères
  techniques de la proposition et un groupe de profil signé sont stockés.
- Un avis nécessite un jeton signé, expire après 24 h et ne peut être réutilisé.
  Chaque groupe de profil est limité à six avis. Les gabarits proches sont
  regroupés pour limiter la fuite d’information lors de l’évaluation.
- Le service vérifie chaque heure s’il peut entraîner un candidat. Minimum :
  200 avis, 40 groupes de profils et 40 avis de chaque classe.
- Les derniers 20 % de groupes de profils, au moins huit, sont réservés à
  l’évaluation. Toutes les alternatives d’un même groupe restent dans le même
  ensemble. Le modèle n’est pas réentraîné ensuite sur les avis de validation.
- Promotion uniquement si le classement hybride atteint une AUC d’au moins
  0,65, conserve ou améliore l’AUC du classement initial et améliore d’au moins
  2 % la perte logarithmique de la combinaison calibrée. Face à un modèle actif,
  il doit aussi améliorer la perte sans dégrader l’AUC. Une nouvelle tentative
  attend au moins 20 nouveaux avis. Les anciennes versions de données et de
  modèles sont conservées séparément.
- Le modèle n’ajuste que 8 % du classement des candidats ayant déjà passé les
  contraintes. Il ne peut pas réintroduire une fixation ou une offre rejetée.
  Un échec d’entraînement laisse le classement précédent fonctionner.

Ces avis mesurent l’adéquation perçue, pas la performance réelle sur neige ni
la sécurité mécanique. Une validation métier et des retours après utilisation
restent nécessaires pour mesurer la qualité réelle. Les seuils de promotion
sont des garde-fous de départ, pas une preuve que le modèle est optimal.

L’état d’apprentissage accompagne la réponse `/recommendations`. Une
évaluation manuelle se lance ainsi :

```bash
docker compose exec recommender python -m service.train_model
```

## Actualiser le catalogue

Voir [catalog/README.md](catalog/README.md) pour les sources, limites et imports.
Le service Compose `catalogue-updater` revérifie les offres EUR déjà connues au
démarrage puis toutes les 48 heures après chaque collecte. Il respecte la
cadence des fabricants et publie progressivement les résultats dans un volume
partagé en lecture seule par les deux applications. Les prix et stocks non
revérifiés expirent au bout de sept jours. L’import de nouveaux modèles ou
de nouvelles variantes se lance avec les commandes suivantes, puis nécessite
la reconstruction des images.

```bash
python3 catalog/import_catalog.py --refresh
python3 catalog/enrich_catalog.py --french --refresh
docker compose up -d --build --wait
```

## Vérifications

Le workflow GitHub Actions `PR checks` lance ces vérifications à chaque pull
request. Pour les lancer localement, installez les dépendances Python du service.

```bash
npm ci
npm run lint
npm run build
python3 -m unittest discover -s service -t . -p 'test_*.py' -v
python3 -m unittest discover -s catalog -p 'test_*.py' -v
```

Les tests d’apprentissage utilisent exclusivement des données artificielles
dans des répertoires temporaires, jamais le volume d’avis de production.

## Sources de conception

Les fiches fabricant et leur provenance sont conservées dans le catalogue.
Les facteurs de choix de longueur sont décrits dans le
[guide Rossignol](https://rossignol.au/pages/sizing-chart).
Le [guide Jones](https://eu.jonessnowboards.com/pages/a-guide-on-how-to-find-your-perfect-snowboard-size)
étaye les repères de largeur en snowboard. Les fiches de chaque planche
fournissent les plages de poids et les largeurs exactes des variantes.
Les caractéristiques et limites de semelle doivent être vérifiées sur la
[fiche exacte de la fixation](https://markerbindings.com/en-us/p/squire-11-bindings-7424v1).
Le [manuel technique Marker](https://www.markercertification.com/downloads/24-25_Marker_Tech_Manual_English.pdf)
documente les opérations réservées aux techniciens. Les sources générales ne
remplacent jamais les spécifications du modèle et du millésime sélectionnés.

# StageVigie : optimisation du rendu (1er janvier 2027)

## Mesure avant / après

Base exacte : commit 756584e35f4e49292b4e9b0df1aabd6df58fc972, tree 4d6da4f4ce9a0a0fb4ee79a3156347b0324c18e8.
Chromium 158.0.8127.0, 1440 × 900, rendu réel sur machine cloud. Dataset synthétique : 250 offres issues d'une réponse simulée et 500 offres distinctes déjà suivies dans le stockage local. Aucun site tiers ni webhook contacté.

Le test alternait le filtre « Python » et le filtre vide. Chaque mesure inclut l'événement input du navigateur, la mise à jour des cartes et le calcul forcé de la disposition (offsetHeight). Trois tours dans des pages neuves, trois paires d'échauffement par tour, neuf mesures par filtre et par tour. La colonne principale est la médiane des trois médianes de tour. Ce n'est pas une mesure d'INP, de réseau, ni une garantie sur la machine utilisateur.

| Mesure | Base MVP | Candidat final | Réduction |
|---|---:|---:|---:|
| Filtre vide, 750 offres disponibles | 323,8 ms | 17,9 ms | 94,5 % |
| Filtre Python, 375 offres disponibles | 140,6 ms | 18,4 ms | 86,9 % |
| Cartes DOM, filtre vide | 750 | 30 | 96 % |
| Nœuds descendants de la liste, filtre vide | 9 000 | 360 | 96 % |
| Cartes DOM, filtre Python | 375 | 30 | 92 % |

Médianes par tour : base vide 412,4 / 289,8 / 323,8 ms ; base Python 140,6 / 108,1 / 149,1 ms. Candidat final vide 10,3 / 20,4 / 17,9 ms ; candidat Python 10,7 / 18,4 / 19,4 ms. Les résultats présentent de la variabilité. Une première mesure après la pagination seule donnait respectivement 31,1 et 24,7 ms (90,4 % et 82,4 % de réduction), ce qui confirme le gain malgré la variation des conditions de la machine partagée.

## Modification retenue

Pagination locale de 30 cartes, avec plage et nombre total mis à jour et l'intégralité des résultats parcourable. Les filtres reviennent en première page ; la page est ajustée si le nombre de résultats change. Le focus est conservé après une action de suivi ou ramené au titre des résultats si la carte disparaît. La navigation remet le titre des offres en vue. Un Set évite des recherches répétées dans la liste des offres actuelles. Aucun changement de fréquence, de concurrence, de réseau, de validation, de sécurité du serveur ou de limite des offres récupérées.

## Économie de manipulations

Copie opt-in des sources et critères dans le navigateur, manuellement enregistrée et effaçable. La restauration n'envoie aucune requête, n'active aucun scan et n'enregistre aucun webhook. Les URL à paramètres/fragment, identifiants ou chemins d'authentification sont refusées pour la copie locale. Les URL peuvent toujours contenir des informations sensibles : ne jamais fournir d'URL privée, même sans paramètres. L'export/import JSON reste disponible ; aucun secret transmis au serveur.

## Reproduction et tests

Utiliser le serveur synthétique fourni : `python -m tests.browser_stagevigie_fixture` (port 8767), puis `node tests/browser_stagevigie_perf.cjs` avec Playwright installé pour la QA et, si nécessaire, CHROMIUM_PATH défini. Aucune dépendance d'exécution n'a été ajoutée.

- RED initial : 500 cartes au lieu des 30 attendues. Après pagination, test de persistance RED : contrôle d'enregistrement local absent.
- GREEN : test Chromium du jeu 250 + 500, toutes les 25 pages jusqu'à la dernière, filtres, compteur, état/focus, sauvegarde facultative, restauration, suppression, refus des URL sensibles et zéro requête implicite.
- 37/37 tests Python historiques et MVP ; test Chromium précédent toujours vert, incluant mise en page à 390 px.
- Pas de télémétrie, de collecte distante ni de promesse de gain de durée réseau : optimisation du rendu seulement.

## Seconde mesure indépendante

Même fixture, même Chromium 158, 3 tours × 9 mesures par filtre : médiane des médianes de 193,6 → 8,1 ms (filtre vide) et 95,4 → 7,5 ms (Python), avec 9 000 → 360 nœuds pour le filtre vide. Les valeurs absolues varient mais confirment la réduction de charge. Les deux parcours navigateur ont également réussi. Ces chiffres décrivent uniquement le rendu synthétique, pas la vitesse de recherche sur Internet.

## Lancement simplifié

Environnement neuf Linux testé : accord explicite, installation réussie, deuxième exécution `--setup-only` sans nouvelle installation, démarrage du serveur local et réponse HTTP 200. Le lanceur `.cmd` est fourni pour Windows ; il n'a pas été exécuté dans une session Windows native lors de cette validation. Les tests isolés simulent refus, manifeste changé, marqueur endommagé et échec/réparation.

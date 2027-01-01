# StageVigie — Radar à Stages

![StageVigie, veille à stages](docs/assets/stagevigie-banner.svg)

StageVigie (anciennement Radar à Stages) surveille des flux RSS et des pages carrières, filtre les offres de stage et d'alternance selon vos mots-clés, puis envoie chaque nouvelle offre dans un salon Discord. Le projet est gratuit et peut s’exécuter avec GitHub Actions : aucun serveur à héberger.

## Interface locale StageVigie

L’interface est gratuite, sans compte, sans base de données et sans service payant. Le dépôt et sa ligne de commande d’origine restent compatibles.

### Démarrer en une étape

Télécharge et décompresse le dépôt, avec Python 3.10 ou plus récent déjà installé.

- **Windows :** double-clique sur `Lancer_StageVigie.cmd`.
- **macOS / Linux :** ouvre le dossier dans un terminal et lance `python3 launch.py`.

Au premier lancement, le script demande ton accord avant de créer `.venv` et d’installer les dépendances gratuites. Ensuite, il ouvre StageVigie sans réinstaller les dépendances tant que leur configuration n’a pas changé. Aucun scan ni envoi automatique. Si une dépendance est cassée, lance `python launch.py --repair` (ou `python3` sur macOS/Linux) pour proposer une réinstallation ; `--setup-only` prépare sans ouvrir l’application.

Le lancement manuel d’origine reste disponible pour les utilisateurs avancés :

**Windows (PowerShell ou Invite de commandes)**
```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m src.stagevigie
```

**macOS / Linux**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m src.stagevigie
```

Le navigateur s’ouvre sur **http://127.0.0.1:8765**. Si nécessaire, ouvre cette adresse manuellement (option `--no-browser`). Ctrl+C arrête le serveur. Si le port est occupé, indique `--port 8766` ; garde toujours la même adresse/port pour retrouver ton suivi local.

1. Explore la **Démo sans réseau** (annonces fictives, aucune action de suivi).
2. Dans **Sources & filtres**, ajoute tes propres flux RSS/Atom ou pages carrières statiques et leurs sélecteurs CSS. Aucun site n’est contacté lors de la configuration.
3. Clique explicitement sur **Tester** pour une source ou **Rechercher les offres** pour toutes. StageVigie retourne un aperçu filtré/dédoublonné avec le statut de chaque source. Une recherche de test affiche clairement les résultats de cette seule source. Une erreur de requête indique que les résultats éventuellement conservés sont antérieurs.
4. Filtre les offres et marque-les en **Favori**, **À revoir**, **Candidature envoyée** ou **Écartée**. Clique à nouveau sur le statut actif pour le retirer. Les résultats sont affichés par pages de 30, avec le nombre total correspondant aux filtres. Le suivi (maximum 500 offres) reste dans le stockage de ce navigateur, même après rechargement. Il ne survit pas à la suppression du stockage, au changement de port/profil, ni nécessairement au mode privé. Les offres conservées peuvent être périmées.
5. Exporte `config.json` pour retrouver tes sources et tes critères plus tard ou les utiliser avec la CLI. Tu peux aussi cliquer sur **Enregistrer sur cet appareil** pour restaurer volontairement une copie de tes sources publiques et critères au prochain lancement, sans recherche automatique. Les URL avec paramètres, fragments, identifiants ou chemins d’authentification ne peuvent pas être enregistrées dans cette copie ; les modifications ne sont jamais sauvegardées automatiquement. **Oublier la copie locale** l’efface, sans toucher au suivi des offres ni à l’onglet actuel. Les webhooks ne sont ni stockés ni exportés par l’interface.

**Confidentialité et limites.** Le serveur écoute exclusivement sur 127.0.0.1, vérifie l’origine et le jeton de session, ne fournit pas de lecture arbitraire de fichiers, et n’envoie **jamais** de notifications Discord. La recherche ne modifie pas `data/seen_offers.json`. Les sources publiques sont interrogées sans proxy ni authentification ; les adresses privées/locales et redirections vers elles sont bloquées. N’utilise que des pages et des flux publics autorisés, sans token ni données personnelles dans les URL. Limites MVP : 8 sources, 2 Mio par source, aperçu de 250 offres, 40 mots-clés par champ (200 caractères chacun), délai cible global d’environ 35–45 secondes (la résolution DNS dépend du système). Les pages seulement rendues en JavaScript ou les réponses compressées malgré la demande de contenu non compressé ne sont pas prises en charge.

**Discord reste facultatif.** L’écran « Alertes Discord » explique comment configurer son propre webhook via un secret GitHub ; le bouton de recherche local ne l’active pas. Avant de configurer GitHub Actions, vérifie tes sources en local. N’ajoute pas de configuration contenant des informations personnelles à un dépôt public.

## Déploiement par fork en 3 étapes

1. **Forkez ce dépôt**, puis créez un webhook Discord dans les paramètres du salon (`Modifier le salon` → `Intégrations` → `Webhooks`). Dans votre fork, ouvrez `Settings` → `Secrets and variables` → `Actions` et ajoutez un secret nommé `DISCORD_WEBHOOK_URL` contenant l'URL du webhook. Ne publiez jamais cette URL dans le dépôt.

2. **Configurez les sources et les filtres** en modifiant `config.example.json`. Les URL `example.com` fournies sont des exemples inactifs et seront refusées. Choisissez de vrais flux autorisés. Ajoutez des sources RSS sous la forme `{"name": "Nom", "url": "https://…", "type": "rss"}` ou des pages carrières sous la forme `{"name": "Nom", "url": "https://…", "type": "html", "link_selector": "a.job-offer"}`. Le sélecteur CSS doit correspondre aux liens des offres, pas au menu de navigation ; celui du fichier exemple est également fictif. Vous pouvez ajouter `"empty_selector": ".no-offers"` si la page possède un marqueur explicite de liste vide. Respectez les conditions de réutilisation de chaque source. Ajustez `include_keywords` et `exclude_keywords` : la recherche n'est pas sensible à la casse. Une offre est retenue si son titre ou sa description contient au moins un mot-clé inclus, et aucun mot-clé exclu. Gardez au moins une source et un mot-clé inclus.

3. **Activez GitHub Actions** dans l'onglet `Actions` de votre fork. Lancez `Radar à Stages` une première fois avec `Run workflow` pour vérifier la configuration. Ensuite, le scan se lance automatiquement toutes les 6 heures. Les offres envoyées sont enregistrées dans `data/seen_offers.json` et ce fichier est commité automatiquement pour éviter les doublons lors des prochains scans.

## Exécution locale (facultatif)

```bash
python -m venv .venv
source .venv/bin/activate  # Windows : .venv\Scripts\activate
python -m pip install -r requirements.txt
cp config.example.json config.json
```

Renseignez `webhook_url` dans `config.json` avec l’URL HTTPS de Discord, puis lancez :

```bash
python src/main.py
```

Pour utiliser un autre fichier de configuration, passez `--config chemin/vers/config.json`. La variable d'environnement `DISCORD_WEBHOOK_URL`, si définie, remplace le webhook du fichier de configuration.

Après avoir remplacé les exemples par de vraies sources, vérifiez les sources et les filtres sans renseigner de webhook, sans envoyer de message et sans modifier l’historique : `python src/main.py --config config.example.json --dry-run`. Le journal distingue le nombre de sources analysées, les échecs et les nouvelles offres ; vérifiez aussi la présence d’offres réelles avant d’activer l’automatisation. L’exécution planifiée normale exige toujours un secret `DISCORD_WEBHOOK_URL` valide dans les paramètres Actions du dépôt.

## Sources et limites

- Les sources sont téléchargées avec un délai d'attente réseau et une limite de 10 Mio pour la réponse finale. Les flux RSS sont analysés avec `feedparser`. Seuls les liens HTTP(S) sont retenus.
- Les pages `html` sont analysées avec BeautifulSoup ; seuls les liens sélectionnés par `link_selector` sont considérés. Si aucun lien valide et aucun marqueur `empty_selector` n’est trouvé, la source est en échec plutôt que supposée vide. Vérifiez que la page fournit des liens directs accessibles sans JavaScript.
- Les sources injoignables ou mal formées sont signalées, sans empêcher les autres sources de fonctionner. Un scan quitte avec un code non nul si au moins une source échoue (y compris en simulation) ; les offres des sources saines envoyées et confirmées restent enregistrées. Un flux RSS/Atom valide mais vide, ou une liste HTML explicitement vide, n’est pas un échec.
- Discord accepte au plus 10 embeds et 6 000 caractères de texte cumulés par requête ; les notifications sont envoyées par lots. Le webhook demande une confirmation explicite de Discord (wait=true) ; seules les offres confirmées sont marquées comme vues. Une réponse HTTP 204 sans confirmation est traitée comme un échec.

## Développement

Python 3.10 ou plus récent est recommandé. Dépendances : `requests`, `feedparser` et `beautifulsoup4`. Le projet est distribué sous licence MIT (voir [`LICENSE`](LICENSE)).

Exécutez les tests locaux sans contacter les sources ni Discord : `python -m unittest discover -s tests -v`.


Le test réel de l’interface utilise des sources fictives, sans accès externe ni envoi Discord. Il est facultatif pour le développement : installe Playwright et Chromium séparément, lance `python -m tests.browser_stagevigie_fixture` (serveur de fixture sur 127.0.0.1:8767), puis `node tests/browser_stagevigie.cjs`. Définis `CHROMIUM_PATH` si ton Chromium est ailleurs ; `STAGEVIGIE_SCREENSHOT_DIR` permet de choisir le dossier des captures.

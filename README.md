# Radar à Stages

Radar à Stages surveille des flux RSS et des pages carrières, filtre les offres de stage et d'alternance selon vos mots-clés, puis envoie chaque nouvelle offre dans un salon Discord. Le projet est gratuit et s'exécute avec GitHub Actions : aucun serveur à héberger.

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

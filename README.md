# Radar à Stages

Radar à Stages surveille des flux RSS et des pages carrières, filtre les offres de stage et d'alternance selon vos mots-clés, puis envoie chaque nouvelle offre dans un salon Discord. Le projet est gratuit et s'exécute avec GitHub Actions : aucun serveur à héberger.

## Déploiement par fork en 3 étapes

1. **Forkez ce dépôt**, puis créez un webhook Discord dans les paramètres du salon (`Modifier le salon` → `Intégrations` → `Webhooks`). Dans votre fork, ouvrez `Settings` → `Secrets and variables` → `Actions` et ajoutez un secret nommé `DISCORD_WEBHOOK_URL` contenant l'URL du webhook. Ne publiez jamais cette URL dans le dépôt.

2. **Configurez les sources et les filtres** en modifiant `config.example.json`. Ajoutez des sources RSS sous la forme `{"name": "Nom", "url": "https://…", "type": "rss"}` ou des pages carrières sous la forme `{"name": "Nom", "url": "https://…", "type": "html"}`. La lecture HTML utilise BeautifulSoup pour extraire les liens de la page. Ajustez `include_keywords` et `exclude_keywords` : la recherche n'est pas sensible à la casse. Une offre est retenue si son titre ou sa description contient au moins un mot-clé inclus, et aucun mot-clé exclu. Gardez au moins une source et un mot-clé inclus.

3. **Activez GitHub Actions** dans l'onglet `Actions` de votre fork. Lancez `Radar à Stages` une première fois avec `Run workflow` pour vérifier la configuration. Ensuite, le scan se lance automatiquement toutes les 6 heures. Les offres envoyées sont enregistrées dans `data/seen_offers.json` et ce fichier est commité automatiquement pour éviter les doublons lors des prochains scans.

## Exécution locale (facultatif)

```bash
python -m venv .venv
source .venv/bin/activate  # Windows : .venv\Scripts\activate
python -m pip install -r requirements.txt
cp config.example.json config.json
```

Renseignez `webhook_url` dans `config.json`, puis lancez :

```bash
python src/main.py
```

Pour utiliser un autre fichier de configuration, passez `--config chemin/vers/config.json`. La variable d'environnement `DISCORD_WEBHOOK_URL`, si définie, remplace le webhook du fichier de configuration.

## Sources et limites

- Les flux RSS sont analysés avec `feedparser` après téléchargement avec un délai d'attente réseau.
- Les pages `html` sont analysées avec BeautifulSoup ; seules les balises de lien (`<a href=...>`) sont considérées comme des offres. Vérifiez que la page fournit des liens directs et accessibles sans JavaScript.
- Les sources injoignables ou mal formées sont signalées et ignorées, sans empêcher les autres sources de fonctionner.
- Discord accepte au plus 10 embeds par requête ; les notifications sont envoyées par lots. Les offres ne sont marquées comme vues qu'après confirmation de Discord.

## Développement

Python 3.10 ou plus récent est recommandé. Dépendances : `requests`, `feedparser` et `beautifulsoup4`. Le projet est distribué sous licence MIT (voir [`LICENSE`](LICENSE)).

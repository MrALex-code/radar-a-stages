# Radar à Stages V2

Recherchez des stages et alternances en France, puis suivez vos candidatures sur votre ordinateur. Le catalogue initial réunit 96 flux publics provenant de SmartRecruiters, Greenhouse, Lever et Ashby. Une source peut avoir des emplois en France sans proposer de stage aujourd’hui.

## Démarrer sous Windows

1. Installez Python 3.12 avec le lanceur Windows. Téléchargez le ZIP du dépôt, extrayez-le puis double-cliquez sur **Radar.bat**. Le premier lancement installe les dépendances dans .venv.
2. Choisissez vos critères dans la barre latérale. Cliquez sur **Rechercher**. La première lecture de tous les flux peut prendre quelques minutes. Aucun message Discord ne part de cette interface.
3. Cliquez sur **Ajouter au suivi**. Dans **Mes candidatures**, indiquez votre étape, vos notes et vos relances. Sauvegardez une copie via **Exporter mon suivi** avant de déplacer le dossier.
4. Cliquez sur **Vérifier les liens** pour repérer les annonces fermées. Un code 404 ou 410, une date dépassée ou une mention de clôture signale une expiration probable. Un lien redirigé ou indisponible reste à vérifier. Une page accessible ne garantit pas que le recrutement continue.

Pour lancer manuellement depuis le dossier du projet :

```bash
python -m pip install -r requirements-ui.txt
python -m streamlit run dashboard.py --server.address localhost
```

Le dossier local .radar contient les réglages et le suivi en clair. Il est ignoré par Git. Gardez-le privé. Le bouton Postuler ouvre l’annonce de l’employeur, sans envoyer de candidature.

## Affiner une recherche

- **Contrats** : stage ou alternance, déduits du titre et du type de contrat indiqué par l’employeur. Les exclusions s’appliquent à ces deux champs.
- **Domaines** : séparez les termes par des virgules. Au moins un doit apparaître dans le titre, le contrat ou le descriptif disponible. Les accents et la casse sont ignorés.
- **Lieu** : saisissez une commune ou son code INSEE en cas d’homonymie. Le rayon est mesuré entre les centres des communes, à vol d’oiseau. Le radar télécharge le référentiel de geo.api.gouv.fr uniquement si ce filtre est activé. Les lieux multiples ou ambigus peuvent être mal reconnus.
- **Diplômes et durée** : indiquez les formulations acceptées, par exemple `BTS, bac+2`. La durée est extraite des mentions en mois. Les équivalences ne sont pas déduites. Cochez **Exiger les informations demandées** pour écarter les offres dont la distance, le diplôme ou la durée sont inconnus.
- **Score** : le contrat vaut 40 points, les domaines 25 au prorata des termes trouvés, le lieu 15, le diplôme et la durée 10 chacun. Les critères non demandés obtiennent tous leurs points. Les critères demandés et clairement incompatibles éliminent l’offre. Les informations inconnues perdent leurs points. À score égal, les offres les plus récentes passent en premier. Sans filtre, les offres retenues ont toutes 100. Ce score ne prédit pas vos chances de recrutement.

## Programmer Discord sur GitHub

1. Dans **Sources et Discord**, choisissez Résumé, Alertes, Les deux ou Désactivé. Exportez **profil.json** et remplacez le fichier du même nom à la racine du dépôt sur la branche principale. Si le dépôt est public, les critères le seront aussi. Les notes ne figurent pas dans cet export.
2. Dans Settings → Secrets and variables → Actions, ajoutez le secret DISCORD_WEBHOOK_URL. Ne le copiez jamais dans les fichiers du dépôt.
3. Activez Actions et autorisez le workflow à écrire son historique dans data/seen_offers.json. Le lancement manuel et les passages programmés toutes les six heures utilisent ce profil et peuvent envoyer de vrais messages.

Le résumé par défaut montre les cinq meilleurs résultats au premier scan réussi de la journée, heure de Paris. Les offres peuvent revenir dans le résumé. Les alertes présentent uniquement les liens inédits, avec un plafond configurable par passage. En mode combiné, les offres déjà présentées dans le résumé ne déclenchent pas une deuxième alerte. L’historique conserve les empreintes des liens envoyés et la date du dernier résumé.

## Sources et vérifications

Le catalogue sources.json indique le connecteur, le nom et l’URL. Les flux SmartRecruiters sont limités à la première page de 100 postes par employeur et ne contiennent généralement pas le descriptif complet. Les lieux Greenhouse et Ashby sont filtrés par texte. La couverture reste partielle. Les sources qui échouent sont signalées. Un échec total interrompt le scan.

Pour ajouter un flux RSS ou une page HTML, utilisez le champ extra de profil.json, par exemple `[{"name":"Mon école","type":"rss","url":"https://exemple.fr/stages.xml"}]`. Les pages HTML doivent fournir des liens sans JavaScript. Leurs titres doivent indiquer le contrat. Les réglages locaux prennent priorité sur profil.json dans le tableau de bord. Le moteur historique reste utilisable avec `python src/main.py --config config.example.json --dry-run`.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m src.v2
```

La dernière commande est une prévisualisation sans envoi. Pour charger un autre fichier, ajoutez --profile chemin.json. Seule l’option --send autorise l’envoi V2. Licence MIT.

# Analyse des risques d'une API de données judiciaires : le cas de Judilibre
Introduction

Ce projet étudie les risques liés à l'utilisation d'une API de données judiciaires, en prenant pour cas d'étude Judilibre, l'API de la Cour de cassation qui donne accès aux décisions de justice en open data. Elle est exposée via la plateforme PISTE et renvoie ses réponses au format JSON.

Les décisions de justice sont des textes longs, semi-structurés et pseudonymisés, accompagnés de métadonnées (juridiction, chambre, date, numéro de pourvoi, solution). Ces caractéristiques rendent leur collecte et leur exploitation sensibles : une donnée incomplète, mal formatée ou dupliquée peut fausser une analyse juridique ou statistique.

Parmi les risques classiques d'une chaîne d'intégration de données (pertes et doublons, qualité et format, retards et pannes, faible traçabilité), nous avons retenu deux risques complémentaires :

Format / Qualité de données : champs manquants ou nuls, hétérogénéité des métadonnées, problèmes d'encodage, incohérences de dates, limites de la pseudonymisation.
Perte / Déduplication de données : décisions manquantes lors de la pagination ou de l'export, doublons, gestion des mises à jour et des versions successives d'une même décision.

Ces deux risques sont étroitement liés : une mauvaise qualité des données complique l'identification des doublons, et une collecte incomplète limite toute mesure fiable de la qualité.

L'objectif est de identifier, mesurer et proposer des mesures de réduction de ces risques à partir d'un échantillon de données collectées via l'API (taux de champs vides, taux de doublons, complétude de la collecte).

# Pipeline JUDILIBRE → Excel de KPI (UE12 – Qualité, intégrité et disponibilité des données)

Traitement de données automatisé, orchestré avec **Apache Airflow** :

```
API JUDILIBRE (Cour de cassation, via PISTE)
        │
        ▼
  extract ──► validate_quality ──► deduplicate_and_transform ──► build_excel_and_notify
  (brut        (schéma pydantic,     (dédoublonnage sur id,        (contrôles d'intégrité,
  horodaté)    quarantaine)          nettoyage, historique)        Excel 1 onglet « kpis », mail)
```

Le fichier Excel reçu par mail contient **un seul onglet, `kpis`** : les indicateurs demandés
(total, par juridiction, par chambre) + les indicateurs de preuve des risques choisis.

**Risques sécurisés** : A — perte / déduplication · B — format / qualité · fuite de données (partie SSI).
Explications détaillées : [`docs/NOTE_FONCTIONNEMENT.md`](docs/NOTE_FONCTIONNEMENT.md).

---

## 1. Installation rapide (sans Airflow, sans compte PISTE) — 2 minutes

Prérequis : Python 3.11 ou 3.12.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # Windows : copy .env.example .env
python run_pipeline.py --reset --no-mail               # 1er run sur le jeu de test fictif
```

Résultat : `output/judilibre_kpis.xlsx` (Excel), `output/quarantine/rejets_<run_id>.csv`
(lignes rejetées), et un résumé des indicateurs dans le terminal. Les tests : `pytest` (50 tests).

## 2. Avec Airflow

### Option A — comme au TP3 (virtualenv)
```bash
python3.12 -m venv .venvAirflow && source .venvAirflow/bin/activate
pip install -r requirements_airflow.txt
cp .env.example .env
export AIRFLOW_HOME=$(pwd)/airflow_home
export AIRFLOW__CORE__DAGS_FOLDER=$(pwd)/dags
export AIRFLOW__CORE__LOAD_EXAMPLES=false
airflow db migrate

airflow dags test judilibre_pipeline 2026-12-09                                   # run de base
airflow dags test judilibre_pipeline 2026-12-09 --conf '{"scenario": "doublons"}' # run avec un scénario
airflow standalone      # interface web http://localhost:8080 (mot de passe affiché au démarrage)
```
Dans l'interface : DAG `judilibre_pipeline` → ▶ *Trigger DAG w/ config* → `{"scenario": "doublons"}`.

### Option B — Docker (Airflow + MailHog, en une commande)
```bash
cp .env.example .env
mkdir -p data output && chmod -R 777 data output     # Linux uniquement (droits d'écriture du conteneur)
docker compose up
```
* Airflow : http://localhost:8080 (identifiants : `docker compose logs airflow | grep -i password`)
* MailHog (boîte mail de test, on y voit le mail + l'Excel) : http://localhost:8025

## 3. Configuration (`.env`)

Tous les paramètres et **tous les secrets** sont dans `.env` (jamais dans le code, jamais dans Git :
`.env` est dans le `.gitignore`). Voir `.env.example`, principaux paramètres :

| Variable | Rôle |
|---|---|
| `SOURCE_MODE` | `mock` (jeu de test fictif, par défaut) ou `api` (vraie API JUDILIBRE) |
| `PISTE_ENV`, `PISTE_CLIENT_ID`, `PISTE_CLIENT_SECRET` | accès PISTE (mode `api` uniquement) |
| `MAIL_TO` / `MAIL_ALLOWED_RECIPIENTS` | destinataire(s) du rapport / **liste blanche** (aucun envoi hors liste) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_STARTTLS`, `SMTP_USER`, `SMTP_PASSWORD` | serveur de mail (MailHog par défaut) |
| `REJECT_RATE_THRESHOLD` | seuil d'alerte du taux de rejet (10 % par défaut) |
| `PIPELINE_SCHEDULE` | `@daily` (défaut) ou `@monthly` |

> **Mettre votre adresse** dans `MAIL_TO` **et** `MAIL_ALLOWED_RECIPIENTS` (sinon le mail est bloqué, volontairement).

### Utiliser la vraie API JUDILIBRE
1. Créer un compte et une application sur PISTE, y activer l'API **JUDILIBRE** (bac à sable ou production).
2. Renseigner dans `.env` : `SOURCE_MODE=api`, `PISTE_ENV=sandbox`, `PISTE_CLIENT_ID=<votre_client_id>`,
   `PISTE_CLIENT_SECRET=<votre_secret>`.
3. `python run_pipeline.py --mode api --no-mail` (ou lancer le DAG).

## 4. Rejouer les scénarios de la démo

Chaque scénario s'applique au **jeu de test** (12 décisions valides). Les lignes « injectées » sont dans
`data/mock/scenarios/*.json` (on peut les modifier ou en ajouter). `--reset` repart d'un historique vide.

| # | Scénario | Commande | Résultat attendu |
|---|---|---|---|
| 0 | Run normal | `python run_pipeline.py --reset --no-mail` | 12 lues, 0 rejet, 0 doublon, 12 décisions, bilan **OK** |
| A | **Risque A — doublons** (3 injectés) | `python run_pipeline.py --reset --no-mail --scenario doublons` | 15 lues, **doublons_ignores = 3**, 12 en sortie, **ecart_integrite = 0**, `ids_uniques_en_sortie = lignes_finales = 12` |
| B | **Risque B — données invalides** (7 injectées) | `python run_pipeline.py --reset --no-mail --scenario format_invalide` | 19 lues, **lignes_rejetees = 7**, 12 valides, pipeline **non interrompu**, rejets dans `output/quarantine/`, `lignes_invalides_en_sortie = 0`, taux de rejet 36,8 % ⇒ **ALERTE** |
| A+B | Les deux | `… --scenario mixte` | 22 lues, 3 doublons, 7 rejetées, 12 en sortie |
| A′ | Aucune perte d'historique | après 0 : `python run_pipeline.py --no-mail --scenario mise_a_jour` | lot de 3 lignes : 1 nouvelle, 1 mise à jour, 1 inchangée, **13 en sortie, ids_historiques_perdus = 0** |
| A″ | Relance / ancien lot rejoué | relancer `--scenario base` | 0 nouvelle, 11 inchangées, **1 version obsolète ignorée** : on ne régresse pas |
| F | **Fuite de données** | `python scripts/demo_fuite_donnees.py` | faux secret planté → détecté (valeur jamais affichée) → KPI `secrets_detectes_dans_depot = 1` ⇒ **ALERTE** |
| F′ | Mail vers un destinataire non autorisé | `MAIL_TO=pirate@evil.com python run_pipeline.py` | **mail bloqué** (liste blanche) |

Avec Airflow, ajouter `--conf '{"scenario": "<nom>"}'` à `airflow dags test` (ou utiliser *Trigger w/ config*).
Pour le mail en démo locale : lancer MailHog (`docker compose up mailhog`) puis retirer `--no-mail`.

## 5. Où regarder les résultats

| Fichier | Contenu |
|---|---|
| `output/judilibre_kpis.xlsx` | **le rapport** : onglet unique `kpis` (statuts colorés OK / ALERTE / ERREUR) |
| `output/quarantine/rejets_<run_id>.csv` | lignes rejetées : `id`, `champ_en_erreur`, `motif_erreur`, `payload_brut`, `run_id`, `date_rejet` |
| `data/history/decisions_history.parquet` | jeu consolidé (une ligne par décision, colonnes : id, numero_pourvoi, date_decision, juridiction, chambre, solution, themes, extrait_ou_texte, run_id, date_traitement, statut) |
| `data/raw/judilibre_raw_<run_id>.json` | brut de l'API sauvegardé à chaque run |

Inspecter le jeu consolidé : `python -c "import pandas as pd; print(pd.read_parquet('data/history/decisions_history.parquet').head())"`

## 6. Arborescence

```
dags/judilibre_dag.py        DAG Airflow (4 tâches)
dags/utils/                  extract.py · judilibre_client.py · validate.py · transform.py
                             report.py · notify.py · security.py · pipeline.py · config.py …
run_pipeline.py              lance toute la chaîne sans Airflow (démo, debug)
scripts/                     scan_secrets.py · demo_fuite_donnees.py · hook Git pre-commit
data/mock/                   jeu de test fictif + scénarios injectables
tests/                       50 tests (validation, déduplication, scénarios de bout en bout, sécurité, mail)
docs/NOTE_FONCTIONNEMENT.md  note explicative
```

## 7. Sécurité (fuite de données)

* Secrets uniquement en variables d'environnement (`.env` ignoré par Git, `.env.example` sans valeur).
* `python scripts/scan_secrets.py` : scan du dépôt (code retour 1 si secret détecté) ;
  `sh scripts/install_git_hook.sh` : refuse automatiquement tout commit contenant un secret.
* Logs : les valeurs des secrets et les jetons Bearer sont masqués (`***`) avant écriture.
* Mail : destinataires restreints à une liste blanche, SMTP chiffré obligatoire (STARTTLS/SSL) sauf serveur de test local.
* Principe de minimisation : seul l'Excel de KPI est envoyé par mail (pas les données ligne à ligne, pas la quarantaine).
## Documentation pour comprendre le projet

- `docs/GUIDE_LECTURE_CODE.md` : rôle des fichiers Python, circulation des données et repères pour lire le code.
- `docs/NOTE_FONCTIONNEMENT.md` : fonctionnement détaillé, risques, indicateurs et démonstrations.
- `docs/GUIDE_DEMARRAGE_EQUIPE.md` : installation et lancement pour les membres du groupe.


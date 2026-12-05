# Guide de lecture du code — JUDILIBRE Pipeline

Ce document accompagne le code existant. Il explique où chercher une fonctionnalité et dans quel ordre lire les fichiers. **Il ne modifie pas les traitements du pipeline.**

## 1. Vue d'ensemble

Le projet suit une chaîne de traitement de données (ETL) :

1. **Extraire** les décisions depuis JUDILIBRE (API PISTE) ou depuis un jeu de données de démonstration.
2. **Valider** chaque décision selon les règles attendues. Les lignes non conformes sont mises en quarantaine.
3. **Transformer** les données valides : nettoyage, dédoublonnage et rapprochement avec l'historique.
4. **Produire et notifier** : calcul des KPI, contrôles d'intégrité et de sécurité, création de l'Excel, puis envoi éventuel du mail.

Airflow planifie les tâches. La commande `run_pipeline.py` permet de lancer le même traitement sans démarrer Airflow. La logique métier est partagée dans `dags/utils/`.

## 2. Où se trouve chaque fonctionnalité ?

| Fichier | Responsabilité | Quand le consulter ? |
|---|---|---|
| `run_pipeline.py` | Point d'entrée en ligne de commande et lecture des options | Pour comprendre comment lancer un scénario ou le mode API |
| `dags/judilibre_dag.py` | Définition du DAG et enchaînement des tâches Airflow | Pour comprendre la planification et les dépendances Airflow |
| `dags/utils/config.py` | Lecture de la configuration et des variables d'environnement | Pour retrouver le nom d'un paramètre ou comprendre `.env` |
| `dags/utils/judilibre_client.py` | Authentification PISTE, appels API et pagination | Pour comprendre la communication avec l'API |
| `dags/utils/extract.py` | Choix de la source et sauvegarde des données brutes | Pour suivre l'étape d'extraction |
| `dags/utils/validate.py` | Schéma de validation, contrôle des lignes et quarantaine | Pour comprendre pourquoi une ligne est acceptée ou rejetée |
| `dags/utils/transform.py` | Nettoyage, dédoublonnage et consolidation de l'historique | Pour suivre les transformations des décisions |
| `dags/utils/io_utils.py` | Fonctions de lecture et d'écriture, notamment atomique | Pour comprendre la sécurisation des fichiers produits |
| `dags/utils/pipeline.py` | Orchestration des étapes, garde-fous et publication | Pour suivre le déroulement complet hors détails techniques |
| `dags/utils/report.py` | Calcul des KPI et création/vérification de l'Excel | Pour comprendre la valeur des indicateurs |
| `dags/utils/security.py` | Contrôles de secrets, SMTP et destinataires | Pour comprendre les contrôles SSI |
| `dags/utils/logging_utils.py` | Configuration des logs et masquage d'informations sensibles | Pour comprendre les messages affichés pendant un run |
| `dags/utils/notify.py` | Envoi du rapport par courriel | Pour suivre la notification finale |
| `tests/` | Tests automatisés des fonctions et du parcours complet | Pour voir les comportements attendus et les cas limites |
| `scripts/` | Outils de contrôle et démonstration SSI | Pour lancer le scan ou la démonstration de fuite |

## 3. Ordre conseillé pour lire le code

Pour une première lecture, ne commencez pas par tous les détails de l'API. Suivez plutôt cet ordre :

1. `README.md` : installation, configuration et commandes.
2. `run_pipeline.py` : comprendre le point de départ.
3. `dags/utils/pipeline.py` : comprendre l'enchaînement global.
4. `extract.py`, `validate.py`, `transform.py` : comprendre les trois premières étapes métier.
5. `report.py`, `security.py`, `notify.py` : comprendre les contrôles et les sorties.
6. `judilibre_dag.py` : voir comment Airflow appelle les mêmes étapes.
7. `tests/` : vérifier les exemples de comportements attendus.

## 4. Comment circulent les données ?

Les fonctions d'orchestration transmettent entre elles un dictionnaire de résultats et de métadonnées (par exemple des chemins de fichiers et des compteurs). Les données détaillées sont conservées dans des fichiers : elles ne sont pas transportées intégralement dans les échanges XCom d'Airflow.

- `data/raw/` : copie brute récupérée à l'extraction.
- `data/staging/` : résultats intermédiaires après validation et consolidation.
- `data/history/` : historique consolidé des décisions.
- `output/` : rapport Excel et fichiers de quarantaine selon la configuration du projet.

Les chemins précis sont pilotés par la configuration du projet. Consultez `config.py` avant de supposer qu'un fichier est toujours enregistré au même endroit.

## 5. Rôle des tests

Les tests servent à vérifier les comportements du code sur des données maîtrisées : validation, doublons, consolidation, contrôles de sécurité, appels API simulés et exécution de bout en bout. Ils ne prouvent pas à eux seuls que les identifiants PISTE fonctionnent sur la vraie API, ni que l'environnement Airflow/Docker de chaque poste est correctement configuré.

Lancer les tests depuis la racine du projet :

```powershell
pytest
```

## 6. Conseils pour contribuer sans casser le pipeline

- Lire la fonction et les tests associés avant de modifier un fichier.
- Faire une modification à la fois, puis lancer les tests concernés et enfin `pytest`.
- Ne pas renommer les colonnes, variables d'environnement, fonctions ou fichiers sans vérifier tous leurs usages.
- Ne jamais écrire de vrais identifiants PISTE, mots de passe ou jetons dans le code, les tests, les captures d'écran ou les logs.
- Garder les identifiants personnels dans le fichier `.env` local, qui ne doit pas être envoyé sur GitHub.
- Ne pas utiliser `--reset` sur un dossier contenant des données que l'on souhaite conserver : cette option réinitialise les données de travail prévues par le projet.
- Avant un commit, vérifier `git status`, le `.gitignore` et lancer le contrôle de secrets documenté dans le README.

## 7. Périmètre de cette documentation

Les commentaires ajoutés dans les fichiers Python indiquent le rôle général de chaque module. Les explications détaillées sont regroupées ici et dans `NOTE_FONCTIONNEMENT.md` afin d'éviter de surcharger le code. Les instructions et exemples de ce guide décrivent le fonctionnement visé par le projet ; les tests et les essais sur l'environnement réel restent nécessaires pour confirmer le comportement sur chaque poste.

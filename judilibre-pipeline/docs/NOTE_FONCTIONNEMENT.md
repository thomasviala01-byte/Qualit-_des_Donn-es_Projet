# Note de fonctionnement — pipeline JUDILIBRE

*À lire avant l'oral : elle explique ce que fait chaque brique, pourquoi, et comment le prouver en démo.*

## 1. En une phrase

Chaque jour (ou mois), Airflow récupère les décisions de la Cour de cassation (API JUDILIBRE via PISTE), les
**contrôle**, les **dédoublonne**, les **fusionne** dans un historique, puis envoie par mail **un Excel à un onglet**
qui contient les KPI demandés et les indicateurs qui *prouvent* que les risques sont maîtrisés.

## 2. Les 4 tâches du DAG (`dags/judilibre_dag.py`)

| Tâche | Code | Ce qu'elle fait | Sortie |
|---|---|---|---|
| `extract` | `utils/extract.py`, `utils/judilibre_client.py` | Appelle l'API (jeton OAuth2, timeouts, retries, pagination) **ou** lit le jeu de test ; sauvegarde le **brut** avant toute transformation | `data/raw/judilibre_raw_<run_id>.json` |
| `validate_quality` | `utils/validate.py` | Valide **chaque ligne** avec un schéma `pydantic`. Valide → suite. Invalide → **quarantaine** avec champ, motif, ligne brute | `data/staging/valid_<run_id>.json`, `output/quarantine/rejets_<run_id>.csv` |
| `deduplicate_and_transform` | `utils/transform.py` | Une seule ligne par `id` (la plus récente), nettoyage (sauts de ligne, texte tronqué à 2000 caractères, thèmes aplatis `a;b;c`), fusion avec l'historique (nouvelle / mise à jour / inchangée / obsolète) | `data/staging/consolidated_<run_id>.parquet` |
| `build_excel_and_notify` | `utils/pipeline.py`, `report.py`, `notify.py`, `security.py` | Contrôles de sécurité → calcul des KPI → **garde-fou d'intégrité** → publication atomique (historique puis Excel) → mail | `output/judilibre_kpis.xlsx` + mail |

Les 4 tâches s'enchaînent en passant un petit dictionnaire (XCom) : chemins des fichiers + compteurs.
Les **données** circulent par fichiers, pas par XCom.

## 3. L'Excel : un seul onglet `kpis`

De haut en bas : informations du run (run_id, date, source, scénario, durée, **bilan global**) →
**indicateurs demandés** (nombre total de décisions, par juridiction, par chambre) → tableau **Risque A** →
tableau **Risque B** → tableau **Fuite de données**. Chaque ligne d'indicateur a une valeur, un attendu/seuil et
un statut coloré : `OK` (vert), `ALERTE` (orange), `ERREUR` (rouge). Le bilan global prend le pire statut.

> Écart avec le compte rendu : les onglets `decisions` et `resume_run` ont disparu. Les compteurs de `resume_run`
> sont dans les tableaux de risques ; les données ligne à ligne restent dans `data/history/decisions_history.parquet`.

## 4. Les risques, un par un

### Risque A — Perte / déduplication
| Mécanisme | Où | Preuve (KPI) |
|---|---|---|
| `id` = clé unique ; doublons d'un même lot écartés (version la plus récente gardée) | `transform.deduplicate` | `doublons_ignores`, `taux_doublons` |
| **Bilan d'intégrité** : lues = valides uniques + doublons + rejetées | `report.build_kpis` | `ecart_integrite` (doit valoir 0), `bilan_integrite` |
| Historique **fusionné**, jamais écrasé par le lot | `transform.consolidate` | `ids_historiques_perdus` = 0 |
| Un ancien lot rejoué ne remplace pas une version plus récente (`update_date` mémorisée) | `transform.consolidate` | `versions_obsoletes_ignorees` |
| Relance du même run = aucun doublon (run_id déterministe + upsert) | DAG (`ts_nodash`) | `decisions_inchangees` |
| Écriture **atomique** : fichier temporaire puis `os.replace` ; l'ancien fichier reste intact en cas de panne | `io_utils.atomic_write` | `ecriture_atomique` |
| Garde-fou : si l'écart ≠ 0, le run est en **erreur** et **rien n'est publié** | `pipeline.run_build_and_notify` | exception `IntegrityError` |
| Extraction tronquée (trop de pages) **signalée** au lieu d'être silencieuse | `judilibre_client.fetch_all_decisions` | `extraction_complete` |

**Démo** : `python run_pipeline.py --reset --no-mail --scenario doublons` → 15 lignes lues, **3 doublons écartés**,
12 en sortie, écart 0. Pour insister : *« on a injecté 3 doublons, on en voit 3, et une seule occurrence de chaque id en sortie »*.

### Risque B — Format / qualité
| Mécanisme | Où | Preuve (KPI) |
|---|---|---|
| Schéma strict : id non vide, date `AAAA-MM-JJ` valide ni future ni < 1900, juridiction et chambre obligatoires, solution **ou** texte, types contrôlés | `validate.Decision` | `rejets_par_motif`, `rejets_par_champ` |
| Une ligne invalide **ne fait pas planter** le run : quarantaine avec motif + ligne brute | `validate.validate_decisions` | `lignes_rejetees`, fichier `rejets_<run_id>.csv` |
| Alerte si le taux de rejet dépasse 10 % | `report.build_kpis` | `taux_rejet` |
| Le jeu final est **re-validé** avec le même schéma | `report.count_invalid_rows` | `lignes_invalides_en_sortie` = 0, `taux_completude` = 100 % |

**Démo** : `--scenario format_invalide` → 7 lignes invalides (date `date-invalide`, id manquant, juridiction vide,
date future, id de mauvais type, deux erreurs sur la même ligne, ni solution ni texte) → le pipeline va au bout,
les 7 sont dans la quarantaine avec leur motif, aucune n'est dans le jeu final.

### Fuite de données (partie SSI)
| Mesure | Où |
|---|---|
| Aucun secret dans le code : tout en variables d'environnement ; `.env` ignoré par Git ; `.env.example` sans valeur | `config.py`, `.gitignore` |
| Scan du dépôt (valeurs réelles des secrets, motifs `KEY=valeur`, clés privées, jetons Bearer) — **ne révèle jamais la valeur** | `security.py`, `scripts/scan_secrets.py` |
| Hook Git qui **refuse le commit** si un secret est détecté | `scripts/install_git_hook.sh` |
| Secrets et jetons **masqués dans les logs** (y compris dans les tracebacks) | `logging_utils.py` |
| Mail : **liste blanche** de destinataires + SMTP **chiffré** obligatoire (sauf serveur de test local) ; seul l'Excel de KPI est envoyé | `security.py`, `notify.py` |
| Les secrets ne sont jamais affichés si on logue la configuration (`repr=False`) | `config.Settings` |
| KPI `secrets_detectes_dans_depot`, `env_ignore_par_git`, `smtp_chiffre`, `destinataires_non_autorises` | `report.py` |

**Démo** : `python scripts/demo_fuite_donnees.py` (faux secret → détecté → KPI en ALERTE → nettoyage) et
`MAIL_TO=pirate@evil.com python run_pipeline.py` (mail bloqué).

## 5. Robustesse (« tous les jours ou tous les mois »)
* **Fréquence** : `PIPELINE_SCHEDULE` (`@daily` ou `@monthly`), `catchup=False`, `max_active_runs=1`.
* **Réseau/API** : timeouts, retries avec backoff exponentiel (codes 429/5xx, `Retry-After` respecté), jeton renouvelé s'il expire.
* **Airflow** : `retries=2`, `retry_delay`, `execution_timeout`, mail d'alerte en cas d'échec.
* **Relance** : tout est idempotent (rejouer un run ne crée pas de doublon) ; un retry de la dernière tâche après un échec SMTP ne republie rien de faux.

## 6. Lien avec la méthode du cours
| Cours | Réutilisé dans le projet |
|---|---|
| TP1 — `requests`, `raise_for_status`, `.json()`, OAuth2 PISTE (`06_api_piste.py`) | `judilibre_client.py` (même `OAuth2Session` + `TokenExpiredError`), mêmes URL sandbox |
| TP2 — fonctions `extract / transform / load`, `logging` (INFO/DEBUG), `try/except`, `pytest` + fixtures, tests de bout en bout sur jeux de données limites, `assert`, parquet | `utils/` (une fonction par étape), `get_logger`, `tests/` (jeux limites = scénarios), historique en parquet |
| TP3 — `DAG`, `default_args`, `PythonOperator`, `retries`, envoi de mail, `airflow dags test` | `judilibre_dag.py` (mail via `smtplib` pour pouvoir imposer liste blanche et chiffrement) |

## 7. Ce qui a été vérifié, et ce qui ne l'a pas été
* ✅ 50 tests automatisés passent (Python 3.12, avec pandas 2.1.4 / Airflow 2.11.0 comme dans `requirements_airflow.txt`).
* ✅ Le DAG s'importe et s'exécute entièrement avec `airflow dags test` (4 tâches en succès, scénario passé par `--conf`), mail reçu avec l'Excel sur un serveur SMTP de test.
* ⚠️ **Appel à la vraie API JUDILIBRE non testé** (identifiants PISTE et réseau non disponibles ici). Le client reprend le code du TP1 et l'endpoint `/search` ; la pagination et le renouvellement du jeton sont testés avec des simulations. À essayer en bac à sable avant l'oral : `python run_pipeline.py --mode api --no-mail`. Si l'API renvoie les champs sous d'autres noms, adapter la fonction `canonicalize` dans `validate.py` (un seul endroit). Adapter aussi `JUDILIBRE_QUERY` à votre sujet.
* ⚠️ `docker-compose.yml` non exécuté ici (pas de Docker) ; l'option Airflow par virtualenv, elle, a été testée.
* ℹ️ Juridiction et chambre sont conservées telles que renvoyées par l'API (codes, ex. `civ1`) ; une table de libellés peut être ajoutée dans `transform.clean_row`.
* ℹ️ Les données de test sont **fictives** (pas de vraies décisions).

## 8. Suggestion de répartition pour l'oral (10 min, sans slides, chacun intervient)
1. **Membre 1** — pipeline et DAG : montrer Airflow, les 4 tâches, un run normal, l'Excel reçu (≈ 2 min 30).
2. **Membre 2** — risque A : provoquer le scénario `doublons` choisi par l'enseignant, lire le bilan d'intégrité (≈ 2 min 30).
3. **Membre 3** — risque B : scénario `format_invalide`, quarantaine, pipeline non interrompu (≈ 2 min 30).
4. **Membre 4 (SSI)** — fuite de données : `.env`, scan, hook, masquage des logs, liste blanche ; démo du faux secret (≈ 2 min 30).
Chacun répond ensuite aux questions sur « ses » bonnes pratiques de code.

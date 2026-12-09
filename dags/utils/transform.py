"""Tâche 3 — deduplicate_and_transform.

Risque « perte / déduplication » :
  * `id` est la clé unique ;
  * dans un même lot, on garde la version la PLUS RÉCENTE d'un id (update_date, sinon la
    dernière occurrence) et on compte les doublons écartés ;
  * on compare à l'historique : id inconnu = « nouvelle », id connu dont le contenu a
    changé = « mise_a_jour », id connu identique = inchangé (relance sans doublon),
    id connu avec une version plus ANCIENNE que celle de l'historique = ignorée (obsolète) ;
  * l'historique n'est JAMAIS écrasé par le lot : on fusionne (upsert), donc aucune
    décision déjà connue ne disparaît (indicateur ids_historiques_perdus).
"""

# Nettoie les decisions, retire les doublons et fusionne le lot avec l historique.

import json
import re
from datetime import datetime, timezone

import pandas as pd

from utils import config
from utils.io_utils import write_parquet_atomic
from utils.logging_utils import get_logger

logger = get_logger(__name__)

BUSINESS_COLUMNS = ["numero_pourvoi", "date_decision", "juridiction", "chambre", "solution", "themes", "extrait_ou_texte"]
# update_date (date de dernière mise à jour côté source) est conservée dans l'historique pour ne jamais
# remplacer une version récente par une version plus ancienne rejouée par erreur.
OUTPUT_COLUMNS = ["id", *BUSINESS_COLUMNS, "run_id", "date_traitement", "statut", "update_date"]


# ----------------------------------------------------------------------------- #
# Nettoyage                                                                      #
# ----------------------------------------------------------------------------- #
def clean_text(value, max_chars: int) -> str:
    """Supprime sauts de ligne / espaces multiples puis tronque."""
    if not value:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()[:max_chars]


def flatten_themes(themes) -> str:
    """['Contrat', 'Vente'] -> 'Contrat;Vente'."""
    if isinstance(themes, str):
        themes = themes.split(";")
    return ";".join(t.strip() for t in (themes or []) if t and t.strip())


def clean_row(row: dict, max_chars: int) -> dict:
    return {
        "id": row["id"],
        "numero_pourvoi": clean_text(row.get("numero_pourvoi"), 100),
        "date_decision": row["date_decision"],
        "juridiction": clean_text(row["juridiction"], 100),
        "chambre": clean_text(row["chambre"], 100),
        "solution": clean_text(row.get("solution"), 200),
        "themes": flatten_themes(row.get("themes")),
        "extrait_ou_texte": clean_text(row.get("extrait_ou_texte"), max_chars),
        "update_date": row.get("update_date") or "",
    }


# ----------------------------------------------------------------------------- #
# Déduplication                                                                  #
# ----------------------------------------------------------------------------- #
def deduplicate(valid_rows: list) -> tuple:
    """Garde une seule ligne par id (la plus récente). Retourne (lignes_uniques, nb_doublons)."""
    best = {}
    for row in valid_rows:
        rank = (row.get("update_date") or "", row.get("_position", 0))
        current = best.get(row["id"])
        if current is None or rank >= (current.get("update_date") or "", current.get("_position", 0)):
            best[row["id"]] = row
    return list(best.values()), len(valid_rows) - len(best)


# ----------------------------------------------------------------------------- #
# Fusion avec l'historique                                                       #
# ----------------------------------------------------------------------------- #
def empty_history() -> pd.DataFrame:
    return pd.DataFrame({col: pd.Series(dtype="object") for col in OUTPUT_COLUMNS})


def load_history() -> pd.DataFrame:
    path = config.history_path()
    if not path.exists():
        return empty_history()
    return pd.read_parquet(path).fillna("")[OUTPUT_COLUMNS]


def consolidate(history: pd.DataFrame, rows: list, run_id: str, date_traitement: str) -> tuple:
    """Upsert des lignes propres dans l'historique. Retourne (nouvel_historique, compteurs)."""
    known = {r["id"]: r for r in history.to_dict("records")}
    merged = dict(known)
    nouvelles = mises_a_jour = inchangees = obsoletes = 0

    for row in rows:
        old = known.get(row["id"])
        if old is None:
            nouvelles += 1
            statut = "nouvelle"
        elif all(str(old[c]) == str(row[c]) for c in BUSINESS_COLUMNS):
            inchangees += 1
            continue  # identique : on garde la ligne d'historique telle quelle
        elif row["update_date"] and old["update_date"] and row["update_date"] < old["update_date"]:
            obsoletes += 1
            continue  # version plus ancienne que celle déjà connue : on ne régresse pas
        else:
            mises_a_jour += 1
            statut = "mise_a_jour"
        merged[row["id"]] = {**row, "run_id": run_id, "date_traitement": date_traitement, "statut": statut}

    new_history = pd.DataFrame(list(merged.values()), columns=OUTPUT_COLUMNS)
    new_history = new_history.sort_values(["date_decision", "id"], ascending=[False, True]).reset_index(drop=True)

    counters = {
        "nouvelles_decisions": nouvelles,
        "mises_a_jour": mises_a_jour,
        "decisions_inchangees": inchangees,
        "versions_obsoletes_ignorees": obsoletes,
        "lignes_historique_avant": len(history),
        "lignes_finales": len(new_history),
        "ids_uniques_en_sortie": int(new_history["id"].nunique()),
        "ids_historiques_perdus": len(set(known) - set(new_history["id"])),
    }
    return new_history, counters


def deduplicate_and_transform(validate_result: dict) -> dict:
    """Tâche Airflow : dédoublonne, nettoie, fusionne avec l'historique, écrit un fichier de staging.

    Le staging n'est PAS encore l'historique officiel : il n'est publié (os.replace) qu'à la
    dernière tâche, une fois les contrôles d'intégrité passés et l'Excel construit.
    """
    run_id = validate_result["run_id"]
    settings = config.get_settings()
    valid_rows = json.loads(open(validate_result["valid_path"], encoding="utf-8").read())
    logger.info("Démarrage deduplicate_and_transform : %s lignes valides", len(valid_rows))

    unique_rows, doublons = deduplicate(valid_rows)
    if doublons:
        logger.warning("%s doublon(s) sur id écarté(s)", doublons)
    cleaned = [clean_row(r, settings.max_text_chars) for r in unique_rows]

    date_traitement = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new_history, counters = consolidate(load_history(), cleaned, run_id, date_traitement)

    staging_path = config.staging_dir() / f"consolidated_{run_id}.parquet"
    write_parquet_atomic(new_history, staging_path)
    logger.info(
        "Consolidation : %s nouvelle(s), %s mise(s) à jour, %s inchangée(s), %s obsolète(s) ignorée(s) -> %s lignes au total",
        counters["nouvelles_decisions"], counters["mises_a_jour"], counters["decisions_inchangees"],
        counters["versions_obsoletes_ignorees"], counters["lignes_finales"],
    )
    return {
        **validate_result,
        "staging_path": str(staging_path),
        "doublons_ignores": doublons,
        "lignes_valides_uniques": len(unique_rows),
        **counters,
    }

"""Tâche 2 — validate_quality : contrôle strict du schéma (pydantic).

Risque « format / qualité de données » :
  * chaque ligne est validée individuellement ;
  * une ligne invalide ne fait JAMAIS planter le pipeline : elle part en QUARANTAINE
    avec le champ en erreur, le motif et la ligne brute d'origine ;
  * les lignes valides continuent vers la suite.
"""

# Valide les donnees entrantes et isole les lignes non conformes dans la quarantaine.

import json
import re
from collections import Counter
from datetime import date, datetime, timezone
from typing import Optional

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from utils import config
from utils.io_utils import write_csv_atomic, write_json_atomic
from utils.logging_utils import get_logger

logger = get_logger(__name__)

DATE_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REJECT_COLUMNS = ["id", "champ_en_erreur", "motif_erreur", "payload_brut", "run_id", "date_rejet"]


class Decision(BaseModel):
    """Schéma d'une décision (voir tableau « Onglet decisions » du compte rendu)."""

    model_config = ConfigDict(extra="ignore")  # l'API renvoie plein d'autres champs : on les ignore

    id: str
    numero_pourvoi: Optional[str] = None
    date_decision: date
    juridiction: str
    chambre: str
    solution: Optional[str] = None
    themes: list = Field(default_factory=list)
    extrait_ou_texte: Optional[str] = None
    update_date: Optional[str] = None   # sert uniquement à choisir la version la plus récente

    # ---- champs obligatoires -------------------------------------------------
    @field_validator("id", mode="before")
    @classmethod
    def _check_id(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError("id manquant ou vide")
        if not isinstance(v, str):
            raise ValueError(f"type incorrect : id doit être du texte (reçu {type(v).__name__})")
        return v.strip()

    @field_validator("juridiction", "chambre", mode="before")
    @classmethod
    def _check_required_text(cls, v, info):
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError("champ obligatoire vide")
        if not isinstance(v, str):
            raise ValueError(f"type incorrect : {info.field_name} doit être du texte (reçu {type(v).__name__})")
        return v.strip()

    @field_validator("date_decision", mode="before")
    @classmethod
    def _check_date(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError("date manquante")
        if isinstance(v, date) and not isinstance(v, datetime):
            parsed = v
        elif not isinstance(v, str):
            raise ValueError(f"type incorrect : date_decision doit être du texte AAAA-MM-JJ (reçu {type(v).__name__})")
        else:
            text = v.strip()
            try:
                if not DATE_FORMAT.match(text):
                    raise ValueError
                parsed = datetime.strptime(text, "%Y-%m-%d").date()
            except ValueError:
                raise ValueError(f'date invalide : "{v}"') from None
        if parsed > date.today():
            raise ValueError(f'date dans le futur : "{parsed.isoformat()}"')
        minimum = config.get_settings().min_decision_date
        if parsed < minimum:
            raise ValueError(f'date antérieure au {minimum.isoformat()} : "{parsed.isoformat()}"')
        return parsed

    # ---- champs facultatifs --------------------------------------------------
    @field_validator("numero_pourvoi", "solution", "extrait_ou_texte", "update_date", mode="before")
    @classmethod
    def _check_optional_text(cls, v, info):
        if v is None:
            return None
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            v = str(v)
        if not isinstance(v, str):
            raise ValueError(f"type incorrect : {info.field_name} doit être du texte (reçu {type(v).__name__})")
        return v.strip() or None

    @field_validator("themes", mode="before")
    @classmethod
    def _check_themes(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [t.strip() for t in v.split(";") if t.strip()]
        if isinstance(v, list):
            if not all(isinstance(t, str) for t in v):
                raise ValueError("type incorrect : themes doit être une liste de textes")
            return [t.strip() for t in v if t.strip()]
        raise ValueError(f"type incorrect : themes doit être une liste (reçu {type(v).__name__})")

    @model_validator(mode="after")
    def _solution_or_text(self):
        if not self.solution and not self.extrait_ou_texte:
            raise ValueError("solution et texte absents")
        return self


def canonicalize(raw: dict) -> dict:
    """Renomme les champs de l'API JUDILIBRE vers les colonnes du fichier final."""
    return {
        "id": raw.get("id"),
        "numero_pourvoi": raw.get("number", raw.get("numero_pourvoi")),
        "date_decision": raw.get("decision_date", raw.get("date_decision")),
        "juridiction": raw.get("jurisdiction", raw.get("juridiction")),
        "chambre": raw.get("chamber", raw.get("chambre")),
        "solution": raw.get("solution"),
        "themes": raw.get("themes"),
        "extrait_ou_texte": raw.get("text") or raw.get("summary") or raw.get("extrait_ou_texte"),
        "update_date": raw.get("update_date"),
    }


def _errors_of(exc: ValidationError) -> list:
    """Transforme une ValidationError pydantic en liste [(champ, motif)]."""
    errors = []
    for err in exc.errors():
        field = str(err["loc"][0]) if err["loc"] else "solution"
        motif = err["msg"].removeprefix("Value error, ")
        if err["type"] != "value_error":  # erreur native pydantic (ex. type) : on la rend lisible
            motif = f"type incorrect : {motif}"
        errors.append((field, motif))
    return errors


def validate_decisions(raw_rows: list, run_id: str) -> dict:
    """Sépare les lignes valides des rejets. Fonction pure (testable sans fichiers)."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    valid, rejects = [], []
    by_motif, by_champ = Counter(), Counter()
    rows_with_date_error = 0

    for position, raw in enumerate(raw_rows):
        if not isinstance(raw, dict):
            errors, row_id = [("ligne", "type incorrect : la ligne n'est pas un objet JSON")], ""
            rows_with_date_error += 1
        else:
            try:
                decision = Decision.model_validate(canonicalize(raw))
                row = decision.model_dump(mode="json")
                row["_position"] = position
                valid.append(row)
                continue
            except ValidationError as exc:
                errors = _errors_of(exc)
            rid = raw.get("id")
            row_id = rid if isinstance(rid, str) else ""
            if any(champ == "date_decision" for champ, _ in errors):
                rows_with_date_error += 1

        for champ, motif in errors:
            by_champ[champ] += 1
            by_motif[motif.split(" : ")[0]] += 1
        rejects.append(
            {
                "id": row_id,
                "champ_en_erreur": ", ".join(dict.fromkeys(c for c, _ in errors)),
                "motif_erreur": " | ".join(m for _, m in errors),
                "payload_brut": json.dumps(raw, ensure_ascii=False, default=str),
                "run_id": run_id,
                "date_rejet": now,
            }
        )

    return {
        "valid": valid,
        "rejects": rejects,
        "rejets_par_motif": dict(by_motif),
        "rejets_par_champ": dict(by_champ),
        "lignes_date_valide": len(raw_rows) - rows_with_date_error,
    }


def validate_quality(extract_result: dict) -> dict:
    """Tâche Airflow : lit le brut, valide, écrit les valides (staging) et la quarantaine."""
    run_id = extract_result["run_id"]
    raw = json.loads(open(extract_result["raw_path"], encoding="utf-8").read())["results"]
    logger.info("Démarrage validate_quality : %s lignes à contrôler", len(raw))

    out = validate_decisions(raw, run_id)

    valid_path = config.staging_dir() / f"valid_{run_id}.json"
    write_json_atomic(out["valid"], valid_path)

    quarantine_path = config.quarantine_dir() / f"rejets_{run_id}.csv"
    write_csv_atomic(pd.DataFrame(out["rejects"], columns=REJECT_COLUMNS), quarantine_path)

    for rej in out["rejects"]:
        logger.warning("Rejet id=%r champ=%s motif=%s", rej["id"], rej["champ_en_erreur"], rej["motif_erreur"])
    logger.info("Validation terminée : %s valides, %s rejetées (quarantaine : %s)",
                len(out["valid"]), len(out["rejects"]), quarantine_path.name)

    return {
        **extract_result,
        "valid_path": str(valid_path),
        "quarantine_path": str(quarantine_path),
        "lignes_valides": len(out["valid"]),
        "lignes_rejetees": len(out["rejects"]),
        "rejets_par_motif": out["rejets_par_motif"],
        "rejets_par_champ": out["rejets_par_champ"],
        "lignes_date_valide": out["lignes_date_valide"],
    }

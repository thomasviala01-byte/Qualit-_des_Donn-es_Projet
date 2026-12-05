"""Tâche 1 — extract : récupère les décisions (API réelle ou jeu de test) et sauvegarde le brut."""

# Etape d extraction : recupere les decisions depuis l API ou depuis les jeux de test.
# Le resultat brut est conserve pour permettre les controles et la traçabilite.

import json
import re
import time
from datetime import datetime, timezone

from utils import config
from utils.io_utils import write_json_atomic
from utils.logging_utils import get_logger

logger = get_logger(__name__)

SCENARIO_NAME = re.compile(r"^[a-z0-9_]+$")  # évite toute injection de chemin (../../)


def load_mock(scenario: str = "") -> dict:
    """Jeu de test : base.json (+ lignes injectées d'un scénario, pour la démo en direct)."""
    mock = config.mock_dir()
    scenario = (scenario or "base").strip().lower()
    base = json.loads((mock / "base.json").read_text(encoding="utf-8"))["results"]
    if scenario == "base":
        return {"results": base, "total_api": len(base), "complete": True}

    if not SCENARIO_NAME.match(scenario):
        raise ValueError(f"Nom de scénario invalide : {scenario!r}")
    path = mock / "scenarios" / f"{scenario}.json"
    if not path.exists():
        dispo = sorted(p.stem for p in (mock / "scenarios").glob("*.json"))
        raise FileNotFoundError(f"Scénario inconnu {scenario!r}. Disponibles : base, {', '.join(dispo)}")
    extra = json.loads(path.read_text(encoding="utf-8"))
    rows = (base if extra.get("with_base", True) else []) + extra["results"]
    logger.info("Scénario %s : %s ligne(s) injectée(s) (%s)", scenario, len(extra["results"]), extra.get("description", ""))
    return {"results": rows, "total_api": len(rows), "complete": True}


def extract(run_id: str, mode: str = None, scenario: str = None) -> dict:
    settings = config.get_settings()
    mode = (mode or settings.source_mode).lower()
    started = time.time()
    logger.info("Démarrage extract (run_id=%s, mode=%s, scenario=%s)", run_id, mode, scenario or "base")

    if mode == "mock":
        payload = load_mock(scenario)
    elif mode == "api":
        from utils.judilibre_client import JudilibreClient, fetch_all_decisions  # import tardif : pas de réseau en mock
        payload = fetch_all_decisions(JudilibreClient(settings), settings)
    else:
        raise ValueError("SOURCE_MODE doit valoir 'mock' ou 'api'")

    # Sauvegarde du brut AVANT toute transformation : permet de rejouer / auditer le run.
    raw_path = config.raw_dir() / f"judilibre_raw_{run_id}.json"
    write_json_atomic(
        {
            "run_id": run_id,
            "mode": mode,
            "scenario": scenario or "base",
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "total_api": payload["total_api"],
            "extraction_complete": payload["complete"],
            "results": payload["results"],
        },
        raw_path,
    )
    n = len(payload["results"])
    logger.info("Extraction terminée : %s lignes lues, brut sauvegardé dans %s", n, raw_path.name)
    return {
        "run_id": run_id,
        "mode": mode,
        "scenario": scenario or "base",
        "raw_path": str(raw_path),
        "lignes_lues": n,
        "extraction_complete": payload["complete"],
        "started_at": started,
    }

"""Écritures ATOMIQUES (risque « perte de données »).

On n'écrit jamais directement dans le fichier final : on écrit dans un fichier
temporaire du même dossier, puis `os.replace` le substitue d'un seul coup.
Si quelque chose plante pendant l'écriture, l'ancien fichier reste intact.
"""

# Fonctions communes de lecture/ecriture des fichiers, dont la publication atomique.
# Une ecriture atomique evite de remplacer un fichier valide par un fichier partiel.

import json
import os
from pathlib import Path
from typing import Callable

import pandas as pd


def atomic_write(final_path, writer: Callable[[Path], None]) -> Path:
    """Appelle `writer(chemin_temporaire)` puis remplace `final_path` atomiquement."""
    final_path = Path(final_path)
    final_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = final_path.with_name(f".tmp-{os.getpid()}-{final_path.name}")  # garde l'extension (.xlsx, .parquet…)
    try:
        writer(tmp_path)
        os.replace(tmp_path, final_path)   # atomique sur le même système de fichiers
    except BaseException:
        tmp_path.unlink(missing_ok=True)   # on nettoie, l'ancien fichier n'a pas bougé
        raise
    return final_path


def write_json_atomic(data, path) -> Path:
    def _write(tmp: Path):
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return atomic_write(path, _write)


def write_parquet_atomic(df: pd.DataFrame, path) -> Path:
    return atomic_write(path, lambda tmp: df.to_parquet(tmp, index=False))


def write_csv_atomic(df: pd.DataFrame, path) -> Path:
    # ';' + utf-8-sig : s'ouvre correctement dans Excel en français (comme au TP2 : sep=';')
    return atomic_write(path, lambda tmp: df.to_csv(tmp, sep=";", index=False, encoding="utf-8-sig"))

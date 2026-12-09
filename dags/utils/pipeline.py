"""Orchestration logique des 4 tâches (utilisée par le DAG Airflow ET par run_pipeline.py).

Chaque fonction prend le dictionnaire renvoyé par la précédente (c'est ce qu'Airflow
transmet via XCom) et renvoie un dictionnaire enrichi.
"""

# Orchestre la logique metier partagee entre le lancement CLI et le DAG Airflow.
# Chaque etape recoit le resultat de la precedente et transmet ses metadonnees.

import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from utils import config, report, security
from utils.extract import extract
from utils.io_utils import atomic_write, write_parquet_atomic
from utils.logging_utils import get_logger
from utils.notify import send_report
from utils.transform import OUTPUT_COLUMNS, deduplicate_and_transform
from utils.validate import validate_quality

logger = get_logger(__name__)


class IntegrityError(RuntimeError):
    """Levée si le bilan d'intégrité n'est pas à zéro : le run est en erreur, rien n'est publié."""


def run_extract(run_id: str, scenario: str = None, mode: str = None) -> dict:
    return extract(run_id, mode=mode, scenario=scenario)


def run_validate(extract_result: dict) -> dict:
    return validate_quality(extract_result)


def run_transform(validate_result: dict) -> dict:
    return deduplicate_and_transform(validate_result)


def _commit_history(res: dict) -> None:
    """Publie l'historique : staging -> historique (os.replace). Idempotent en cas de retry."""
    staging, history = res["staging_path"], config.history_path()
    if Path(staging).exists():
        df = pd.read_parquet(staging)[OUTPUT_COLUMNS]
        if len(df) != res["lignes_finales"]:
            raise IntegrityError("Le fichier de staging ne contient pas le nombre de lignes attendu")
        write_parquet_atomic(df, history)
        Path(staging).unlink()
        logger.info("Historique publié (%s lignes)", len(df))
    else:  # retry après un échec tardif : l'historique a déjà été publié, on le vérifie
        current = pd.read_parquet(history)
        if len(current) != res["lignes_finales"]:
            raise IntegrityError("Staging absent et historique incohérent : relancer tout le DAG")
        logger.info("Historique déjà publié lors d'une tentative précédente (%s lignes)", len(current))


def run_build_and_notify(transform_result: dict, send_mail: bool = None) -> dict:
    settings = config.get_settings()
    res = transform_result
    logger.info("Démarrage build_excel_and_notify")

    # 1) Contrôles de sécurité (fuite de données)
    findings = security.scan_repo_for_secrets(config.PROJECT_DIR)
    for f in findings:
        logger.error("SECRET POTENTIEL DÉTECTÉ : %s", f)
    sec = {
        "secrets_detectes": len(findings),
        "env_ignore": security.env_file_is_ignored(config.PROJECT_DIR),
        "smtp_chiffre": security.smtp_is_secure(settings.smtp_host, settings.smtp_starttls, settings.smtp_ssl,
                                                  settings.smtp_plaintext_hosts),
        "destinataires_non_autorises": len(security.unauthorized_recipients(settings.mail_to, settings.mail_allowed)),
    }

    # 2) Jeu final (staging si présent, sinon historique déjà publié) + indicateurs
    source = res["staging_path"] if Path(res["staging_path"]).exists() else config.history_path()
    final_df = pd.read_parquet(source)[OUTPUT_COLUMNS].fillna("")
    date_run = datetime.now(timezone.utc).isoformat(timespec="seconds")
    kpis = report.build_kpis(res, final_df, sec, settings, date_run, time.time() - res["started_at"])

    # 3) GARDE-FOUS : si l'intégrité est cassée, on ne publie RIEN (ancien Excel et historique intacts)
    invalides = next(r["valeur"] for r in kpis["risque_b"] if r["indicateur"] == "lignes_invalides_en_sortie")
    if kpis["ecart_integrite"] != 0 or res["ids_historiques_perdus"] != 0 or invalides != 0:
        raise IntegrityError(
            f"Bilan d'intégrité KO (écart={kpis['ecart_integrite']}, ids perdus={res['ids_historiques_perdus']}, "
            f"lignes invalides en sortie={invalides}) : rien n'est publié"
        )

    # 4) Publication : historique puis Excel, chacun par remplacement atomique
    _commit_history(res)
    excel = atomic_write(config.excel_path(), lambda tmp: _write_and_verify(kpis, tmp))
    logger.info("Excel publié : %s (bilan %s)", excel.name, kpis["bilan_global"])

    # 5) Notification
    mail = {"mail_envoye": False, "destinataires": 0}
    if settings.send_mail if send_mail is None else send_mail:
        mail = send_report(excel, kpis, settings)
    else:
        logger.info("Envoi du mail désactivé (SEND_MAIL=false)")

    return {**res, "excel_path": str(excel), "bilan_global": kpis["bilan_global"], "kpis": kpis, **mail}


def _write_and_verify(kpis: dict, tmp_path) -> None:
    report.write_kpis_excel(kpis, tmp_path)
    report.verify_excel(tmp_path, kpis["demandes"]["total"])

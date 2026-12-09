"""DAG Airflow : JUDILIBRE (Cour de cassation) -> Excel de KPI envoyé par mail.

    extract >> validate_quality >> deduplicate_and_transform >> build_excel_and_notify

Même structure que les DAG du TP3 (default_args, PythonOperator, retries), avec :
  * la fréquence (@daily par défaut, @monthly possible) dans le DAG lui-même ;
  * un run_id déterministe (ts_nodash) => une relance du même run ne crée pas de doublons ;
  * un paramètre « scenario » pour rejouer les scénarios de démo depuis l'interface Airflow.

Lancer un run de test en ligne de commande (comme au TP3) :
    airflow dags test judilibre_pipeline 2026-12-09 
Avec un scénario :
    airflow dags test judilibre_pipeline 2026-12-09 --conf '{"scenario": "doublons"}'
"""

# Definition du DAG Airflow : planifie et enchaine les quatre grandes etapes du pipeline.
# La logique metier est deleguee aux fonctions du dossier dags/utils.

import os
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from utils import pipeline

# Adresse(s) pour les alertes d'échec Airflow : lues dans l'environnement, jamais écrites ici.
ALERT_EMAILS = [m.strip() for m in os.getenv("MAIL_TO", "").split(",") if m.strip()]

default_args = {
    "owner": "groupe-ue12",
    "start_date": datetime(2026, 12, 1),
    "retries": 2,                                 # relance automatique en cas d'erreur réseau/API
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "execution_timeout": timedelta(minutes=15),   # aucune tâche ne peut rester bloquée indéfiniment
    "email": ALERT_EMAILS,
    "email_on_failure": bool(ALERT_EMAILS),
    "email_on_retry": False,
}


# --- Wrappers fins : ils lisent le résultat de la tâche précédente via XCom ---------------
def _extract(ts_nodash, params, **_):
    return pipeline.run_extract(run_id=ts_nodash, scenario=params.get("scenario") or None)


def _validate(ti, **_):
    return pipeline.run_validate(ti.xcom_pull(task_ids="extract"))


def _transform(ti, **_):
    return pipeline.run_transform(ti.xcom_pull(task_ids="validate_quality"))


def _build_and_notify(ti, **_):
    result = pipeline.run_build_and_notify(ti.xcom_pull(task_ids="deduplicate_and_transform"))
    result.pop("kpis", None)   # on n'envoie pas tout le détail dans XCom
    return result


with DAG(
    dag_id="judilibre_pipeline",
    default_args=default_args,
    schedule=os.getenv("PIPELINE_SCHEDULE", "@daily"),   # "@monthly" pour une exécution mensuelle
    catchup=False,
    max_active_runs=1,                                    # pas deux runs en parallèle (évite les écritures concurrentes)
    params={"scenario": "base"},                          # base | doublons | format_invalide | mixte | mise_a_jour
    tags=["ue12", "judilibre"],
    doc_md=__doc__,
) as dag:

    extract = PythonOperator(task_id="extract", python_callable=_extract)
    validate_quality = PythonOperator(task_id="validate_quality", python_callable=_validate)
    deduplicate_and_transform = PythonOperator(task_id="deduplicate_and_transform", python_callable=_transform)
    build_excel_and_notify = PythonOperator(task_id="build_excel_and_notify", python_callable=_build_and_notify)

    extract >> validate_quality >> deduplicate_and_transform >> build_excel_and_notify

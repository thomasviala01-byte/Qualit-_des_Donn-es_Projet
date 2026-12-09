# Fixtures pytest partagees par les tests : preparation des donnees et de l environnement.

import pytest


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Chaque test travaille dans un dossier temporaire : aucun effet sur data/ ni output/."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.setenv("SOURCE_MODE", "mock")
    monkeypatch.setenv("SEND_MAIL", "false")
    monkeypatch.setenv("MAIL_TO", "equipe@example.com")
    monkeypatch.setenv("MAIL_ALLOWED_RECIPIENTS", "equipe@example.com")
    for var in ("PISTE_CLIENT_ID", "PISTE_CLIENT_SECRET", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


def run_all(scenario="base", send_mail=False, run_id="20261209T080000"):
    """Enchaîne les 4 tâches comme le DAG."""
    from utils import pipeline
    r = pipeline.run_extract(run_id, scenario=scenario)
    r = pipeline.run_validate(r)
    r = pipeline.run_transform(r)
    return pipeline.run_build_and_notify(r, send_mail=send_mail)

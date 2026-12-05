"""Scénarios de démo de bout en bout : ce sont exactement ceux rejoués devant l'enseignant."""

# Tests de bout en bout du pipeline sur les jeux de donnees de test.

import os

import pandas as pd
import pytest
from openpyxl import load_workbook

from conftest import run_all
from utils import config, pipeline


def kpi(result, name):
    for rows in (result["kpis"]["risque_a"], result["kpis"]["risque_b"], result["kpis"]["fuite"]):
        for r in rows:
            if r["indicateur"] == name:
                return r["valeur"]
    raise KeyError(name)


def test_base_run_propre():
    r = run_all("base")
    assert kpi(r, "lignes_lues") == 12 and kpi(r, "lignes_rejetees") == 0 and kpi(r, "doublons_ignores") == 0
    assert kpi(r, "bilan_integrite") == "OK" and r["bilan_global"] == "OK"
    assert len(pd.read_parquet(config.history_path())) == 12


def test_excel_un_seul_onglet_avec_les_kpi():
    r = run_all("base")
    wb = load_workbook(r["excel_path"])
    assert wb.sheetnames == ["kpis"]
    cells = [c.value for row in wb["kpis"].iter_rows() for c in row if c.value is not None]
    for expected in ("Nombre total de décisions", "Juridiction", "Chambre", "ecart_integrite", "taux_rejet"):
        assert expected in cells


def test_kpi_par_juridiction_et_chambre():
    r = run_all("base")
    d = r["kpis"]["demandes"]
    assert d["total"] == 12
    assert dict(d["par_juridiction"]) == {"cc": 9, "ca": 3}
    assert sum(n for _, n in d["par_chambre"]) == 12


def test_scenario_doublons_risque_A():
    r = run_all("doublons")
    assert kpi(r, "doublons_ignores") == 3
    assert kpi(r, "lignes_finales") == 12 == kpi(r, "ids_uniques_en_sortie")   # une seule occurrence par id
    assert kpi(r, "ecart_integrite") == 0 and kpi(r, "bilan_integrite") == "OK"
    hist = pd.read_parquet(config.history_path())
    assert hist["id"].is_unique
    # la version la plus récente de l'id ...00005 a été conservée
    assert hist.set_index("id").loc["64a1f0c8e5c3b2d1a0000005", "solution"] == "Cassation sans renvoi"


def test_scenario_format_invalide_risque_B():
    r = run_all("format_invalide")
    assert kpi(r, "lignes_rejetees") == 7 and kpi(r, "lignes_valides") == 12
    assert kpi(r, "lignes_invalides_en_sortie") == 0 and kpi(r, "taux_completude") == 1.0
    assert kpi(r, "ecart_integrite") == 0
    assert r["kpis"]["risque_b"][1]["statut"] == "ALERTE"          # taux de rejet > 10 %
    quarantine = pd.read_csv(r["quarantine_path"], sep=";", encoding="utf-8-sig")
    assert len(quarantine) == 7
    assert list(quarantine.columns) == ["id", "champ_en_erreur", "motif_erreur", "payload_brut", "run_id", "date_rejet"]
    hist_ids = set(pd.read_parquet(config.history_path())["id"])
    assert not any(str(i).startswith("bad-") for i in hist_ids)     # aucune ligne invalide dans le jeu final


def test_scenario_mixte():
    r = run_all("mixte")
    assert (kpi(r, "doublons_ignores"), kpi(r, "lignes_rejetees"), kpi(r, "lignes_finales")) == (3, 7, 12)
    assert kpi(r, "ecart_integrite") == 0


def test_relance_sans_doublons_idempotence():
    run_all("base", run_id="20261209T080000")
    r2 = run_all("base", run_id="20261209T080000")            # même run relancé
    assert kpi(r2, "nouvelles_decisions") == 0 and kpi(r2, "decisions_inchangees") == 12
    assert len(pd.read_parquet(config.history_path())) == 12


def test_historique_jamais_perdu_et_version_obsolete():
    run_all("base", run_id="r1")
    r = run_all("mise_a_jour", run_id="r2")                    # lot SANS la base
    assert kpi(r, "ids_historiques_perdus") == 0 and kpi(r, "lignes_finales") == 13
    assert (kpi(r, "nouvelles_decisions"), kpi(r, "mises_a_jour"), kpi(r, "decisions_inchangees")) == (1, 1, 1)
    r3 = run_all("base", run_id="r3")                          # on rejoue un vieux lot
    assert kpi(r3, "versions_obsoletes_ignorees") == 1 and kpi(r3, "mises_a_jour") == 0


def test_ecriture_atomique_ancien_excel_intact_si_echec(monkeypatch):
    r1 = run_all("base", run_id="r1")
    before = open(r1["excel_path"], "rb").read()
    from utils import report

    def boom(*a, **k):
        raise RuntimeError("panne pendant l'écriture")
    monkeypatch.setattr(report, "write_kpis_excel", boom)
    with pytest.raises(RuntimeError):
        run_all("doublons", run_id="r2")
    assert open(r1["excel_path"], "rb").read() == before         # ancien fichier intact
    leftovers = [p for p in os.listdir(config.output_dir()) if p.startswith(".tmp-")]
    assert leftovers == []                                        # pas de fichier temporaire qui traîne


def test_integrite_cassee_rien_n_est_publie(monkeypatch):
    r1 = run_all("base", run_id="r1")
    before = open(r1["excel_path"], "rb").read()
    hist_before = pd.read_parquet(config.history_path())
    ext = pipeline.run_extract("r2", scenario="doublons")
    val = pipeline.run_validate(ext)
    tr = pipeline.run_transform(val)
    tr["lignes_lues"] += 1                                         # on simule une perte silencieuse d'une ligne
    with pytest.raises(pipeline.IntegrityError):
        pipeline.run_build_and_notify(tr, send_mail=False)
    assert open(r1["excel_path"], "rb").read() == before
    pd.testing.assert_frame_equal(pd.read_parquet(config.history_path()), hist_before)


def test_retry_apres_echec_du_mail_ne_duplique_rien(monkeypatch):
    from utils import pipeline as p
    ext = p.run_extract("r1", scenario="base")
    tr = p.run_transform(p.run_validate(ext))
    monkeypatch.setenv("SEND_MAIL", "true")
    monkeypatch.setattr(p, "send_report", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("SMTP down")))
    with pytest.raises(ConnectionError):
        p.run_build_and_notify(tr)                                 # 1re tentative : mail KO
    monkeypatch.setattr(p, "send_report", lambda *a, **k: {"mail_envoye": True, "destinataires": 1})
    r = p.run_build_and_notify(tr)                                 # retry Airflow
    assert r["mail_envoye"] and len(pd.read_parquet(config.history_path())) == 12


def test_scenario_inconnu_ou_malveillant():
    with pytest.raises(FileNotFoundError):
        pipeline.run_extract("r1", scenario="nexiste_pas")
    with pytest.raises(ValueError):
        pipeline.run_extract("r1", scenario="../../etc/passwd")

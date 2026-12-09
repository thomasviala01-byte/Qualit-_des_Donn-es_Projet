"""Risque B — format / qualité : une ligne invalide est tracée en quarantaine, jamais fatale."""

# Tests du schema de validation et de la mise en quarantaine des lignes invalides.

import copy

from utils.validate import validate_decisions

GOOD = {"id": "abc123", "jurisdiction": "cc", "chamber": "civ1", "number": "22-12.345",
        "decision_date": "2025-03-12", "solution": "Cassation", "themes": ["Contrat", "Vente"],
        "summary": "Texte de la décision."}


def check(**changes):
    row = copy.deepcopy(GOOD)
    for k, v in changes.items():
        if v is ...:
            row.pop(k, None)
        else:
            row[k] = v
    return validate_decisions([row], "r1")


def test_ligne_valide():
    out = check()
    assert len(out["valid"]) == 1 and not out["rejects"]
    assert out["valid"][0]["date_decision"] == "2025-03-12"


def test_date_invalide_exemple_du_compte_rendu():
    out = check(decision_date="date-invalide")
    assert not out["valid"]
    rej = out["rejects"][0]
    assert rej["champ_en_erreur"] == "date_decision"
    assert 'date invalide : "date-invalide"' in rej["motif_erreur"]
    assert "date-invalide" in rej["payload_brut"]  # ligne brute conservée pour audit


def test_id_manquant():
    out = check(id=...)
    assert out["rejects"][0]["champ_en_erreur"] == "id"
    assert out["rejects"][0]["motif_erreur"].startswith("id manquant")


def test_id_vide_et_mauvais_type():
    assert check(id="   ")["rejects"][0]["motif_erreur"].startswith("id manquant")
    assert check(id=["x"])["rejects"][0]["motif_erreur"].startswith("type incorrect")


def test_champs_obligatoires_vides():
    assert check(jurisdiction="")["rejects"][0]["champ_en_erreur"] == "juridiction"
    assert check(chamber=None)["rejects"][0]["champ_en_erreur"] == "chambre"


def test_date_future_et_trop_ancienne():
    assert "futur" in check(decision_date="2099-01-01")["rejects"][0]["motif_erreur"]
    assert "antérieure" in check(decision_date="1850-05-01")["rejects"][0]["motif_erreur"]


def test_formats_de_date_refuses():
    for bad in ("31/12/2025", "2025-13-45", "2025-1-5", "hier", 20250312):
        assert check(decision_date=bad)["rejects"], bad


def test_solution_ou_texte_requis():
    assert check(solution=None, summary="")["rejects"][0]["motif_erreur"] == "solution et texte absents"
    assert check(solution=None)["valid"]          # texte seul : OK
    assert check(summary="")["valid"]             # solution seule : OK


def test_plusieurs_erreurs_sur_une_ligne():
    out = check(decision_date="31/12/2025", chamber=None)
    assert len(out["rejects"]) == 1                       # une seule ligne rejetée...
    assert out["rejets_par_champ"] == {"date_decision": 1, "chambre": 1}  # ...mais chaque champ compté


def test_ligne_qui_n_est_pas_un_objet():
    out = validate_decisions(["n'importe quoi", None, 42], "r1")
    assert len(out["rejects"]) == 3 and not out["valid"]


def test_le_lot_continue_apres_un_rejet():
    rows = [copy.deepcopy(GOOD), {**GOOD, "id": "x2", "decision_date": "nope"}, {**GOOD, "id": "x3"}]
    out = validate_decisions(rows, "r1")
    assert [r["id"] for r in out["valid"]] == ["abc123", "x3"]
    assert len(out["rejects"]) == 1

"""Risque A — perte / déduplication."""

# Tests du nettoyage, du dedoublonnage et de la fusion avec l historique.

import pandas as pd

from utils.transform import OUTPUT_COLUMNS, clean_text, consolidate, deduplicate, empty_history, flatten_themes


def row(i, solution="Rejet", upd="2025-01-01", pos=0, **kw):
    base = {"id": i, "numero_pourvoi": "1", "date_decision": "2025-01-01", "juridiction": "cc", "chambre": "civ1",
            "solution": solution, "themes": "A;B", "extrait_ou_texte": "t", "update_date": upd, "_position": pos}
    return {**base, **kw}


def test_deduplicate_compte_les_doublons():
    unique, n = deduplicate([row("a", pos=0), row("a", pos=1), row("a", pos=2), row("b", pos=3)])
    assert n == 2 and sorted(r["id"] for r in unique) == ["a", "b"]


def test_deduplicate_garde_la_version_la_plus_recente():
    unique, _ = deduplicate([row("a", "ancienne", "2025-01-01", 0), row("a", "recente", "2025-06-01", 1),
                             row("a", "intermediaire", "2025-03-01", 2)])
    assert unique[0]["solution"] == "recente"


def test_deduplicate_sans_update_date_derniere_occurrence_gagne():
    unique, _ = deduplicate([row("a", "premiere", "", 0), row("a", "derniere", "", 1)])
    assert unique[0]["solution"] == "derniere"


def test_clean_text_et_troncature():
    assert clean_text("a\n\n  b\tc", 100) == "a b c"
    assert len(clean_text("x" * 5000, 2000)) == 2000
    assert clean_text(None, 10) == ""


def test_flatten_themes():
    assert flatten_themes(["Contrat", " Vente ", ""]) == "Contrat;Vente"
    assert flatten_themes([]) == ""


def clean(r):
    return {k: v for k, v in r.items() if k != "_position"}


def test_consolidate_nouvelle_maj_inchangee_obsolete():
    h, c = consolidate(empty_history(), [clean(row("a")), clean(row("b")), clean(row("c"))], "r1", "t1")
    assert c["nouvelles_decisions"] == 3 and len(h) == 3
    lot = [clean(row("a")),                                                  # identique
           clean(row("b", "Cassation", "2025-06-01")),                       # plus récente et modifiée
           clean(row("c", "Cassation", "2024-01-01")),                       # modifiée mais plus ANCIENNE
           clean(row("d"))]                                                  # nouvelle
    h2, c2 = consolidate(h, lot, "r2", "t2")
    assert (c2["nouvelles_decisions"], c2["mises_a_jour"], c2["decisions_inchangees"],
            c2["versions_obsoletes_ignorees"]) == (1, 1, 1, 1)
    assert c2["lignes_finales"] == 4 and c2["ids_historiques_perdus"] == 0
    assert h2.set_index("id").loc["b", "statut"] == "mise_a_jour"
    assert h2.set_index("id").loc["c", "solution"] == "Rejet"   # version ancienne non appliquée


def test_consolidate_ne_perd_jamais_un_id_de_l_historique():
    h, _ = consolidate(empty_history(), [clean(row("a")), clean(row("b"))], "r1", "t1")
    h2, c2 = consolidate(h, [clean(row("z"))], "r2", "t2")   # lot qui ne contient QUE z
    assert set(h2["id"]) == {"a", "b", "z"} and c2["ids_historiques_perdus"] == 0


def test_colonnes_de_sortie():
    h, _ = consolidate(empty_history(), [clean(row("a"))], "r1", "t1")
    assert list(h.columns) == OUTPUT_COLUMNS and isinstance(h, pd.DataFrame)

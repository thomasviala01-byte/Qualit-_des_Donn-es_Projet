"""Calcul des indicateurs (KPI) et génération de l'Excel : UN SEUL onglet « kpis »."""

# Calcule les indicateurs de suivi et construit/verifie le classeur Excel final.

from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from utils.config import Settings

SHEET_NAME = "kpis"
MANDATORY = ["id", "date_decision", "juridiction", "chambre"]


def _row(indicateur, valeur, attendu="", statut="INFO"):
    return {"indicateur": indicateur, "valeur": valeur, "attendu": attendu, "statut": statut}


def _status(ok: bool, bad="ERREUR") -> str:
    return "OK" if ok else bad


def _pct(part, whole) -> float:
    return round(100.0 * part / whole, 2) if whole else 0.0


def count_invalid_rows(final_df: pd.DataFrame) -> int:
    """Re-contrôle le jeu FINAL avec le même schéma que la validation (preuve en sortie)."""
    from pydantic import ValidationError
    from utils.validate import Decision

    invalid = 0
    for record in final_df.to_dict("records"):
        try:
            Decision.model_validate({**record, "update_date": None})
        except ValidationError:
            invalid += 1
    return invalid


def build_kpis(res: dict, final_df: pd.DataFrame, security: dict, settings: Settings, date_run: str, duree: float) -> dict:
    """`res` = dictionnaire cumulé des 3 premières tâches. Retourne une structure prête à écrire."""
    lues = res["lignes_lues"]
    rejetees = res["lignes_rejetees"]
    doublons = res["doublons_ignores"]
    valides_uniques = (res["nouvelles_decisions"] + res["mises_a_jour"] + res["decisions_inchangees"]
                       + res["versions_obsoletes_ignorees"])
    ecart = lues - (valides_uniques + doublons + rejetees)
    taux_rejet = _pct(rejetees, lues)
    taux_doublons = _pct(doublons, lues)
    invalides_sortie = count_invalid_rows(final_df)
    complets = int(final_df[MANDATORY].apply(lambda col: col.astype(str).str.strip() != "").all(axis=1).sum()) if len(final_df) else 0
    taux_completude = _pct(complets, len(final_df)) if len(final_df) else 100.0

    risque_a = [
        _row("lignes_lues", lues, "décisions reçues de l'API"),
        _row("lignes_valides", res["lignes_valides"], "lignes ayant passé le contrôle qualité"),
        _row("doublons_ignores", doublons, "= nombre de doublons injectés (démo)"),
        _row("taux_doublons", taux_doublons / 100, f"alerte si > {settings.duplicate_rate_threshold:.0f} %",
             _status(taux_doublons <= settings.duplicate_rate_threshold, "ALERTE")),
        _row("lignes_valides_uniques", valides_uniques, "valides − doublons"),
        _row("ecart_integrite", ecart, "toujours 0", _status(ecart == 0)),
        _row("bilan_integrite", "OK" if ecart == 0 else "ERREUR", "lues = valides uniques + doublons + rejetées",
             _status(ecart == 0)),
        _row("nouvelles_decisions", res["nouvelles_decisions"], "id jamais vus dans l'historique"),
        _row("mises_a_jour", res["mises_a_jour"], "id connus dont le contenu a changé"),
        _row("decisions_inchangees", res["decisions_inchangees"], "id connus identiques (relance sans doublon)"),
        _row("versions_obsoletes_ignorees", res["versions_obsoletes_ignorees"], "id connus, version plus ancienne que l'historique"),
        _row("lignes_finales", res["lignes_finales"], "taille du jeu consolidé"),
        _row("ids_uniques_en_sortie", res["ids_uniques_en_sortie"], f"= lignes_finales ({res['lignes_finales']})",
             _status(res["ids_uniques_en_sortie"] == res["lignes_finales"])),
        _row("ids_historiques_perdus", res["ids_historiques_perdus"], "toujours 0", _status(res["ids_historiques_perdus"] == 0)),
        _row("extraction_complete", "OUI" if res["extraction_complete"] else "NON", "toutes les pages récupérées",
             _status(res["extraction_complete"], "ALERTE")),
        _row("ecriture_atomique", "OK", "fichiers remplacés seulement si tout a réussi", "OK"),
    ]

    risque_b = [
        _row("lignes_rejetees", rejetees, "= nombre de lignes invalides injectées (démo)"),
        _row("taux_rejet", taux_rejet / 100, f"alerte si > {settings.reject_rate_threshold:.0f} %",
             _status(taux_rejet <= settings.reject_rate_threshold, "ALERTE")),
    ]
    for motif, n in sorted(res["rejets_par_motif"].items(), key=lambda kv: -kv[1]):
        risque_b.append(_row(f"rejets_par_motif : {motif}", n, "détail dans la quarantaine"))
    for champ, n in sorted(res["rejets_par_champ"].items(), key=lambda kv: -kv[1]):
        risque_b.append(_row(f"rejets_par_champ : {champ}", n, "repère le champ le plus problématique"))
    risque_b += [
        _row("taux_completude", taux_completude / 100, "100 % dans le jeu final", _status(taux_completude == 100.0)),
        _row("taux_dates_valides", _pct(res["lignes_date_valide"], lues) / 100, "suivi dans le temps"),
        _row("lignes_invalides_en_sortie", invalides_sortie, "toujours 0", _status(invalides_sortie == 0)),
        _row("fichier_quarantaine", Path(res["quarantine_path"]).name, "hors de l'Excel"),
    ]

    fuite = [
        _row("secrets_detectes_dans_depot", security["secrets_detectes"], "toujours 0",
             _status(security["secrets_detectes"] == 0, "ALERTE")),
        _row("env_ignore_par_git", "OUI" if security["env_ignore"] else "NON", ".env dans .gitignore",
             _status(security["env_ignore"], "ALERTE")),
        _row("smtp_chiffre", "OUI" if security["smtp_chiffre"] else "NON", "STARTTLS/SSL (sauf serveur de test local)",
             _status(security["smtp_chiffre"], "ALERTE")),
        _row("destinataires_non_autorises", security["destinataires_non_autorises"], "toujours 0",
             _status(security["destinataires_non_autorises"] == 0, "ALERTE")),
    ]

    by_juridiction = final_df.groupby("juridiction").size().sort_values(ascending=False) if len(final_df) else pd.Series(dtype=int)
    by_chambre = final_df.groupby("chambre").size().sort_values(ascending=False) if len(final_df) else pd.Series(dtype=int)

    all_status = [r["statut"] for r in risque_a + risque_b + fuite]
    bilan = "ERREUR" if "ERREUR" in all_status else ("ALERTE" if "ALERTE" in all_status else "OK")
    return {
        "run": {"run_id": res["run_id"], "date_run": date_run, "source": res["mode"],
                "scenario": res["scenario"], "duree_run": round(duree, 2)},
        "demandes": {"total": len(final_df),
                     "par_juridiction": [(k, int(v)) for k, v in by_juridiction.items()],
                     "par_chambre": [(k, int(v)) for k, v in by_chambre.items()]},
        "risque_a": risque_a, "risque_b": risque_b, "fuite": fuite,
        "bilan_global": bilan,
        "fuite_detectee": security["secrets_detectes"] > 0,
        "ecart_integrite": ecart,
    }


# ----------------------------------------------------------------------------- #
# Excel : un seul onglet                                                         #
# ----------------------------------------------------------------------------- #
_FONT = "Arial"
_FILLS = {"OK": "C6EFCE", "ALERTE": "FFEB9C", "ERREUR": "FFC7CE", "INFO": "FFFFFF"}
_THIN = Side(style="thin", color="BFBFBF")


def write_kpis_excel(kpis: dict, path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    for col, width in zip("ABCD", (44, 30, 52, 12)):
        ws.column_dimensions[col].width = width

    row = 1

    def put(r, c, value, bold=False, fill=None, size=10, color="000000", fmt=None, align=None, border=False):
        cell = ws.cell(row=r, column=c, value=value)
        cell.font = Font(name=_FONT, size=size, bold=bold, color=color)
        if fill:
            cell.fill = PatternFill("solid", start_color=fill)
        if fmt:
            cell.number_format = fmt
        if align:
            cell.alignment = Alignment(horizontal=align)
        if border:
            cell.border = Border(top=_THIN, bottom=_THIN, left=_THIN, right=_THIN)
        return cell

    def section(title):
        nonlocal row
        row += 1
        for c in range(1, 5):
            put(row, c, title if c == 1 else None, bold=True, fill="1F3864", color="FFFFFF", size=11)
        row += 1

    def header(*labels):
        nonlocal row
        for c, label in enumerate(labels, start=1):
            put(row, c, label, bold=True, fill="D9E1F2", border=True)
        row += 1

    put(row, 1, f"Indicateurs JUDILIBRE — run {kpis['run']['run_id']}", bold=True, size=14)
    row += 1

    section("Informations du run")
    for label, value in (("run_id", kpis["run"]["run_id"]), ("date_run", kpis["run"]["date_run"]),
                         ("source", kpis["run"]["source"]), ("scénario", kpis["run"]["scenario"]),
                         ("duree_run (secondes)", kpis["run"]["duree_run"])):
        put(row, 1, label, border=True)
        put(row, 2, value, align="right", border=True)
        row += 1
    put(row, 1, "bilan_global", bold=True, border=True)
    put(row, 2, kpis["bilan_global"], bold=True, fill=_FILLS[kpis["bilan_global"]], align="right", border=True)
    row += 1

    section("Indicateurs demandés")
    put(row, 1, "Nombre total de décisions", bold=True, border=True)
    put(row, 2, kpis["demandes"]["total"], bold=True, fmt="#,##0", align="right", border=True)
    row += 2
    for title, key in (("Nombre de décisions par juridiction", "par_juridiction"),
                       ("Nombre de décisions par chambre", "par_chambre")):
        header(title.split(" par ")[1].capitalize(), "Nombre de décisions")
        for label, n in kpis["demandes"][key]:
            put(row, 1, label, border=True)
            put(row, 2, n, fmt="#,##0", align="right", border=True)
            row += 1
        row += 1

    def indicator_table(title, rows):
        nonlocal row
        section(title)
        header("Indicateur", "Valeur", "Attendu / seuil", "Statut")
        for r in rows:
            put(row, 1, r["indicateur"], border=True)
            value = r["valeur"]
            is_ratio = isinstance(value, float)
            put(row, 2, value, fmt="0.0%" if is_ratio else "#,##0" if isinstance(value, int) else None,
                align="right", border=True)
            put(row, 3, r["attendu"], border=True)
            put(row, 4, r["statut"], bold=True, fill=_FILLS[r["statut"]], align="center", border=True)
            row += 1

    indicator_table("Risque A — Perte / déduplication de données", kpis["risque_a"])
    indicator_table("Risque B — Format / qualité de données", kpis["risque_b"])
    indicator_table("Fuite de données (sécurisation)", kpis["fuite"])

    ws.sheet_view.showGridLines = False
    wb.save(path)


def verify_excel(path, expected_total: int) -> None:
    """Relit le fichier temporaire AVANT de le publier : un seul onglet, total cohérent."""
    wb = load_workbook(path, read_only=True)
    try:
        if wb.sheetnames != [SHEET_NAME]:
            raise ValueError(f"Excel invalide : onglets {wb.sheetnames} (attendu ['{SHEET_NAME}'])")
        ws = wb[SHEET_NAME]
        totals = [r[1] for r in ws.iter_rows(values_only=True) if r[0] == "Nombre total de décisions"]
        if totals != [expected_total]:
            raise ValueError(f"Excel invalide : total {totals} ≠ {expected_total}")
    finally:
        wb.close()

"""Envoi du mail (SMTP) avec l'Excel en pièce jointe.

Contrairement au TP3 (EmailOperator avec une adresse écrite dans le DAG), les destinataires
viennent de l'environnement et sont contrôlés contre une liste blanche avant tout envoi.
"""

# Gere l envoi du rapport KPI par courriel, apres les controles de securite.

import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from utils import security
from utils.config import Settings
from utils.logging_utils import get_logger

logger = get_logger(__name__)


def _fmt(value) -> str:
    return f"{value:.1f} %" if isinstance(value, float) else str(value)


def build_body(kpis: dict) -> str:
    """Corps du mail : compteurs et bilan d'intégrité (repris des indicateurs de l'Excel)."""
    run = kpis["run"]
    lines = [
        f"Run {run['run_id']} — {run['date_run']} — source : {run['source']} (scénario : {run['scenario']})",
        f"BILAN GLOBAL : {kpis['bilan_global']}",
        "",
        f"Nombre total de décisions : {kpis['demandes']['total']}",
        "",
    ]
    for title, rows in (("Risque A — perte / déduplication", kpis["risque_a"]),
                        ("Risque B — format / qualité", kpis["risque_b"]),
                        ("Fuite de données", kpis["fuite"])):
        lines.append(title)
        lines += [f"  - {r['indicateur']} : {_fmt(r['valeur'])}  [{r['statut']}]" for r in rows]
        lines.append("")
    lines.append("Détail et répartitions par juridiction / chambre : voir le fichier Excel joint.")
    return "\n".join(lines)


def send_report(excel_path, kpis: dict, settings: Settings) -> dict:
    recipients = list(settings.mail_to)
    security.check_recipients(recipients, settings.mail_allowed)          # liste blanche
    if not security.smtp_is_secure(settings.smtp_host, settings.smtp_starttls, settings.smtp_ssl,
                                   settings.smtp_plaintext_hosts):
        raise PermissionError("Connexion SMTP non chiffrée refusée (activer SMTP_STARTTLS ou SMTP_SSL)")

    excel_path = Path(excel_path)
    alert = " — ALERTE SÉCURITÉ" if kpis["fuite_detectee"] else ""
    msg = EmailMessage()
    msg["Subject"] = f"[JUDILIBRE] Run {kpis['run']['run_id']} — bilan {kpis['bilan_global']}{alert}"
    msg["From"] = settings.mail_from
    msg["To"] = ", ".join(recipients)
    msg.set_content(build_body(kpis))
    msg.add_attachment(
        excel_path.read_bytes(), maintype="application",
        subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=excel_path.name,
    )

    context = ssl.create_default_context()
    if settings.smtp_ssl:
        server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=30, context=context)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30)
    with server:
        if settings.smtp_starttls and not settings.smtp_ssl:
            server.starttls(context=context)
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
    logger.info("Mail envoyé à %s destinataire(s) via %s:%s", len(recipients), settings.smtp_host, settings.smtp_port)
    return {"mail_envoye": True, "destinataires": len(recipients)}

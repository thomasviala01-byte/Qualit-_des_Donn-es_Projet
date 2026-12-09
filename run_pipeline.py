"""Lance toute la chaîne SANS Airflow (pratique pour la démo, les tests et le debug).

Exemples :
    python run_pipeline.py                         # jeu de test de base (12 décisions valides)
    python run_pipeline.py --scenario doublons     # risque A : injection de doublons
    python run_pipeline.py --scenario format_invalide   # risque B : lignes invalides
    python run_pipeline.py --reset                 # repart d'un historique vide
    python run_pipeline.py --mode api              # vraie API JUDILIBRE (identifiants PISTE dans .env)
Les mêmes fonctions sont appelées par le DAG Airflow (dags/judilibre_dag.py).
"""

# Point d entree en ligne de commande : permet de lancer le pipeline sans demarrer Airflow.
# Les options et leurs valeurs par defaut sont definies dans ce fichier.

#!/usr/bin/env python

import argparse
import shutil
import smtplib
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "dags"))  # comme Airflow le fait avec le dossier dags/

from utils import config, pipeline  # noqa: E402


def reset_state() -> None:
    for folder in (config.data_dir() / "history", config.data_dir() / "raw", config.data_dir() / "staging",
                   config.output_dir()):
        shutil.rmtree(folder, ignore_errors=True)
    print("État réinitialisé (historique, bruts, staging, sorties supprimés).")


def main() -> int:
    # Console Windows (cp1252) : évite un UnicodeEncodeError sur les accents / emojis affichés
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenario", default="base", help="base | doublons | format_invalide | mixte | mise_a_jour")
    parser.add_argument("--mode", choices=["mock", "api"], default=None, help="par défaut : SOURCE_MODE du .env")
    parser.add_argument("--run-id", default=None, help="par défaut : date/heure courante (ex. 20261209T080000)")
    parser.add_argument("--reset", action="store_true", help="supprime l'historique avant de lancer")
    parser.add_argument("--no-mail", action="store_true", help="n'envoie pas le mail")
    args = parser.parse_args()

    if args.reset:
        reset_state()
    run_id = args.run_id or datetime.now().strftime("%Y%m%dT%H%M%S")

    try:
        r = pipeline.run_extract(run_id, scenario=args.scenario, mode=args.mode)
        r = pipeline.run_validate(r)
        r = pipeline.run_transform(r)
        r = pipeline.run_build_and_notify(r, send_mail=False if args.no_mail else None)
    except pipeline.IntegrityError as exc:
        print(f"\n❌ BILAN D'INTÉGRITÉ KO : {exc}")
        return 2
    except PermissionError as exc:
        print(f"\n🔒 ENVOI DU MAIL BLOQUÉ (sécurité) : {exc}")
        return 3
    except ValueError as exc:
        print(f"\n✉️  MAIL NON ENVOYÉ (configuration) : {exc} — renseigner MAIL_TO dans le fichier .env")
        return 4
    except smtplib.SMTPAuthenticationError:
        print("\n✉️  MAIL NON ENVOYÉ : authentification SMTP refusée (vérifier SMTP_USER / SMTP_PASSWORD ;"
              " pour Gmail, utiliser un mot de passe d'application)")
        return 4
    except (smtplib.SMTPException, OSError) as exc:
        print(f"\n✉️  MAIL NON ENVOYÉ : serveur SMTP injoignable ou erreur d'envoi ({type(exc).__name__}: {exc})."
              " Vérifier SMTP_HOST / SMTP_PORT, ou lancer MailHog : docker compose up mailhog")
        return 4

    k = r["kpis"]
    print("\n" + "=" * 64)
    print(f" Run {run_id} | source={r['mode']} | scénario={r['scenario']} | bilan global : {k['bilan_global']}")
    print("=" * 64)
    for title, rows in (("RISQUE A — perte / déduplication", k["risque_a"]),
                        ("RISQUE B — format / qualité", k["risque_b"]),
                        ("FUITE DE DONNÉES", k["fuite"])):
        print(f"\n{title}")
        for row in rows:
            value = f"{row['valeur']:.1%}" if isinstance(row["valeur"], float) else row["valeur"]
            print(f"  {row['indicateur']:<42} {str(value):>18}   [{row['statut']}]")
    print(f"\nTotal décisions consolidées : {k['demandes']['total']}")
    print(f"Excel      : {r['excel_path']}")
    print(f"Quarantaine: {r['quarantine_path']}")
    print(f"Mail envoyé: {'oui' if r['mail_envoye'] else 'non'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

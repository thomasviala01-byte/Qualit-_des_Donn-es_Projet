"""Démo « fuite de données » en 3 temps (sans rien casser, tout est nettoyé à la fin) :

  1. on plante un FAUX secret dans un fichier du dépôt ;
  2. le scan le détecte (et ne révèle pas sa valeur) ;
  3. le pipeline passe le KPI « secrets_detectes_dans_depot » à 1 -> statut ALERTE dans l'Excel et le mail ;
  puis le fichier est supprimé.

    python scripts/demo_fuite_donnees.py
    MAIL_TO=pirate@evil.com python run_pipeline.py      # 2e démo : destinataire non autorisé => mail bloqué
"""

# Demonstration pedagogique : simule la presence d un faux secret pour tester les alertes.
# Ne pas utiliser de vrai identifiant ou mot de passe dans cette demonstration.

#!/usr/bin/env python

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEAK_FILE = ROOT / "dags" / "utils" / "_demo_fuite.py"
# Faux secret construit à l'exécution (ce fichier-ci reste propre pour le scan)
FAKE_LINE = "PISTE_CLIENT_" + "SECRET = " + chr(34) + "Zx9Qw7Lm2" + "Kp4Rt8Vb" + chr(34) + "\n"


def run(*cmd) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *cmd], cwd=ROOT, capture_output=True, text=True)


def main() -> int:
    try:
        print("1) On plante un faux secret dans", LEAK_FILE.relative_to(ROOT))
        LEAK_FILE.write_text(FAKE_LINE, encoding="utf-8")

        print("\n2) Scan du dépôt :")
        print(run("scripts/scan_secrets.py").stdout)

        print("3) Le pipeline remonte l'alerte dans les indicateurs :")
        out = run("run_pipeline.py", "--no-mail").stdout
        print("\n".join(l for l in out.splitlines() if "FUITE" in l or "secrets_detectes" in l or "bilan global" in l))
    finally:
        LEAK_FILE.unlink(missing_ok=True)
        print("\nFichier de démo supprimé.")
    print("Re-scan :", run("scripts/scan_secrets.py").stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())

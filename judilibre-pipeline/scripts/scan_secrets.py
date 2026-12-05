"""Scanne le dépôt à la recherche de secrets en clair (identifiants PISTE, mots de passe SMTP, clés...).

    python scripts/scan_secrets.py          # code retour 0 = dépôt propre, 1 = fuite détectée

Utilisable à la main, dans le hook Git (scripts/install_git_hook.sh) ou en CI.
La valeur du secret n'est jamais affichée : seulement fichier, ligne et règle.
"""

# Lance le controle de depot visant a detecter les secrets qui auraient ete ajoutes par erreur.

#!/usr/bin/env python

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dags"))

from utils import config, security  # noqa: E402,F401  (config charge .env : permet de repérer les VRAIES valeurs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(ROOT), help="dossier à scanner (défaut : racine du projet)")
    args = parser.parse_args()

    findings = security.scan_repo_for_secrets(args.root)
    env_ok = security.env_file_is_ignored(args.root)
    if not env_ok:
        print("⚠️  .env n'est pas ignoré par Git : ajouter '.env' au .gitignore (ou le retirer de l'index).")
    if findings:
        print(f"❌ {len(findings)} secret(s) potentiel(s) détecté(s) :")
        for f in findings:
            print(f"   - {f}")
        print("   Les retirer du code, les mettre dans .env, et RÉVOQUER/RENOUVELER le secret s'il a été committé.")
        return 1
    print("✅ Aucun secret détecté dans le dépôt." if env_ok else "❌ Dépôt propre mais .env non ignoré.")
    return 0 if env_ok else 1


if __name__ == "__main__":
    sys.exit(main())

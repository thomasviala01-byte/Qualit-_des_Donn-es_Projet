"""Risque « fuite de données » (partie SSI).

Mesures implémentées ici :
  1. scan du dépôt à la recherche de secrets en clair (valeurs réelles + motifs génériques) ;
  2. liste blanche de destinataires de mail (aucun envoi hors liste) ;
  3. connexion SMTP obligatoirement chiffrée (sauf serveur de test local type MailHog) ;
  4. vérification que `.env` est bien ignoré par Git.
Le masquage des secrets dans les logs est dans `logging_utils.py`.

IMPORTANT : ce module ne renvoie et n'affiche JAMAIS la valeur d'un secret trouvé,
uniquement le fichier, la ligne et la règle.
"""

# Regroupe les controles SSI : recherche de secrets, regles SMTP et destinataires autorises.

import fnmatch
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from utils.logging_utils import SENSITIVE_ENV_VARS

# Dossiers jamais scannés (environnements virtuels, caches, dépôt git interne)
SKIP_DIRS = {".git", ".venv", ".venvAirflow", "venv", "__pycache__", ".pytest_cache", "node_modules"}
MAX_FILE_SIZE = 1_000_000  # on ignore les gros fichiers (binaires, données)

# Valeurs d'exemple acceptées (fichier .env.example, documentation)
_PLACEHOLDER_HINTS = ("change", "your", "xxx", "example", "placeholder", "todo", "<", ">", "...", "votre", "a_definir")

# Ligne de type .env : NOM_EN_MAJUSCULES=valeur (le code Python en minuscules est traité plus bas)
_DOTENV_LINE = re.compile(
    r"^\s*(?:export\s+)?([A-Z0-9_]*(?:SECRET|PASSWORD|PASSWD|TOKEN|API_?KEY|CLIENT_ID)[A-Z0-9_]*)\s*=\s*(\S.*?)\s*$"
)
_PY_ASSIGN = re.compile(
    r"""(?ix)\b\w*(secret|password|passwd|token|api_?key)\w*\s*[:=]\s*(['"])([^'"\s]{8,})\2"""
)
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/=]{20,}")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}  [{self.rule}]"


def _is_placeholder(value: str) -> bool:
    v = value.strip().strip("'\"").lower()
    if not v or any(h in v for h in _PLACEHOLDER_HINTS):
        return True
    if re.fullmatch(r"[A-Z0-9_]+", value.strip().strip("'\"")):  # nom de variable, pas une valeur
        return True
    return v.startswith(("os.", "os.environ", "getenv", "env(", "${", "$("))


def _gitignore_patterns(root: Path) -> list:
    path = root / ".gitignore"
    if not path.exists():
        return []
    patterns = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and not line.startswith("!"):
            patterns.append(line.rstrip("/"))
    return patterns


def _is_ignored(rel: Path, patterns: list) -> bool:
    rel_str = rel.as_posix()
    for pat in patterns:
        pat = pat.lstrip("/")
        if fnmatch.fnmatch(rel_str, pat) or fnmatch.fnmatch(rel.name, pat) or rel_str.startswith(pat + "/"):
            return True
    return False


def _files_to_scan(root: Path) -> list:
    """Fichiers que Git suivrait (tracked + non ignorés). Repli : parcours + .gitignore."""
    if (root / ".git").exists():
        try:
            out = subprocess.run(
                ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
                capture_output=True, text=True, timeout=20, check=True,
            ).stdout
            return [root / p for p in out.splitlines() if (root / p).is_file()]
        except (OSError, subprocess.SubprocessError):
            pass
    patterns, files = _gitignore_patterns(root), []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            path = Path(dirpath) / name
            if not _is_ignored(path.relative_to(root), patterns):
                files.append(path)
    return files


def scan_repo_for_secrets(root) -> list:
    """Retourne la liste des fuites potentielles (jamais les valeurs elles-mêmes)."""
    root = Path(root)
    real_secrets = [v for name in SENSITIVE_ENV_VARS if len(v := os.getenv(name, "")) >= 6]
    findings = []
    for path in _files_to_scan(root):
        if path.name == ".env" or any(part in SKIP_DIRS for part in path.parts):
            continue  # .env est censé contenir les secrets ; sa présence dans Git est testée à part
        try:
            if path.stat().st_size > MAX_FILE_SIZE:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        rel = path.relative_to(root).as_posix()
        for number, line in enumerate(text.splitlines(), start=1):
            if any(secret in line for secret in real_secrets):
                findings.append(Finding(rel, number, "valeur réelle d'un secret présente dans le dépôt"))
            elif _PRIVATE_KEY.search(line):
                findings.append(Finding(rel, number, "clé privée"))
            elif _BEARER.search(line):
                findings.append(Finding(rel, number, "jeton Bearer en clair"))
            else:
                m = _DOTENV_LINE.match(line)
                if m and not _is_placeholder(m.group(2)):
                    findings.append(Finding(rel, number, f"secret en clair ({m.group(1)})"))
                    continue
                m = _PY_ASSIGN.search(line)
                if m and not _is_placeholder(m.group(3)):
                    findings.append(Finding(rel, number, "secret codé en dur"))
    return findings


def env_file_is_ignored(root) -> bool:
    """`.env` doit apparaître dans le .gitignore (et ne pas être suivi par Git)."""
    root = Path(root)
    gitignore = root / ".gitignore"
    listed = gitignore.exists() and any(
        line.strip() in {".env", "/.env", ".env*", "*.env"}
        for line in gitignore.read_text(encoding="utf-8", errors="ignore").splitlines()
    )
    if (root / ".git").exists():
        try:
            tracked = subprocess.run(
                ["git", "-C", str(root), "ls-files", ".env"], capture_output=True, text=True, timeout=10
            ).stdout.strip()
            if tracked:
                return False
        except (OSError, subprocess.SubprocessError):
            pass
    return listed


# ----------------------------------------------------------------------------- #
# Mail : destinataires autorisés + chiffrement                                   #
# ----------------------------------------------------------------------------- #
def unauthorized_recipients(recipients, allowed) -> list:
    """Destinataires absents de la liste blanche. Une entrée '@domaine.fr' autorise tout le domaine."""
    allowed = [a.lower() for a in allowed]
    bad = []
    for r in recipients:
        addr = r.strip().lower()
        ok = any(addr == a or (a.startswith("@") and addr.endswith(a)) for a in allowed)
        if not ok:
            bad.append(r)
    return bad


def check_recipients(recipients, allowed) -> None:
    if not recipients:
        raise ValueError("Aucun destinataire (MAIL_TO vide)")
    if not allowed:
        raise PermissionError("MAIL_ALLOWED_RECIPIENTS est vide : aucun envoi autorisé")
    bad = unauthorized_recipients(recipients, allowed)
    if bad:
        raise PermissionError(f"Destinataire(s) non autorisé(s) : {', '.join(bad)} — mail NON envoyé")


def smtp_is_secure(host: str, starttls: bool, ssl: bool, plaintext_hosts) -> bool:
    """Vrai si la connexion est chiffrée, ou si le serveur est un serveur de test local."""
    return bool(ssl or starttls or host.lower() in {h.lower() for h in plaintext_hosts})

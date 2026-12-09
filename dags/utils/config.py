"""Configuration centralisée.

Règle de sécurité (risque « fuite de données ») : AUCUN secret n'est écrit dans le code.
Tout vient des variables d'environnement, chargées depuis un fichier `.env` qui est
dans le `.gitignore` (voir `.env.example` pour la liste des variables).
"""

# Centralise la lecture et la validation de la configuration (variables d environnement).
# Les secrets doivent rester dans le fichier local .env, jamais dans le depot Git.

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

# Racine du projet : dags/utils/config.py -> parents[2]
PROJECT_DIR = Path(os.getenv("PROJECT_DIR") or Path(__file__).resolve().parents[2])

# Ne remplace pas les variables déjà définies (Docker, CI, shell) : l'environnement prime.
load_dotenv(PROJECT_DIR / ".env")


# --------------------------------------------------------------------------- #
# Dossiers (relus à chaque appel pour pouvoir être redéfinis dans les tests)   #
# --------------------------------------------------------------------------- #
def data_dir() -> Path:
    return Path(os.getenv("DATA_DIR") or PROJECT_DIR / "data")


def output_dir() -> Path:
    return Path(os.getenv("OUTPUT_DIR") or PROJECT_DIR / "output")


def mock_dir() -> Path:
    return Path(os.getenv("MOCK_DIR") or PROJECT_DIR / "data" / "mock")


def raw_dir() -> Path:
    return data_dir() / "raw"


def staging_dir() -> Path:
    return data_dir() / "staging"


def history_path() -> Path:
    return data_dir() / "history" / "decisions_history.parquet"


def quarantine_dir() -> Path:
    return output_dir() / "quarantine"


def excel_path() -> Path:
    return output_dir() / "judilibre_kpis.xlsx"


# --------------------------------------------------------------------------- #
# Lecture des variables d'environnement                                        #
# --------------------------------------------------------------------------- #
def _str(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_str(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_str(name, str(default)).replace(",", "."))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    return _str(name, str(default)).lower() in {"1", "true", "yes", "oui", "on"}


def _list(name: str) -> list:
    return [item.strip() for item in _str(name).split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    # --- Source des données -------------------------------------------------
    source_mode: str = "mock"            # "mock" (jeu de test) ou "api" (JUDILIBRE réelle)
    piste_env: str = "sandbox"           # "sandbox" ou "production"
    judilibre_query: str = "contrat"
    page_size: int = 50
    max_pages: int = 100
    lookback_days: int = 0               # 0 = pas de filtre de date
    date_start: str = ""
    date_end: str = ""
    http_timeout: int = 30
    http_retries: int = 5
    http_backoff: float = 1.0

    # --- Qualité -------------------------------------------------------------
    min_decision_date: date = date(1900, 1, 1)
    max_text_chars: int = 2000
    reject_rate_threshold: float = 10.0       # % au-delà duquel on lève une alerte
    duplicate_rate_threshold: float = 20.0    # % au-delà duquel on lève une alerte

    # --- Mail ----------------------------------------------------------------
    send_mail: bool = True
    mail_from: str = ""
    mail_to: tuple = ()
    mail_allowed: tuple = ()
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_starttls: bool = True
    smtp_ssl: bool = False
    smtp_plaintext_hosts: tuple = ("localhost", "127.0.0.1", "::1", "mailhog")

    # --- Secrets : repr=False => jamais affichés si on logue l'objet ---------
    piste_client_id: str = field(default="", repr=False)
    piste_client_secret: str = field(default="", repr=False)
    smtp_user: str = field(default="", repr=False)
    smtp_password: str = field(default="", repr=False)


def get_settings() -> Settings:
    plaintext = _list("SMTP_PLAINTEXT_HOSTS") or list(Settings.smtp_plaintext_hosts)
    return Settings(
        source_mode=_str("SOURCE_MODE", "mock").lower(),
        piste_env=_str("PISTE_ENV", "sandbox").lower(),
        judilibre_query=_str("JUDILIBRE_QUERY", "contrat"),
        page_size=min(max(_int("JUDILIBRE_PAGE_SIZE", 50), 1), 50),
        max_pages=max(_int("JUDILIBRE_MAX_PAGES", 20), 1),
        lookback_days=max(_int("JUDILIBRE_LOOKBACK_DAYS", 0), 0),
        date_start=_str("JUDILIBRE_DATE_START"),
        date_end=_str("JUDILIBRE_DATE_END"),
        http_timeout=_int("HTTP_TIMEOUT", 30),
        http_retries=_int("HTTP_RETRIES", 5),
        http_backoff=_float("HTTP_BACKOFF", 1.0),
        max_text_chars=_int("MAX_TEXT_CHARS", 2000),
        reject_rate_threshold=_float("REJECT_RATE_THRESHOLD", 10.0),
        duplicate_rate_threshold=_float("DUPLICATE_RATE_THRESHOLD", 20.0),
        send_mail=_bool("SEND_MAIL", True),
        mail_from=_str("MAIL_FROM", "pipeline-judilibre@example.local"),
        mail_to=tuple(_list("MAIL_TO")),
        mail_allowed=tuple(_list("MAIL_ALLOWED_RECIPIENTS")),
        smtp_host=_str("SMTP_HOST", "localhost"),
        smtp_port=_int("SMTP_PORT", 1025),
        smtp_starttls=_bool("SMTP_STARTTLS", True),
        smtp_ssl=_bool("SMTP_SSL", False),
        smtp_plaintext_hosts=tuple(h.lower() for h in plaintext),
        piste_client_id=_str("PISTE_CLIENT_ID"),
        piste_client_secret=_str("PISTE_CLIENT_SECRET"),
        smtp_user=_str("SMTP_USER"),
        smtp_password=_str("SMTP_PASSWORD"),
    )

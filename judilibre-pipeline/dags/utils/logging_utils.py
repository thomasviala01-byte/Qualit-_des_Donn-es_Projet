"""Logs : on garde la même approche que le cours (module `logging`), mais avec un filtre
qui masque les secrets. Même si une exception ou un message contient un secret par
erreur, il est remplacé par *** avant d'être écrit dans les logs Airflow.
"""

# Configure les journaux du projet et masque les informations sensibles avant affichage.

import logging
import os
import re

# Variables d'environnement dont la VALEUR ne doit jamais apparaître dans un log.
SENSITIVE_ENV_VARS = ("PISTE_CLIENT_SECRET", "PISTE_CLIENT_ID", "SMTP_PASSWORD", "SMTP_USER")

_BEARER = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/=]{8,}")


def mask_secrets(text: str) -> str:
    """Remplace les valeurs secrètes connues (et les jetons Bearer) par ***."""
    for var in SENSITIVE_ENV_VARS:
        value = os.getenv(var, "")
        if len(value) >= 4:
            text = text.replace(value, "***")
    return _BEARER.sub(r"\1***", text)


class SecretMaskingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # message mal formé : on ne bloque pas le log
            return True
        masked = mask_secrets(message)
        if masked != message:
            record.msg, record.args = masked, ()
        # Les tracebacks peuvent aussi contenir une URL ou un message avec un secret.
        if record.exc_info:
            trace = logging.Formatter().formatException(record.exc_info)
            record.exc_text = mask_secrets(trace)
            record.exc_info = None
        return True


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not any(isinstance(f, SecretMaskingFilter) for f in logger.filters):
        logger.addFilter(SecretMaskingFilter())
    # urllib3 / requests peuvent être très bavards en DEBUG : on les garde en WARNING.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    return logger

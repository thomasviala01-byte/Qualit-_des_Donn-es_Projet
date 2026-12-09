"""Client de l'API JUDILIBRE (Cour de cassation) via PISTE.

Reprend la méthode du TP1 (`06_api_piste.py`) : OAuth2 « client credentials » avec
`requests_oauthlib`, renouvellement du jeton si expiré. On y ajoute ce qui rend la
chaîne robuste : timeouts, retries avec backoff, pagination, détection de troncature.
"""

# Client technique de l API JUDILIBRE via PISTE : authentification OAuth2 et pagination.
# Les erreurs reseau et les reponses incompletes sont gerees dans ce module.

from datetime import date, timedelta

from oauthlib.oauth2 import BackendApplicationClient
from oauthlib.oauth2.rfc6749.errors import TokenExpiredError
from requests.adapters import HTTPAdapter
from requests_oauthlib import OAuth2Session
from urllib3.util.retry import Retry

from utils.config import Settings
from utils.logging_utils import get_logger

logger = get_logger(__name__)

BASE_PATH = "/cassation/judilibre/v1.0"
ENDPOINTS = {
    "sandbox": {
        "token": "https://sandbox-oauth.piste.gouv.fr/api/oauth/token",
        "host": "https://sandbox-api.piste.gouv.fr",
    },
    "production": {
        "token": "https://oauth.piste.gouv.fr/api/oauth/token",
        "host": "https://api.piste.gouv.fr",
    },
}


class JudilibreClient:
    def __init__(self, settings: Settings):
        if settings.piste_env not in ENDPOINTS:
            raise ValueError("PISTE_ENV doit valoir 'sandbox' ou 'production'")
        if not settings.piste_client_id or not settings.piste_client_secret:
            raise RuntimeError(
                "PISTE_CLIENT_ID / PISTE_CLIENT_SECRET absents : à définir dans le fichier .env "
                "(jamais dans le code)."
            )
        self.settings = settings
        self.token_url = ENDPOINTS[settings.piste_env]["token"]
        self.host = ENDPOINTS[settings.piste_env]["host"]
        self.timeout = settings.http_timeout

        self.oauth = OAuth2Session(client=BackendApplicationClient(client_id=settings.piste_client_id))
        # Retries automatiques sur les erreurs réseau et les codes 429 / 5xx (respecte Retry-After)
        retry = Retry(
            total=settings.http_retries,
            backoff_factor=settings.http_backoff,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET", "POST"}),
            respect_retry_after_header=True,
            raise_on_status=False,
        )
        self.oauth.mount("https://", HTTPAdapter(max_retries=retry))

    def _fetch_token(self):
        logger.info("Récupération d'un jeton PISTE (%s)", self.settings.piste_env)
        self.oauth.fetch_token(
            token_url=self.token_url,
            client_id=self.settings.piste_client_id,
            client_secret=self.settings.piste_client_secret,
            timeout=self.timeout,
        )

    def get(self, path: str, params: dict) -> dict:
        """GET authentifié. Renouvelle le jeton s'il a expiré, lève HTTPError si échec final."""
        if not self.oauth.authorized:
            self._fetch_token()
        url = f"{self.host}{BASE_PATH}{path}"
        try:
            response = self.oauth.get(url, params=params, timeout=self.timeout)
        except TokenExpiredError:
            self._fetch_token()
            response = self.oauth.get(url, params=params, timeout=self.timeout)
        if response.status_code == 401:  # jeton refusé : on le renouvelle une seule fois
            self._fetch_token()
            response = self.oauth.get(url, params=params, timeout=self.timeout)
        if not response.ok:
            logger.error("Erreur HTTP %s sur %s", response.status_code, path)
        response.raise_for_status()
        return response.json()


def fetch_all_decisions(client: JudilibreClient, settings: Settings) -> dict:
    """Parcourt toutes les pages de /search. Retourne {results, total_api, complete}."""
    params = {"query": settings.judilibre_query, "page_size": settings.page_size}
    if settings.date_start:
        params["date_start"] = settings.date_start
    elif settings.lookback_days:
        params["date_start"] = (date.today() - timedelta(days=settings.lookback_days)).isoformat()
    if settings.date_end:
        params["date_end"] = settings.date_end

    results, total_api, page, complete = [], None, 0, True
    while True:
        if page >= settings.max_pages:
            complete = False  # on s'arrête par sécurité : on le SIGNALE (risque de perte)
            logger.warning("Pagination interrompue à max_pages=%s : extraction incomplète", settings.max_pages)
            break
        data = client.get("/search", {**params, "page": page})
        batch = data.get("results") or []
        results.extend(batch)
        total_api = data.get("total", total_api)
        logger.info("Page %s : %s décisions (cumul %s / %s)", page, len(batch), len(results), total_api)
        if not batch or (isinstance(total_api, int) and len(results) >= total_api):
            break
        page += 1

    if isinstance(total_api, int) and len(results) < total_api:
        complete = False
    return {"results": results, "total_api": total_api, "complete": complete}

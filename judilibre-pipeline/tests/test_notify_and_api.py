"""Envoi réel d'un mail vers un faux serveur SMTP local + logique de pagination / jeton de l'API."""

# Tests du client API et de la notification ; les appels externes sont simules.

import pytest

from utils import config


def test_envoi_mail_avec_excel_en_piece_jointe(monkeypatch):
    aiosmtpd = pytest.importorskip("aiosmtpd.controller")
    received = []

    class Handler:
        async def handle_DATA(self, server, session, envelope):
            received.append(envelope)
            return "250 OK"

    import socket
    with socket.socket() as sock:           # port libre
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    controller = aiosmtpd.Controller(Handler(), hostname="127.0.0.1", port=port)
    controller.start()
    try:
        monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
        monkeypatch.setenv("SMTP_PORT", str(port))
        monkeypatch.setenv("SMTP_STARTTLS", "false")
        from conftest import run_all
        r = run_all("doublons", send_mail=True)
    finally:
        controller.stop()
    assert r["mail_envoye"] and len(received) == 1
    raw = received[0].content.decode("utf-8", errors="replace")
    assert received[0].rcpt_tos == ["equipe@example.com"]
    assert "judilibre_kpis.xlsx" in raw                         # pièce jointe
    assert "Run 20261209T080000" in raw or "20261209T080000" in raw


def test_corps_du_mail_contient_compteurs_et_bilan():
    from conftest import run_all
    from utils.notify import build_body
    body = build_body(run_all("doublons")["kpis"])
    for expected in ("BILAN GLOBAL", "doublons_ignores : 3", "ecart_integrite : 0", "bilan_integrite : OK"):
        assert expected in body


# ------------------------------- API : pagination / jeton -------------------------------
class FakeClient:
    def __init__(self, pages, total):
        self.pages, self.total, self.calls = pages, total, []

    def get(self, path, params):
        self.calls.append(params["page"])
        page = self.pages[params["page"]] if params["page"] < len(self.pages) else []
        return {"results": page, "total": self.total}


def test_pagination_parcourt_toutes_les_pages():
    from utils.judilibre_client import fetch_all_decisions
    client = FakeClient([[{"id": 1}, {"id": 2}], [{"id": 3}, {"id": 4}], [{"id": 5}]], total=5)
    out = fetch_all_decisions(client, config.get_settings())
    assert len(out["results"]) == 5 and out["complete"] and client.calls == [0, 1, 2]


def test_pagination_signale_une_extraction_incomplete(monkeypatch):
    from utils.judilibre_client import fetch_all_decisions
    monkeypatch.setenv("JUDILIBRE_MAX_PAGES", "2")
    client = FakeClient([[{"id": 1}], [{"id": 2}], [{"id": 3}]], total=3)
    out = fetch_all_decisions(client, config.get_settings())
    assert len(out["results"]) == 2 and out["complete"] is False   # perte potentielle SIGNALÉE


def test_client_refuse_de_demarrer_sans_identifiants():
    from utils.judilibre_client import JudilibreClient
    with pytest.raises(RuntimeError, match=".env"):
        JudilibreClient(config.get_settings())


def test_jeton_renouvele_quand_expire(monkeypatch):
    from oauthlib.oauth2.rfc6749.errors import TokenExpiredError
    from utils.judilibre_client import JudilibreClient
    monkeypatch.setenv("PISTE_CLIENT_ID", "id-de-test-1234")
    monkeypatch.setenv("PISTE_CLIENT_SECRET", "secret-de-test-1234")
    client = JudilibreClient(config.get_settings())
    tokens, state = [], {"n": 0}

    class Resp:
        status_code, ok = 200, True
        def raise_for_status(self): pass
        def json(self): return {"results": []}

    def fake_fetch(*a, **k):
        tokens.append(1)
        client.oauth.token = {"access_token": "t", "token_type": "Bearer"}
    def fake_get(url, **k):
        state["n"] += 1
        if state["n"] == 1:
            raise TokenExpiredError()
        return Resp()
    monkeypatch.setattr(client, "_fetch_token", fake_fetch)
    monkeypatch.setattr(client.oauth, "get", fake_get)
    assert client.get("/search", {"page": 0}) == {"results": []}
    assert len(tokens) == 2                                       # jeton initial + renouvellement


def test_mode_api_inconnu():
    from utils import extract
    with pytest.raises(ValueError):
        extract.extract("r1", mode="n_importe_quoi")

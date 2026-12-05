"""Fuite de données : détection de secrets, liste blanche de destinataires, SMTP chiffré, logs masqués."""

# Tests des controles de securite et des regles de protection des secrets.

import logging

import pytest

from utils import security
from utils.logging_utils import SecretMaskingFilter, get_logger, mask_secrets

# Faux secrets construits à l'exécution : le dépôt lui-même reste « propre » pour le scan.
FAKE = "Zx9" + "Qw7Lm2Kp4Rt8Vb"


def make_repo(tmp_path, files):
    for name, content in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return tmp_path


def test_scan_detecte_un_secret_en_clair(tmp_path):
    repo = make_repo(tmp_path, {"a/leak.py": "PISTE_CLIENT_" + f'SECRET = "{FAKE}"\n'})
    findings = security.scan_repo_for_secrets(repo)
    assert len(findings) == 1 and findings[0].path == "a/leak.py" and findings[0].line == 1
    assert FAKE not in str(findings[0])          # la valeur n'est JAMAIS affichée


def test_scan_detecte_style_dotenv_et_bearer_et_cle_privee(tmp_path):
    repo = make_repo(tmp_path, {
        "conf.txt": "SMTP_PASS" + f"WORD={FAKE}\n",
        "h.py": "headers = {'Authorization': 'Bearer" + f" {FAKE}{FAKE}'}}\n",
        "k.pem.txt": "-----BEGIN RSA " + "PRIVATE KEY-----\n",
    })
    assert len(security.scan_repo_for_secrets(repo)) == 3


def test_scan_detecte_la_valeur_reelle_du_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("PISTE_CLIENT_SECRET", FAKE)
    repo = make_repo(tmp_path, {"notes.md": f"mon secret : {FAKE}\n"})
    assert security.scan_repo_for_secrets(repo)[0].rule.startswith("valeur réelle")


def test_scan_ne_signale_pas_les_valeurs_d_exemple_ni_le_code_propre(tmp_path):
    repo = make_repo(tmp_path, {
        ".env.example": "PISTE_CLIENT_SECRET=\nSMTP_PASSWORD=change_me\nPISTE_CLIENT_ID=<votre_client_id>\n",
        "ok.py": 'secret = os.getenv("PISTE_CLIENT_SECRET")\nclient_id=settings.piste_client_id,\n',
    })
    assert security.scan_repo_for_secrets(repo) == []


def test_scan_ignore_le_fichier_env_ignore_par_git(tmp_path):
    repo = make_repo(tmp_path, {".gitignore": ".env\n", ".env": f"PISTE_CLIENT_SECRET={FAKE}\n"})
    assert security.scan_repo_for_secrets(repo) == []
    assert security.env_file_is_ignored(repo)


def test_env_non_ignore_detecte(tmp_path):
    assert not security.env_file_is_ignored(make_repo(tmp_path, {".gitignore": "*.pyc\n"}))


def test_le_depot_reel_est_propre():
    from utils import config
    assert security.scan_repo_for_secrets(config.PROJECT_DIR) == []
    assert security.env_file_is_ignored(config.PROJECT_DIR)


def test_destinataires_liste_blanche():
    security.check_recipients(["a@univ.fr"], ["a@univ.fr"])
    security.check_recipients(["b@univ.fr"], ["@univ.fr"])             # domaine entier autorisé
    with pytest.raises(PermissionError):
        security.check_recipients(["a@univ.fr", "pirate@evil.com"], ["a@univ.fr"])
    with pytest.raises(PermissionError):
        security.check_recipients(["a@univ.fr"], [])                   # liste blanche vide = rien d'autorisé
    with pytest.raises(ValueError):
        security.check_recipients([], ["a@univ.fr"])
    assert security.unauthorized_recipients(["x@evil.com.univ.fr.attaquant.io"], ["@univ.fr"])  # pas de contournement par suffixe


def test_smtp_doit_etre_chiffre_sauf_serveur_local():
    local = ("localhost", "mailhog")
    assert security.smtp_is_secure("smtp.univ.fr", True, False, local)
    assert security.smtp_is_secure("smtp.univ.fr", False, True, local)
    assert security.smtp_is_secure("mailhog", False, False, local)
    assert not security.smtp_is_secure("smtp.univ.fr", False, False, local)


def test_masquage_des_secrets_dans_les_logs(monkeypatch, caplog):
    monkeypatch.setenv("PISTE_CLIENT_SECRET", FAKE)
    assert FAKE not in mask_secrets(f"url=https://x?secret={FAKE}")
    assert "***" in mask_secrets("Authorization: Bearer" + " abcdefghijklmnop12345")
    logger = get_logger("test.masquage")
    with caplog.at_level(logging.INFO):
        logger.info("connexion avec %s", FAKE)
        try:
            raise RuntimeError(f"échec avec {FAKE}")
        except RuntimeError:
            logger.exception("erreur")
    assert FAKE not in caplog.text and "***" in caplog.text


def test_settings_ne_divulgue_pas_les_secrets_dans_repr(monkeypatch):
    from utils import config
    monkeypatch.setenv("PISTE_CLIENT_SECRET", FAKE)
    monkeypatch.setenv("SMTP_PASSWORD", FAKE)
    assert FAKE not in repr(config.get_settings())


def test_mail_bloque_si_destinataire_non_autorise(monkeypatch):
    from conftest import run_all
    monkeypatch.setenv("MAIL_TO", "pirate@evil.com")
    with pytest.raises(PermissionError):
        run_all("base", send_mail=True)

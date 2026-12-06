from app.core.config import Settings
from app.models.identity import UserSession


def test_koha_auth_settings_default_blank(monkeypatch):
    monkeypatch.delenv("LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID", raising=False)
    monkeypatch.delenv("KOHA_STUDENT_CATEGORIES", raising=False)
    settings = Settings(_env_file=None)
    assert settings.bootstrap_koha_patron_id == ""
    assert settings.koha_student_categories == ""


def test_koha_auth_settings_read_the_environment(monkeypatch):
    monkeypatch.setenv("LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID", "42")
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST, GS")
    settings = Settings(_env_file=None)
    assert settings.bootstrap_koha_patron_id == "42"
    assert settings.koha_student_categories == "ST, GS"


def test_user_session_has_patron_checked_at():
    assert "patron_checked_at" in UserSession.__table__.columns
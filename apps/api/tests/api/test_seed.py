import pytest

from app.models.identity import AppUser, AuthIdentity, Role, UserCredential, UserRoleAssignment
from app.scripts.seed import seed_bootstrap


def test_seed_requires_the_bootstrap_password(monkeypatch):
    monkeypatch.delenv("LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID", raising=False)
    with pytest.raises(SystemExit) as raised:
        seed_bootstrap(None)
    assert raised.value.code == 1


def test_seed_creates_maria_once(db, monkeypatch):
    monkeypatch.setenv("LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID", "42")
    existing = db.query(AppUser).filter_by(username="m.reyes").one_or_none()
    if existing is not None:
        db.delete(existing)
        db.commit()
    seed_bootstrap(db)
    seed_bootstrap(db)
    users = db.query(AppUser).filter_by(username="m.reyes").all()
    assert len(users) == 1
    user = users[0]
    assert user.email == "m.reyes@usant.edu.ph"
    assert user.display_name == "Maria Reyes"
    assert user.status == "active"
    assert db.query(UserCredential).filter_by(user_id=user.id).count() == 0
    identity = db.query(AuthIdentity).filter_by(user_id=user.id).one()
    assert identity.provider == "koha"
    assert identity.provider_subject == "42"
    assert identity.koha_borrowernumber == "42"
    assignment = db.query(UserRoleAssignment).filter_by(user_id=user.id).one()
    assert assignment.department_id is None
    assert db.query(Role).filter_by(id=assignment.role_id).one().name == "Super Administrator"


def test_seed_refuses_to_move_a_patron_link(db, monkeypatch):
    monkeypatch.setenv("LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID", "42")
    other = AppUser(
        username="other.patron",
        email="other@usant.edu.ph",
        display_name="Other Patron",
        status="active",
    )
    db.add(other)
    db.flush()
    db.add(
        AuthIdentity(
            user_id=other.id,
            provider="koha",
            provider_subject="42",
            koha_borrowernumber="42",
        )
    )
    db.commit()
    with pytest.raises(SystemExit) as raised:
        seed_bootstrap(db)
    assert raised.value.code == 1
    assert (
        db.query(AuthIdentity)
        .filter_by(provider="koha", provider_subject="42")
        .one()
        .user_id
        == other.id
    )
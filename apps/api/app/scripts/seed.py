import os
import sys

from sqlalchemy.orm import Session

from app.database.session import get_session_factory
from app.models.identity import (
    AppUser,
    AuthIdentity,
    Role,
    UserRoleAssignment,
)

_BOOTSTRAP_USERNAME = "m.reyes"
_BOOTSTRAP_EMAIL = "m.reyes@usant.edu.ph"
_BOOTSTRAP_DISPLAY_NAME = "Maria Reyes"


def seed_bootstrap(db: Session | None) -> None:
    patron_id = os.environ.get("LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID", "")
    if not patron_id.strip():
        print(
            "LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID is missing or blank. "
            "Set it in the repository root .env or pass -e when running docker compose exec.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    if db is None:
        return

    patron_subject = patron_id.strip()
    existing_patron_identity = (
        db.query(AuthIdentity)
        .filter_by(provider="koha", provider_subject=patron_subject)
        .one_or_none()
    )
    if existing_patron_identity is not None:
        owner = db.query(AppUser).filter_by(id=existing_patron_identity.user_id).one()
        if owner.username != _BOOTSTRAP_USERNAME:
            raise SystemExit(1)
        return

    user = db.query(AppUser).filter_by(username=_BOOTSTRAP_USERNAME).one_or_none()
    if user is None:
        user = AppUser(
            username=_BOOTSTRAP_USERNAME,
            email=_BOOTSTRAP_EMAIL,
            display_name=_BOOTSTRAP_DISPLAY_NAME,
            status="active",
        )
        db.add(user)
        db.flush()

        role = db.query(Role).filter_by(name="Super Administrator").one()
        db.add(
            UserRoleAssignment(
                user_id=user.id,
                role_id=role.id,
                department_id=None,
                assigned_by=None,
            )
        )

    db.add(
        AuthIdentity(
            user_id=user.id,
            provider="koha",
            provider_subject=patron_subject,
            koha_borrowernumber=patron_subject,
        )
    )


def main() -> None:
    session = get_session_factory()()
    try:
        seed_bootstrap(session)
        session.commit()
    finally:
        session.close()


if __name__ == "__main__":
    main()
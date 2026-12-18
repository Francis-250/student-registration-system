#!/usr/bin/env python
"""Create or update the first super_admin from environment variables."""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import User, UserRole  # noqa: E402
from app.services.passwords import hash_password, validate_password_policy  # noqa: E402


def main() -> int:
    email = (settings.super_admin_email or "").strip().lower()
    password = settings.super_admin_password or ""
    phone = (settings.super_admin_phone or "").strip()
    full_name = (settings.super_admin_full_name or "System Administrator").strip()

    missing = [
        name
        for name, value in (
            ("SUPER_ADMIN_EMAIL", email),
            ("SUPER_ADMIN_PASSWORD", password),
            ("SUPER_ADMIN_PHONE", phone),
        )
        if not value
    ]
    if missing:
        print(
            "Missing required environment variables: " + ", ".join(missing),
            file=sys.stderr,
        )
        return 1

    try:
        validate_password_policy(password)
    except ValueError as exc:
        print(f"Invalid SUPER_ADMIN_PASSWORD: {exc}", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        existing = db.scalar(select(User).where(User.email == email))
        if existing is not None and existing.role != UserRole.SUPER_ADMIN:
            print(
                "SUPER_ADMIN_EMAIL belongs to a non-super_admin user",
                file=sys.stderr,
            )
            return 1

        phone_owner = db.scalar(select(User).where(User.phone == phone))
        if phone_owner is not None and (existing is None or phone_owner.id != existing.id):
            print("SUPER_ADMIN_PHONE belongs to another user", file=sys.stderr)
            return 1

        password_hash = hash_password(password)

        if existing is not None:
            existing.full_name = full_name
            existing.phone = phone
            existing.password_hash = password_hash
            existing.is_active = True
            db.commit()
            print(f"Updated super admin {existing.email} ({existing.id})")
            return 0

        user = User(
            full_name=full_name,
            email=email,
            phone=phone,
            role=UserRole.SUPER_ADMIN,
            is_active=True,
            password_hash=password_hash,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        print(f"Created super admin {user.email} ({user.id})")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

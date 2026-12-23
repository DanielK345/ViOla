"""Create missing local accounts for the three web consoles after backend startup."""

import asyncio
import os

from dotenv import dotenv_values

from src.backend.config import get_settings
from src.backend.repositories.persistence_repository import PersistenceRepository
from src.backend.services.auth_service import _hash_password
from src.backend.services.policy_service import PolicyService

ACCOUNTS = (
    ("CUSTOMER", "0900000000", "Khách demo", "DEMO_USER_PASSWORD"),
    ("OPERATOR", "0900000001", "Tổng đài viên demo", "DEMO_OPERATOR_PASSWORD"),
    ("ADMIN", "0900000002", "Quản trị demo", "DEMO_ADMIN_PASSWORD"),
)


async def seed() -> None:
    if get_settings().app_env != "development":
        raise SystemExit("Demo accounts require APP_ENV=development.")
    env = {**dotenv_values(".env"), **os.environ}
    repository = PersistenceRepository()
    pending = []
    for role, phone, name, key in ACCOUNTS:
        existing = await repository.user_by_phone(phone)
        if existing is not None:
            if existing["role"] != role:
                raise SystemExit(f"Role conflict for {phone}. No accounts changed.")
            print(f"Keeping existing {role} {phone} and its original password.")
            continue
        password = env.get(key) or ""
        if len(password.strip()) < 8 or len(password) > 128:
            raise SystemExit(f"Set {key} in .env (8-128 characters).")
        pending.append((role, phone, name, password))

    catalog = PolicyService().catalog
    for role, phone, name, password in pending:
        await repository.create_user(
            full_name=name,
            phone=phone,
            role=role,
            password_hash=_hash_password(password),
            terms_version=catalog.catalog_version,
            privacy_version=catalog.catalog_version,
            source_sha256=catalog.source_sha256,
        )
        print(f"Created {role} {phone}.")


if __name__ == "__main__":
    asyncio.run(seed())

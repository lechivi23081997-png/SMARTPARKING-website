"""CLI tool to bootstrap the first Admin account safely without hardcoding credentials."""

import argparse
from getpass import getpass
from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.database import SessionLocal, begin_immediate, bootstrap_sqlite_wal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.accounts import Account, UserProfile  # noqa: E402
from app.repositories.account_repo import AccountRepository  # noqa: E402
from app.services.audit_log_service import AuditLogService  # noqa: E402
from app.services.auth_service import normalize_phone  # noqa: E402
from app.services.staff_seed import ensure_fixed_staff_accounts  # noqa: E402


def create_admin_account(
    *,
    phone: str,
    password: str,
    full_name: str,
    email: str | None = None,
    session_factory=SessionLocal,
) -> Account:
    """Create an active Admin account, profile, and append-only audit log inside BEGIN IMMEDIATE."""
    clean_phone = normalize_phone(phone)
    clean_name = full_name.strip()
    clean_email = email.strip().lower() if email and email.strip() else None

    if len(clean_phone) < 8:
        raise ValueError("Phone number must be at least 8 characters.")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    if not clean_name:
        raise ValueError("Full name is required.")

    repo = AccountRepository()
    audit = AuditLogService()

    with session_factory() as db:
        with begin_immediate(db):
            admin_role = repo.get_role_by_code(db, "admin")
            if admin_role is None:
                raise RuntimeError("Role 'admin' is not seeded. Run 'alembic upgrade head' first.")

            if repo.get_active_by_phone(db, clean_phone) is not None:
                raise ValueError(f"Active account with phone {clean_phone!r} already exists.")

            account = Account(
                role_id=admin_role.id,
                phone=clean_phone,
                email=clean_email,
                password_hash=hash_password(password),
                status="active",
            )
            repo.add_account(db, account)

            profile = UserProfile(
                account_id=account.id,
                full_name=clean_name,
            )
            repo.add_profile(db, profile)

            audit.record(
                db,
                actor_account_id=None,
                actor_role="system",
                action="CLI_CREATED_ADMIN",
                entity_type="account",
                entity_id=account.id,
                after={
                    "phone": clean_phone,
                    "role": "admin",
                    "full_name": clean_name,
                    "status": "active",
                },
                reason="Bootstrapped via backend/scripts/create_admin.py",
            )
            account_id = account.id
        loaded = db.get(Account, account_id)
        assert loaded is not None
        db.expunge(loaded)
        return loaded


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an Admin account or seed fixed Admin & Operator accounts.")
    parser.add_argument(
        "--seed-fixed",
        action="store_true",
        help="Idempotently seed the fixed Admin and Operator accounts from .env/config defaults.",
    )
    parser.add_argument("--phone", help="Admin phone number (unique login identifier)")
    parser.add_argument("--password", help="Admin password (min 8 characters)")
    parser.add_argument("--full-name", dest="full_name", help="Admin full name")
    parser.add_argument("--email", default=None, help="Optional email address")
    args = parser.parse_args()

    bootstrap_sqlite_wal(engine)
    if args.seed_fixed:
        created = ensure_fixed_staff_accounts(SessionLocal)
        print(f"Fixed staff seed completed: admin_created={created['admin']}, operator_created={created['operator']}")
        return 0

    phone = args.phone or input("Admin phone number: ").strip()
    full_name = args.full_name or input("Admin full name: ").strip()
    password = args.password or getpass("Admin password (min 8 chars): ")
    if not args.password:
        confirm = getpass("Confirm password: ")
        if password != confirm:
            print("Error: passwords do not match.", file=sys.stderr)
            return 1

    try:
        account = create_admin_account(
            phone=phone,
            password=password,
            full_name=full_name,
            email=args.email,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Admin account created successfully: id={account.id}, phone={account.phone}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Idempotent fixed staff account seeder (1 Admin + 1 Operator from settings/.env)."""

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import INSECURE_DEFAULT_STAFF_PASSWORDS, get_settings
from app.core.database import SessionLocal, begin_immediate
from app.core.security import hash_password
from app.models.accounts import Account, Role, UserProfile
from app.services.audit_log_service import AuditLogService
from app.services.auth_service import normalize_phone


def ensure_fixed_staff_accounts(
    session_factory: sessionmaker = SessionLocal,
) -> dict[str, bool]:
    """Ensure the fixed Admin and Operator accounts exist idempotently without overwriting existing accounts."""
    settings = get_settings()
    if settings.ENVIRONMENT.strip().lower() == "production":
        if (
            settings.DEFAULT_ADMIN_PASSWORD in INSECURE_DEFAULT_STAFF_PASSWORDS
            or settings.DEFAULT_OPERATOR_PASSWORD in INSECURE_DEFAULT_STAFF_PASSWORDS
        ):
            raise RuntimeError(
                "Refusing to auto-seed fixed staff accounts in production with default sample passwords."
            )
    created = {"admin": False, "operator": False}
    audit = AuditLogService()

    specs = (
        (
            "admin",
            normalize_phone(settings.DEFAULT_ADMIN_PHONE),
            settings.DEFAULT_ADMIN_PASSWORD,
            settings.DEFAULT_ADMIN_FULL_NAME.strip() or "Quản trị viên Hệ thống",
            settings.DEFAULT_ADMIN_EMAIL.strip().lower() or None,
        ),
        (
            "operator",
            normalize_phone(settings.DEFAULT_OPERATOR_PHONE),
            settings.DEFAULT_OPERATOR_PASSWORD,
            settings.DEFAULT_OPERATOR_FULL_NAME.strip() or "Nhân viên Trực cổng",
            settings.DEFAULT_OPERATOR_EMAIL.strip().lower() or None,
        ),
    )

    with session_factory() as db:
        with begin_immediate(db):
            roles = {r.code: r for r in db.scalars(select(Role)).all()}
            if "admin" not in roles or "operator" not in roles:
                return created

            for role_code, phone, password, full_name, email in specs:
                if len(phone) < 8 or len(password) < 8:
                    continue
                role = roles[role_code]
                existing_phone = db.scalar(
                    select(Account).where(Account.phone == phone, Account.deleted_at.is_(None))
                )
                if existing_phone is not None:
                    continue

                account = Account(
                    role_id=role.id,
                    phone=phone,
                    email=email,
                    password_hash=hash_password(password),
                    status="active",
                )
                db.add(account)
                db.flush()

                db.add(UserProfile(account_id=account.id, full_name=full_name))
                db.flush()

                audit.record(
                    db,
                    actor_account_id=None,
                    actor_role="system",
                    action=f"FIXED_{role_code.upper()}_SEEDED",
                    entity_type="account",
                    entity_id=account.id,
                    after={
                        "phone": phone,
                        "role": role_code,
                        "full_name": full_name,
                        "status": "active",
                    },
                    reason="Fixed system staff account auto-seeded from configuration",
                )
                created[role_code] = True

    return created

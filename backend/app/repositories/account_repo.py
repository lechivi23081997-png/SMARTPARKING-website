"""Repositories for roles, accounts, user_profiles, and revoked_tokens."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounts import Account, RevokedToken, Role, UserProfile


class AccountRepository:
    """Data access helpers for accounts, roles, profiles, and durable JWT revocation."""

    def get_role_by_code(self, db: Session, code: str) -> Role | None:
        return db.scalar(select(Role).where(Role.code == code))

    def get_role_by_id(self, db: Session, role_id: int) -> Role | None:
        return db.get(Role, role_id)

    def get_account_by_id(self, db: Session, account_id: int) -> Account | None:
        return db.get(Account, account_id)

    def get_active_by_phone(self, db: Session, phone: str) -> Account | None:
        return db.scalar(
            select(Account).where(Account.phone == phone, Account.status != "deleted")
        )

    def list_accounts(self, db: Session, *, limit: int = 100, offset: int = 0) -> list[Account]:
        return list(
            db.scalars(
                select(Account).order_by(Account.id.desc()).limit(limit).offset(offset)
            )
        )

    def add_account(self, db: Session, account: Account) -> Account:
        db.add(account)
        db.flush()
        return account

    def get_profile_by_account_id(self, db: Session, account_id: int) -> UserProfile | None:
        return db.scalar(select(UserProfile).where(UserProfile.account_id == account_id))

    def add_profile(self, db: Session, profile: UserProfile) -> UserProfile:
        db.add(profile)
        db.flush()
        return profile

    def is_jti_revoked(self, db: Session, jti: str) -> bool:
        return db.get(RevokedToken, jti) is not None

    def add_revoked_token(
        self,
        db: Session,
        *,
        jti: str,
        account_id: int,
        expires_at: datetime,
        revoked_at: datetime,
    ) -> RevokedToken:
        existing = db.get(RevokedToken, jti)
        if existing is not None:
            return existing
        record = RevokedToken(
            jti=jti,
            account_id=account_id,
            expires_at=expires_at,
            revoked_at=revoked_at,
        )
        db.add(record)
        db.flush()
        return record

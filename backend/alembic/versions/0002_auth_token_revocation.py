"""Add durable JWT revocation support (revoked_tokens & accounts.token_revoked_before).

Revision ID: 0002_auth_token_revocation
Revises: 0001_initial_schema
Create Date: 2026-12-10
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0002_auth_token_revocation"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("token_revoked_before", sa.Text(), nullable=True))

    op.create_table(
        "revoked_tokens",
        sa.Column("jti", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Text(), nullable=False),
        sa.Column("revoked_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index("idx_revoked_tokens_account", "revoked_tokens", ["account_id"])
    op.create_index("idx_revoked_tokens_expires", "revoked_tokens", ["expires_at"])


def downgrade() -> None:
    op.drop_index("idx_revoked_tokens_expires", table_name="revoked_tokens")
    op.drop_index("idx_revoked_tokens_account", table_name="revoked_tokens")
    op.drop_table("revoked_tokens")

    op.drop_column("accounts", "token_revoked_before")

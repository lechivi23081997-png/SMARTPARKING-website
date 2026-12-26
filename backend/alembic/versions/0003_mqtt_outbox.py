"""Add durable mqtt_outbox table for reliable gate barrier command delivery.

Revision ID: 0003_mqtt_outbox
Revises: 0002_auth_token_revocation
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0003_mqtt_outbox"
down_revision: str | None = "0002_auth_token_revocation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mqtt_outbox",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("command_id", sa.Text(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("gate_event_id", sa.Integer(), nullable=True),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default=sa.text("3")),
        sa.Column("next_retry_at", sa.Text(), nullable=True),
        sa.Column("ack_received_at", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending','sent','acked','timeout','failed')",
            name="ck_mqtt_outbox_status",
        ),
        sa.CheckConstraint("retry_count >= 0", name="ck_mqtt_outbox_retry_count"),
        sa.CheckConstraint("max_retries >= 0", name="ck_mqtt_outbox_max_retries"),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["gate_event_id"], ["gate_events.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("command_id"),
    )
    op.create_index("idx_mqtt_outbox_status_retry", "mqtt_outbox", ["status", "next_retry_at"])
    op.create_index("idx_mqtt_outbox_device", "mqtt_outbox", ["device_id"])


def downgrade() -> None:
    op.drop_index("idx_mqtt_outbox_device", table_name="mqtt_outbox")
    op.drop_index("idx_mqtt_outbox_status_retry", table_name="mqtt_outbox")
    op.drop_table("mqtt_outbox")

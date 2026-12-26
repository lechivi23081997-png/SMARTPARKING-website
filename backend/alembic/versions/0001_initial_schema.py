"""Initial SQLite schema (23 tables, indexes, triggers, and 3 RBAC roles).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-09
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

from app.core.types import format_utc_iso, utc_now

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TRIGGERS: list[str] = [
    # 1-2. Bookings non-overlapping time window per slot
    """
    CREATE TRIGGER trg_bookings_no_overlap_ins
    BEFORE INSERT ON bookings
    FOR EACH ROW
    WHEN NEW.status IN ('pending', 'confirmed', 'checked_in')
    BEGIN
        SELECT CASE
            WHEN EXISTS (
                SELECT 1 FROM bookings
                WHERE slot_id = NEW.slot_id
                  AND status IN ('pending', 'confirmed', 'checked_in')
                  AND reserved_start_at < NEW.reserved_end_at
                  AND reserved_end_at > NEW.reserved_start_at
            )
            THEN RAISE(ABORT, 'OVERLAPPING_BOOKING')
        END;
    END;
    """,
    """
    CREATE TRIGGER trg_bookings_no_overlap_upd
    BEFORE UPDATE OF slot_id, status, reserved_start_at, reserved_end_at ON bookings
    FOR EACH ROW
    WHEN NEW.status IN ('pending', 'confirmed', 'checked_in')
    BEGIN
        SELECT CASE
            WHEN EXISTS (
                SELECT 1 FROM bookings
                WHERE slot_id = NEW.slot_id
                  AND id != NEW.id
                  AND status IN ('pending', 'confirmed', 'checked_in')
                  AND reserved_start_at < NEW.reserved_end_at
                  AND reserved_end_at > NEW.reserved_start_at
            )
            THEN RAISE(ABORT, 'OVERLAPPING_BOOKING')
        END;
    END;
    """,
    # 3-4. Pricing configs non-overlapping active effective window per (vehicle_type, zone)
    """
    CREATE TRIGGER trg_pricing_no_overlap_ins
    BEFORE INSERT ON pricing_configs
    FOR EACH ROW
    WHEN NEW.is_active = 1
    BEGIN
        SELECT CASE
            WHEN EXISTS (
                SELECT 1 FROM pricing_configs
                WHERE vehicle_type = NEW.vehicle_type
                  AND COALESCE(zone_id, 0) = COALESCE(NEW.zone_id, 0)
                  AND is_active = 1
                  AND effective_from < COALESCE(NEW.effective_to, '9999-12-31T23:59:59Z')
                  AND COALESCE(effective_to, '9999-12-31T23:59:59Z') > NEW.effective_from
            )
            THEN RAISE(ABORT, 'OVERLAPPING_PRICING')
        END;
    END;
    """,
    """
    CREATE TRIGGER trg_pricing_no_overlap_upd
    BEFORE UPDATE OF vehicle_type, zone_id, is_active, effective_from, effective_to ON pricing_configs
    FOR EACH ROW
    WHEN NEW.is_active = 1
    BEGIN
        SELECT CASE
            WHEN EXISTS (
                SELECT 1 FROM pricing_configs
                WHERE id != NEW.id
                  AND vehicle_type = NEW.vehicle_type
                  AND COALESCE(zone_id, 0) = COALESCE(NEW.zone_id, 0)
                  AND is_active = 1
                  AND effective_from < COALESCE(NEW.effective_to, '9999-12-31T23:59:59Z')
                  AND COALESCE(effective_to, '9999-12-31T23:59:59Z') > NEW.effective_from
            )
            THEN RAISE(ABORT, 'OVERLAPPING_PRICING')
        END;
    END;
    """,
    # 5. Parking session fee update timing and paid-sum floor guard
    """
    CREATE TRIGGER trg_sessions_fee_floor_upd
    BEFORE UPDATE OF estimated_fee_vnd, final_fee_vnd ON parking_sessions
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN OLD.status = 'completed'
            THEN RAISE(ABORT, 'SESSION_COMPLETED_FEE_IMMUTABLE')
            WHEN NEW.estimated_fee_vnd != OLD.estimated_fee_vnd AND OLD.status != 'active'
            THEN RAISE(ABORT, 'ESTIMATED_FEE_ONLY_EDITABLE_WHEN_ACTIVE')
            WHEN COALESCE(NEW.final_fee_vnd, NEW.estimated_fee_vnd) < COALESCE(
                (SELECT SUM(amount_vnd) FROM payments
                 WHERE session_id = NEW.id AND status = 'paid'),
                0
            )
            THEN RAISE(ABORT, 'FEE_BELOW_PAID_SUM')
        END;
    END;
    """,
    # 6-7. Payments cap guard (active only when NEW.status = 'paid')
    """
    CREATE TRIGGER trg_payments_cap_ins
    BEFORE INSERT ON payments
    FOR EACH ROW
    WHEN NEW.status = 'paid'
    BEGIN
        SELECT CASE
            WHEN (
                COALESCE((SELECT SUM(amount_vnd) FROM payments
                          WHERE session_id = NEW.session_id
                            AND status = 'paid'
                            AND (NEW.id IS NULL OR id != NEW.id)), 0) + NEW.amount_vnd
            ) > (
                SELECT COALESCE(final_fee_vnd, estimated_fee_vnd)
                FROM parking_sessions WHERE id = NEW.session_id
            )
            THEN RAISE(ABORT, 'PAYMENT_EXCEEDS_SESSION_FEE')
        END;
    END;
    """,
    """
    CREATE TRIGGER trg_payments_cap_upd
    BEFORE UPDATE OF status, amount_vnd, session_id ON payments
    FOR EACH ROW
    WHEN NEW.status = 'paid'
    BEGIN
        SELECT CASE
            WHEN (
                COALESCE((SELECT SUM(amount_vnd) FROM payments
                          WHERE session_id = NEW.session_id
                            AND status = 'paid'
                            AND (NEW.id IS NULL OR id != NEW.id)), 0) + NEW.amount_vnd
            ) > (
                SELECT COALESCE(final_fee_vnd, estimated_fee_vnd)
                FROM parking_sessions WHERE id = NEW.session_id
            )
            THEN RAISE(ABORT, 'PAYMENT_EXCEEDS_SESSION_FEE')
        END;
    END;
    """,
    # 8-9. Refunds cap guard (both INSERT and UPDATE, excluding NEW.id)
    """
    CREATE TRIGGER trg_refunds_cap_ins
    BEFORE INSERT ON refunds
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN NOT EXISTS (
                SELECT 1 FROM payments WHERE id = NEW.payment_id AND status = 'paid'
            ) THEN RAISE(ABORT, 'PAYMENT_NOT_PAID')
            WHEN NEW.status IN ('requested', 'approved', 'processing', 'completed') AND (
                COALESCE((SELECT SUM(amount_vnd) FROM refunds
                          WHERE payment_id = NEW.payment_id
                            AND status IN ('requested', 'approved', 'processing', 'completed')
                            AND (NEW.id IS NULL OR id != NEW.id)), 0) + NEW.amount_vnd
            ) > (SELECT amount_vnd FROM payments WHERE id = NEW.payment_id)
            THEN RAISE(ABORT, 'REFUND_EXCEEDS_PAID_AMOUNT')
        END;
    END;
    """,
    """
    CREATE TRIGGER trg_refunds_cap_upd
    BEFORE UPDATE OF payment_id, amount_vnd, status ON refunds
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN NOT EXISTS (
                SELECT 1 FROM payments WHERE id = NEW.payment_id AND status = 'paid'
            ) THEN RAISE(ABORT, 'PAYMENT_NOT_PAID')
            WHEN NEW.status IN ('requested', 'approved', 'processing', 'completed') AND (
                COALESCE((SELECT SUM(amount_vnd) FROM refunds
                          WHERE payment_id = NEW.payment_id
                            AND status IN ('requested', 'approved', 'processing', 'completed')
                            AND (NEW.id IS NULL OR id != NEW.id)), 0) + NEW.amount_vnd
            ) > (SELECT amount_vnd FROM payments WHERE id = NEW.payment_id)
            THEN RAISE(ABORT, 'REFUND_EXCEEDS_PAID_AMOUNT')
        END;
    END;
    """,
    # 10-11. Append-only audit_logs
    """
    CREATE TRIGGER trg_audit_logs_no_update
    BEFORE UPDATE ON audit_logs
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'AUDIT_LOG_IMMUTABLE');
    END;
    """,
    """
    CREATE TRIGGER trg_audit_logs_no_delete
    BEFORE DELETE ON audit_logs
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'AUDIT_LOG_IMMUTABLE');
    END;
    """,
    # 12-13. Append-only face_consents
    """
    CREATE TRIGGER trg_face_consents_no_update
    BEFORE UPDATE ON face_consents
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'FACE_CONSENT_IMMUTABLE');
    END;
    """,
    """
    CREATE TRIGGER trg_face_consents_no_delete
    BEFORE DELETE ON face_consents
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'FACE_CONSENT_IMMUTABLE');
    END;
    """,
]

TRIGGER_NAMES: list[str] = [
    "trg_bookings_no_overlap_ins",
    "trg_bookings_no_overlap_upd",
    "trg_pricing_no_overlap_ins",
    "trg_pricing_no_overlap_upd",
    "trg_sessions_fee_floor_upd",
    "trg_payments_cap_ins",
    "trg_payments_cap_upd",
    "trg_refunds_cap_ins",
    "trg_refunds_cap_upd",
    "trg_audit_logs_no_update",
    "trg_audit_logs_no_delete",
    "trg_face_consents_no_update",
    "trg_face_consents_no_delete",
]


def upgrade() -> None:
    # 1. roles
    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.CheckConstraint("code IN ('user','operator','admin')", name="ck_roles_code"),
    )

    # 2. accounts
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("phone", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("last_login_at", sa.Text(), nullable=True),
        sa.Column("deleted_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('active','locked','suspended','deleted')",
            name="ck_accounts_status",
        ),
    )
    op.create_index("idx_accounts_role_status", "accounts", ["role_id", "status"])
    op.create_index(
        "uq_accounts_active_phone",
        "accounts",
        ["phone"],
        unique=True,
        sqlite_where=sa.text("status != 'deleted'"),
    )
    op.create_index(
        "uq_accounts_active_email",
        "accounts",
        ["email"],
        unique=True,
        sqlite_where=sa.text("email IS NOT NULL AND status != 'deleted'"),
    )

    # 3. user_profiles
    op.create_table(
        "user_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("avatar_path", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id"),
    )

    # 4. vehicles
    op.create_table(
        "vehicles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.Column("plate_number", sa.Text(), nullable=False),
        sa.Column("vehicle_type", sa.Text(), nullable=False),
        sa.Column("brand", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("color", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "account_id", name="uq_vehicles_id_account"),
        sa.CheckConstraint("vehicle_type IN ('car','motorbike')", name="ck_vehicles_type"),
        sa.CheckConstraint("is_active IN (0,1)", name="ck_vehicles_is_active"),
    )
    op.create_index(
        "uq_vehicles_one_active_per_account",
        "vehicles",
        ["account_id"],
        unique=True,
        sqlite_where=sa.text("is_active = 1 AND account_id IS NOT NULL"),
    )
    op.create_index(
        "uq_vehicles_active_plate",
        "vehicles",
        ["plate_number"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
    )

    # 5. vehicle_plate_change_requests
    op.create_table(
        "vehicle_plate_change_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("requested_by_account_id", sa.Integer(), nullable=False),
        sa.Column("old_plate_number", sa.Text(), nullable=False),
        sa.Column("old_vehicle_type", sa.Text(), nullable=False),
        sa.Column("new_plate_number", sa.Text(), nullable=False),
        sa.Column("new_vehicle_type", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_image_path", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reviewed_by_account_id", sa.Integer(), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requested_by_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["vehicle_id", "requested_by_account_id"],
            ["vehicles.id", "vehicles.account_id"],
            ondelete="RESTRICT",
            name="fk_plate_req_vehicle_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("old_vehicle_type IN ('car','motorbike')", name="ck_plate_req_old_type"),
        sa.CheckConstraint("new_vehicle_type IN ('car','motorbike')", name="ck_plate_req_new_type"),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected','cancelled')",
            name="ck_plate_req_status",
        ),
    )
    op.create_index(
        "uq_plate_req_pending_vehicle",
        "vehicle_plate_change_requests",
        ["vehicle_id"],
        unique=True,
        sqlite_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "idx_plate_req_status_created",
        "vehicle_plate_change_requests",
        ["status", "created_at"],
    )

    # 6. face_profiles
    op.create_table(
        "face_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("embedding_file_path", sa.Text(), nullable=True),
        sa.Column("embedding_sha256", sa.Text(), nullable=True),
        sa.Column("encryption_key_id", sa.Text(), nullable=True),
        sa.Column("embedding_model_version", sa.Text(), nullable=False),
        sa.Column("sample_image_path", sa.Text(), nullable=True),
        sa.Column("sample_image_sha256", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("embedding_deleted_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id"),
        sa.CheckConstraint(
            "status IN ('pending_verification','active','revoked','deleted')",
            name="ck_face_profiles_status",
        ),
    )

    # 7. face_consents
    op.create_table(
        "face_consents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("face_profile_id", sa.Integer(), nullable=True),
        sa.Column("consent_version", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("consented_at", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["face_profile_id"], ["face_profiles.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("action IN ('granted','withdrawn')", name="ck_face_consents_action"),
    )
    op.execute(
        "CREATE INDEX idx_face_consents_account_time ON face_consents (account_id, consented_at DESC);"
    )

    # 8. file_deletion_queue
    op.create_table(
        "file_deletion_queue",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_retries", sa.Integer(), server_default="5", nullable=False),
        sa.Column("next_retry_at", sa.Text(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "entity_type IN ('face_profile','gate_event','parking_session','plate_change_request','user_profile')",
            name="ck_deletion_queue_entity_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending','processing','completed','failed')",
            name="ck_deletion_queue_status",
        ),
        sa.CheckConstraint("retry_count >= 0", name="ck_deletion_queue_retry_count"),
        sa.CheckConstraint("max_retries > 0", name="ck_deletion_queue_max_retries"),
    )
    op.create_index("idx_deletion_queue_poll", "file_deletion_queue", ["status", "next_retry_at"])
    op.create_index(
        "uq_deletion_queue_pending_path",
        "file_deletion_queue",
        ["file_path"],
        unique=True,
        sqlite_where=sa.text("status IN ('pending','processing')"),
    )

    # 9. parking_zones
    op.create_table(
        "parking_zones",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("vehicle_type", sa.Text(), nullable=False),
        sa.Column("floor", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.CheckConstraint("vehicle_type IN ('car','motorbike')", name="ck_zones_vehicle_type"),
        sa.CheckConstraint("is_active IN (0,1)", name="ck_zones_is_active"),
    )

    # 10. parking_slots
    op.create_table(
        "parking_slots",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("zone_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("slot_type", sa.Text(), server_default="standard", nullable=False),
        sa.Column("status", sa.Text(), server_default="available", nullable=False),
        sa.Column("is_active", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["zone_id"], ["parking_zones.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.CheckConstraint(
            "slot_type IN ('standard','ev','disabled','vip')",
            name="ck_slots_type",
        ),
        sa.CheckConstraint(
            "status IN ('available','occupied','reserved','blocked','maintenance')",
            name="ck_slots_status",
        ),
        sa.CheckConstraint("is_active IN (0,1)", name="ck_slots_is_active"),
    )
    op.create_index("idx_parking_slots_zone_status", "parking_slots", ["zone_id", "status", "is_active"])

    # 11. parking_maps
    op.create_table(
        "parking_maps",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("floor", sa.Text(), nullable=False),
        sa.Column("width_px", sa.Integer(), nullable=False),
        sa.Column("height_px", sa.Integer(), nullable=False),
        sa.Column("background_image_path", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("is_active", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by_account_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["created_by_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("width_px > 0", name="ck_maps_width"),
        sa.CheckConstraint("height_px > 0", name="ck_maps_height"),
        sa.CheckConstraint("is_active IN (0,1)", name="ck_maps_is_active"),
    )
    op.create_index(
        "uq_parking_maps_one_active_per_floor",
        "parking_maps",
        ["floor"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
    )

    # 12. parking_map_elements
    op.create_table(
        "parking_map_elements",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("map_id", sa.Integer(), nullable=False),
        sa.Column("slot_id", sa.Integer(), nullable=True),
        sa.Column("element_type", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("x", sa.Float(), nullable=False),
        sa.Column("y", sa.Float(), nullable=False),
        sa.Column("width", sa.Float(), nullable=False),
        sa.Column("height", sa.Float(), nullable=False),
        sa.Column("rotation_deg", sa.Float(), server_default="0", nullable=False),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["map_id"], ["parking_maps.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["slot_id"], ["parking_slots.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "element_type IN ('slot','lane','gate_in','gate_out','wall','pillar','label')",
            name="ck_map_elements_type",
        ),
        sa.CheckConstraint("width > 0", name="ck_map_elements_width"),
        sa.CheckConstraint("height > 0", name="ck_map_elements_height"),
        sa.CheckConstraint(
            "(element_type = 'slot' AND slot_id IS NOT NULL) OR (element_type != 'slot' AND slot_id IS NULL)",
            name="ck_map_elements_slot_coupling",
        ),
    )
    op.create_index(
        "uq_map_elements_slot_per_map",
        "parking_map_elements",
        ["map_id", "slot_id"],
        unique=True,
        sqlite_where=sa.text("slot_id IS NOT NULL"),
    )

    # 13. pricing_configs
    op.create_table(
        "pricing_configs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("zone_id", sa.Integer(), nullable=True),
        sa.Column("vehicle_type", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("base_minutes", sa.Integer(), nullable=False),
        sa.Column("base_fee_vnd", sa.Integer(), nullable=False),
        sa.Column("extra_unit_minutes", sa.Integer(), nullable=False),
        sa.Column("extra_unit_fee_vnd", sa.Integer(), nullable=False),
        sa.Column("grace_period_minutes", sa.Integer(), server_default="15", nullable=False),
        sa.Column("minimum_fee_vnd", sa.Integer(), nullable=True),
        sa.Column("daily_max_fee_vnd", sa.Integer(), nullable=True),
        sa.Column("overnight_fee_vnd", sa.Integer(), nullable=True),
        sa.Column("effective_from", sa.Text(), nullable=False),
        sa.Column("effective_to", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by_account_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["zone_id"], ["parking_zones.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("vehicle_type IN ('car','motorbike')", name="ck_pricing_vehicle_type"),
        sa.CheckConstraint("base_minutes >= 0", name="ck_pricing_base_minutes"),
        sa.CheckConstraint("base_fee_vnd >= 0", name="ck_pricing_base_fee"),
        sa.CheckConstraint("extra_unit_minutes > 0", name="ck_pricing_extra_unit_minutes"),
        sa.CheckConstraint("extra_unit_fee_vnd >= 0", name="ck_pricing_extra_unit_fee"),
        sa.CheckConstraint("grace_period_minutes >= 0", name="ck_pricing_grace_period"),
        sa.CheckConstraint(
            "minimum_fee_vnd IS NULL OR minimum_fee_vnd >= 0",
            name="ck_pricing_minimum_fee",
        ),
        sa.CheckConstraint(
            "daily_max_fee_vnd IS NULL OR daily_max_fee_vnd >= 0",
            name="ck_pricing_daily_max",
        ),
        sa.CheckConstraint(
            "overnight_fee_vnd IS NULL OR overnight_fee_vnd >= 0",
            name="ck_pricing_overnight_fee",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="ck_pricing_effective_window",
        ),
        sa.CheckConstraint("is_active IN (0,1)", name="ck_pricing_is_active"),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_pricing_one_open_active "
        "ON pricing_configs (vehicle_type, COALESCE(zone_id, 0)) "
        "WHERE is_active = 1 AND effective_to IS NULL;"
    )
    op.create_index(
        "idx_pricing_lookup",
        "pricing_configs",
        ["vehicle_type", "zone_id", "is_active", "effective_from", "effective_to"],
    )

    # 14. bookings
    op.create_table(
        "bookings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("booking_code", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("slot_id", sa.Integer(), nullable=False),
        sa.Column("reserved_start_at", sa.Text(), nullable=False),
        sa.Column("reserved_end_at", sa.Text(), nullable=False),
        sa.Column("grace_expires_at", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("cancelled_at", sa.Text(), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["slot_id"], ["parking_slots.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["vehicle_id", "account_id"],
            ["vehicles.id", "vehicles.account_id"],
            ondelete="RESTRICT",
            name="fk_bookings_vehicle_owner",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("booking_code"),
        sa.UniqueConstraint("id", "vehicle_id", "slot_id", name="uq_bookings_id_vehicle_slot"),
        sa.CheckConstraint("reserved_end_at > reserved_start_at", name="ck_bookings_time_window"),
        sa.CheckConstraint(
            "status IN ('pending','confirmed','checked_in','expired','cancelled','no_show')",
            name="ck_bookings_status",
        ),
    )
    op.create_index(
        "idx_bookings_slot_window",
        "bookings",
        ["slot_id", "status", "reserved_start_at", "reserved_end_at"],
    )
    op.execute(
        "CREATE INDEX idx_bookings_account_created ON bookings (account_id, created_at DESC);"
    )
    op.create_index("idx_bookings_grace_expiry", "bookings", ["status", "grace_expires_at"])

    # 15. parking_sessions
    op.create_table(
        "parking_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_code", sa.Text(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.Column("booking_id", sa.Integer(), nullable=True),
        sa.Column("slot_id", sa.Integer(), nullable=False),
        sa.Column("pricing_config_id", sa.Integer(), nullable=False),
        sa.Column("snapshot_pricing_name", sa.Text(), nullable=False),
        sa.Column("snapshot_base_minutes", sa.Integer(), nullable=False),
        sa.Column("snapshot_base_fee_vnd", sa.Integer(), nullable=False),
        sa.Column("snapshot_extra_unit_minutes", sa.Integer(), nullable=False),
        sa.Column("snapshot_extra_unit_fee_vnd", sa.Integer(), nullable=False),
        sa.Column("snapshot_minimum_fee_vnd", sa.Integer(), nullable=True),
        sa.Column("snapshot_daily_max_fee_vnd", sa.Integer(), nullable=True),
        sa.Column("snapshot_overnight_fee_vnd", sa.Integer(), nullable=True),
        sa.Column("snapshot_pricing_json", sa.Text(), nullable=False),
        sa.Column("entry_plate_number", sa.Text(), nullable=False),
        sa.Column("entry_image_path", sa.Text(), nullable=True),
        sa.Column("exit_image_path", sa.Text(), nullable=True),
        sa.Column("check_in_at", sa.Text(), nullable=False),
        sa.Column("check_out_at", sa.Text(), nullable=True),
        sa.Column("estimated_fee_vnd", sa.Integer(), server_default="0", nullable=False),
        sa.Column("final_fee_vnd", sa.Integer(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_by_operator_id", sa.Integer(), nullable=True),
        sa.Column("closed_by_operator_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["slot_id"], ["parking_slots.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["pricing_config_id"], ["pricing_configs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_operator_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["closed_by_operator_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["vehicle_id", "account_id"],
            ["vehicles.id", "vehicles.account_id"],
            ondelete="RESTRICT",
            name="fk_sessions_vehicle_owner",
        ),
        sa.ForeignKeyConstraint(
            ["booking_id", "vehicle_id", "slot_id"],
            ["bookings.id", "bookings.vehicle_id", "bookings.slot_id"],
            ondelete="RESTRICT",
            name="fk_sessions_booking_match",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_code"),
        sa.UniqueConstraint("booking_id"),
        sa.CheckConstraint("estimated_fee_vnd >= 0", name="ck_sessions_estimated_fee"),
        sa.CheckConstraint(
            "final_fee_vnd IS NULL OR final_fee_vnd >= 0",
            name="ck_sessions_final_fee",
        ),
        sa.CheckConstraint(
            "status IN ('active','paid_waiting_exit','exited_unpaid','completed','cancelled','disputed')",
            name="ck_sessions_status",
        ),
    )
    op.create_index(
        "uq_sessions_one_active_per_vehicle",
        "parking_sessions",
        ["vehicle_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('active','paid_waiting_exit')"),
    )
    op.create_index("idx_sessions_slot_active", "parking_sessions", ["slot_id", "status"])
    op.create_index("idx_sessions_vehicle_unpaid", "parking_sessions", ["vehicle_id", "status"])
    op.execute(
        "CREATE INDEX idx_sessions_status_checkin ON parking_sessions (status, check_in_at DESC);"
    )

    # 16. payments
    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("payment_code", sa.Text(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("qr_payload", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("paid_at", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["parking_sessions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("payment_code"),
        sa.CheckConstraint("amount_vnd >= 0", name="ck_payments_amount"),
        sa.CheckConstraint(
            "method IN ('qr_bank','cash','wallet','manual')",
            name="ck_payments_method",
        ),
        sa.CheckConstraint(
            "status IN ('pending','processing','paid','failed','expired','cancelled')",
            name="ck_payments_status",
        ),
    )
    op.create_index(
        "uq_payments_one_pending_per_session",
        "payments",
        ["session_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('pending','processing')"),
    )
    op.create_index("idx_payments_session_status", "payments", ["session_id", "status"])

    # 17. payment_transactions
    op.create_table(
        "payment_transactions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("provider_tx_id", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("tx_type", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("raw_response_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
        sa.CheckConstraint("amount_vnd >= 0", name="ck_payment_tx_amount"),
        sa.CheckConstraint("tx_type IN ('charge','verify','webhook')", name="ck_payment_tx_type"),
        sa.CheckConstraint(
            "status IN ('initiated','success','failed','timeout')",
            name="ck_payment_tx_status",
        ),
    )
    op.create_index(
        "uq_tx_provider_tx",
        "payment_transactions",
        ["provider", "provider_tx_id"],
        unique=True,
        sqlite_where=sa.text("provider_tx_id IS NOT NULL"),
    )

    # 18. refunds
    op.create_table(
        "refunds",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("refund_code", sa.Text(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("requested_by_account_id", sa.Integer(), nullable=False),
        sa.Column("approved_by_account_id", sa.Integer(), nullable=True),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("provider_refund_id", sa.Text(), nullable=True),
        sa.Column("processed_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requested_by_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["approved_by_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("refund_code"),
        sa.CheckConstraint("amount_vnd > 0", name="ck_refunds_amount"),
        sa.CheckConstraint(
            "status IN ('requested','approved','processing','completed','rejected','failed')",
            name="ck_refunds_status",
        ),
    )
    op.create_index("idx_refunds_payment_status", "refunds", ["payment_id", "status"])

    # 19. devices
    op.create_table(
        "devices",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("device_type", sa.Text(), nullable=False),
        sa.Column("zone_id", sa.Integer(), nullable=True),
        sa.Column("lane_direction", sa.Text(), server_default="none", nullable=False),
        sa.Column("mqtt_topic", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("last_heartbeat_at", sa.Text(), nullable=True),
        sa.Column("firmware_version", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["zone_id"], ["parking_zones.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_code"),
        sa.CheckConstraint(
            "device_type IN ('camera','barrier','loop_sensor','edge_node')",
            name="ck_devices_type",
        ),
        sa.CheckConstraint(
            "lane_direction IN ('in','out','both','none')",
            name="ck_devices_lane_direction",
        ),
        sa.CheckConstraint(
            "status IN ('online','offline','maintenance','error')",
            name="ck_devices_status",
        ),
    )

    # 20. cameras
    op.create_table(
        "cameras",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("stream_url", sa.Text(), nullable=False),
        sa.Column("resolution", sa.Text(), nullable=False),
        sa.Column("fps", sa.Integer(), nullable=False),
        sa.Column("ai_enabled", sa.Integer(), server_default="1", nullable=False),
        sa.Column("confidence_threshold", sa.Float(), server_default="0.85", nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id"),
        sa.CheckConstraint("fps > 0", name="ck_cameras_fps"),
        sa.CheckConstraint("ai_enabled IN (0,1)", name="ck_cameras_ai_enabled"),
        sa.CheckConstraint(
            "confidence_threshold >= 0.0 AND confidence_threshold <= 1.0",
            name="ck_cameras_confidence",
        ),
    )

    # 21. gate_events
    op.create_table(
        "gate_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("device_event_id", sa.Text(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=True),
        sa.Column("operator_account_id", sa.Integer(), nullable=True),
        sa.Column("lane_direction", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("detected_plate", sa.Text(), nullable=True),
        sa.Column("ai_confidence", sa.Float(), nullable=True),
        sa.Column("snapshot_image_path", sa.Text(), nullable=True),
        sa.Column("sensor_confirmed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["session_id"], ["parking_sessions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["operator_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "device_event_id", name="uq_gate_events_device_event"),
        sa.CheckConstraint("lane_direction IN ('in','out')", name="ck_gate_events_lane"),
        sa.CheckConstraint(
            "event_type IN ('plate_detected','face_detected','entry_requested',"
            "'exit_requested','barrier_open_commanded','vehicle_passed_confirmed',"
            "'barrier_closed','sensor_timeout','access_denied','manual_override')",
            name="ck_gate_events_type",
        ),
        sa.CheckConstraint("sensor_confirmed IN (0,1)", name="ck_gate_events_sensor_bool"),
        sa.CheckConstraint(
            "sensor_confirmed = 0 OR event_type = 'vehicle_passed_confirmed'",
            name="ck_gate_events_sensor_only_passed",
        ),
    )
    op.execute("CREATE INDEX idx_gate_events_time ON gate_events (occurred_at DESC);")
    op.create_index("idx_gate_events_session", "gate_events", ["session_id"])

    # 22. notifications
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("channel", sa.Text(), server_default="in_app", nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("reference_type", sa.Text(), nullable=True),
        sa.Column("reference_id", sa.Text(), nullable=True),
        sa.Column("is_read", sa.Integer(), server_default="0", nullable=False),
        sa.Column("read_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("channel = 'in_app'", name="ck_notifications_channel"),
        sa.CheckConstraint(
            "category IN ('booking','session','payment','plate_change','system')",
            name="ck_notifications_category",
        ),
        sa.CheckConstraint("is_read IN (0,1)", name="ck_notifications_is_read"),
    )
    op.execute(
        "CREATE INDEX idx_notifications_account_unread "
        "ON notifications (account_id, is_read, created_at DESC);"
    )

    # 23. audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actor_account_id", sa.Integer(), nullable=True),
        sa.Column("actor_role", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.Text(), nullable=False),
        sa.Column("before_json", sa.Text(), nullable=True),
        sa.Column("after_json", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["actor_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_audit_entity", "audit_logs", ["entity_type", "entity_id"])
    op.execute(
        "CREATE INDEX idx_audit_actor_time ON audit_logs (actor_account_id, created_at DESC);"
    )

    # Create all SQLite triggers after tables exist
    for trigger_sql in TRIGGERS:
        op.execute(trigger_sql)

    # Seed the 3 standard RBAC roles (no default Admin account or password)
    now_iso = format_utc_iso(utc_now())
    roles_table = sa.table(
        "roles",
        sa.column("code", sa.Text()),
        sa.column("name", sa.Text()),
        sa.column("description", sa.Text()),
        sa.column("created_at", sa.Text()),
    )
    op.bulk_insert(
        roles_table,
        [
            {
                "code": "user",
                "name": "User",
                "description": "Registered driver account",
                "created_at": now_iso,
            },
            {
                "code": "operator",
                "name": "Operator",
                "description": "Gate and floor monitoring operator",
                "created_at": now_iso,
            },
            {
                "code": "admin",
                "name": "Admin",
                "description": "System administrator",
                "created_at": now_iso,
            },
        ],
    )


def downgrade() -> None:
    for trigger_name in reversed(TRIGGER_NAMES):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger_name};")

    # Drop tables in strict reverse FK dependency order
    op.drop_table("audit_logs")
    op.drop_table("notifications")
    op.drop_table("gate_events")
    op.drop_table("cameras")
    op.drop_table("devices")
    op.drop_table("refunds")
    op.drop_table("payment_transactions")
    op.drop_table("payments")
    op.drop_table("parking_sessions")
    op.drop_table("bookings")
    op.drop_table("pricing_configs")
    op.drop_table("parking_map_elements")
    op.drop_table("parking_maps")
    op.drop_table("parking_slots")
    op.drop_table("parking_zones")
    op.drop_table("file_deletion_queue")
    op.drop_table("face_consents")
    op.drop_table("face_profiles")
    op.drop_table("vehicle_plate_change_requests")
    op.drop_table("vehicles")
    op.drop_table("user_profiles")
    op.drop_table("accounts")
    op.drop_table("roles")

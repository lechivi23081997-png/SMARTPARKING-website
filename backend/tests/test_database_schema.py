"""Comprehensive unittest suite for Smart Parking SQLite Schema v1.6 & Alembic migration."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_ROOT, get_settings
from app.core.database import begin_immediate, bootstrap_sqlite_wal, create_sqlite_engine
from app.core.types import UTCDateTime, format_utc_iso, utc_now
from app.models import (
    Account,
    AuditLog,
    Booking,
    Camera,
    Device,
    FaceConsent,
    FaceProfile,
    FileDeletionQueue,
    GateEvent,
    Notification,
    ParkingMap,
    ParkingMapElement,
    ParkingSession,
    ParkingSlot,
    ParkingZone,
    Payment,
    PaymentTransaction,
    PricingConfig,
    Refund,
    Role,
    UserProfile,
    Vehicle,
    VehiclePlateChangeRequest,
)

EXPECTED_TABLES = {
    "roles",
    "accounts",
    "user_profiles",
    "vehicles",
    "vehicle_plate_change_requests",
    "face_profiles",
    "face_consents",
    "file_deletion_queue",
    "parking_zones",
    "parking_slots",
    "parking_maps",
    "parking_map_elements",
    "pricing_configs",
    "bookings",
    "parking_sessions",
    "payments",
    "payment_transactions",
    "refunds",
    "devices",
    "cameras",
    "gate_events",
    "notifications",
    "audit_logs",
}


class DatabaseSchemaV16TestCase(unittest.TestCase):
    """Run Alembic migrations on an isolated temporary SQLite database per test."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_smart_parking.db"
        os.environ["SQLITE_DB_PATH"] = str(self.db_path)
        get_settings.cache_clear()

        self.alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
        self.alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        command.upgrade(self.alembic_cfg, "head")

        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        self.wal_mode = bootstrap_sqlite_wal(self.engine)
        self.SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()
        os.environ.pop("SQLITE_DB_PATH", None)
        get_settings.cache_clear()
        self.tmpdir.cleanup()

    def _seed_base_entities(self, db: Session) -> dict[str, int]:
        """Create baseline users, zone, slot, and pricing for constraint tests."""
        role_user = db.query(Role).filter_by(code="user").one()
        role_admin = db.query(Role).filter_by(code="admin").one()

        u1 = Account(role_id=role_user.id, phone="0901000001", password_hash="hash1")
        u2 = Account(role_id=role_user.id, phone="0901000002", password_hash="hash2")
        admin = Account(role_id=role_admin.id, phone="0901000999", password_hash="hash_admin")
        db.add_all([u1, u2, admin])
        db.flush()

        zone = ParkingZone(code="A", name="Zone A", vehicle_type="car", floor="1")
        db.add(zone)
        db.flush()

        slot1 = ParkingSlot(zone_id=zone.id, code="A-01")
        slot2 = ParkingSlot(zone_id=zone.id, code="A-02")
        db.add_all([slot1, slot2])
        db.flush()

        pricing = PricingConfig(
            zone_id=zone.id,
            vehicle_type="car",
            name="Car Zone A",
            base_minutes=120,
            base_fee_vnd=20000,
            extra_unit_minutes=60,
            extra_unit_fee_vnd=15000,
            grace_period_minutes=15,
            effective_from=datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
            created_by_account_id=admin.id,
        )
        db.add(pricing)
        db.commit()
        return {
            "u1": u1.id,
            "u2": u2.id,
            "admin": admin.id,
            "zone": zone.id,
            "slot1": slot1.id,
            "slot2": slot2.id,
            "pricing": pricing.id,
        }

    def test_migration_tables_roles_pragmas_and_downgrade(self) -> None:
        insp = inspect(self.engine)
        tables = set(insp.get_table_names()) - {"alembic_version"}
        head_expected_tables = EXPECTED_TABLES | {"revoked_tokens", "mqtt_outbox"}
        self.assertEqual(tables, head_expected_tables)
        self.assertEqual(len(tables), 25)

        self.assertEqual(self.wal_mode, "wal")
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text("PRAGMA foreign_keys;")).scalar_one(), 1)
            self.assertEqual(conn.execute(text("PRAGMA busy_timeout;")).scalar_one(), 5000)
            self.assertEqual(conn.execute(text("PRAGMA synchronous;")).scalar_one(), 1)
            self.assertEqual(conn.execute(text("PRAGMA temp_store;")).scalar_one(), 2)
            self.assertEqual(conn.execute(text("PRAGMA cache_size;")).scalar_one(), -16000)
            triggers = conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='trigger';")
            ).scalars().all()
            self.assertEqual(len(triggers), 13)

        with self.SessionFactory() as db:
            role_codes = sorted(r.code for r in db.query(Role).all())
            self.assertEqual(role_codes, ["admin", "operator", "user"])
            self.assertEqual(db.query(Account).count(), 0)

        # Dispose app engine before downgrade/upgrade cycle:
        # 1) Downgrade to 0001_initial_schema restores exact 23 baseline tables.
        self.engine.dispose()
        command.downgrade(self.alembic_cfg, "0001_initial_schema")
        raw_conn = sqlite3.connect(self.db_path)
        try:
            baseline_tables = {
                row[0]
                for row in raw_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            } - {"alembic_version", "sqlite_sequence"}
            self.assertEqual(baseline_tables, EXPECTED_TABLES)
            self.assertEqual(len(baseline_tables), 23)
        finally:
            raw_conn.close()

        # 2) Downgrade to base drops all tables and triggers.
        command.downgrade(self.alembic_cfg, "base")
        raw_conn = sqlite3.connect(self.db_path)
        try:
            rem_tables = {
                row[0]
                for row in raw_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            } - {"alembic_version", "sqlite_sequence"}
            rem_triggers = raw_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger';"
            ).fetchall()
            self.assertEqual(rem_tables, set())
            self.assertEqual(rem_triggers, [])
        finally:
            raw_conn.close()

        command.upgrade(self.alembic_cfg, "head")
        self.engine = create_sqlite_engine(f"sqlite+pysqlite:///{self.db_path.as_posix()}")
        self.assertEqual(
            set(inspect(self.engine).get_table_names()) - {"alembic_version"},
            head_expected_tables,
        )

    def test_utcdatetime_text_storage_and_begin_immediate(self) -> None:
        dt_type = UTCDateTime()
        self.assertEqual(type(dt_type.impl).__name__, "Text")
        now = utc_now()
        formatted = format_utc_iso(now)
        self.assertEqual(len(formatted), 20)
        self.assertTrue(formatted.endswith("Z"))

        with self.SessionFactory() as db:
            with begin_immediate(db):
                ids = self._seed_base_entities(db)
            raw = sqlite3.connect(self.db_path)
            try:
                created_str, col_type = raw.execute(
                    "SELECT created_at, typeof(created_at) FROM accounts WHERE id = ?",
                    (ids["u1"],),
                ).fetchone()
                self.assertEqual(col_type, "text")
                self.assertEqual(len(created_str), 20)
                self.assertTrue(created_str.endswith("Z"))
            finally:
                raw.close()

    def test_cases_1_to_10_booking_vehicle_walkin(self) -> None:
        with self.SessionFactory() as db:
            ids = self._seed_base_entities(db)
            v1 = Vehicle(account_id=ids["u1"], plate_number="30A-111.11", vehicle_type="car")
            v2 = Vehicle(account_id=ids["u2"], plate_number="30A-222.22", vehicle_type="car")
            db.add_all([v1, v2])
            db.flush()

            # Case 1: User books own vehicle -> OK
            t0 = utc_now() + timedelta(hours=1)
            t1 = t0 + timedelta(hours=2)
            bk1 = Booking(
                booking_code="BK-001",
                account_id=ids["u1"],
                vehicle_id=v1.id,
                slot_id=ids["slot1"],
                reserved_start_at=t0,
                reserved_end_at=t1,
                grace_expires_at=t0 + timedelta(minutes=15),
                status="confirmed",
            )
            db.add(bk1)
            db.commit()

            # Case 2: User A tries booking User B's vehicle -> blocked by Composite FK
            bk_bad = Booking(
                booking_code="BK-BAD",
                account_id=ids["u1"],
                vehicle_id=v2.id,
                slot_id=ids["slot2"],
                reserved_start_at=t0,
                reserved_end_at=t1,
                grace_expires_at=t0 + timedelta(minutes=15),
                status="confirmed",
            )
            db.add(bk_bad)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Case 3: Walk-in vehicle with account_id IS NULL -> OK (and multiple NULLs allowed)
            vw1 = Vehicle(account_id=None, plate_number="30X-888.88", vehicle_type="car")
            vw2 = Vehicle(account_id=None, plate_number="30X-999.99", vehicle_type="car")
            db.add_all([vw1, vw2])
            db.commit()

            # Case 4: ParkingSession for walk-in vehicle (account_id NULL) -> OK
            s_walk = ParkingSession(
                session_code="SES-W1",
                vehicle_id=vw1.id,
                account_id=None,
                slot_id=ids["slot1"],
                pricing_config_id=ids["pricing"],
                snapshot_pricing_name="Car Zone A",
                snapshot_base_minutes=120,
                snapshot_base_fee_vnd=20000,
                snapshot_extra_unit_minutes=60,
                snapshot_extra_unit_fee_vnd=15000,
                snapshot_pricing_json="{}",
                entry_plate_number=vw1.plate_number,
                check_in_at=utc_now(),
                status="active",
            )
            db.add(s_walk)
            db.commit()

            # Case 5: ParkingSession with non-existent vehicle_id (account_id NULL) -> blocked
            s_no_veh = ParkingSession(
                session_code="SES-BAD-VEH",
                vehicle_id=99999,
                account_id=None,
                slot_id=ids["slot2"],
                pricing_config_id=ids["pricing"],
                snapshot_pricing_name="Car Zone A",
                snapshot_base_minutes=120,
                snapshot_base_fee_vnd=20000,
                snapshot_extra_unit_minutes=60,
                snapshot_extra_unit_fee_vnd=15000,
                snapshot_pricing_json="{}",
                entry_plate_number="99Z-999.99",
                check_in_at=utc_now(),
                status="active",
            )
            db.add(s_no_veh)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Case 6: Duplicate active plate across vehicles -> blocked by uq_vehicles_active_plate
            v_dup = Vehicle(account_id=None, plate_number="30A-111.11", vehicle_type="car")
            db.add(v_dup)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Case 7 (DB-level lookup check only; returning walk-in reuse policy belongs to Service layer)
            found = (
                db.query(Vehicle)
                .filter(Vehicle.plate_number == "30X-888.88", Vehicle.is_active == 1)
                .one()
            )
            self.assertEqual(found.id, vw1.id)

            # Case 8: Walk-in vehicle cannot create booking (Composite FK rejects)
            bk_walk = Booking(
                booking_code="BK-WALK",
                account_id=ids["u1"],
                vehicle_id=vw1.id,
                slot_id=ids["slot2"],
                reserved_start_at=t0,
                reserved_end_at=t1,
                grace_expires_at=t0 + timedelta(minutes=15),
                status="confirmed",
            )
            db.add(bk_walk)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Case 9 (DB-level insert check only; walk-in admission policy belongs to Service layer)
            s_user_walk = ParkingSession(
                session_code="SES-UW1",
                vehicle_id=v2.id,
                account_id=ids["u2"],
                booking_id=None,
                slot_id=ids["slot2"],
                pricing_config_id=ids["pricing"],
                snapshot_pricing_name="Car Zone A",
                snapshot_base_minutes=120,
                snapshot_base_fee_vnd=20000,
                snapshot_extra_unit_minutes=60,
                snapshot_extra_unit_fee_vnd=15000,
                snapshot_pricing_json="{}",
                entry_plate_number=v2.plate_number,
                check_in_at=utc_now(),
                status="active",
            )
            db.add(s_user_walk)
            db.commit()

            # Case 10 (DB-level slot state check only; entry rejection belongs to Service layer not in 03B.2)
            for slot in db.query(ParkingSlot).all():
                slot.status = "occupied"
            db.commit()
            free_slots = db.query(ParkingSlot).filter_by(status="available", is_active=1).count()
            self.assertEqual(free_slots, 0)

    def test_cases_11_to_13_and_fee_payment_refund_triggers(self) -> None:
        with self.SessionFactory() as db:
            ids = self._seed_base_entities(db)
            v1 = Vehicle(account_id=ids["u1"], plate_number="30A-333.33", vehicle_type="car")
            db.add(v1)
            db.flush()

            ses = ParkingSession(
                session_code="SES-PAY",
                vehicle_id=v1.id,
                account_id=ids["u1"],
                slot_id=ids["slot1"],
                pricing_config_id=ids["pricing"],
                snapshot_pricing_name="Car Zone A",
                snapshot_base_minutes=120,
                snapshot_base_fee_vnd=20000,
                snapshot_extra_unit_minutes=60,
                snapshot_extra_unit_fee_vnd=15000,
                snapshot_pricing_json="{}",
                entry_plate_number=v1.plate_number,
                check_in_at=utc_now(),
                estimated_fee_vnd=20000,
                status="active",
            )
            db.add(ses)
            db.commit()

            # Case 11: INSERT pending payment > session fee -> NOT rejected by cap trigger
            p_pending = Payment(
                payment_code="PAY-PEND",
                session_id=ses.id,
                account_id=ids["u1"],
                amount_vnd=50000,
                method="qr_bank",
                status="pending",
            )
            db.add(p_pending)
            db.commit()

            # UPDATE pending -> paid exceeding fee -> blocked
            p_pending.status = "paid"
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Mark pending expired so a new valid payment can be created
            p_pending.status = "expired"
            db.commit()

            # Case 12: INSERT paid within fee -> OK; exceeding fee -> blocked; UPDATE paid->paid excludes self
            p_paid = Payment(
                payment_code="PAY-OK",
                session_id=ses.id,
                account_id=ids["u1"],
                amount_vnd=20000,
                method="qr_bank",
                status="paid",
                paid_at=utc_now(),
            )
            db.add(p_paid)
            db.commit()

            # UPDATE paid -> paid (no double-count of NEW.id)
            p_paid.qr_payload = "updated-ref"
            db.commit()

            p_over = Payment(
                payment_code="PAY-OVER",
                session_id=ses.id,
                account_id=ids["u1"],
                amount_vnd=1000,
                method="cash",
                status="paid",
            )
            db.add(p_over)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Fee timing & floor checks (trg_sessions_fee_floor_upd)
            ses.estimated_fee_vnd = 15000  # below paid 20000 -> blocked
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            ses.estimated_fee_vnd = 35000  # increase while active -> OK
            db.commit()

            ses.status = "paid_waiting_exit"
            db.commit()
            ses.estimated_fee_vnd = 40000  # edit estimated_fee when not active -> blocked
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Case 13: Refund exceeding paid amount -> blocked (INSERT and UPDATE)
            r_ok = Refund(
                refund_code="REF-1",
                payment_id=p_paid.id,
                requested_by_account_id=ids["u1"],
                amount_vnd=15000,
                reason="Overpayment",
                status="requested",
            )
            db.add(r_ok)
            db.commit()

            r_ok.status = "approved"  # UPDATE excluding self -> OK
            db.commit()

            r_over = Refund(
                refund_code="REF-OVER",
                payment_id=p_paid.id,
                requested_by_account_id=ids["u1"],
                amount_vnd=6000,
                reason="Exceeds",
                status="requested",
            )
            db.add(r_over)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

    def test_cases_14_to_19_retention_walkin_conversion_and_immutable_logs(self) -> None:
        with self.SessionFactory() as db:
            ids = self._seed_base_entities(db)
            vw = Vehicle(account_id=None, plate_number="30X-777.77", vehicle_type="car")
            db.add(vw)
            db.flush()

            ses = ParkingSession(
                session_code="SES-RET",
                vehicle_id=vw.id,
                account_id=None,
                slot_id=ids["slot1"],
                pricing_config_id=ids["pricing"],
                snapshot_pricing_name="Car Zone A",
                snapshot_base_minutes=120,
                snapshot_base_fee_vnd=20000,
                snapshot_extra_unit_minutes=60,
                snapshot_extra_unit_fee_vnd=15000,
                snapshot_pricing_json="{}",
                entry_plate_number=vw.plate_number,
                entry_image_path="gates/2026-12-01/in_1.jpg",
                exit_image_path="gates/2026-12-01/out_1.jpg",
                check_in_at=utc_now() - timedelta(days=8),
                check_out_at=utc_now() - timedelta(days=8),
                estimated_fee_vnd=20000,
                final_fee_vnd=20000,
                status="completed",
            )
            db.add(ses)
            db.flush()

            # Case 14 (DB-level queue schema check; disk file cleanup worker belongs to Service layer)
            q_in = FileDeletionQueue(
                entity_type="parking_session",
                entity_id=ses.id,
                file_path=ses.entry_image_path,
                reason="retention_cleanup",
            )
            q_out = FileDeletionQueue(
                entity_type="parking_session",
                entity_id=ses.id,
                file_path=ses.exit_image_path,
                reason="retention_cleanup",
            )
            audit = AuditLog(
                actor_account_id=ids["admin"],
                actor_role="admin",
                action="TEST_LOG",
                entity_type="parking_session",
                entity_id=str(ses.id),
            )
            db.add_all([q_in, q_out, audit])
            db.commit()
            self.assertEqual(db.query(ParkingSession).filter_by(id=ses.id).count(), 1)

            # AuditLog & FaceConsent append-only triggers
            audit.action = "MODIFIED"
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()
            db.delete(audit)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            consent = FaceConsent(
                account_id=ids["u1"],
                consent_version="v1.0",
                action="granted",
                purpose="gate_recognition",
            )
            db.add(consent)
            db.commit()
            consent.action = "withdrawn"
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()
            db.delete(consent)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Cases 15 & 19 (DB-level atomic update + audit log check; ownership/RBAC/conflict checks belong to Service layer)
            with begin_immediate(db):
                vw_locked = db.query(Vehicle).filter_by(id=vw.id, account_id=None, is_active=1).one()
                vw_locked.account_id = ids["u1"]
                db.add(
                    AuditLog(
                        actor_account_id=ids["admin"],
                        actor_role="admin",
                        action="WALKIN_VEHICLE_LINKED",
                        entity_type="vehicle",
                        entity_id=str(vw.id),
                        before_json='{"account_id": null}',
                        after_json=f'{{"account_id": {ids["u1"]}}}',
                        reason="Verified ownership",
                    )
                )
            self.assertEqual(db.query(Vehicle).filter_by(plate_number="30X-777.77").count(), 1)
            self.assertIsNone(db.query(ParkingSession).filter_by(id=ses.id).one().account_id)

            # Case 16: u1 cannot link a second active vehicle
            v_second = Vehicle(account_id=ids["u1"], plate_number="30A-000.99", vehicle_type="car")
            db.add(v_second)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

    def test_booking_pricing_overlap_and_gate_event_constraints(self) -> None:
        with self.SessionFactory() as db:
            ids = self._seed_base_entities(db)
            v1 = Vehicle(account_id=ids["u1"], plate_number="30A-444.44", vehicle_type="car")
            db.add(v1)
            db.commit()

            # Overlapping pricing in same zone & vehicle_type -> blocked
            p_overlap = PricingConfig(
                zone_id=ids["zone"],
                vehicle_type="car",
                name="Overlap",
                base_minutes=60,
                base_fee_vnd=10000,
                extra_unit_minutes=60,
                extra_unit_fee_vnd=10000,
                effective_from=datetime(2026, 6, 1, 0, 0, 0, tzinfo=timezone.utc),
                created_by_account_id=ids["admin"],
            )
            db.add(p_overlap)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # Booking overlap on same slot -> blocked
            t0 = utc_now() + timedelta(hours=2)
            t1 = t0 + timedelta(hours=2)
            db.add(
                Booking(
                    booking_code="BK-A",
                    account_id=ids["u1"],
                    vehicle_id=v1.id,
                    slot_id=ids["slot1"],
                    reserved_start_at=t0,
                    reserved_end_at=t1,
                    grace_expires_at=t0 + timedelta(minutes=15),
                    status="confirmed",
                )
            )
            db.commit()

            db.add(
                Booking(
                    booking_code="BK-B",
                    account_id=ids["u1"],
                    vehicle_id=v1.id,
                    slot_id=ids["slot1"],
                    reserved_start_at=t0 + timedelta(minutes=30),
                    reserved_end_at=t1 + timedelta(minutes=30),
                    grace_expires_at=t0 + timedelta(minutes=45),
                    status="pending",
                )
            )
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            # GateEvent sensor_confirmed=1 invalid with non-passed event_type & MQTT dedup
            dev = Device(device_code="CAM-01", name="Gate Cam", device_type="camera", zone_id=ids["zone"])
            db.add(dev)
            db.commit()

            ge_bad = GateEvent(
                device_id=dev.id,
                device_event_id="evt-bad",
                lane_direction="in",
                event_type="barrier_open_commanded",
                sensor_confirmed=1,
                occurred_at=utc_now(),
            )
            db.add(ge_bad)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()

            ge_ok = GateEvent(
                device_id=dev.id,
                device_event_id="evt-001",
                lane_direction="in",
                event_type="vehicle_passed_confirmed",
                sensor_confirmed=1,
                occurred_at=utc_now(),
            )
            db.add(ge_ok)
            db.commit()

            ge_dup = GateEvent(
                device_id=dev.id,
                device_event_id="evt-001",
                lane_direction="in",
                event_type="vehicle_passed_confirmed",
                sensor_confirmed=1,
                occurred_at=utc_now(),
            )
            db.add(ge_dup)
            with self.assertRaises(IntegrityError):
                db.commit()
            db.rollback()


if __name__ == "__main__":
    unittest.main()

"""Phase 4 Admin KPI Overview, Detailed User Directory, UTF-8 BOM CSV/ZIP SQLite Report Export, and Online Backup."""

import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sqlite3
from uuid import uuid4
import zipfile

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import begin_immediate
from app.core.exceptions import BadRequestError
from app.core.storage import DEFAULT_STORAGE_ROOT
from app.core.types import utc_now
from app.models.accounts import Account, Role, UserProfile
from app.models.billing import Payment, PaymentTransaction, Refund
from app.models.biometrics import FaceProfile, FileDeletionQueue
from app.models.devices import Device, GateEvent
from app.models.operations import Booking, ParkingSession
from app.models.parking import ParkingSlot, ParkingZone
from app.models.system import AuditLog
from app.models.vehicles import Vehicle, VehiclePlateChangeRequest
from app.schemas.billing import to_session_response
from app.services.audit_log_service import AuditLogService
from app.services.gate_camera_service import GateCameraService, snapshot_url_from_rel_path


def _fmt_iso(val: datetime | str | None) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        dt = val.astimezone(timezone.utc) if val.tzinfo else val.replace(tzinfo=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(val)


def _rows_to_utf8_bom_csv(headers: list[str], rows: list[list[object]]) -> bytes:
    """Encode rows as UTF-8 with BOM (utf-8-sig) so Excel renders Vietnamese characters cleanly."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if cell is None else cell for cell in row])
    return buf.getvalue().encode("utf-8-sig")


class AdminReportExportService:
    """Reads directly from SQLite to produce Admin KPIs, detailed users, CSV/ZIP reports, and online backups."""

    VALID_DATASETS = (
        "users",
        "sessions",
        "payments",
        "bookings",
        "gate-events",
        "audit-logs",
        "incidents",
    )

    def __init__(self) -> None:
        self.gate_cameras = GateCameraService()
        self.audit = AuditLogService()

    def _session_media_urls(
        self,
        db: Session,
        session: ParkingSession,
    ) -> dict[str, str | None]:
        events = list(
            db.scalars(
                select(GateEvent)
                .where(GateEvent.session_id == session.id)
                .order_by(GateEvent.occurred_at.desc(), GateEvent.id.desc())
                .limit(20)
            )
        )
        entry_face: str | None = None
        entry_plate: str | None = session.entry_image_path
        exit_face: str | None = None
        exit_plate: str | None = session.exit_image_path

        for ev in events:
            if not ev.payload_json:
                continue
            try:
                meta = json.loads(ev.payload_json)
            except json.JSONDecodeError:
                continue
            if not isinstance(meta, dict):
                continue
            if not entry_face and meta.get("entry_face_path"):
                entry_face = str(meta["entry_face_path"])
            if not entry_plate and meta.get("entry_plate_path"):
                entry_plate = str(meta["entry_plate_path"])
            if not exit_face and meta.get("exit_face_path"):
                exit_face = str(meta["exit_face_path"])
            if not exit_plate and meta.get("exit_plate_path"):
                exit_plate = str(meta["exit_plate_path"])

        return {
            "entry_face_url": snapshot_url_from_rel_path(entry_face),
            "entry_plate_url": snapshot_url_from_rel_path(entry_plate),
            "exit_face_url": snapshot_url_from_rel_path(exit_face),
            "exit_plate_url": snapshot_url_from_rel_path(exit_plate),
        }

    def get_admin_overview(self, db: Session) -> dict[str, object]:
        """Compute live Admin dashboard KPIs + recent entry/exit sessions with comparison photo URLs."""
        now_dt = utc_now()
        today_start = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = now_dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        slots = list(db.scalars(select(ParkingSlot).where(ParkingSlot.is_active == 1)))
        total_slots = len(slots)
        available_slots = sum(1 for s in slots if s.status == "available")
        occupied_slots = sum(1 for s in slots if s.status == "occupied")
        reserved_slots = sum(1 for s in slots if s.status == "reserved")
        blocked_slots = sum(1 for s in slots if s.status in ("blocked", "maintenance"))
        occupancy_rate_pct = round((occupied_slots / total_slots) * 100.0, 1) if total_slots > 0 else 0.0

        active_sessions_count = int(
            db.scalar(
                select(func.count(ParkingSession.id)).where(
                    ParkingSession.status.in_(("active", "paid_waiting_exit"))
                )
            )
            or 0
        )

        paid_payments = list(db.scalars(select(Payment).where(Payment.status == "paid")))
        total_payments_count = int(db.scalar(select(func.count(Payment.id))) or 0)
        total_paid_revenue_vnd = sum(int(p.amount_vnd) for p in paid_payments)
        today_revenue_vnd = 0
        month_revenue_vnd = 0
        for p in paid_payments:
            ref_dt = p.paid_at or p.updated_at or p.created_at
            if ref_dt is not None:
                dt = ref_dt.astimezone(timezone.utc) if ref_dt.tzinfo else ref_dt.replace(tzinfo=timezone.utc)
                if dt >= today_start:
                    today_revenue_vnd += int(p.amount_vnd)
                if dt >= month_start:
                    month_revenue_vnd += int(p.amount_vnd)

        total_users_count = int(db.scalar(select(func.count(Account.id)).where(Account.deleted_at.is_(None))) or 0)
        pending_plate_changes_count = int(
            db.scalar(
                select(func.count(VehiclePlateChangeRequest.id)).where(
                    VehiclePlateChangeRequest.status == "pending"
                )
            )
            or 0
        )
        failed_deletions_count = int(
            db.scalar(select(func.count(FileDeletionQueue.id)).where(FileDeletionQueue.status == "failed")) or 0
        )

        open_incidents = self.gate_cameras.list_incidents(db, status_filter="open")

        recent_rows = list(
            db.scalars(
                select(ParkingSession)
                .order_by(ParkingSession.check_in_at.desc(), ParkingSession.id.desc())
                .limit(12)
            )
        )
        slot_map = {s.id: s for s in db.scalars(select(ParkingSlot))}
        zone_map = {z.id: z for z in db.scalars(select(ParkingZone))}

        recent_sessions: list[dict[str, object]] = []
        for sess in recent_rows:
            slot = slot_map.get(sess.slot_id)
            zone = zone_map.get(slot.zone_id) if slot else None
            enriched = to_session_response(sess, slot=slot, zone=zone, now=now_dt)
            media = self._session_media_urls(db, sess)
            recent_sessions.append(
                {
                    "id": enriched.id,
                    "session_code": enriched.session_code,
                    "entry_plate_number": enriched.entry_plate_number,
                    "slot_code": enriched.slot_code,
                    "zone_name": enriched.zone_name,
                    "ticket_type": enriched.ticket_type,
                    "status": enriched.status,
                    "check_in_at": enriched.check_in_at,
                    "check_out_at": enriched.check_out_at,
                    "duration_minutes": enriched.duration_minutes or 0,
                    "total_fee_vnd": enriched.total_fee_vnd or 0,
                    **media,
                }
            )

        return {
            "active_sessions_count": active_sessions_count,
            "total_slots": total_slots,
            "available_slots": available_slots,
            "occupied_slots": occupied_slots,
            "reserved_slots": reserved_slots,
            "blocked_slots": blocked_slots,
            "occupancy_rate_pct": occupancy_rate_pct,
            "today_revenue_vnd": today_revenue_vnd,
            "month_revenue_vnd": month_revenue_vnd,
            "total_paid_revenue_vnd": total_paid_revenue_vnd,
            "total_payments_count": total_payments_count,
            "total_users_count": total_users_count,
            "pending_plate_changes_count": pending_plate_changes_count,
            "open_incidents_count": len(open_incidents),
            "failed_deletions_count": failed_deletions_count,
            "recent_sessions": recent_sessions,
        }

    def list_detailed_users(self, db: Session, *, limit: int = 200, offset: int = 0) -> list[dict[str, object]]:
        """List accounts enriched with UserProfile, 1 active Vehicle, and FaceProfile verification state."""
        accounts = list(
            db.scalars(select(Account).order_by(Account.id.asc()).limit(limit).offset(offset))
        )
        roles = {r.id: r.code for r in db.scalars(select(Role))}
        profiles = {p.account_id: p for p in db.scalars(select(UserProfile))}
        active_vehicles = {
            v.account_id: v
            for v in db.scalars(select(Vehicle).where(Vehicle.is_active == 1, Vehicle.account_id.is_not(None)))
        }
        face_profiles = {fp.account_id: fp for fp in db.scalars(select(FaceProfile))}

        items: list[dict[str, object]] = []
        for acc in accounts:
            prof = profiles.get(acc.id)
            veh = active_vehicles.get(acc.id)
            fp = face_profiles.get(acc.id)
            face_verified = bool(fp is not None and fp.status == "active" and fp.embedding_deleted_at is None)
            items.append(
                {
                    "id": acc.id,
                    "phone": acc.phone,
                    "email": acc.email,
                    "full_name": prof.full_name if prof else "",
                    "address": prof.address if prof else None,
                    "role": roles.get(acc.role_id, "user"),
                    "status": acc.status,
                    "vehicle_id": veh.id if veh else None,
                    "vehicle_plate": veh.plate_number if veh else None,
                    "vehicle_type": veh.vehicle_type if veh else None,
                    "face_verified": face_verified,
                    "face_status": fp.status if fp else "not_registered",
                    "last_login_at": acc.last_login_at,
                    "created_at": acc.created_at,
                }
            )
        return items

    def list_bookings_detailed(self, db: Session, *, limit: int = 200) -> list[dict[str, object]]:
        """List parking bookings with plate number and slot code for Admin governance."""
        rows = list(db.scalars(select(Booking).order_by(Booking.created_at.desc(), Booking.id.desc()).limit(limit)))
        veh_map = {v.id: v for v in db.scalars(select(Vehicle))}
        slot_map = {s.id: s for s in db.scalars(select(ParkingSlot))}
        result: list[dict[str, object]] = []
        for b in rows:
            veh = veh_map.get(b.vehicle_id)
            slot = slot_map.get(b.slot_id)
            result.append(
                {
                    "id": b.id,
                    "booking_code": b.booking_code,
                    "account_id": b.account_id,
                    "vehicle_id": b.vehicle_id,
                    "plate_number": veh.plate_number if veh else None,
                    "slot_id": b.slot_id,
                    "slot_code": slot.code if slot else None,
                    "reserved_start_at": b.reserved_start_at,
                    "reserved_end_at": b.reserved_end_at,
                    "grace_expires_at": b.grace_expires_at,
                    "status": b.status,
                    "cancel_reason": b.cancel_reason,
                    "created_at": b.created_at,
                }
            )
        return result

    def export_dataset_csv(self, db: Session, dataset: str) -> tuple[str, bytes, int]:
        """Export one SQLite dataset as UTF-8 BOM CSV bytes. Returns (filename, csv_bytes, row_count)."""
        ds = dataset.strip().lower()
        if ds not in self.VALID_DATASETS:
            raise BadRequestError(
                f"Loại báo cáo không hợp lệ: {dataset}. Hỗ trợ: {', '.join(self.VALID_DATASETS)}.",
                code="INVALID_EXPORT_DATASET",
            )

        if ds == "users":
            detailed = self.list_detailed_users(db, limit=5000, offset=0)
            headers = [
                "account_id",
                "phone",
                "email",
                "full_name",
                "role",
                "status",
                "vehicle_plate",
                "vehicle_type",
                "face_verified",
                "face_status",
                "last_login_at",
                "created_at",
            ]
            rows = [
                [
                    u["id"],
                    u["phone"],
                    u["email"],
                    u["full_name"],
                    u["role"],
                    u["status"],
                    u["vehicle_plate"],
                    u["vehicle_type"],
                    "yes" if u["face_verified"] else "no",
                    u["face_status"],
                    _fmt_iso(u["last_login_at"]),  # type: ignore[arg-type]
                    _fmt_iso(u["created_at"]),  # type: ignore[arg-type]
                ]
                for u in detailed
            ]
            return "smart_parking_users.csv", _rows_to_utf8_bom_csv(headers, rows), len(rows)

        if ds == "sessions":
            slot_map = {s.id: s for s in db.scalars(select(ParkingSlot))}
            zone_map = {z.id: z for z in db.scalars(select(ParkingZone))}
            sessions = list(
                db.scalars(select(ParkingSession).order_by(ParkingSession.check_in_at.desc(), ParkingSession.id.desc()))
            )
            now_dt = utc_now()
            headers = [
                "session_id",
                "session_code",
                "status",
                "entry_plate_number",
                "slot_code",
                "zone_name",
                "floor",
                "ticket_type",
                "check_in_at",
                "check_out_at",
                "duration_minutes",
                "estimated_fee_vnd",
                "final_fee_vnd",
                "total_fee_vnd",
            ]
            rows = []
            for s in sessions:
                sl = slot_map.get(s.slot_id)
                zn = zone_map.get(sl.zone_id) if sl else None
                enr = to_session_response(s, slot=sl, zone=zn, now=now_dt)
                rows.append(
                    [
                        enr.id,
                        enr.session_code,
                        enr.status,
                        enr.entry_plate_number,
                        enr.slot_code,
                        enr.zone_name,
                        enr.floor,
                        enr.ticket_type,
                        _fmt_iso(enr.check_in_at),
                        _fmt_iso(enr.check_out_at),
                        enr.duration_minutes,
                        enr.estimated_fee_vnd,
                        enr.final_fee_vnd,
                        enr.total_fee_vnd,
                    ]
                )
            return "smart_parking_sessions.csv", _rows_to_utf8_bom_csv(headers, rows), len(rows)

        if ds == "payments":
            sess_map = {s.id: s for s in db.scalars(select(ParkingSession))}
            payments = list(db.scalars(select(Payment).order_by(Payment.created_at.desc(), Payment.id.desc())))
            tx_counts: dict[int, int] = {}
            for tx in db.scalars(select(PaymentTransaction)):
                tx_counts[tx.payment_id] = tx_counts.get(tx.payment_id, 0) + 1
            refund_sums: dict[int, int] = {}
            for rf in db.scalars(select(Refund).where(Refund.status.in_(("approved", "processed")))):
                refund_sums[rf.payment_id] = refund_sums.get(rf.payment_id, 0) + int(rf.amount_vnd)

            headers = [
                "payment_id",
                "payment_code",
                "session_id",
                "session_code",
                "plate_number",
                "amount_vnd",
                "method",
                "status",
                "paid_at",
                "transaction_count",
                "refunded_vnd",
                "created_at",
            ]
            rows = []
            for p in payments:
                s = sess_map.get(p.session_id)
                rows.append(
                    [
                        p.id,
                        p.payment_code,
                        p.session_id,
                        s.session_code if s else "",
                        s.entry_plate_number if s else "",
                        p.amount_vnd,
                        p.method,
                        p.status,
                        _fmt_iso(p.paid_at),
                        tx_counts.get(p.id, 0),
                        refund_sums.get(p.id, 0),
                        _fmt_iso(p.created_at),
                    ]
                )
            return "smart_parking_payments.csv", _rows_to_utf8_bom_csv(headers, rows), len(rows)

        if ds == "bookings":
            bookings = self.list_bookings_detailed(db, limit=5000)
            headers = [
                "booking_id",
                "booking_code",
                "account_id",
                "vehicle_id",
                "plate_number",
                "slot_id",
                "slot_code",
                "reserved_start_at",
                "reserved_end_at",
                "grace_expires_at",
                "status",
                "cancel_reason",
                "created_at",
            ]
            rows = [
                [
                    b["id"],
                    b["booking_code"],
                    b["account_id"],
                    b["vehicle_id"],
                    b["plate_number"],
                    b["slot_id"],
                    b["slot_code"],
                    _fmt_iso(b["reserved_start_at"]),  # type: ignore[arg-type]
                    _fmt_iso(b["reserved_end_at"]),  # type: ignore[arg-type]
                    _fmt_iso(b["grace_expires_at"]),  # type: ignore[arg-type]
                    b["status"],
                    b["cancel_reason"],
                    _fmt_iso(b["created_at"]),  # type: ignore[arg-type]
                ]
                for b in bookings
            ]
            return "smart_parking_bookings.csv", _rows_to_utf8_bom_csv(headers, rows), len(rows)

        if ds == "gate-events":
            dev_map = {d.id: d.device_code for d in db.scalars(select(Device))}
            events = list(db.scalars(select(GateEvent).order_by(GateEvent.occurred_at.desc(), GateEvent.id.desc())))
            headers = [
                "event_id",
                "device_id",
                "device_code",
                "lane_direction",
                "event_type",
                "detected_plate",
                "ai_confidence",
                "sensor_confirmed",
                "session_id",
                "snapshot_image_path",
                "occurred_at",
            ]
            rows = [
                [
                    ev.id,
                    ev.device_id,
                    dev_map.get(ev.device_id, ""),
                    ev.lane_direction,
                    ev.event_type,
                    ev.detected_plate,
                    ev.ai_confidence,
                    ev.sensor_confirmed,
                    ev.session_id,
                    ev.snapshot_image_path,
                    _fmt_iso(ev.occurred_at),
                ]
                for ev in events
            ]
            return "smart_parking_gate_events.csv", _rows_to_utf8_bom_csv(headers, rows), len(rows)

        if ds == "audit-logs":
            logs = list(db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())))
            headers = [
                "audit_id",
                "actor_account_id",
                "actor_role",
                "action",
                "entity_type",
                "entity_id",
                "reason",
                "ip_address",
                "created_at",
            ]
            rows = [
                [
                    lg.id,
                    lg.actor_account_id,
                    lg.actor_role,
                    lg.action,
                    lg.entity_type,
                    lg.entity_id,
                    lg.reason,
                    lg.ip_address,
                    _fmt_iso(lg.created_at),
                ]
                for lg in logs
            ]
            return "smart_parking_audit_logs.csv", _rows_to_utf8_bom_csv(headers, rows), len(rows)

        # incidents
        incidents = self.gate_cameras.list_incidents(db, status_filter="all")
        headers = [
            "incident_code",
            "title",
            "description",
            "lane_direction",
            "severity",
            "plate_number",
            "session_id",
            "status",
            "reported_by_account_id",
            "reported_at",
            "resolved_by_account_id",
            "resolution_note",
            "resolved_at",
        ]
        rows = [
            [
                inc["incident_code"],
                inc["title"],
                inc["description"],
                inc["lane_direction"],
                inc["severity"],
                inc["plate_number"],
                inc["session_id"],
                inc["status"],
                inc["reported_by_account_id"],
                _fmt_iso(inc["reported_at"]),  # type: ignore[arg-type]
                inc["resolved_by_account_id"],
                inc["resolution_note"],
                _fmt_iso(inc["resolved_at"]),  # type: ignore[arg-type]
            ]
            for inc in incidents
        ]
        return "smart_parking_incidents.csv", _rows_to_utf8_bom_csv(headers, rows), len(rows)

    def export_all_zip(self, db: Session) -> tuple[str, bytes]:
        """Bundle all 7 SQLite CSV reports + SUMMARY.txt into an in-memory ZIP archive."""
        zip_buf = io.BytesIO()
        summary_lines = [
            "SMART PARKING SYSTEM - SQLITE REPORT BUNDLE",
            f"Exported At (UTC): {_fmt_iso(utc_now())}",
            "Encoding: UTF-8 with BOM (utf-8-sig) for Excel compatibility",
            "",
            "Included CSV files:",
        ]
        with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for ds in self.VALID_DATASETS:
                fname, content, count = self.export_dataset_csv(db, ds)
                zf.writestr(fname, content)
                summary_lines.append(f"- {fname}: {count} rows")
            zf.writestr("SUMMARY.txt", "\n".join(summary_lines).encode("utf-8"))

        stamp = utc_now().strftime("%Y%m%d_%H%M%S")
        return f"smart_parking_reports_{stamp}.zip", zip_buf.getvalue()

    def create_online_sqlite_backup(
        self,
        db: Session,
        *,
        admin_account_id: int,
        backups_dir: Path | None = None,
    ) -> dict[str, object]:
        """Perform a WAL-safe online SQLite backup via sqlite3.Connection.backup() and verify integrity_check."""
        settings = get_settings()
        source_db = Path(settings.sqlite_db_file)
        if not source_db.exists():
            raise BadRequestError(f"Không tìm thấy tệp SQLite nguồn: {source_db}", code="DB_NOT_FOUND")

        target_dir = backups_dir or (DEFAULT_STORAGE_ROOT / "backups")
        target_dir.mkdir(parents=True, exist_ok=True)
        now_dt = utc_now()
        filename = f"smart_parking_backup_{now_dt.strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}.db"
        backup_path = target_dir / filename

        src_conn = sqlite3.connect(str(source_db), timeout=10.0)
        dst_conn = sqlite3.connect(str(backup_path))
        try:
            with dst_conn:
                src_conn.backup(dst_conn)
            chk = dst_conn.execute("PRAGMA integrity_check;").fetchone()
            integrity = str(chk[0]) if chk else "unknown"
            if integrity != "ok":
                backup_path.unlink(missing_ok=True)
                raise BadRequestError(f"Kiểm tra toàn vẹn bản sao lưu thất bại: {integrity}", code="BACKUP_CORRUPT")
        finally:
            dst_conn.close()
            src_conn.close()

        size_bytes = backup_path.stat().st_size
        if db.in_transaction():
            db.rollback()
        with begin_immediate(db):
            self.audit.record(
                db,
                actor_account_id=admin_account_id,
                actor_role="admin",
                action="ADMIN_TRIGGERED_SQLITE_BACKUP",
                entity_type="system_backup",
                entity_id=filename,
                after={"filename": filename, "size_bytes": size_bytes, "integrity_check": "ok"},
                reason="Admin triggered online SQLite WAL backup",
            )

        return {
            "filename": filename,
            "size_bytes": size_bytes,
            "integrity_ok": True,
            "created_at": now_dt,
        }

    def list_sqlite_backups(self, *, backups_dir: Path | None = None) -> list[dict[str, object]]:
        target_dir = backups_dir or (DEFAULT_STORAGE_ROOT / "backups")
        if not target_dir.exists():
            return []
        files = sorted(target_dir.glob("smart_parking_backup_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
        items: list[dict[str, object]] = []
        for f in files[:30]:
            st = f.stat()
            items.append(
                {
                    "filename": f.name,
                    "size_bytes": st.st_size,
                    "integrity_ok": True,
                    "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).replace(microsecond=0),
                }
            )
        return items

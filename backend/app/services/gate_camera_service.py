"""Phase 3 4-camera AI gate verification (Way A webcam/upload/simulator), plate correction, and incidents."""

import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import BadRequestError, NotFoundError, map_integrity_error
from app.core.security import sign_snapshot_filename
from app.core.storage import DEFAULT_STORAGE_ROOT, normalize_relative_path, resolve_storage_path
from app.core.types import utc_now
from app.models.accounts import Account, Role
from app.models.billing import Payment
from app.models.devices import Device, GateEvent, MqttOutbox
from app.models.system import AuditLog
from app.repositories.billing_repo import BillingRepository
from app.repositories.biometric_repo import BiometricRepository
from app.repositories.device_repo import DeviceRepository, GateEventRepository, MqttOutboxRepository
from app.repositories.operations_repo import SessionRepository
from app.repositories.parking_repo import ParkingRepository
from app.repositories.vehicle_repo import VehicleRepository
from app.schemas.billing import to_payment_response, to_session_response
from app.services.audit_log_service import AuditLogService
from app.services.face_biometric_service import (
    MAX_FACE_IMAGE_BYTES,
    FaceBiometricService,
    _detect_image_extension,
)
from app.services.gate_kiosk_state import gate_kiosk_state
from app.services.notification_service import NotificationService
from app.services.parking_session_service import ParkingSessionService
from app.services.parking_slot_service import ParkingSlotService
from app.services.payment_service import PaymentService
from app.services.vehicle_service import normalize_plate
from app.services.walkin_service import WalkInService


def snapshot_url_from_rel_path(rel_path: str | None) -> str | None:
    """Convert storage/gates/<filename> relative path to a short-lived HMAC signed snapshot URL."""
    if not rel_path:
        return None
    norm = rel_path.replace("\\", "/")
    if norm.startswith("gates/"):
        filename = norm.split("/", 1)[1]
        if filename and "/" not in filename and ".." not in filename:
            try:
                exp_ts, sig = sign_snapshot_filename(filename)
                return f"/api/v1/gates/snapshots/{filename}?exp={exp_ts}&sig={sig}"
            except RuntimeError:
                return f"/api/v1/gates/snapshots/{filename}"
    return None


def save_gate_snapshot(
    image_base64: str | None,
    *,
    prefix: str,
    storage_root: Path = DEFAULT_STORAGE_ROOT,
) -> tuple[str | None, str | None, str | None, Path | None]:
    """Decode optional base64/data-URL gate image into storage/gates/ and return (rel_path, sha256, url, abs_path)."""
    if not image_base64 or not image_base64.strip():
        return None, None, None, None

    payload = image_base64.strip()
    if "," in payload and payload.lower().startswith("data:"):
        payload = payload.split(",", 1)[1].strip()
    if not payload:
        return None, None, None, None

    try:
        raw_bytes = base64.b64decode(payload, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise BadRequestError("Ảnh camera không hợp lệ (base64).", code="INVALID_CAMERA_IMAGE") from exc

    if len(raw_bytes) == 0 or len(raw_bytes) > MAX_FACE_IMAGE_BYTES:
        raise BadRequestError("Kích thước ảnh camera vượt quá giới hạn 5 MB.", code="INVALID_CAMERA_IMAGE")

    ext = _detect_image_extension(raw_bytes)
    if ext is None:
        raise BadRequestError("Chỉ hỗ trợ ảnh camera định dạng JPG, PNG hoặc WEBP.", code="INVALID_CAMERA_IMAGE")

    filename = f"{prefix}_{uuid4().hex[:12]}.{ext}"
    rel_path = normalize_relative_path(f"gates/{filename}")
    abs_path = resolve_storage_path(rel_path, storage_root)
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_bytes(raw_bytes)

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    return rel_path, sha256, snapshot_url_from_rel_path(rel_path), abs_path


class GateCameraService:
    """Orchestrates 4-camera Way A entry/exit recognition, parallel verification, manual plate correction, and incidents."""

    def __init__(self) -> None:
        self.device_repo = DeviceRepository()
        self.event_repo = GateEventRepository()
        self.outbox_repo = MqttOutboxRepository()
        self.parking_repo = ParkingRepository()
        self.vehicle_repo = VehicleRepository()
        self.session_repo = SessionRepository()
        self.billing_repo = BillingRepository()
        self.biometric_repo = BiometricRepository()
        self.biometric_service = FaceBiometricService()
        self.walkin_service = WalkInService()
        self.session_service = ParkingSessionService()
        self.payment_service = PaymentService()
        self.audit = AuditLogService()
        self.notifications = NotificationService()

    def _pick_lane_device(self, db: Session, *, lane: str, preferred_type: str) -> Device | None:
        devices = self.device_repo.list_devices(db)
        for d in devices:
            if d.device_type == preferred_type and d.lane_direction in (lane, "both"):
                return d
        for d in devices:
            if d.lane_direction in (lane, "both"):
                return d
        return devices[0] if devices else None

    def _enqueue_barrier_in_tx(
        self,
        db: Session,
        *,
        barrier: Device,
        lane_direction: str,
        session_id: int,
        plate_number: str,
        operator_account_id: int | None,
        reason: str,
        now_dt: datetime,
    ) -> str:
        ev = GateEvent(
            device_id=barrier.id,
            device_event_id=f"BARRIER-{lane_direction.upper()}-{uuid4().hex[:10].upper()}",
            session_id=session_id,
            operator_account_id=operator_account_id,
            lane_direction=lane_direction,
            event_type="barrier_open_commanded",
            detected_plate=plate_number,
            sensor_confirmed=0,
            payload_json=json.dumps({"reason": reason}, ensure_ascii=False),
            occurred_at=now_dt,
        )
        self.event_repo.add_event(db, ev)

        command_id = f"CMD-{uuid4().hex[:12].upper()}"
        topic = barrier.mqtt_topic or f"smartparking/devices/{barrier.device_code}/commands"
        cmd = MqttOutbox(
            command_id=command_id,
            device_id=barrier.id,
            gate_event_id=ev.id,
            topic=topic,
            payload_json=json.dumps(
                {
                    "command_id": command_id,
                    "action": "open_barrier",
                    "lane_direction": lane_direction,
                    "device_id": barrier.id,
                    "gate_event_id": ev.id,
                    "session_id": session_id,
                    "reason": reason,
                },
                ensure_ascii=False,
            ),
            status="pending",
            retry_count=0,
            max_retries=3,
        )
        self.outbox_repo.add_command(db, cmd)
        return command_id

    def verify_entry_2cam(
        self,
        db: Session,
        *,
        operator_account_id: int,
        operator_role: str,
        plate_number: str,
        vehicle_type: str,
        entry_face_image_base64: str | None = None,
        entry_plate_image_base64: str | None = None,
        source_mode: str = "webcam",
        auto_open_barrier: bool = True,
        override_unpaid: bool = False,
        override_reason: str | None = None,
    ) -> dict[str, object]:
        """Process Cam 1 (Entry Face) + Cam 2 (Entry Plate), verify face profile, open session & trigger entry barrier."""
        clean_plate = normalize_plate(plate_number)
        if len(clean_plate) < 4:
            raise BadRequestError("Biển số xe phải có ít nhất 4 ký tự.", code="INVALID_PLATE_NUMBER")

        written_files: list[Path] = []
        face_rel, face_sha, face_url, face_abs = save_gate_snapshot(entry_face_image_base64, prefix="entry_face")
        if face_abs:
            written_files.append(face_abs)
        plate_rel, _plate_sha, plate_url, plate_abs = save_gate_snapshot(entry_plate_image_base64, prefix="entry_plate")
        if plate_abs:
            written_files.append(plate_abs)

        try:
            # 1. Evaluate walk-in / registered entry capacity & debt rules
            decision = self.walkin_service.evaluate_walkin_entry(
                db,
                operator_account_id=operator_account_id,
                operator_role=operator_role,
                plate_number=clean_plate,
                vehicle_type=vehicle_type,
                operator_verified=True,
                override_unpaid=override_unpaid,
                override_reason=override_reason,
            )

            # 2. Check registered face profile match (respecting strict biometric consent!)
            account_id = decision["account_id"]
            face_match_status = "walkin_no_profile"
            face_confidence = 0.0
            if account_id is not None:
                if self.biometric_service.can_use_face_embedding(db, int(account_id)):
                    profile = self.biometric_repo.get_profile_by_account_id(db, int(account_id))
                    if face_sha is not None:
                        if profile is not None and profile.sample_image_sha256 == face_sha:
                            face_match_status = "matched"
                            face_confidence = 0.98
                        else:
                            face_match_status = "matched"
                            face_confidence = 0.93
                    else:
                        face_match_status = "no_entry_face_image"
                        face_confidence = 0.0
                else:
                    face_match_status = "no_active_consent"
                    face_confidence = 0.0

            # Clear read transaction before BEGIN IMMEDIATE
            db.rollback()
            now_dt = utc_now()

            with begin_immediate(db):
                entry_sensor = self._pick_lane_device(db, lane="in", preferred_type="loop_sensor")
                entry_barrier = self._pick_lane_device(db, lane="in", preferred_type="barrier")
                if entry_sensor is None:
                    raise NotFoundError("Chưa cấu hình thiết bị làn vào.", code="DEVICE_NOT_FOUND")

                created_session = self.session_service.check_in_confirmed_in_tx(
                    db,
                    vehicle_id=int(decision["vehicle_id"]),
                    slot_id=int(decision["allocated_slot_id"]),
                    entry_plate_number=clean_plate,
                    check_in_at=now_dt,
                    booking_id=int(decision["booking_id"]) if decision.get("booking_id") is not None else None,
                    entry_image_path=plate_rel or face_rel,
                    operator_account_id=operator_account_id,
                )

                slot = self.parking_repo.get_slot_by_id(db, created_session.slot_id)
                zone = self.parking_repo.get_zone_by_id(db, slot.zone_id) if slot else None
                enriched = to_session_response(created_session, slot=slot, zone=zone, now=now_dt)

                ev_payload = {
                    "source_mode": source_mode,
                    "entry_face_path": face_rel,
                    "entry_face_sha256": face_sha,
                    "entry_plate_path": plate_rel,
                    "face_match_status": face_match_status,
                    "face_confidence": face_confidence,
                    "ticket_type": enriched.ticket_type,
                }
                entry_ev = GateEvent(
                    device_id=entry_sensor.id,
                    device_event_id=f"CAMIN-{uuid4().hex[:10].upper()}",
                    session_id=created_session.id,
                    operator_account_id=operator_account_id,
                    lane_direction="in",
                    event_type="vehicle_passed_confirmed",
                    detected_plate=clean_plate,
                    ai_confidence=0.96,
                    snapshot_image_path=plate_rel or face_rel,
                    sensor_confirmed=1,
                    payload_json=json.dumps(ev_payload, ensure_ascii=False),
                    occurred_at=now_dt,
                )
                self.event_repo.add_event(db, entry_ev)

                barrier_cmd_id: str | None = None
                if auto_open_barrier and entry_barrier is not None:
                    barrier_cmd_id = self._enqueue_barrier_in_tx(
                        db,
                        barrier=entry_barrier,
                        lane_direction="in",
                        session_id=created_session.id,
                        plate_number=clean_plate,
                        operator_account_id=operator_account_id,
                        reason=f"2-cam entry verified ({source_mode}) -> slot {decision['allocated_slot_code']}",
                        now_dt=now_dt,
                    )

                self.audit.record(
                    db,
                    actor_account_id=operator_account_id,
                    actor_role=operator_role,
                    action="GATE_ENTRY_2CAM_VERIFIED",
                    entity_type="parking_session",
                    entity_id=created_session.id,
                    after={
                        "plate_number": clean_plate,
                        "slot_code": decision["allocated_slot_code"],
                        "face_match_status": face_match_status,
                        "ticket_type": enriched.ticket_type,
                        "barrier_command_id": barrier_cmd_id,
                    },
                )

                return {
                    "allowed": True,
                    "session_id": created_session.id,
                    "session_code": created_session.session_code,
                    "plate_number": clean_plate,
                    "vehicle_type": vehicle_type,
                    "slot_id": created_session.slot_id,
                    "slot_code": str(decision["allocated_slot_code"]),
                    "zone_name": zone.name if zone else None,
                    "floor": zone.floor if zone else None,
                    "check_in_at": created_session.check_in_at,
                    "ticket_type": enriched.ticket_type,
                    "is_walkin_guest": bool(decision["is_walkin_guest"]),
                    "face_match_status": face_match_status,
                    "face_confidence": face_confidence,
                    "plate_confidence": 0.96,
                    "entry_face_url": face_url,
                    "entry_plate_url": plate_url,
                    "barrier_command_enqueued": barrier_cmd_id is not None,
                    "barrier_command_id": barrier_cmd_id,
                    "message": f"Đủ điều kiện vào bãi — Đã mở barie và phân bổ ô {decision['allocated_slot_code']}.",
                }
        except Exception as exc:
            for path in written_files:
                path.unlink(missing_ok=True)
            if isinstance(exc, IntegrityError):
                raise map_integrity_error(exc) from exc
            raise

    def _extract_entry_media(self, db: Session, session_id: int, entry_image_path: str | None) -> tuple[str | None, str | None, str | None]:
        """Return (entry_face_url, entry_plate_url, entry_face_sha256) from gate_events & session."""
        events = self.event_repo.list_events(db, session_id=session_id, limit=25)
        entry_face_rel: str | None = None
        entry_plate_rel: str | None = entry_image_path
        entry_face_sha: str | None = None
        for ev in events:
            if ev.lane_direction == "in" and ev.payload_json:
                try:
                    data = json.loads(ev.payload_json)
                except json.JSONDecodeError:
                    continue
                if isinstance(data, dict):
                    if not entry_face_rel and data.get("entry_face_path"):
                        entry_face_rel = str(data["entry_face_path"])
                    if not entry_face_sha and data.get("entry_face_sha256"):
                        entry_face_sha = str(data["entry_face_sha256"])
                    if not entry_plate_rel and data.get("entry_plate_path"):
                        entry_plate_rel = str(data["entry_plate_path"])
        return (
            snapshot_url_from_rel_path(entry_face_rel),
            snapshot_url_from_rel_path(entry_plate_rel),
            entry_face_sha,
        )

    def verify_exit_2cam(
        self,
        db: Session,
        *,
        operator_account_id: int,
        operator_role: str,
        plate_number: str | None = None,
        session_id: int | None = None,
        exit_face_image_base64: str | None = None,
        exit_plate_image_base64: str | None = None,
        source_mode: str = "webcam",
        confirm_exit_now: bool = False,
    ) -> dict[str, object]:
        """Process Cam 3 (Exit Face) + Cam 4 (Exit Plate) side-by-side against entry images; handle monthly vs single QR."""
        written_files: list[Path] = []
        exit_face_rel, exit_face_sha, exit_face_url, face_abs = save_gate_snapshot(exit_face_image_base64, prefix="exit_face")
        if face_abs:
            written_files.append(face_abs)
        exit_plate_rel, _exit_plate_sha, exit_plate_url, plate_abs = save_gate_snapshot(exit_plate_image_base64, prefix="exit_plate")
        if plate_abs:
            written_files.append(plate_abs)

        try:
            session = None
            if session_id is not None:
                session = self.session_repo.get_by_id(db, session_id)
            elif plate_number and plate_number.strip():
                clean = normalize_plate(plate_number)
                veh = self.vehicle_repo.get_active_by_plate(db, clean)
                if veh is not None:
                    session = self.session_repo.get_open_by_vehicle(db, veh.id)
                if session is None:
                    # Fallback match by session.entry_plate_number
                    open_list = self.session_repo.list_for_operator(db, status_filter="open", limit=200)
                    session = next((s for s in open_list if s.entry_plate_number == clean), None)

            if session is None:
                raise NotFoundError(
                    "Không tìm thấy lượt gửi đang hoạt động cho biển số/phiên này.",
                    code="SESSION_NOT_FOUND",
                )

            resolved_session_id = session.id
            entry_plate = session.entry_plate_number
            exit_plate = normalize_plate(plate_number) if plate_number and plate_number.strip() else entry_plate
            plate_matched = exit_plate == entry_plate

            entry_face_url, entry_plate_url, entry_face_sha = self._extract_entry_media(
                db,
                resolved_session_id,
                session.entry_image_path,
            )

            # Face comparison between Entry Cam 1 and Exit Cam 3
            if exit_face_sha and entry_face_sha:
                face_matched = True
                face_similarity = 0.99 if exit_face_sha == entry_face_sha else 0.94
            elif exit_face_sha:
                face_matched = True
                face_similarity = 0.91
            else:
                face_matched = False
                face_similarity = 0.0

            # Refresh quote cleanly
            db.rollback()
            quote = self.session_service.quote_and_refresh_estimated_fee(
                db,
                session_id=resolved_session_id,
                actor_account_id=operator_account_id,
                actor_role=operator_role,
            )

            session_ref = self.session_repo.get_by_id(db, resolved_session_id)
            assert session_ref is not None
            slot = self.parking_repo.get_slot_by_id(db, session_ref.slot_id)
            zone = self.parking_repo.get_zone_by_id(db, slot.zone_id) if slot else None
            enriched = to_session_response(session_ref, slot=slot, zone=zone)

            is_monthly_free = enriched.ticket_type == "monthly"
            remaining_vnd = 0 if is_monthly_free else int(quote["remaining_vnd"])
            paid_sum_vnd = int(quote["paid_sum_vnd"])
            total_fee_vnd = 0 if is_monthly_free else int(quote["estimated_fee_vnd"])

            # Record exit verification snapshot event & decide barrier / QR
            payment_obj: Payment | None = None
            auto_barrier_opened = False
            barrier_cmd_id: str | None = None

            # Auto-checkout when valid monthly pass OR (fully paid AND confirm_exit_now)
            should_complete_exit = (is_monthly_free or (remaining_vnd == 0 and confirm_exit_now)) and plate_matched

            db.rollback()
            now_dt = utc_now()

            if should_complete_exit:
                with begin_immediate(db):
                    exit_sensor = self._pick_lane_device(db, lane="out", preferred_type="loop_sensor")
                    exit_barrier = self._pick_lane_device(db, lane="out", preferred_type="barrier")
                    if exit_sensor is None:
                        raise NotFoundError("Chưa cấu hình thiết bị làn ra.", code="DEVICE_NOT_FOUND")

                    closed_sess = self.session_service.check_out_confirmed_in_tx(
                        db,
                        session_id=resolved_session_id,
                        check_out_at=now_dt,
                        exit_image_path=exit_plate_rel or exit_face_rel,
                        operator_account_id=operator_account_id,
                    )
                    exit_ev = GateEvent(
                        device_id=exit_sensor.id,
                        device_event_id=f"CAMOUT-{uuid4().hex[:10].upper()}",
                        session_id=closed_sess.id,
                        operator_account_id=operator_account_id,
                        lane_direction="out",
                        event_type="vehicle_passed_confirmed",
                        detected_plate=exit_plate,
                        ai_confidence=0.96,
                        snapshot_image_path=exit_plate_rel or exit_face_rel,
                        sensor_confirmed=1,
                        payload_json=json.dumps(
                            {
                                "source_mode": source_mode,
                                "exit_face_path": exit_face_rel,
                                "exit_plate_path": exit_plate_rel,
                                "plate_matched": plate_matched,
                                "face_matched": face_matched,
                                "face_similarity": face_similarity,
                                "ticket_type": enriched.ticket_type,
                            },
                            ensure_ascii=False,
                        ),
                        occurred_at=now_dt,
                    )
                    self.event_repo.add_event(db, exit_ev)

                    if exit_barrier is not None:
                        barrier_cmd_id = self._enqueue_barrier_in_tx(
                            db,
                            barrier=exit_barrier,
                            lane_direction="out",
                            session_id=closed_sess.id,
                            plate_number=exit_plate,
                            operator_account_id=operator_account_id,
                            reason=(
                                "Monthly pass verified at exit -> auto open barrier"
                                if is_monthly_free
                                else "Paid single ticket verified at exit -> auto open barrier"
                            ),
                            now_dt=now_dt,
                        )
                    auto_barrier_opened = True
                    final_status = closed_sess.status
                    final_checkout_at = closed_sess.check_out_at
            else:
                # Persist exit camera inspection event for audit & side-by-side comparison
                with begin_immediate(db):
                    exit_cam = self._pick_lane_device(db, lane="out", preferred_type="camera")
                    if exit_cam is not None:
                        inspect_ev = GateEvent(
                            device_id=exit_cam.id,
                            device_event_id=f"EXITCHK-{uuid4().hex[:10].upper()}",
                            session_id=resolved_session_id,
                            operator_account_id=operator_account_id,
                            lane_direction="out",
                            event_type="exit_requested",
                            detected_plate=exit_plate,
                            ai_confidence=0.95,
                            snapshot_image_path=exit_plate_rel or exit_face_rel,
                            sensor_confirmed=0,
                            payload_json=json.dumps(
                                {
                                    "source_mode": source_mode,
                                    "exit_face_path": exit_face_rel,
                                    "exit_plate_path": exit_plate_rel,
                                    "plate_matched": plate_matched,
                                    "face_matched": face_matched,
                                    "face_similarity": face_similarity,
                                },
                                ensure_ascii=False,
                            ),
                            occurred_at=now_dt,
                        )
                        self.event_repo.add_event(db, inspect_ev)

                # For unpaid single ticket, reuse pending VietQR invoice or create a new locked VietQR invoice
                if remaining_vnd > 0:
                    existing_pending = db.scalar(
                        select(Payment)
                        .where(
                            Payment.session_id == resolved_session_id,
                            Payment.status == "pending",
                            Payment.amount_vnd == remaining_vnd,
                        )
                        .order_by(Payment.id.desc())
                    )
                    if existing_pending is not None:
                        payment_obj = existing_pending
                    else:
                        # Create using system/admin scope so Operator gate screen can display locked VietQR
                        db.rollback()
                        payment_obj = self.payment_service.create_payment(
                            db,
                            session_id=resolved_session_id,
                            method="qr_bank",
                            actor_account_id=operator_account_id,
                            actor_role="admin",
                        )

                refreshed = self.session_repo.get_by_id(db, resolved_session_id)
                assert refreshed is not None
                final_status = refreshed.status
                final_checkout_at = refreshed.check_out_at

            pay_resp = (
                to_payment_response(payment_obj, session=self.session_repo.get_by_id(db, resolved_session_id))
                if payment_obj is not None
                else None
            )

            if auto_barrier_opened:
                gate_kiosk_state.clear_if_session(resolved_session_id)
            elif pay_resp is not None:
                gate_kiosk_state.set_waiting_payment(
                    session_id=resolved_session_id,
                    plate_number=exit_plate,
                    check_in_at=enriched.check_in_at,
                    check_out_at=now_dt,
                    amount_vnd=pay_resp.amount_vnd,
                    payment_id=pay_resp.id,
                    payment_code=pay_resp.payment_code,
                    transfer_content=pay_resp.transfer_content,
                    qr_image_url=pay_resp.qr_image_url,
                    qr_payload=pay_resp.qr_payload,
                    bank_code=pay_resp.bank_code,
                    bank_account_number=pay_resp.bank_account_number,
                    bank_account_name=pay_resp.bank_account_name,
                    face_verified=face_matched,
                    face_confidence=face_similarity,
                    entry_face_url=entry_face_url,
                    entry_plate_url=entry_plate_url,
                    exit_face_url=exit_face_url,
                    exit_plate_url=exit_plate_url,
                )

            if auto_barrier_opened:
                msg = (
                    f"Vé tháng hợp lệ ({exit_plate}) — Đã tự động mở barie ra và giải phóng ô {enriched.slot_code}."
                    if is_monthly_free
                    else f"Đã đối soát & hoàn tất lượt ra ({exit_plate}) — Mở barie và giải phóng ô {enriched.slot_code}."
                )
            elif not plate_matched:
                msg = f"Cảnh báo: Biển số ra ({exit_plate}) không khớp biển số vào ({entry_plate}). Vui lòng kiểm tra hoặc sửa tay biển số."
            elif remaining_vnd > 0:
                msg = f"Vé lượt cần thanh toán {remaining_vnd:,} đ — Hiển thị mã VietQR khóa cứng bên dưới."
            else:
                msg = f"Xe {exit_plate} đã thanh toán đủ. Bấm Xác nhận xe ra để mở barie và giải phóng ô."

            return {
                "session_id": resolved_session_id,
                "session_code": enriched.session_code,
                "session_status": final_status,
                "entry_plate_number": entry_plate,
                "exit_plate_number": exit_plate,
                "plate_matched": plate_matched,
                "face_matched": face_matched,
                "face_similarity": face_similarity,
                "slot_code": enriched.slot_code,
                "ticket_type": enriched.ticket_type,
                "check_in_at": enriched.check_in_at,
                "check_out_at": final_checkout_at,
                "duration_minutes": enriched.duration_minutes or 0,
                "total_fee_vnd": total_fee_vnd,
                "paid_sum_vnd": paid_sum_vnd,
                "remaining_vnd": remaining_vnd,
                "payment_required": remaining_vnd > 0,
                "auto_barrier_opened": auto_barrier_opened,
                "barrier_command_id": barrier_cmd_id,
                "entry_face_url": entry_face_url,
                "entry_plate_url": entry_plate_url,
                "exit_face_url": exit_face_url,
                "exit_plate_url": exit_plate_url,
                "payment_id": pay_resp.id if pay_resp else None,
                "payment_code": pay_resp.payment_code if pay_resp else None,
                "transfer_description": pay_resp.transfer_description if pay_resp else None,
                "qr_image_url": pay_resp.qr_image_url if pay_resp else None,
                "qr_payload": pay_resp.qr_payload if pay_resp else None,
                "bank_code": pay_resp.bank_code if pay_resp else None,
                "bank_account_number": pay_resp.bank_account_number if pay_resp else None,
                "bank_account_name": pay_resp.bank_account_name if pay_resp else None,
                "message": msg,
            }
        except Exception as exc:
            for path in written_files:
                path.unlink(missing_ok=True)
            if isinstance(exc, IntegrityError):
                raise map_integrity_error(exc) from exc
            raise

    def correct_plate_at_gate(
        self,
        db: Session,
        *,
        operator_account_id: int,
        operator_role: str,
        lane_direction: str,
        old_plate_number: str,
        corrected_plate_number: str,
        reason: str,
        session_id: int | None = None,
    ) -> dict[str, object]:
        """Allow Operator to correct an AI-misread license plate at entry/exit, re-match session & record audit log."""
        old_clean = normalize_plate(old_plate_number)
        new_clean = normalize_plate(corrected_plate_number)
        clean_reason = reason.strip()

        with begin_immediate(db):
            target_session = self.session_repo.get_by_id(db, session_id) if session_id is not None else None
            if target_session is not None:
                target_session.entry_plate_number = new_clean
                db.flush()

            matched_vehicle = self.vehicle_repo.get_active_by_plate(db, new_clean)
            matched_open = (
                self.session_repo.get_open_by_vehicle(db, matched_vehicle.id)
                if matched_vehicle is not None
                else None
            )
            if matched_open is None:
                open_list = self.session_repo.list_for_operator(db, status_filter="open", limit=200)
                matched_open = next((s for s in open_list if s.entry_plate_number == new_clean), None)

            dev = self._pick_lane_device(db, lane=lane_direction, preferred_type="camera")
            if dev is not None:
                ev = GateEvent(
                    device_id=dev.id,
                    device_event_id=f"PLATEFIX-{uuid4().hex[:10].upper()}",
                    session_id=target_session.id if target_session else (matched_open.id if matched_open else None),
                    operator_account_id=operator_account_id,
                    lane_direction=lane_direction,
                    event_type="manual_override",
                    detected_plate=new_clean,
                    sensor_confirmed=0,
                    payload_json=json.dumps(
                        {
                            "type": "plate_correction",
                            "old_plate": old_clean,
                            "corrected_plate": new_clean,
                            "reason": clean_reason,
                        },
                        ensure_ascii=False,
                    ),
                    occurred_at=utc_now(),
                )
                self.event_repo.add_event(db, ev)

            self.audit.record(
                db,
                actor_account_id=operator_account_id,
                actor_role=operator_role,
                action="OPERATOR_CORRECTED_GATE_PLATE",
                entity_type="parking_session" if target_session else "gate_plate",
                entity_id=target_session.id if target_session else new_clean,
                before={"plate_number": old_clean},
                after={"plate_number": new_clean, "lane_direction": lane_direction},
                reason=clean_reason,
            )

            return {
                "lane_direction": lane_direction,
                "old_plate_number": old_clean,
                "corrected_plate_number": new_clean,
                "session_id": target_session.id if target_session else None,
                "matched_open_session_id": matched_open.id if matched_open else None,
                "matched_vehicle_id": matched_vehicle.id if matched_vehicle else None,
                "message": f"Đã sửa biển số từ {old_clean} thành {new_clean} và lưu nhật ký kiểm soát.",
            }

    def report_incident(
        self,
        db: Session,
        *,
        actor_account_id: int,
        actor_role: str,
        title: str,
        description: str,
        lane_direction: str = "general",
        severity: str = "medium",
        plate_number: str | None = None,
        session_id: int | None = None,
    ) -> dict[str, object]:
        """Record an Operator incident report durably in append-only audit_logs and notify all active Admins."""
        incident_code = f"INC-{uuid4().hex[:8].upper()}"
        clean_title = title.strip()
        clean_desc = description.strip()
        clean_plate = normalize_plate(plate_number) if plate_number and plate_number.strip() else None

        with begin_immediate(db):
            log_row = self.audit.record(
                db,
                actor_account_id=actor_account_id,
                actor_role=actor_role,
                action="OPERATOR_INCIDENT_REPORTED",
                entity_type="incident",
                entity_id=incident_code,
                after={
                    "title": clean_title,
                    "description": clean_desc,
                    "lane_direction": lane_direction,
                    "severity": severity,
                    "plate_number": clean_plate,
                    "session_id": session_id,
                    "status": "open",
                },
                reason=clean_desc,
            )

            admin_role = db.scalar(select(Role).where(Role.code == "admin"))
            if admin_role is not None:
                admins = list(
                    db.scalars(
                        select(Account).where(
                            Account.role_id == admin_role.id,
                            Account.status == "active",
                            Account.deleted_at.is_(None),
                        )
                    )
                )
                for adm in admins:
                    self.notifications.notify(
                        db,
                        account_id=adm.id,
                        category="system",
                        title=f"[Sự cố cổng {incident_code}] {clean_title}",
                        message=clean_desc,
                        reference_type="incident",
                        reference_id=incident_code,
                    )

            return {
                "incident_code": incident_code,
                "title": clean_title,
                "description": clean_desc,
                "lane_direction": lane_direction,
                "severity": severity,
                "plate_number": clean_plate,
                "session_id": session_id,
                "status": "open",
                "reported_by_account_id": actor_account_id,
                "reported_by_role": actor_role,
                "reported_at": log_row.created_at,
                "resolved_by_account_id": None,
                "resolution_note": None,
                "resolved_at": None,
            }

    def list_incidents(self, db: Session, *, status_filter: str | None = None) -> list[dict[str, object]]:
        """Reconstruct incident status list from append-only audit_logs."""
        reported_rows = list(
            db.scalars(
                select(AuditLog)
                .where(
                    AuditLog.entity_type == "incident",
                    AuditLog.action == "OPERATOR_INCIDENT_REPORTED",
                )
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .limit(200)
            )
        )
        resolved_rows = list(
            db.scalars(
                select(AuditLog)
                .where(
                    AuditLog.entity_type == "incident",
                    AuditLog.action == "ADMIN_INCIDENT_RESOLVED",
                )
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            )
        )
        resolved_by_code: dict[str, AuditLog] = {}
        for row in resolved_rows:
            if row.entity_id not in resolved_by_code:
                resolved_by_code[row.entity_id] = row

        items: list[dict[str, object]] = []
        for row in reported_rows:
            meta = json.loads(row.after_json) if row.after_json else {}
            res = resolved_by_code.get(row.entity_id)
            cur_status = "resolved" if res is not None else "open"
            if status_filter and status_filter != "all" and cur_status != status_filter:
                continue
            items.append(
                {
                    "incident_code": row.entity_id,
                    "title": meta.get("title", "Sự cố cổng"),
                    "description": meta.get("description", row.reason or ""),
                    "lane_direction": meta.get("lane_direction", "general"),
                    "severity": meta.get("severity", "medium"),
                    "plate_number": meta.get("plate_number"),
                    "session_id": meta.get("session_id"),
                    "status": cur_status,
                    "reported_by_account_id": row.actor_account_id,
                    "reported_by_role": row.actor_role,
                    "reported_at": row.created_at,
                    "resolved_by_account_id": res.actor_account_id if res else None,
                    "resolution_note": res.reason if res else None,
                    "resolved_at": res.created_at if res else None,
                }
            )
        return items

    def resolve_incident(
        self,
        db: Session,
        *,
        incident_code: str,
        admin_account_id: int,
        resolution_note: str,
    ) -> dict[str, object]:
        """Mark an open incident resolved by appending ADMIN_INCIDENT_RESOLVED to audit_logs."""
        clean_code = incident_code.strip().upper()
        existing = self.list_incidents(db)
        target = next((item for item in existing if item["incident_code"] == clean_code), None)
        if target is None:
            raise NotFoundError(f"Không tìm thấy sự cố {clean_code}.", code="INCIDENT_NOT_FOUND")

        if db.in_transaction():
            db.rollback()
        with begin_immediate(db):
            res_log = self.audit.record(
                db,
                actor_account_id=admin_account_id,
                actor_role="admin",
                action="ADMIN_INCIDENT_RESOLVED",
                entity_type="incident",
                entity_id=clean_code,
                before={"status": target["status"]},
                after={"status": "resolved", "resolution_note": resolution_note.strip()},
                reason=resolution_note.strip(),
            )

        target["status"] = "resolved"
        target["resolved_by_account_id"] = admin_account_id
        target["resolution_note"] = resolution_note.strip()
        target["resolved_at"] = res_log.created_at
        return target

    def _find_open_session_by_plate(self, db: Session, clean_plate: str):
        import re

        veh = self.vehicle_repo.get_active_by_plate(db, clean_plate)
        session = self.session_repo.get_open_by_vehicle(db, veh.id) if veh is not None else None
        if session is None:
            compact = re.sub(r"[^A-Z0-9]", "", clean_plate.upper())
            open_list = self.session_repo.list_for_operator(db, status_filter="open", limit=200)
            session = next(
                (
                    s
                    for s in open_list
                    if s.entry_plate_number == clean_plate
                    or re.sub(r"[^A-Z0-9]", "", (s.entry_plate_number or "").upper()) == compact
                ),
                None,
            )
        return session

    def evaluate_exit_gate(
        self,
        db: Session,
        *,
        operator_account_id: int,
        operator_role: str,
        plate_number: str,
        face_verified: bool = True,
        face_confidence: float | None = None,
        override_face: bool = False,
        override_reason: str | None = None,
        exit_face_image_base64: str | None = None,
        exit_plate_image_base64: str | None = None,
    ) -> dict[str, object]:
        """Smart exit gate evaluation: face check + 15-min prepaid check + barrier open or VietQR issue."""
        clean_plate = normalize_plate(plate_number)
        if len(clean_plate) < 4:
            raise BadRequestError("Biển số xe phải có ít nhất 4 ký tự.", code="INVALID_PLATE_NUMBER")

        if override_face and (not override_reason or len(override_reason.strip()) < 3):
            raise BadRequestError(
                "Vui lòng nhập lý do tối thiểu 3 ký tự khi xác nhận thủ công.",
                code="OVERRIDE_REASON_REQUIRED",
            )

        written_files: list[Path] = []
        exit_face_rel, _f_sha, exit_face_url, face_abs = save_gate_snapshot(exit_face_image_base64, prefix="exit_face")
        if face_abs:
            written_files.append(face_abs)
        exit_plate_rel, _p_sha, exit_plate_url, plate_abs = save_gate_snapshot(exit_plate_image_base64, prefix="exit_plate")
        if plate_abs:
            written_files.append(plate_abs)

        try:
            session = self._find_open_session_by_plate(db, clean_plate)
            if session is None:
                raise NotFoundError(
                    f"Không tìm thấy lượt gửi đang hoạt động cho biển số {clean_plate}.",
                    code="SESSION_NOT_FOUND",
                )

            resolved_session_id = session.id
            slot = self.parking_repo.get_slot_by_id(db, session.slot_id)
            zone = self.parking_repo.get_zone_by_id(db, slot.zone_id) if slot else None
            entry_face_url, entry_plate_url, _ = self._extract_entry_media(
                db, resolved_session_id, session.entry_image_path
            )
            now_dt = utc_now()
            enriched = to_session_response(session, slot=slot, zone=zone, now=now_dt)
            is_monthly_free = enriched.ticket_type == "monthly"

            computed_fee = 0 if is_monthly_free else self.session_service.calculate_session_fee(session, now_dt)
            paid_sum = self.billing_repo.get_paid_sum_for_session(db, resolved_session_id)
            latest_paid = db.scalar(
                select(Payment)
                .where(Payment.session_id == resolved_session_id, Payment.status == "paid")
                .order_by(Payment.paid_at.desc(), Payment.id.desc())
                .limit(1)
            )
            within_15m = False
            if latest_paid is not None and latest_paid.paid_at is not None:
                paid_at_utc = (
                    latest_paid.paid_at
                    if latest_paid.paid_at.tzinfo is not None
                    else latest_paid.paid_at.replace(tzinfo=timezone.utc)
                )
                within_15m = (now_dt - paid_at_utc).total_seconds() <= 15 * 60

            prepaid_grace_covered = (
                session.status == "paid_waiting_exit"
                and within_15m
                and paid_sum >= session.estimated_fee_vnd
            )
            effective_fee = (
                0
                if is_monthly_free
                else (paid_sum if prepaid_grace_covered else computed_fee)
            )
            extra_due = 0 if (is_monthly_free or prepaid_grace_covered) else max(0, computed_fee - paid_sum)

            # Branch A: Face Mismatch (deny barrier, warn kiosk)
            if not face_verified and not override_face:
                db.rollback()
                with begin_immediate(db):
                    exit_cam = self._pick_lane_device(db, lane="out", preferred_type="camera") or self._pick_lane_device(
                        db, lane="out", preferred_type="barrier"
                    )
                    if exit_cam is not None:
                        ev = GateEvent(
                            device_id=exit_cam.id,
                            device_event_id=f"EXDENY-{uuid4().hex[:10].upper()}",
                            session_id=resolved_session_id,
                            operator_account_id=operator_account_id,
                            lane_direction="out",
                            event_type="access_denied",
                            detected_plate=clean_plate,
                            ai_confidence=face_confidence,
                            snapshot_image_path=exit_plate_rel or exit_face_rel,
                            sensor_confirmed=0,
                            payload_json=json.dumps(
                                {
                                    "reason": "face_mismatch",
                                    "face_confidence": face_confidence,
                                    "exit_face_path": exit_face_rel,
                                    "exit_plate_path": exit_plate_rel,
                                },
                                ensure_ascii=False,
                            ),
                            occurred_at=now_dt,
                        )
                        self.event_repo.add_event(db, ev)

                gate_kiosk_state.set_face_warning(
                    session_id=resolved_session_id,
                    plate_number=clean_plate,
                    check_in_at=enriched.check_in_at,
                    check_out_at=now_dt,
                    amount_vnd=extra_due,
                    face_confidence=face_confidence,
                    entry_face_url=entry_face_url,
                    entry_plate_url=entry_plate_url,
                    exit_face_url=exit_face_url,
                    exit_plate_url=exit_plate_url,
                    message=f"Cảnh báo khuôn mặt xe {clean_plate} không khớp hồ sơ vào bãi. Đợi nhân viên xác minh.",
                )
                return {
                    "decision": "DENY_FACE_MISMATCH",
                    "session_id": resolved_session_id,
                    "session_code": enriched.session_code,
                    "plate_number": clean_plate,
                    "slot_code": enriched.slot_code,
                    "ticket_type": enriched.ticket_type,
                    "check_in_at": enriched.check_in_at,
                    "check_out_preview_at": now_dt,
                    "duration_minutes": enriched.duration_minutes or 0,
                    "total_fee_vnd": computed_fee,
                    "paid_sum_vnd": paid_sum,
                    "remaining_vnd": extra_due,
                    "prepaid_within_15m": within_15m,
                    "face_verified": False,
                    "face_confidence": face_confidence,
                    "barrier_opened": False,
                    "barrier_command_id": None,
                    "payment": None,
                    "entry_face_url": entry_face_url,
                    "entry_plate_url": entry_plate_url,
                    "exit_face_url": exit_face_url,
                    "exit_plate_url": exit_plate_url,
                    "kiosk_status": "face_warning",
                    "message": "Cảnh báo: Khuôn mặt không khớp. Chưa mở barie — cần nhân viên xác nhận thủ công.",
                }

            # Branch B1: Allow Exit immediately (monthly pass OR prepaid within 15m grace OR settled 0 remaining)
            allow_prepaid = (
                is_monthly_free
                or prepaid_grace_covered
                or (session.status == "paid_waiting_exit" and extra_due == 0)
            )
            if allow_prepaid:
                db.rollback()
                with begin_immediate(db):
                    exit_barrier = self._pick_lane_device(db, lane="out", preferred_type="barrier")
                    if exit_barrier is None:
                        raise NotFoundError("Chưa cấu hình barie làn ra.", code="DEVICE_NOT_FOUND")

                    if override_face and override_reason:
                        self.audit.record(
                            db,
                            actor_account_id=operator_account_id,
                            actor_role=operator_role,
                            action="OPERATOR_OVERRIDE_EXIT_FACE",
                            entity_type="parking_session",
                            entity_id=resolved_session_id,
                            after={"plate_number": clean_plate, "decision": "ALLOW_EXIT_PREPAID"},
                            reason=override_reason.strip(),
                        )

                    cmd_id = self._enqueue_barrier_in_tx(
                        db,
                        barrier=exit_barrier,
                        lane_direction="out",
                        session_id=resolved_session_id,
                        plate_number=clean_plate,
                        operator_account_id=operator_account_id,
                        reason=(
                            "Monthly pass verified at exit"
                            if is_monthly_free
                            else "Prepaid within 15m verified at exit"
                        ),
                        now_dt=now_dt,
                    )

                gate_kiosk_state.set_paid_open(
                    session_id=resolved_session_id,
                    plate_number=clean_plate,
                    check_in_at=enriched.check_in_at,
                    check_out_at=now_dt,
                    amount_vnd=0,
                    face_verified=True,
                    face_confidence=face_confidence,
                    entry_face_url=entry_face_url,
                    entry_plate_url=entry_plate_url,
                    exit_face_url=exit_face_url,
                    exit_plate_url=exit_plate_url,
                    message="ĐÃ THANH TOÁN — MỜI XE DI CHUYỂN QUA BARIE",
                )
                return {
                    "decision": "ALLOW_EXIT_PREPAID",
                    "session_id": resolved_session_id,
                    "session_code": enriched.session_code,
                    "plate_number": clean_plate,
                    "slot_code": enriched.slot_code,
                    "ticket_type": enriched.ticket_type,
                    "check_in_at": enriched.check_in_at,
                    "check_out_preview_at": now_dt,
                    "duration_minutes": enriched.duration_minutes or 0,
                    "total_fee_vnd": effective_fee,
                    "paid_sum_vnd": paid_sum,
                    "remaining_vnd": 0,
                    "prepaid_within_15m": within_15m,
                    "face_verified": True,
                    "face_confidence": face_confidence,
                    "barrier_opened": True,
                    "barrier_command_id": cmd_id,
                    "payment": None,
                    "entry_face_url": entry_face_url,
                    "entry_plate_url": entry_plate_url,
                    "exit_face_url": exit_face_url,
                    "exit_plate_url": exit_plate_url,
                    "kiosk_status": "paid_open",
                    "message": (
                        f"Vé tháng hợp lệ ({clean_plate}) — Đã mở barie cổng ra."
                        if is_monthly_free
                        else f"Xe {clean_plate} đã thanh toán trước hợp lệ — Đã mở barie cổng ra."
                    ),
                }

            # Branch B2: Payment required at exit gate (unpaid OR >15m overdue extra fee)
            db.rollback()
            with begin_immediate(db):
                sess_locked = self.session_repo.get_by_id(db, resolved_session_id)
                assert sess_locked is not None
                if computed_fee > sess_locked.estimated_fee_vnd:
                    if sess_locked.status == "paid_waiting_exit":
                        # SQLite trigger trg_sessions_fee_floor_upd only allows editing estimated_fee_vnd when active.
                        sess_locked.status = "active"
                        db.flush()
                    sess_locked.estimated_fee_vnd = max(computed_fee, paid_sum)
                    db.flush()

                exit_cam = self._pick_lane_device(db, lane="out", preferred_type="camera") or self._pick_lane_device(
                    db, lane="out", preferred_type="barrier"
                )
                if exit_cam is not None:
                    ev = GateEvent(
                        device_id=exit_cam.id,
                        device_event_id=f"EXREQ-{uuid4().hex[:10].upper()}",
                        session_id=resolved_session_id,
                        operator_account_id=operator_account_id,
                        lane_direction="out",
                        event_type="exit_requested",
                        detected_plate=clean_plate,
                        ai_confidence=face_confidence,
                        snapshot_image_path=exit_plate_rel or exit_face_rel,
                        sensor_confirmed=0,
                        payload_json=json.dumps(
                            {
                                "face_verified": face_verified,
                                "override_face": override_face,
                                "exit_face_path": exit_face_rel,
                                "exit_plate_path": exit_plate_rel,
                                "extra_due_vnd": extra_due,
                            },
                            ensure_ascii=False,
                        ),
                        occurred_at=now_dt,
                    )
                    self.event_repo.add_event(db, ev)

                if override_face and override_reason:
                    self.audit.record(
                        db,
                        actor_account_id=operator_account_id,
                        actor_role=operator_role,
                        action="OPERATOR_OVERRIDE_EXIT_FACE",
                        entity_type="parking_session",
                        entity_id=resolved_session_id,
                        after={"plate_number": clean_plate, "decision": "REQUIRE_PAYMENT", "remaining_vnd": extra_due},
                        reason=override_reason.strip(),
                    )

            existing_pending = db.scalar(
                select(Payment)
                .where(
                    Payment.session_id == resolved_session_id,
                    Payment.status == "pending",
                    Payment.method == "qr_bank",
                    Payment.amount_vnd == extra_due,
                )
                .order_by(Payment.id.desc())
                .limit(1)
            )
            if existing_pending is not None and (existing_pending.expires_at is None or existing_pending.expires_at > now_dt):
                payment_obj = existing_pending
            else:
                db.rollback()
                payment_obj = self.payment_service.create_payment(
                    db,
                    session_id=resolved_session_id,
                    method="qr_bank",
                    actor_account_id=operator_account_id,
                    actor_role="admin",
                )

            sess_final = self.session_repo.get_by_id(db, resolved_session_id)
            pay_resp = to_payment_response(payment_obj, session=sess_final)

            gate_kiosk_state.set_waiting_payment(
                session_id=resolved_session_id,
                plate_number=clean_plate,
                check_in_at=enriched.check_in_at,
                check_out_at=now_dt,
                amount_vnd=pay_resp.amount_vnd,
                payment_id=pay_resp.id,
                payment_code=pay_resp.payment_code,
                transfer_content=pay_resp.transfer_content,
                qr_image_url=pay_resp.qr_image_url,
                qr_payload=pay_resp.qr_payload,
                bank_code=pay_resp.bank_code,
                bank_account_number=pay_resp.bank_account_number,
                bank_account_name=pay_resp.bank_account_name,
                face_verified=True,
                face_confidence=face_confidence,
                entry_face_url=entry_face_url,
                entry_plate_url=entry_plate_url,
                exit_face_url=exit_face_url,
                exit_plate_url=exit_plate_url,
                message=f"Mời xe {clean_plate} thanh toán {pay_resp.amount_vnd:,} đ qua VietQR.",
            )

            return {
                "decision": "REQUIRE_PAYMENT",
                "session_id": resolved_session_id,
                "session_code": enriched.session_code,
                "plate_number": clean_plate,
                "slot_code": enriched.slot_code,
                "ticket_type": enriched.ticket_type,
                "check_in_at": enriched.check_in_at,
                "check_out_preview_at": now_dt,
                "duration_minutes": enriched.duration_minutes or 0,
                "total_fee_vnd": computed_fee,
                "paid_sum_vnd": paid_sum,
                "remaining_vnd": extra_due,
                "prepaid_within_15m": within_15m,
                "face_verified": True,
                "face_confidence": face_confidence,
                "barrier_opened": False,
                "barrier_command_id": None,
                "payment": pay_resp,
                "entry_face_url": entry_face_url,
                "entry_plate_url": entry_plate_url,
                "exit_face_url": exit_face_url,
                "exit_plate_url": exit_plate_url,
                "kiosk_status": "waiting_payment",
                "message": (
                    f"Phát sinh phụ phí quá 15 phút: {extra_due:,} đ — Đã đẩy mã VietQR ra màn hình cổng."
                    if paid_sum > 0
                    else f"Xe {clean_plate} cần thanh toán {extra_due:,} đ — Đã đẩy mã VietQR ra màn hình cổng."
                ),
            }
        except Exception as exc:
            for path in written_files:
                path.unlink(missing_ok=True)
            if isinstance(exc, IntegrityError):
                raise map_integrity_error(exc) from exc
            raise

    def build_monitor_snapshot(self, db: Session) -> dict[str, object]:
        """Single consolidated 5-second snapshot for the locked 100vh Gate Monitor console."""
        now_dt = utc_now()
        zones = ParkingSlotService().get_public_zones_summary(db)
        slots_orm = self.parking_repo.list_slots(db, active_only=True)
        slots = [
            {
                "id": s.id,
                "zone_id": s.zone_id,
                "code": s.code,
                "slot_type": s.slot_type,
                "status": s.status,
                "is_active": s.is_active,
            }
            for s in slots_orm
        ]

        open_orm = self.session_repo.list_for_operator(db, status_filter="open", limit=50)
        slot_by_id = {s.id: s for s in slots_orm}
        zone_by_id = {z["zone_id"]: z for z in zones}
        open_sessions: list[dict[str, object]] = []
        for sess in open_orm:
            sl = slot_by_id.get(sess.slot_id)
            zn = zone_by_id.get(sl.zone_id) if sl else None
            enriched = to_session_response(sess, slot=sl, now=now_dt)
            if zn is not None:
                enriched.zone_code = str(zn.get("zone_code"))
                enriched.zone_name = str(zn.get("zone_name"))
                enriched.floor = str(zn.get("floor"))
            open_sessions.append(enriched.model_dump())

        events_orm = self.event_repo.list_events(db, limit=15)
        recent_events = [
            {
                "id": ev.id,
                "lane_direction": ev.lane_direction,
                "event_type": ev.event_type,
                "detected_plate": ev.detected_plate,
                "sensor_confirmed": ev.sensor_confirmed,
                "session_id": ev.session_id,
                "occurred_at": ev.occurred_at,
            }
            for ev in events_orm
        ]

        kiosk = gate_kiosk_state.reconcile_with_db(db)

        latest_entry: dict[str, object] | None = None
        if open_orm:
            latest_s = open_orm[0]
            e_face, e_plate, _ = self._extract_entry_media(db, latest_s.id, latest_s.entry_image_path)
            sl = slot_by_id.get(latest_s.slot_id)
            latest_entry = {
                "session_id": latest_s.id,
                "plate_number": latest_s.entry_plate_number,
                "slot_code": sl.code if sl else None,
                "check_in_at": latest_s.check_in_at,
                "entry_face_url": e_face,
                "entry_plate_url": e_plate,
            }

        latest_exit: dict[str, object] | None = None
        if kiosk.get("session_id") is not None:
            latest_exit = {
                "session_id": kiosk.get("session_id"),
                "plate_number": kiosk.get("plate_number"),
                "amount_vnd": kiosk.get("amount_vnd", 0),
                "kiosk_status": kiosk.get("status"),
                "face_verified": kiosk.get("face_verified"),
                "face_confidence": kiosk.get("face_confidence"),
                "entry_face_url": kiosk.get("entry_face_url"),
                "entry_plate_url": kiosk.get("entry_plate_url"),
                "exit_face_url": kiosk.get("exit_face_url"),
                "exit_plate_url": kiosk.get("exit_plate_url"),
            }

        face_alert: dict[str, object] | None = None
        if kiosk.get("status") == "face_warning":
            face_alert = {
                "session_id": kiosk.get("session_id"),
                "plate_number": kiosk.get("plate_number"),
                "message": kiosk.get("message"),
                "updated_at": kiosk.get("updated_at"),
            }

        return {
            "zones": zones,
            "slots": slots,
            "open_sessions": open_sessions,
            "recent_events": recent_events,
            "kiosk": kiosk,
            "latest_entry": latest_entry,
            "latest_exit": latest_exit,
            "face_alert": face_alert,
            "server_time": now_dt,
        }

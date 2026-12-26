"""Gate event ingestion, deduplication, sensor check-in/out orchestration, and durable MQTT outbox."""

from datetime import datetime, timezone
import json
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import BadRequestError, NotFoundError, UnprocessableError, map_integrity_error
from app.core.types import utc_now
from app.models.devices import GateEvent, MqttOutbox
from app.repositories.device_repo import DeviceRepository, GateEventRepository, MqttOutboxRepository
from app.repositories.operations_repo import BookingRepository, SessionRepository
from app.repositories.vehicle_repo import VehicleRepository
from app.services.audit_log_service import AuditLogService
from app.services.gate_kiosk_state import gate_kiosk_state
from app.services.parking_session_service import ParkingSessionService
from app.services.parking_slot_service import ParkingSlotService
from app.services.vehicle_service import normalize_plate


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class GateEventService:
    """Ingests lane events idempotently, dispatches barrier commands via MqttOutbox, and triggers sensor check-in/out."""

    def __init__(
        self,
        device_repo: DeviceRepository | None = None,
        event_repo: GateEventRepository | None = None,
        outbox_repo: MqttOutboxRepository | None = None,
        vehicle_repo: VehicleRepository | None = None,
        session_repo: SessionRepository | None = None,
        booking_repo: BookingRepository | None = None,
        session_service: ParkingSessionService | None = None,
        slot_service: ParkingSlotService | None = None,
        audit: AuditLogService | None = None,
    ) -> None:
        self.device_repo = device_repo or DeviceRepository()
        self.event_repo = event_repo or GateEventRepository()
        self.outbox_repo = outbox_repo or MqttOutboxRepository()
        self.vehicle_repo = vehicle_repo or VehicleRepository()
        self.session_repo = session_repo or SessionRepository()
        self.booking_repo = booking_repo or BookingRepository()
        self.session_service = session_service or ParkingSessionService()
        self.slot_service = slot_service or ParkingSlotService()
        self.audit = audit or AuditLogService()

    def _enqueue_barrier_command_in_tx(
        self,
        db: Session,
        *,
        device_id: int,
        gate_event_id: int,
        lane_direction: str,
        action: str,
        topic: str,
        session_id: int | None = None,
        reason: str | None = None,
    ) -> MqttOutbox:
        command_id = f"CMD-{uuid4().hex[:12].upper()}"
        payload = {
            "command_id": command_id,
            "action": action,
            "lane_direction": lane_direction,
            "device_id": device_id,
            "gate_event_id": gate_event_id,
            "session_id": session_id,
            "reason": reason,
        }
        cmd = MqttOutbox(
            command_id=command_id,
            device_id=device_id,
            gate_event_id=gate_event_id,
            topic=topic,
            payload_json=json.dumps(payload, ensure_ascii=False),
            status="pending",
            retry_count=0,
            max_retries=3,
        )
        return self.outbox_repo.add_command(db, cmd)

    def ingest_event(
        self,
        db: Session,
        *,
        actor_account_id: int | None,
        device_id: int,
        device_event_id: str,
        lane_direction: str,
        event_type: str,
        sensor_confirmed: int = 0,
        detected_plate: str | None = None,
        ai_confidence: float | None = None,
        snapshot_image_path: str | None = None,
        session_id: int | None = None,
        vehicle_id: int | None = None,
        slot_id: int | None = None,
        booking_id: int | None = None,
        payload_json: str | None = None,
        occurred_at: datetime | None = None,
    ) -> tuple[GateEvent, bool]:
        if sensor_confirmed == 1 and event_type != "vehicle_passed_confirmed":
            raise UnprocessableError(
                "sensor_confirmed=1 is only valid for event_type='vehicle_passed_confirmed'.",
                code="INVALID_SENSOR_CONFIRMATION",
            )

        clean_event_id = device_event_id.strip()
        occurred_utc = _as_utc(occurred_at).replace(microsecond=0) if occurred_at is not None else utc_now()
        clean_plate = normalize_plate(detected_plate) if detected_plate and detected_plate.strip() else None

        try:
            with begin_immediate(db):
                existing = self.event_repo.get_by_device_event_id(db, device_id, clean_event_id)
                if existing is not None:
                    return existing, True

                device = self.device_repo.get_device_by_id(db, device_id)
                if device is None:
                    raise NotFoundError("Device not found.", code="DEVICE_NOT_FOUND")

                event = GateEvent(
                    device_id=device_id,
                    device_event_id=clean_event_id,
                    session_id=session_id,
                    operator_account_id=actor_account_id,
                    lane_direction=lane_direction,
                    event_type=event_type,
                    detected_plate=clean_plate,
                    ai_confidence=ai_confidence,
                    snapshot_image_path=snapshot_image_path,
                    sensor_confirmed=sensor_confirmed,
                    payload_json=payload_json,
                    occurred_at=occurred_utc,
                )
                self.event_repo.add_event(db, event)

                if event_type == "barrier_open_commanded":
                    # Only enqueue reliable barrier command; never treat as vehicle passage!
                    topic = device.mqtt_topic or f"smartparking/devices/{device.device_code}/commands"
                    self._enqueue_barrier_command_in_tx(
                        db,
                        device_id=device.id,
                        gate_event_id=event.id,
                        lane_direction=lane_direction,
                        action="open_barrier",
                        topic=topic,
                        session_id=session_id,
                    )
                elif event_type == "vehicle_passed_confirmed" and sensor_confirmed == 1:
                    if lane_direction == "in":
                        resolved_vid = vehicle_id
                        resolved_plate = clean_plate
                        if resolved_vid is None and clean_plate is not None:
                            veh = self.vehicle_repo.get_active_by_plate(db, clean_plate)
                            if veh is not None:
                                resolved_vid = veh.id
                                resolved_plate = veh.plate_number
                        if resolved_vid is None:
                            raise BadRequestError(
                                "Entry passage confirmation requires vehicle_id or active detected_plate.",
                                code="MISSING_VEHICLE_FOR_ENTRY",
                            )
                        veh_obj = self.vehicle_repo.get_by_id(db, resolved_vid)
                        if veh_obj is None:
                            raise NotFoundError("Vehicle not found.", code="VEHICLE_NOT_FOUND")
                        if resolved_plate is None:
                            resolved_plate = veh_obj.plate_number

                        resolved_booking_id = booking_id
                        target_slot_id = slot_id
                        if resolved_booking_id is None:
                            active_booking = self.booking_repo.get_active_booking_for_vehicle(db, veh_obj.id)
                            if active_booking is not None:
                                resolved_booking_id = active_booking.id
                                target_slot_id = active_booking.slot_id
                        if target_slot_id is None:
                            allocated = self.slot_service.allocate_slot_for_walkin(
                                db,
                                vehicle_type=veh_obj.vehicle_type,
                                zone_id=device.zone_id,
                                now=occurred_utc,
                            )
                            target_slot_id = allocated.id

                        created_session = self.session_service.check_in_confirmed_in_tx(
                            db,
                            vehicle_id=veh_obj.id,
                            slot_id=target_slot_id,
                            entry_plate_number=resolved_plate,
                            check_in_at=occurred_utc,
                            booking_id=resolved_booking_id,
                            entry_image_path=snapshot_image_path,
                            operator_account_id=actor_account_id,
                        )
                        event.session_id = created_session.id
                    else:
                        resolved_sid = session_id
                        if resolved_sid is None:
                            target_vid = vehicle_id
                            if target_vid is None and clean_plate is not None:
                                veh = self.vehicle_repo.get_active_by_plate(db, clean_plate)
                                if veh is not None:
                                    target_vid = veh.id
                            if target_vid is not None:
                                open_sess = self.session_repo.get_open_by_vehicle(db, target_vid)
                                if open_sess is not None:
                                    resolved_sid = open_sess.id
                        if resolved_sid is None:
                            raise BadRequestError(
                                "Exit passage confirmation requires session_id or an open session for the vehicle.",
                                code="MISSING_SESSION_FOR_EXIT",
                            )
                        closed_session = self.session_service.check_out_confirmed_in_tx(
                            db,
                            session_id=resolved_sid,
                            check_out_at=occurred_utc,
                            exit_image_path=snapshot_image_path,
                            operator_account_id=actor_account_id,
                        )
                        event.session_id = closed_session.id
                        gate_kiosk_state.clear_if_session(closed_session.id)

                db.flush()
                db.refresh(event)
                return event, False
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def manual_override(
        self,
        db: Session,
        *,
        operator_account_id: int,
        operator_role: str,
        device_id: int,
        lane_direction: str,
        reason: str,
        action: str = "open",
        session_id: int | None = None,
    ) -> GateEvent:
        clean_reason = reason.strip()
        cmd_action = "manual_close_barrier" if action == "close" else "manual_open_barrier"
        try:
            with begin_immediate(db):
                device = self.device_repo.get_device_by_id(db, device_id)
                if device is None:
                    raise NotFoundError("Device not found.", code="DEVICE_NOT_FOUND")

                now_dt = utc_now()
                event = GateEvent(
                    device_id=device_id,
                    device_event_id=f"OVR-{uuid4().hex[:12].upper()}",
                    session_id=session_id,
                    operator_account_id=operator_account_id,
                    lane_direction=lane_direction,
                    event_type="manual_override",
                    sensor_confirmed=0,
                    payload_json=json.dumps({"reason": clean_reason, "action": cmd_action}, ensure_ascii=False),
                    occurred_at=now_dt,
                )
                self.event_repo.add_event(db, event)

                topic = device.mqtt_topic or f"smartparking/devices/{device.device_code}/commands"
                self._enqueue_barrier_command_in_tx(
                    db,
                    device_id=device.id,
                    gate_event_id=event.id,
                    lane_direction=lane_direction,
                    action=cmd_action,
                    topic=topic,
                    session_id=session_id,
                    reason=clean_reason,
                )
                self.audit.record(
                    db,
                    actor_account_id=operator_account_id,
                    actor_role=operator_role,
                    action="GATE_MANUAL_OVERRIDE",
                    entity_type="gate_event",
                    entity_id=event.id,
                    after={
                        "device_id": device_id,
                        "lane_direction": lane_direction,
                        "action": cmd_action,
                        "session_id": session_id,
                    },
                    reason=clean_reason,
                )
                db.flush()
                db.refresh(event)
                return event
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

    def list_events(
        self,
        db: Session,
        *,
        device_id: int | None = None,
        session_id: int | None = None,
        limit: int = 100,
    ) -> list[GateEvent]:
        return self.event_repo.list_events(db, device_id=device_id, session_id=session_id, limit=limit)

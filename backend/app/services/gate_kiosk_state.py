"""Thread-safe in-memory runtime state for the Exit Gate Kiosk & Monitor comparison strip."""

from dataclasses import asdict, dataclass
from datetime import datetime
import threading
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.types import utc_now
from app.models.operations import ParkingSession
from app.models.parking import ParkingSlot

KioskStatus = Literal["idle", "waiting_payment", "paid_open", "face_warning"]


@dataclass
class GateKioskSnapshot:
    status: KioskStatus = "idle"
    session_id: int | None = None
    plate_number: str | None = None
    check_in_at: datetime | None = None
    check_out_at: datetime | None = None
    amount_vnd: int = 0
    payment_id: int | None = None
    payment_code: str | None = None
    transfer_content: str | None = None
    qr_image_url: str | None = None
    qr_payload: str | None = None
    bank_code: str | None = None
    bank_account_number: str | None = None
    bank_account_name: str | None = None
    face_verified: bool | None = None
    face_confidence: float | None = None
    entry_face_url: str | None = None
    entry_plate_url: str | None = None
    exit_face_url: str | None = None
    exit_plate_url: str | None = None
    message: str = "Cổng ra sẵn sàng đón xe"
    updated_at: datetime | None = None


class GateKioskStateManager:
    """Tracks live exit-lane display state and reconciles automatically against SQLite state."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = GateKioskSnapshot()

    def reset_kiosk_state(self) -> None:
        with self._lock:
            self._state = GateKioskSnapshot()

    def clear_if_session(self, session_id: int) -> None:
        with self._lock:
            if self._state.session_id == session_id:
                self._state = GateKioskSnapshot(updated_at=utc_now())

    def set_waiting_payment(
        self,
        *,
        session_id: int,
        plate_number: str,
        check_in_at: datetime | None,
        check_out_at: datetime | None,
        amount_vnd: int,
        payment_id: int | None,
        payment_code: str | None,
        transfer_content: str | None,
        qr_image_url: str | None,
        qr_payload: str | None,
        bank_code: str | None,
        bank_account_number: str | None,
        bank_account_name: str | None,
        face_verified: bool | None = True,
        face_confidence: float | None = None,
        entry_face_url: str | None = None,
        entry_plate_url: str | None = None,
        exit_face_url: str | None = None,
        exit_plate_url: str | None = None,
        message: str | None = None,
    ) -> None:
        with self._lock:
            self._state = GateKioskSnapshot(
                status="waiting_payment",
                session_id=session_id,
                plate_number=plate_number,
                check_in_at=check_in_at,
                check_out_at=check_out_at,
                amount_vnd=max(0, int(amount_vnd)),
                payment_id=payment_id,
                payment_code=payment_code,
                transfer_content=transfer_content,
                qr_image_url=qr_image_url,
                qr_payload=qr_payload,
                bank_code=bank_code,
                bank_account_number=bank_account_number,
                bank_account_name=bank_account_name,
                face_verified=face_verified,
                face_confidence=face_confidence,
                entry_face_url=entry_face_url,
                entry_plate_url=entry_plate_url,
                exit_face_url=exit_face_url,
                exit_plate_url=exit_plate_url,
                message=message or f"Mời xe {plate_number} quét mã VietQR để thanh toán.",
                updated_at=utc_now(),
            )

    def set_paid_open(
        self,
        *,
        session_id: int,
        plate_number: str,
        check_in_at: datetime | None = None,
        check_out_at: datetime | None = None,
        amount_vnd: int = 0,
        face_verified: bool | None = True,
        face_confidence: float | None = None,
        entry_face_url: str | None = None,
        entry_plate_url: str | None = None,
        exit_face_url: str | None = None,
        exit_plate_url: str | None = None,
        message: str | None = None,
    ) -> None:
        with self._lock:
            prev = self._state if self._state.session_id == session_id else None
            self._state = GateKioskSnapshot(
                status="paid_open",
                session_id=session_id,
                plate_number=plate_number,
                check_in_at=check_in_at or (prev.check_in_at if prev else None),
                check_out_at=check_out_at or (prev.check_out_at if prev else None),
                amount_vnd=max(0, int(amount_vnd)),
                face_verified=face_verified if face_verified is not None else (prev.face_verified if prev else True),
                face_confidence=face_confidence if face_confidence is not None else (prev.face_confidence if prev else None),
                entry_face_url=entry_face_url or (prev.entry_face_url if prev else None),
                entry_plate_url=entry_plate_url or (prev.entry_plate_url if prev else None),
                exit_face_url=exit_face_url or (prev.exit_face_url if prev else None),
                exit_plate_url=exit_plate_url or (prev.exit_plate_url if prev else None),
                message=message or "ĐÃ THANH TOÁN — MỜI XE DI CHUYỂN QUA BARIE",
                updated_at=utc_now(),
            )

    def set_face_warning(
        self,
        *,
        session_id: int,
        plate_number: str,
        check_in_at: datetime | None = None,
        check_out_at: datetime | None = None,
        amount_vnd: int = 0,
        face_confidence: float | None = None,
        entry_face_url: str | None = None,
        entry_plate_url: str | None = None,
        exit_face_url: str | None = None,
        exit_plate_url: str | None = None,
        message: str | None = None,
    ) -> None:
        with self._lock:
            self._state = GateKioskSnapshot(
                status="face_warning",
                session_id=session_id,
                plate_number=plate_number,
                check_in_at=check_in_at,
                check_out_at=check_out_at,
                amount_vnd=max(0, int(amount_vnd)),
                face_verified=False,
                face_confidence=face_confidence,
                entry_face_url=entry_face_url,
                entry_plate_url=entry_plate_url,
                exit_face_url=exit_face_url,
                exit_plate_url=exit_plate_url,
                message=message or "Cảnh báo xác thực khuôn mặt không khớp. Vui lòng đợi nhân viên hỗ trợ.",
                updated_at=utc_now(),
            )

    def mark_session_paid(
        self,
        session_id: int,
        *,
        plate_number: str | None = None,
        amount_vnd: int | None = None,
    ) -> None:
        with self._lock:
            if self._state.session_id == session_id:
                self.set_paid_open(
                    session_id=session_id,
                    plate_number=plate_number or self._state.plate_number or "",
                    amount_vnd=amount_vnd if amount_vnd is not None else self._state.amount_vnd,
                )

    def snapshot_raw(self) -> dict[str, Any]:
        with self._lock:
            return asdict(self._state)

    def reconcile_with_db(self, db: Session) -> dict[str, Any]:
        """Sync kiosk state with SQLite session lifecycle and live available-slot counts."""
        with self._lock:
            if self._state.session_id is not None:
                sess = db.get(ParkingSession, self._state.session_id)
                if sess is None or sess.status in ("completed", "cancelled"):
                    self._state = GateKioskSnapshot(updated_at=utc_now())
                elif self._state.status == "waiting_payment" and sess.status == "paid_waiting_exit":
                    self.set_paid_open(
                        session_id=sess.id,
                        plate_number=self._state.plate_number or sess.entry_plate_number,
                        amount_vnd=self._state.amount_vnd,
                    )

            total_slots = int(
                db.scalar(select(func.count(ParkingSlot.id)).where(ParkingSlot.is_active == 1)) or 0
            )
            available_slots = int(
                db.scalar(
                    select(func.count(ParkingSlot.id)).where(
                        ParkingSlot.is_active == 1,
                        ParkingSlot.status == "available",
                    )
                )
                or 0
            )
            data = asdict(self._state)
            data["total_slots"] = total_slots
            data["available_slots"] = available_slots
            return data


gate_kiosk_state = GateKioskStateManager()

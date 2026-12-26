"""Pricing configuration management and continuous fee calculation service."""

from datetime import datetime, timezone
import math

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import begin_immediate
from app.core.exceptions import BadRequestError, NotFoundError, map_integrity_error
from app.core.types import utc_now
from app.models.pricing import PricingConfig
from app.repositories.parking_repo import ParkingRepository
from app.repositories.pricing_repo import PricingRepository
from app.services.audit_log_service import AuditLogService


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class PricingService:
    """Manages pricing configs (zone priority + default fallback) and continuous fee math."""

    def __init__(
        self,
        repo: PricingRepository | None = None,
        parking_repo: ParkingRepository | None = None,
        audit: AuditLogService | None = None,
    ) -> None:
        self.repo = repo or PricingRepository()
        self.parking_repo = parking_repo or ParkingRepository()
        self.audit = audit or AuditLogService()

    @staticmethod
    def calculate_fee(
        *,
        base_minutes: int,
        base_fee_vnd: int,
        extra_unit_minutes: int,
        extra_unit_fee_vnd: int,
        check_in_at: datetime,
        end_at: datetime,
    ) -> int:
        """Calculate continuous parking fee in VND (MVP: no minimum fee, daily cap, or midnight reset)."""
        start_utc = _as_utc(check_in_at)
        end_utc = _as_utc(end_at)
        duration_seconds = max(0.0, (end_utc - start_utc).total_seconds())
        total_minutes = math.ceil(duration_seconds / 60.0) if duration_seconds > 0 else 0
        if total_minutes <= base_minutes:
            return int(base_fee_vnd)
        extra_minutes = total_minutes - base_minutes
        extra_units = math.ceil(extra_minutes / extra_unit_minutes)
        return int(base_fee_vnd + extra_units * extra_unit_fee_vnd)

    def list_public_pricing(self, db: Session, *, at_time: datetime | None = None) -> list[PricingConfig]:
        check_at = _as_utc(at_time) if at_time is not None else utc_now()
        return self.repo.list_effective_active(db, check_at)

    def resolve_effective_pricing(
        self,
        db: Session,
        *,
        vehicle_type: str,
        zone_id: int | None,
        at_time: datetime | None = None,
    ) -> PricingConfig:
        check_at = _as_utc(at_time) if at_time is not None else utc_now()
        config = self.repo.find_effective_for_vehicle(
            db,
            vehicle_type=vehicle_type,
            zone_id=zone_id,
            at_time=check_at,
        )
        if config is None:
            raise NotFoundError(
                f"No active effective pricing found for vehicle_type={vehicle_type!r}.",
                code="PRICING_NOT_FOUND",
            )
        return config

    def admin_create_pricing(
        self,
        db: Session,
        *,
        admin_account_id: int,
        zone_id: int | None,
        vehicle_type: str,
        name: str,
        base_minutes: int,
        base_fee_vnd: int,
        extra_unit_minutes: int,
        extra_unit_fee_vnd: int,
        grace_period_minutes: int,
        minimum_fee_vnd: int | None,
        daily_max_fee_vnd: int | None,
        overnight_fee_vnd: int | None,
        effective_from: datetime,
        effective_to: datetime | None,
    ) -> PricingConfig:
        if minimum_fee_vnd is not None or daily_max_fee_vnd is not None or overnight_fee_vnd is not None:
            raise BadRequestError(
                "MVP pricing policy requires minimum_fee_vnd, daily_max_fee_vnd, and overnight_fee_vnd to be NULL.",
                code="MVP_PRICING_POLICY_LOCKED",
            )
        start_utc = _as_utc(effective_from).replace(microsecond=0)
        end_utc = _as_utc(effective_to).replace(microsecond=0) if effective_to is not None else None
        if end_utc is not None and end_utc <= start_utc:
            raise BadRequestError(
                "effective_to must be strictly after effective_from.",
                code="INVALID_EFFECTIVE_WINDOW",
            )

        try:
            with begin_immediate(db):
                if zone_id is not None and self.parking_repo.get_zone_by_id(db, zone_id) is None:
                    raise NotFoundError("Target parking zone not found.", code="ZONE_NOT_FOUND")

                config = PricingConfig(
                    zone_id=zone_id,
                    vehicle_type=vehicle_type,
                    name=name.strip(),
                    base_minutes=base_minutes,
                    base_fee_vnd=base_fee_vnd,
                    extra_unit_minutes=extra_unit_minutes,
                    extra_unit_fee_vnd=extra_unit_fee_vnd,
                    grace_period_minutes=grace_period_minutes,
                    minimum_fee_vnd=None,
                    daily_max_fee_vnd=None,
                    overnight_fee_vnd=None,
                    effective_from=start_utc,
                    effective_to=end_utc,
                    is_active=1,
                    created_by_account_id=admin_account_id,
                )
                self.repo.add(db, config)
                self.audit.record(
                    db,
                    actor_account_id=admin_account_id,
                    actor_role="admin",
                    action="PRICING_CONFIG_CREATED",
                    entity_type="pricing_config",
                    entity_id=config.id,
                    after={
                        "zone_id": zone_id,
                        "vehicle_type": vehicle_type,
                        "name": config.name,
                        "base_minutes": base_minutes,
                        "base_fee_vnd": base_fee_vnd,
                        "extra_unit_minutes": extra_unit_minutes,
                        "extra_unit_fee_vnd": extra_unit_fee_vnd,
                    },
                )
                db.refresh(config)
                return config
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

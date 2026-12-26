"""Repository for pricing_configs."""

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.pricing import PricingConfig


class PricingRepository:
    """Data access helpers for zone-specific and default pricing configurations."""

    def add(self, db: Session, config: PricingConfig) -> PricingConfig:
        db.add(config)
        db.flush()
        return config

    def get_by_id(self, db: Session, config_id: int) -> PricingConfig | None:
        return db.get(PricingConfig, config_id)

    def list_effective_active(self, db: Session, at_time: datetime) -> list[PricingConfig]:
        return list(
            db.scalars(
                select(PricingConfig)
                .where(
                    PricingConfig.is_active == 1,
                    PricingConfig.effective_from <= at_time,
                    or_(
                        PricingConfig.effective_to.is_(None),
                        PricingConfig.effective_to > at_time,
                    ),
                )
                .order_by(PricingConfig.vehicle_type.asc(), PricingConfig.zone_id.asc(), PricingConfig.id.desc())
            )
        )

    def find_effective_for_vehicle(
        self,
        db: Session,
        *,
        vehicle_type: str,
        zone_id: int | None,
        at_time: datetime,
    ) -> PricingConfig | None:
        """Prioritize active zone-specific pricing, then fall back to default (zone_id IS NULL)."""
        if zone_id is not None:
            zone_specific = db.scalar(
                select(PricingConfig)
                .where(
                    PricingConfig.vehicle_type == vehicle_type,
                    PricingConfig.zone_id == zone_id,
                    PricingConfig.is_active == 1,
                    PricingConfig.effective_from <= at_time,
                    or_(
                        PricingConfig.effective_to.is_(None),
                        PricingConfig.effective_to > at_time,
                    ),
                )
                .order_by(PricingConfig.effective_from.desc(), PricingConfig.id.desc())
                .limit(1)
            )
            if zone_specific is not None:
                return zone_specific

        return db.scalar(
            select(PricingConfig)
            .where(
                PricingConfig.vehicle_type == vehicle_type,
                PricingConfig.zone_id.is_(None),
                PricingConfig.is_active == 1,
                PricingConfig.effective_from <= at_time,
                or_(
                    PricingConfig.effective_to.is_(None),
                    PricingConfig.effective_to > at_time,
                ),
            )
            .order_by(PricingConfig.effective_from.desc(), PricingConfig.id.desc())
            .limit(1)
        )

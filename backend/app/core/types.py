"""Custom SQLAlchemy types and UTC timestamp helpers."""

from datetime import datetime, timezone

from sqlalchemy import Text
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator

ISO_UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_now() -> datetime:
    """Return current UTC datetime truncated to whole seconds."""
    return datetime.now(timezone.utc).replace(microsecond=0)


def format_utc_iso(dt: datetime) -> str:
    """Format a datetime as fixed 20-char ISO-8601 UTC string."""
    if dt.tzinfo is None:
        normalized = dt.replace(tzinfo=timezone.utc)
    else:
        normalized = dt.astimezone(timezone.utc)
    return normalized.replace(microsecond=0).strftime(ISO_UTC_FORMAT)


class UTCDateTime(TypeDecorator[datetime]):
    """Store timezone-aware UTC datetimes in SQLite TEXT as YYYY-MM-DDTHH:MM:SSZ."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: datetime | str | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            if len(value) != 20 or not value.endswith("Z"):
                raise ValueError(f"Timestamp string must be 20-char UTC ISO-8601: {value!r}")
            datetime.strptime(value, ISO_UTC_FORMAT)
            return value
        if isinstance(value, datetime):
            return format_utc_iso(value)
        raise TypeError(f"Unsupported datetime value: {type(value)!r}")

    def process_result_value(self, value: str | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return datetime.strptime(value, ISO_UTC_FORMAT).replace(tzinfo=timezone.utc)

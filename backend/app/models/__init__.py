"""SQLAlchemy ORM models registry (23 tables matching Database Design v1.6)."""

from app.core.database import Base
from app.models.accounts import Account, RevokedToken, Role, UserProfile
from app.models.billing import Payment, PaymentTransaction, Refund
from app.models.biometrics import FaceConsent, FaceProfile, FileDeletionQueue
from app.models.devices import Camera, Device, GateEvent, MqttOutbox
from app.models.operations import Booking, ParkingSession
from app.models.parking import ParkingMap, ParkingMapElement, ParkingSlot, ParkingZone
from app.models.pricing import PricingConfig
from app.models.system import AuditLog, Notification
from app.models.vehicles import Vehicle, VehiclePlateChangeRequest

__all__ = [
    "Base",
    "Role",
    "Account",
    "RevokedToken",
    "UserProfile",
    "Vehicle",
    "VehiclePlateChangeRequest",
    "FaceProfile",
    "FaceConsent",
    "FileDeletionQueue",
    "ParkingZone",
    "ParkingSlot",
    "ParkingMap",
    "ParkingMapElement",
    "PricingConfig",
    "Booking",
    "ParkingSession",
    "Payment",
    "PaymentTransaction",
    "Refund",
    "Device",
    "Camera",
    "GateEvent",
    "MqttOutbox",
    "Notification",
    "AuditLog",
]

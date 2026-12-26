"""API v1 router registration."""

from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.biometrics import router as biometrics_router
from app.api.v1.bookings import router as bookings_router
from app.api.v1.gates import router as gates_router
from app.api.v1.health import router as health_router
from app.api.v1.parking import router as parking_router
from app.api.v1.payments import router as payments_router
from app.api.v1.public import router as public_router
from app.api.v1.refunds import router as refunds_router
from app.api.v1.sessions import router as sessions_router
from app.api.v1.users import router as users_router
from app.api.v1.vehicles import router as vehicles_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(vehicles_router)
api_v1_router.include_router(biometrics_router)
api_v1_router.include_router(public_router)
api_v1_router.include_router(parking_router)
api_v1_router.include_router(bookings_router)
api_v1_router.include_router(sessions_router)
api_v1_router.include_router(payments_router)
api_v1_router.include_router(refunds_router)
api_v1_router.include_router(gates_router)
api_v1_router.include_router(admin_router)

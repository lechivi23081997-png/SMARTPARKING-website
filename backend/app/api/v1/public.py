"""Public unauthenticated endpoints for Guest zone summaries, pricing, kiosk state, and chatbot."""

from collections import deque
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.chatbot import GuestChatRequest, GuestChatResponse
from app.schemas.gate import PublicGateKioskResponse
from app.schemas.parking import ZoneSummaryResponse
from app.schemas.pricing import PricingConfigResponse
from app.services.chatbot_service import ChatbotService
from app.services.gate_kiosk_state import gate_kiosk_state
from app.services.parking_slot_service import ParkingSlotService
from app.services.pricing_service import PricingService

router = APIRouter(prefix="/public", tags=["public"])


class ChatRateLimiter:
    """Lightweight in-memory sliding-window rate limiter per client IP (20 req/min)."""

    def __init__(self, max_requests: int = 20, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def allow(self, ip: str) -> int | None:
        """Record hit if allowed and return None; otherwise return Retry-After seconds."""
        now = time.monotonic()
        with self._lock:
            bucket = self._hits.get(ip)
            if bucket is None:
                bucket = deque()
                self._hits[ip] = bucket
            cutoff = now - self.window_seconds
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return max(1, int(self.window_seconds - (now - bucket[0])) + 1)
            bucket.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_chat_rate_limiter = ChatRateLimiter(max_requests=20, window_seconds=60.0)


def reset_chat_rate_limiter() -> None:
    """Reset in-memory chatbot rate limiter (used by automated tests)."""
    _chat_rate_limiter.reset()


def _extract_client_ip(request: Request) -> str:
    cf_ip = request.headers.get("cf-connecting-ip", "").strip()
    if cf_ip:
        return cf_ip
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@router.get("/zones-summary", response_model=list[ZoneSummaryResponse])
def get_public_zones_summary(db: Session = Depends(get_db)) -> list[ZoneSummaryResponse]:
    rows = ParkingSlotService().get_public_zones_summary(db)
    return [ZoneSummaryResponse(**row) for row in rows]


@router.get("/pricing", response_model=list[PricingConfigResponse])
def get_public_pricing(db: Session = Depends(get_db)) -> list[PricingConfigResponse]:
    items = PricingService().list_public_pricing(db)
    return [PricingConfigResponse.model_validate(item) for item in items]


@router.get("/gate-kiosk", response_model=PublicGateKioskResponse)
def get_public_gate_kiosk(db: Session = Depends(get_db)) -> PublicGateKioskResponse:
    """Public read-only exit kiosk state (zero PII/phone exposed)."""
    data = gate_kiosk_state.reconcile_with_db(db)
    return PublicGateKioskResponse(**data)


@router.post("/chat", response_model=GuestChatResponse)
async def post_public_chat(
    request: Request,
    body: GuestChatRequest,
    db: Session = Depends(get_db),
) -> GuestChatResponse:
    """Hybrid Guest parking assistant (Groq/Gemini REST + live DB context + smart offline fallback)."""
    client_ip = _extract_client_ip(request)
    retry_after = _chat_rate_limiter.allow(client_ip)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Bạn đã gửi quá nhiều câu hỏi. Vui lòng thử lại sau ít phút.",
            headers={"Retry-After": str(retry_after)},
        )
    return await ChatbotService().reply(db, body)

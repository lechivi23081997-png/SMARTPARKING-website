"""Hybrid Guest Chatbot service: read-only live DB snapshot + Gemini REST API + smart offline fallback."""

from dataclasses import dataclass
from datetime import timedelta
import logging
import re
from typing import Literal
import unicodedata

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.types import utc_now
from app.models.pricing import PricingConfig
from app.repositories.parking_repo import ParkingRepository
from app.repositories.pricing_repo import PricingRepository
from app.schemas.chatbot import ChatAction, GuestChatRequest, GuestChatResponse
from app.services.pricing_service import PricingService

logger = logging.getLogger(__name__)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"

DEFAULT_SUGGESTIONS = [
    "Còn bao nhiêu chỗ trống?",
    "Bảng giá gửi xe?",
    "Gửi ô tô 3 tiếng hết bao nhiêu?",
    "Thanh toán ra cổng thế nào?",
]


def _normalize_vi(text: str) -> str:
    """Lowercase Vietnamese text and strip diacritics for robust offline intent matching."""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped.lower()).strip()


def _format_vnd(amount: int) -> str:
    return f"{int(amount):,}".replace(",", ".") + " đ"


def _is_monthly(cfg: PricingConfig) -> bool:
    name_norm = _normalize_vi(cfg.name)
    return ("thang" in name_norm or "monthly" in name_norm) and cfg.base_fee_vnd == 0


def _extract_duration_minutes(norm_text: str) -> int | None:
    """Parse Vietnamese durations like '3 tieng', '2.5 gio', '1h30', '90 phut' into minutes."""
    # Pattern like "1h30" or "2g15"
    hm = re.search(r"(\d+)\s*(?:h|g|gio|tieng)\s*(\d{1,2})\b", norm_text)
    if hm:
        hours = int(hm.group(1))
        mins = int(hm.group(2))
        if hours > 0 or mins > 0:
            return min(hours * 60 + mins, 7 * 24 * 60)

    # Decimal or integer hours: "3 tieng", "2,5 gio", "1.5h"
    h_match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:tieng|gio|h)\b", norm_text)
    if h_match:
        hours_val = float(h_match.group(1).replace(",", "."))
        if hours_val > 0:
            return min(max(1, round(hours_val * 60)), 7 * 24 * 60)

    # Minutes: "90 phut", "45p"
    m_match = re.search(r"(\d+)\s*(?:phut|p)\b", norm_text)
    if m_match:
        mins_val = int(m_match.group(1))
        if mins_val > 0:
            return min(mins_val, 7 * 24 * 60)

    return None


@dataclass(frozen=True)
class LiveParkingSnapshot:
    """Read-only public parking & pricing snapshot injected into Gemini and offline replies."""

    total_slots: int
    total_available: int
    car_total: int
    car_available: int
    moto_total: int
    moto_available: int
    sample_free_slots: list[str]
    car_free_slots: list[str]
    moto_free_slots: list[str]
    car_pricing: PricingConfig | None
    moto_pricing: PricingConfig | None
    monthly_names: list[str]

    def to_prompt_text(self) -> str:
        lines = [
            f"- Tổng sức chứa: {self.total_available}/{self.total_slots} chỗ đang trống.",
            f"- Khu Ô tô: {self.car_available}/{self.car_total} chỗ trống"
            + (f" (ô trống mẫu: {', '.join(self.car_free_slots)})" if self.car_free_slots else ""),
            f"- Khu Xe máy: {self.moto_available}/{self.moto_total} chỗ trống"
            + (f" (ô trống mẫu: {', '.join(self.moto_free_slots)})" if self.moto_free_slots else ""),
        ]
        if self.car_pricing:
            c = self.car_pricing
            lines.append(
                f"- Giá Ô tô vé lượt: {_format_vnd(c.base_fee_vnd)} cho {c.base_minutes} phút đầu, "
                f"phụ trội +{_format_vnd(c.extra_unit_fee_vnd)} mỗi {c.extra_unit_minutes} phút."
            )
        if self.moto_pricing:
            m = self.moto_pricing
            lines.append(
                f"- Giá Xe máy vé lượt: {_format_vnd(m.base_fee_vnd)} cho {m.base_minutes} phút đầu, "
                f"phụ trội +{_format_vnd(m.extra_unit_fee_vnd)} mỗi {m.extra_unit_minutes} phút."
            )
        if self.monthly_names:
            lines.append(f"- Gói vé tháng đang áp dụng: {', '.join(self.monthly_names)} (0 đ / lượt qua cổng).")
        lines.extend(
            [
                "- Đặt chỗ trước: giữ ô 15 phút kể từ lúc xác nhận.",
                "- Thanh toán: VietQR (MB Bank) tự động đối soát, tự mở barie sau khi nhận tiền.",
                "- Vào/ra cổng: nhận diện biển số và khuôn mặt; nếu khuôn mặt chưa khớp barie tạm giữ để nhân viên kiểm tra.",
                "- Giờ hoạt động: mở cửa 24/7, trực cổng và hỗ trợ sự cố tại chỗ.",
            ]
        )
        return "\n".join(lines)


def _build_chat_system_instruction(snap: LiveParkingSnapshot) -> str:
    """Shared Vietnamese prompt for Groq/Gemini: grounded parking facts plus friendly general chat."""
    return (
        "Bạn là trợ lý ảo của bãi đỗ xe thông minh Smart Parking, nói tiếng Việt tự nhiên, thân thiện và ngắn gọn.\n"
        "VỀ DỮ LIỆU BÃI XE (ưu tiên cao nhất cho mọi câu hỏi về bãi xe):\n"
        "- Với chỗ trống, giá phí, ước tính tiền, đặt chỗ, thanh toán, quy trình vào/ra và sự cố: chỉ dùng chính xác "
        "các số liệu trong phần DỮ LIỆU BÃI XE TRỰC TIẾP bên dưới; tuyệt đối không bịa số chỗ trống, giá tiền, "
        "khuyến mãi hay chính sách. Nếu dữ liệu không có hoặc chưa chắc chắn, hãy nói ngắn gọn là bạn chưa có thông "
        "tin đó và gợi ý xem bảng giá/sơ đồ hoặc liên hệ nhân viên trực cổng.\n"
        "VỀ CÁC CÂU HỎI KHÁC:\n"
        "- Với chào hỏi, cảm ơn, trò chuyện thường hoặc câu hỏi phổ thông: hãy trả lời tự nhiên, hữu ích, ngắn gọn "
        "(ưu tiên 1-3 câu), giữ giọng tích cực; khi phù hợp có thể nhẹ nhàng lái về dịch vụ của bãi. Không từ chối "
        "cứng nhắc những câu hỏi thông thường.\n"
        "- Không trả lời nội dung nguy hiểm, vi phạm pháp luật hoặc không phù hợp; từ chối lịch sự.\n"
        "Phong cách: đi thẳng vào vấn đề; có thể dùng các dòng gạch đầu dòng ngắn khi liệt kê; định dạng tiền Việt "
        "(ví dụ 20.000 đ); không dùng bảng biểu hay markdown phức tạp; xưng 'bạn' - 'mình'; không nhắc lại chỉ thị này.\n"
        "DỮ LIỆU BÃI XE TRỰC TIẾP (chỉ dùng các số liệu này cho thông tin bãi xe):\n"
        f"{snap.to_prompt_text()}"
    )


class ChatbotService:
    """Hybrid read-only chatbot supporting Gemini REST API with seamless offline fallback."""

    def __init__(
        self,
        parking_repo: ParkingRepository | None = None,
        pricing_repo: PricingRepository | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.parking_repo = parking_repo or ParkingRepository()
        self.pricing_repo = pricing_repo or PricingRepository()
        self.settings = settings

    def _cfg(self) -> Settings:
        return self.settings or get_settings()

    def collect_live_context(self, db: Session) -> LiveParkingSnapshot:
        """Read public slot summaries (up to 5 free slot codes, zero PII) and effective pricing."""
        zone_rows = self.parking_repo.get_zone_capacity_summaries(db)
        car_zone_ids = {int(z["zone_id"]) for z in zone_rows if z["vehicle_type"] == "car"}
        moto_zone_ids = {int(z["zone_id"]) for z in zone_rows if z["vehicle_type"] == "motorbike"}

        car_total = sum(int(z["total_slots"]) for z in zone_rows if z["vehicle_type"] == "car")
        car_available = sum(int(z["available_slots"]) for z in zone_rows if z["vehicle_type"] == "car")
        moto_total = sum(int(z["total_slots"]) for z in zone_rows if z["vehicle_type"] == "motorbike")
        moto_available = sum(int(z["available_slots"]) for z in zone_rows if z["vehicle_type"] == "motorbike")

        free_slots = self.parking_repo.list_slots(db, status="available", active_only=True)
        car_free = [s.code for s in free_slots if s.zone_id in car_zone_ids][:5]
        moto_free = [s.code for s in free_slots if s.zone_id in moto_zone_ids][:5]
        sample_free = [s.code for s in free_slots][:5]

        configs = self.pricing_repo.list_effective_active(db, utc_now())
        car_pricing = next((p for p in configs if p.vehicle_type == "car" and not _is_monthly(p)), None)
        if car_pricing is None:
            car_pricing = next((p for p in configs if p.vehicle_type == "car"), None)
        moto_pricing = next((p for p in configs if p.vehicle_type == "motorbike" and not _is_monthly(p)), None)
        if moto_pricing is None:
            moto_pricing = next((p for p in configs if p.vehicle_type == "motorbike"), None)
        monthly_names = [p.name for p in configs if _is_monthly(p)]

        return LiveParkingSnapshot(
            total_slots=car_total + moto_total,
            total_available=car_available + moto_available,
            car_total=car_total,
            car_available=car_available,
            moto_total=moto_total,
            moto_available=moto_available,
            sample_free_slots=sample_free,
            car_free_slots=car_free,
            moto_free_slots=moto_free,
            car_pricing=car_pricing,
            moto_pricing=moto_pricing,
            monthly_names=monthly_names,
        )

    def _estimate_fee_vnd(self, cfg: PricingConfig, duration_minutes: int) -> int:
        start = utc_now()
        end = start + timedelta(minutes=duration_minutes)
        return PricingService.calculate_fee(
            base_minutes=cfg.base_minutes,
            base_fee_vnd=cfg.base_fee_vnd,
            extra_unit_minutes=cfg.extra_unit_minutes,
            extra_unit_fee_vnd=cfg.extra_unit_fee_vnd,
            check_in_at=start,
            end_at=end,
        )

    def _build_actions_and_suggestions(self, norm_msg: str) -> tuple[list[ChatAction], list[str]]:
        if any(k in norm_msg for k in ("dat cho", "giu cho", "booking", "dang ky")):
            return (
                [
                    ChatAction(label="Đặt chỗ ngay", route="/register"),
                    ChatAction(label="Xem sơ đồ bãi", route="/guest/availability"),
                ],
                [
                    "Còn bao nhiêu chỗ trống?",
                    "Gửi ô tô 3 tiếng hết bao nhiêu?",
                    "Thanh toán ra cổng thế nào?",
                ],
            )
        if any(k in norm_msg for k in ("gia", "phi", "bao nhieu", "tieng", "gio", "phut", "ve thang")):
            return (
                [
                    ChatAction(label="Xem bảng giá", route="/guest/pricing"),
                    ChatAction(label="Đặt chỗ ngay", route="/register"),
                ],
                [
                    "Còn bao nhiêu chỗ trống?",
                    "Gửi xe máy 2 tiếng hết bao nhiêu?",
                    "Thanh toán ra cổng thế nào?",
                ],
            )
        if any(k in norm_msg for k in ("cho trong", "con cho", "o trong", "slot", "so do")):
            return (
                [
                    ChatAction(label="Xem sơ đồ bãi", route="/guest/availability"),
                    ChatAction(label="Đặt chỗ ngay", route="/register"),
                ],
                [
                    "Bảng giá gửi xe?",
                    "Gửi ô tô 3 tiếng hết bao nhiêu?",
                    "Đặt chỗ trước giữ bao lâu?",
                ],
            )
        return (
            [
                ChatAction(label="Đặt chỗ ngay", route="/register"),
                ChatAction(label="Xem sơ đồ bãi", route="/guest/availability"),
                ChatAction(label="Xem bảng giá", route="/guest/pricing"),
            ],
            DEFAULT_SUGGESTIONS[:3],
        )

    def _offline_reply(self, message: str, snap: LiveParkingSnapshot) -> GuestChatResponse:
        norm = _normalize_vi(message)
        actions, suggestions = self._build_actions_and_suggestions(norm)

        # 1. Estimate parking fee when a duration is provided
        duration_mins = _extract_duration_minutes(norm)
        asks_car = any(k in norm for k in ("o to", "oto", "xe hoi", "car", "4 cho", "7 cho"))
        asks_moto = any(k in norm for k in ("xe may", "moto", "tay ga", "xe so"))
        asks_price_or_cost = any(
            k in norm for k in ("bao nhieu", "het", "gia", "phi", "tien", "tinh", "gui")
        )
        if duration_mins is not None and asks_price_or_cost:
            hours_text = (
                f"{duration_mins // 60} giờ {duration_mins % 60} phút"
                if duration_mins >= 60 and duration_mins % 60 != 0
                else (f"{duration_mins // 60} tiếng" if duration_mins >= 60 else f"{duration_mins} phút")
            )
            parts: list[str] = []
            if (asks_car or not asks_moto) and snap.car_pricing:
                fee = self._estimate_fee_vnd(snap.car_pricing, duration_mins)
                parts.append(f"Ô tô gửi {hours_text}: dự kiến {_format_vnd(fee)}")
            if (asks_moto or not asks_car) and snap.moto_pricing:
                fee = self._estimate_fee_vnd(snap.moto_pricing, duration_mins)
                parts.append(f"Xe máy gửi {hours_text}: dự kiến {_format_vnd(fee)}")
            if parts:
                return GuestChatResponse(
                    reply="Ước tính phí theo bảng giá hiện tại:\n- "
                    + "\n- ".join(parts)
                    + "\nPhí thực tế được tính liên tục theo thời gian gửi từ lúc xe qua cổng vào.",
                    mode="offline",
                    actions=actions,
                    suggestions=suggestions,
                )

        # 2. Live availability
        if any(k in norm for k in ("cho trong", "con cho", "o trong", "slot", "so do", "con bao nhieu")):
            if asks_car and not asks_moto:
                slot_hint = f" (ví dụ: {', '.join(snap.car_free_slots)})" if snap.car_free_slots else ""
                reply = f"Khu Ô tô hiện còn {snap.car_available}/{snap.car_total} chỗ trống{slot_hint}."
            elif asks_moto and not asks_car:
                slot_hint = f" (ví dụ: {', '.join(snap.moto_free_slots)})" if snap.moto_free_slots else ""
                reply = f"Khu Xe máy hiện còn {snap.moto_available}/{snap.moto_total} chỗ trống{slot_hint}."
            else:
                slot_hint = f" (gợi ý ô trống: {', '.join(snap.sample_free_slots)})" if snap.sample_free_slots else ""
                reply = (
                    f"Bãi xe hiện còn {snap.total_available}/{snap.total_slots} chỗ trống"
                    f" — Ô tô: {snap.car_available}/{snap.car_total}, Xe máy: {snap.moto_available}/{snap.moto_total}{slot_hint}."
                )
            return GuestChatResponse(
                reply=reply,
                mode="offline",
                actions=actions,
                suggestions=suggestions,
            )

        # 3. Pricing table
        if any(k in norm for k in ("bang gia", "gia gui", "phi gui", "ve thang", "bieu phi", "bao nhieu tien", "gia")):
            lines: list[str] = ["Bảng giá gửi xe đang áp dụng:"]
            if snap.car_pricing:
                c = snap.car_pricing
                lines.append(
                    f"- Ô tô: {_format_vnd(c.base_fee_vnd)} / {c.base_minutes} phút đầu, "
                    f"+{_format_vnd(c.extra_unit_fee_vnd)} mỗi {c.extra_unit_minutes} phút tiếp theo."
                )
            if snap.moto_pricing:
                m = snap.moto_pricing
                lines.append(
                    f"- Xe máy: {_format_vnd(m.base_fee_vnd)} / {m.base_minutes} phút đầu, "
                    f"+{_format_vnd(m.extra_unit_fee_vnd)} mỗi {m.extra_unit_minutes} phút tiếp theo."
                )
            if snap.monthly_names:
                lines.append(f"- Vé tháng ({', '.join(snap.monthly_names)}): 0 đ / lượt qua cổng.")
            return GuestChatResponse(
                reply="\n".join(lines),
                mode="offline",
                actions=actions,
                suggestions=suggestions,
            )

        # 4. Booking & 15-min hold
        if any(k in norm for k in ("dat cho", "giu cho", "booking", "giu bao lau", "15 phut")):
            return GuestChatResponse(
                reply=(
                    "Bạn có thể đăng ký/đăng nhập tài khoản khách hàng, bấm vào 1 ô màu xanh lá trên sơ đồ để đặt chỗ. "
                    "Hệ thống sẽ giữ ô trong 15 phút (hiện còn "
                    f"{snap.total_available}/{snap.total_slots} chỗ trống)."
                ),
                mode="offline",
                actions=[
                    ChatAction(label="Đặt chỗ ngay", route="/register"),
                    ChatAction(label="Đăng nhập", route="/login"),
                ],
                suggestions=["Còn bao nhiêu chỗ trống?", "Bảng giá gửi xe?", "Thanh toán ra cổng thế nào?"],
            )

        # 5. Payment & VietQR
        if any(k in norm for k in ("thanh toan", "vietqr", "chuyen khoan", "qr", "mb bank", "sepay")):
            return GuestChatResponse(
                reply=(
                    "Khi rời bãi, bạn có thể trả trước trên web hoặc quét mã VietQR (MB Bank) trên màn hình cổng ra. "
                    "Mã QR khóa sẵn đúng số tiền và nội dung chuyển khoản; nhận tiền xong barie sẽ tự mở."
                ),
                mode="offline",
                actions=[
                    ChatAction(label="Xem bảng giá", route="/guest/pricing"),
                    ChatAction(label="Đăng nhập", route="/login"),
                ],
                suggestions=["Gửi ô tô 3 tiếng hết bao nhiêu?", "Khuôn mặt chưa khớp xử lý thế nào?"],
            )

        # 6. Entry/Exit & Face mismatch
        if any(k in norm for k in ("khuon mat", "sai mat", "khong khop", "bien so", "barie", "vao cong", "ra cong", "quy trinh")):
            return GuestChatResponse(
                reply=(
                    "Quy trình vào/ra gồm 3 bước: (1) Camera đọc biển số & khuôn mặt tự mở barie vào, "
                    "(2) Theo dõi ô đỗ trên web, (3) Quét VietQR ra cổng. "
                    "Nếu khuôn mặt chưa khớp, barie tạm giữ an toàn để nhân viên trực cổng đối chiếu hỗ trợ."
                ),
                mode="offline",
                actions=[
                    ChatAction(label="Xem sơ đồ bãi", route="/guest/availability"),
                    ChatAction(label="Đặt chỗ ngay", route="/register"),
                ],
                suggestions=["Thanh toán ra cổng thế nào?", "Bãi xe mở cửa mấy giờ?"],
            )

        # 7. Opening hours & support
        if any(k in norm for k in ("mo cua", "24/7", "may gio", "ho tro", "su co", "lien he", "dia chi")):
            return GuestChatResponse(
                reply=(
                    "Smart Parking hoạt động 24/7 cho cả Ô tô và Xe máy, luôn có nhân viên trực cổng hỗ trợ sự cố tại chỗ. "
                    f"Hiện bãi còn {snap.total_available}/{snap.total_slots} chỗ trống."
                ),
                mode="offline",
                actions=[
                    ChatAction(label="Xem sơ đồ bãi", route="/guest/availability"),
                    ChatAction(label="Đăng nhập", route="/login"),
                ],
                suggestions=["Còn bao nhiêu chỗ trống?", "Bảng giá gửi xe?"],
            )

        # 8. Greeting / off-topic steering
        if any(k in norm for k in ("xin chao", "chao", "hello", "hi", "alo")):
            return GuestChatResponse(
                reply=(
                    f"Chào bạn! Tôi là trợ lý Smart Parking. Hiện bãi xe còn {snap.total_available}/{snap.total_slots} chỗ trống "
                    f"(Ô tô: {snap.car_available}/{snap.car_total}, Xe máy: {snap.moto_available}/{snap.moto_total}). "
                    "Bạn cần hỏi về chỗ trống, bảng giá hay cách đặt chỗ?"
                ),
                mode="offline",
                actions=actions,
                suggestions=DEFAULT_SUGGESTIONS[:3],
            )

        return GuestChatResponse(
            reply=(
                "Tôi chỉ hỗ trợ thông tin về bãi xe Smart Parking (chỗ trống trực tiếp, bảng giá, ước tính phí, "
                "đặt chỗ 15 phút, thanh toán VietQR và quy trình ra vào cổng). Bạn có thể chọn nhanh câu hỏi bên dưới nhé!"
            ),
            mode="offline",
            actions=actions,
            suggestions=DEFAULT_SUGGESTIONS[:3],
        )

    async def _call_groq_api(
        self,
        request: GuestChatRequest,
        snap: LiveParkingSnapshot,
    ) -> str | None:
        """Call Groq's OpenAI-compatible Chat Completions API; None when unconfigured or on any error."""
        cfg = self._cfg()
        api_key = cfg.GROQ_API_KEY.strip()
        if not api_key:
            return None

        messages: list[dict[str, object]] = [
            {"role": "system", "content": _build_chat_system_instruction(snap)},
        ]
        for item in request.history[-6:]:
            role = "assistant" if item.role == "assistant" else "user"
            messages.append({"role": role, "content": item.content})
        messages.append({"role": "user", "content": request.message})

        payload = {
            "model": cfg.GROQ_MODEL.strip() or "openai/gpt-oss-20b",
            "messages": messages,
            "temperature": 0.4,
            "max_tokens": 320,
        }
        request_timeout = max(1.0, float(cfg.CHATBOT_TIMEOUT_SECONDS))
        try:
            async with httpx.AsyncClient(timeout=request_timeout) as client:
                resp = await client.post(
                    GROQ_CHAT_COMPLETIONS_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=payload,
                )
            if resp.status_code != 200:
                # The API key only travels in the Authorization header, never in the URL or request body.
                error_body = resp.text[:500].replace("\n", " ").strip()
                if resp.status_code == 401:
                    logger.error(
                        "Groq API authentication failed: HTTP 401 - GROQ_API_KEY is missing, invalid or expired. "
                        "Falling back to Gemini/offline mode. Response: %s",
                        error_body,
                    )
                elif resp.status_code == 429:
                    logger.warning(
                        "Groq API rate limit/quota exceeded: HTTP 429. "
                        "Falling back to Gemini/offline mode. Response: %s",
                        error_body,
                    )
                else:
                    logger.warning(
                        "Groq API request failed: HTTP %s. Falling back to Gemini/offline mode. Response: %s",
                        resp.status_code,
                        error_body,
                    )
                return None
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                logger.warning("Groq API returned no choices; falling back to Gemini/offline mode.")
                return None
            message = choices[0].get("message") or {}
            text = str(message.get("content") or "").strip()
            if not text:
                logger.warning("Groq API returned empty message content; falling back to Gemini/offline mode.")
            return text or None
        except httpx.TimeoutException:
            logger.warning(
                "Groq API request timed out after %.1fs (timeout); falling back to Gemini/offline mode.",
                request_timeout,
            )
            return None
        except httpx.HTTPError:
            logger.warning(
                "Groq API network/HTTP error; falling back to Gemini/offline mode.",
                exc_info=True,
            )
            return None
        except Exception:  # noqa: BLE001 - the chat endpoint must never fail because of the AI call
            logger.warning("Groq API response processing failed; falling back to Gemini/offline mode.", exc_info=True)
            return None

    async def _call_gemini_api(
        self,
        request: GuestChatRequest,
        snap: LiveParkingSnapshot,
    ) -> str | None:
        """Call Gemini REST API via httpx.AsyncClient; return None on any error/timeout."""
        cfg = self._cfg()
        api_key = cfg.GEMINI_API_KEY.strip()
        if not api_key:
            return None

        model = cfg.GEMINI_MODEL.strip() or "gemini-3.5-flash-lite"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        system_instruction = _build_chat_system_instruction(snap)

        contents: list[dict[str, object]] = []
        for item in request.history[-6:]:
            role: Literal["user", "model"] = "user" if item.role == "user" else "model"
            contents.append({"role": role, "parts": [{"text": item.content}]})
        contents.append({"role": "user", "parts": [{"text": request.message}]})

        payload = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 320},
        }

        request_timeout = max(1.0, float(cfg.CHATBOT_TIMEOUT_SECONDS))
        try:
            async with httpx.AsyncClient(timeout=request_timeout) as client:
                resp = await client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
            if resp.status_code != 200:
                # API key only travels in the x-goog-api-key header, never in the URL, so the body is safe to log.
                error_body = resp.text[:500].replace("\n", " ").strip()
                if resp.status_code == 401:
                    logger.error(
                        "Gemini API authentication failed: HTTP 401 - GEMINI_API_KEY is missing, invalid or expired. "
                        "Falling back to offline mode. Response: %s",
                        error_body,
                    )
                elif resp.status_code == 429:
                    logger.warning(
                        "Gemini API rate limit/quota exceeded: HTTP 429. "
                        "Falling back to offline mode. Response: %s",
                        error_body,
                    )
                else:
                    logger.warning(
                        "Gemini API request failed: HTTP %s. Falling back to offline mode. Response: %s",
                        resp.status_code,
                        error_body,
                    )
                return None
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                logger.warning("Gemini API returned no candidates; falling back to offline mode.")
                return None
            parts = candidates[0].get("content", {}).get("parts") or []
            text = "".join(str(part.get("text", "")) for part in parts).strip()
            if not text:
                logger.warning("Gemini API returned empty text; falling back to offline mode.")
            return text or None
        except httpx.TimeoutException:
            logger.warning(
                "Gemini API request timed out after %.1fs (timeout); falling back to offline mode.",
                request_timeout,
            )
            return None
        except httpx.HTTPError:
            logger.warning(
                "Gemini API network/HTTP error; falling back to offline mode.",
                exc_info=True,
            )
            return None
        except Exception:  # noqa: BLE001 - the chat endpoint must never fail because of the AI call
            logger.warning("Gemini API response processing failed; falling back to offline mode.", exc_info=True)
            return None

    async def reply(self, db: Session, request: GuestChatRequest) -> GuestChatResponse:
        """Generate a hybrid chatbot response using live read-only DB state."""
        snap = self.collect_live_context(db)
        norm = _normalize_vi(request.message)
        actions, suggestions = self._build_actions_and_suggestions(norm)

        groq_text = await self._call_groq_api(request, snap)
        if groq_text:
            return GuestChatResponse(
                reply=groq_text,
                mode="groq",
                actions=actions,
                suggestions=suggestions,
            )

        gemini_text = await self._call_gemini_api(request, snap)
        if gemini_text:
            return GuestChatResponse(
                reply=gemini_text,
                mode="gemini",
                actions=actions,
                suggestions=suggestions,
            )

        return self._offline_reply(request.message, snap)

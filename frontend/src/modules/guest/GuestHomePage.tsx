import { useEffect, useState } from "react";
import { ArrowRight, Bike, CarFront, LogIn, MapPin } from "lucide-react";
import { ApiError, fetchPublicPricing, fetchPublicZonesSummary } from "../../api/client";
import { DetailModal } from "../../components/DetailModal";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import type { PricingConfigResponse, ZoneSummaryResponse } from "../../types/api";
import { formatVnd } from "../../utils/labels";

function isMonthlyPricing(cfg: PricingConfigResponse): boolean {
  const n = cfg.name.toLowerCase();
  return (n.includes("tháng") || n.includes("thang") || n.includes("monthly")) && cfg.base_fee_vnd === 0;
}

export function GuestHomePage() {
  const { navigate } = useRouter();
  const { isAuthenticated, role } = useAuth();
  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [pricing, setPricing] = useState<PricingConfigResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [detailModal, setDetailModal] = useState<"car" | "motorbike" | "directions" | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetchPublicZonesSummary(controller.signal),
      fetchPublicPricing(controller.signal).catch(() => [] as PricingConfigResponse[]),
    ])
      .then(([zoneRows, priceRows]) => {
        setZones(zoneRows);
        setPricing(priceRows);
        setError(null);
      })
      .catch((err) => {
        if ((err as { name?: string }).name === "AbortError") return;
        setError(err instanceof ApiError ? err.detail : "Không thể tải tình trạng bãi xe.");
      })
      .finally(() => setLoading(false));

    return () => controller.abort();
  }, []);

  const carZones = zones.filter((z) => z.vehicle_type === "car");
  const motoZones = zones.filter((z) => z.vehicle_type === "motorbike");

  const carTotal = carZones.reduce((sum, z) => sum + z.total_slots, 0);
  const carFree = carZones.reduce((sum, z) => sum + z.available_slots, 0);

  const motoTotal = motoZones.reduce((sum, z) => sum + z.total_slots, 0);
  const motoFree = motoZones.reduce((sum, z) => sum + z.available_slots, 0);

  const carPrice =
    pricing.find((p) => p.vehicle_type === "car" && !isMonthlyPricing(p)) ??
    pricing.find((p) => p.vehicle_type === "car");
  const motoPrice =
    pricing.find((p) => p.vehicle_type === "motorbike" && !isMonthlyPricing(p)) ??
    pricing.find((p) => p.vehicle_type === "motorbike");

  const handleBookNow = () => {
    if (isAuthenticated) {
      if (role === "admin") navigate("/admin");
      else if (role === "operator") navigate("/monitor");
      else navigate("/user");
    } else {
      navigate("/register");
    }
  };

  const modalZones = detailModal === "car" ? carZones : motoZones;
  const modalPrice = detailModal === "car" ? carPrice : motoPrice;

  return (
    <>
      {/* 1. HERO VỚI HIỆU ỨNG BONG BÓNG NHẸ + 2 THẺ CHỖ TRỐNG TRỰC TIẾP */}
      <section className="guest-orb-hero" aria-label="Tổng quan bãi đỗ xe">
        <span className="guest-orb guest-orb--1" aria-hidden="true" />
        <span className="guest-orb guest-orb--2" aria-hidden="true" />
        <span className="guest-orb guest-orb--3" aria-hidden="true" />

        <div style={{ display: "grid", gap: "0.65rem", maxWidth: "620px" }}>
          <span className="rn-hero__eyebrow" style={{ margin: "0 auto" }}>
            <span className="rn-live-dot" aria-hidden="true" />
            Hoạt động 24/7
          </span>
          <h1 className="rn-hero__title">Đỗ xe thông minh, vào ra tự động</h1>
        </div>

        <div className="guest-bubble-pair">
          <button
            type="button"
            className="guest-bubble-card"
            onClick={() => setDetailModal("car")}
          >
            <div className="guest-bubble-card__top">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                <CarFront size={16} />
                Ô tô
              </span>
              <StatusBadge tone={carFree > 0 ? "ok" : "error"}>
                {carFree > 0 ? "Còn chỗ" : "Hết chỗ"}
              </StatusBadge>
            </div>
            <strong className="guest-bubble-card__num mono">
              {loading ? "…" : `${carFree}/${carTotal}`} chỗ trống
            </strong>
            <span className="guest-bubble-card__hint">Bấm để xem sơ đồ &amp; giá</span>
          </button>

          <button
            type="button"
            className="guest-bubble-card"
            onClick={() => setDetailModal("motorbike")}
          >
            <div className="guest-bubble-card__top">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                <Bike size={16} />
                Xe máy
              </span>
              <StatusBadge tone={motoFree > 0 ? "ok" : "error"}>
                {motoFree > 0 ? "Còn chỗ" : "Hết chỗ"}
              </StatusBadge>
            </div>
            <strong className="guest-bubble-card__num mono">
              {loading ? "…" : `${motoFree}/${motoTotal}`} chỗ trống
            </strong>
            <span className="guest-bubble-card__hint">Bấm để xem sơ đồ &amp; giá</span>
          </button>
        </div>

        <div className="rn-hero__actions">
          <button type="button" className="btn btn--lg btn--cta" onClick={handleBookNow}>
            <span>{isAuthenticated ? "Vào trang của tôi" : "Đặt chỗ ngay"}</span>
            <ArrowRight size={17} />
          </button>
          {!isAuthenticated && (
            <button type="button" className="btn btn--lg btn--secondary" onClick={() => navigate("/login")}>
              <LogIn size={17} />
              <span>Đăng nhập</span>
            </button>
          )}
        </div>
      </section>

      {error && <div className="alert alert--error">{error}</div>}

      {/* 2. BA BƯỚC DÙNG BÃI (MỖI THẺ 1 CÂU NGẮN) */}
      <section className="guest-steps-grid" aria-label="3 bước sử dụng">
        <article className="guest-step-card">
          <span className="guest-step-num mono">1</span>
          <h3 style={{ margin: 0, fontSize: "1rem" }}>Đặt chỗ</h3>
          <p className="muted">Chọn ô trống trên sơ đồ và giữ chỗ 15 phút.</p>
        </article>
        <article className="guest-step-card">
          <span className="guest-step-num mono">2</span>
          <h3 style={{ margin: 0, fontSize: "1rem" }}>AI nhận diện vào cổng</h3>
          <p className="muted">Camera quét biển số và khuôn mặt, barie tự mở.</p>
        </article>
        <article className="guest-step-card">
          <span className="guest-step-num mono">3</span>
          <h3 style={{ margin: 0, fontSize: "1rem" }}>Quét QR ra bãi</h3>
          <p className="muted">Chuyển khoản VietQR đúng số tiền để rời bãi nhanh.</p>
        </article>
      </section>

      {/* 3. BẢNG GIÁ GỌN 2 DÒNG + NÚT CHỈ ĐƯỜNG */}
      <section className="guest-mini-price-card" aria-label="Bảng giá gửi xe">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
          <h2 style={{ margin: 0, fontSize: "1.08rem" }}>Bảng giá</h2>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => setDetailModal("directions")}>
            <MapPin size={14} />
            <span>Chỉ đường</span>
          </button>
        </div>

        <div>
          <div className="guest-price-row">
            <strong style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem" }}>
              <CarFront size={16} /> Ô tô
            </strong>
            <span className="mono" style={{ fontWeight: 700 }}>
              {carPrice
                ? `${formatVnd(carPrice.base_fee_vnd)} / ${carPrice.base_minutes}p đầu · +${formatVnd(carPrice.extra_unit_fee_vnd)} / ${carPrice.extra_unit_minutes}p`
                : "Đang cập nhật"}
            </span>
          </div>
          <div className="guest-price-row">
            <strong style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem" }}>
              <Bike size={16} /> Xe máy
            </strong>
            <span className="mono" style={{ fontWeight: 700 }}>
              {motoPrice
                ? `${formatVnd(motoPrice.base_fee_vnd)} / ${motoPrice.base_minutes}p đầu · +${formatVnd(motoPrice.extra_unit_fee_vnd)} / ${motoPrice.extra_unit_minutes}p`
                : "Đang cập nhật"}
            </span>
          </div>
        </div>
      </section>

      {/* POP-UP CHI TIẾT CHỖ TRỐNG & GIÁ (Ô TÔ / XE MÁY) */}
      <DetailModal
        open={detailModal === "car" || detailModal === "motorbike"}
        title={detailModal === "car" ? "Chỗ trống & Giá — Ô tô" : "Chỗ trống & Giá — Xe máy"}
        subtitle="Cập nhật trực tiếp từ bãi xe"
        onClose={() => setDetailModal(null)}
        size="sm"
        footer={
          <>
            <button type="button" className="btn btn--secondary" onClick={() => setDetailModal(null)}>
              Đóng
            </button>
            <button
              type="button"
              className="btn btn--cta"
              onClick={() => {
                setDetailModal(null);
                handleBookNow();
              }}
            >
              Đặt chỗ ngay
            </button>
          </>
        }
      >
        <div className="modal-kv-grid">
          <div className="modal-kv">
            <span className="modal-kv__label">Ô còn trống</span>
            <strong className="modal-kv__value mono">
              {detailModal === "car" ? `${carFree}/${carTotal}` : `${motoFree}/${motoTotal}`}
            </strong>
          </div>
          <div className="modal-kv">
            <span className="modal-kv__label">Phí mở đầu</span>
            <strong className="modal-kv__value mono">
              {modalPrice ? formatVnd(modalPrice.base_fee_vnd) : "—"}
            </strong>
          </div>
        </div>

        {modalPrice && (
          <div className="modal-kv">
            <span className="modal-kv__label">Cách tính phí</span>
            <span style={{ fontSize: "0.88rem" }}>
              <strong className="mono">{formatVnd(modalPrice.base_fee_vnd)}</strong> cho {modalPrice.base_minutes} phút đầu, sau đó cộng{" "}
              <strong className="mono">{formatVnd(modalPrice.extra_unit_fee_vnd)}</strong> mỗi {modalPrice.extra_unit_minutes} phút.
            </span>
          </div>
        )}

        <div style={{ display: "grid", gap: "0.5rem" }}>
          <strong style={{ fontSize: "0.86rem" }}>Các khu vực</strong>
          {modalZones.length === 0 ? (
            <span className="muted">Chưa có khu vực mở.</span>
          ) : (
            modalZones.map((z) => (
              <div key={z.zone_id} className="locked-field">
                <div>
                  <strong>{z.name}</strong> <span className="muted">· Tầng {z.floor}</span>
                </div>
                <StatusBadge tone={z.available_slots > 0 ? "ok" : "error"}>
                  {z.available_slots}/{z.total_slots} trống
                </StatusBadge>
              </div>
            ))
          )}
        </div>
      </DetailModal>

      {/* POP-UP CHỈ ĐƯỜNG */}
      <DetailModal
        open={detailModal === "directions"}
        title="Chỉ đường vào bãi"
        subtitle="Mở cửa 24/7 cho Ô tô và Xe máy"
        onClose={() => setDetailModal(null)}
        size="sm"
        footer={
          <button type="button" className="btn btn--cta" onClick={() => setDetailModal(null)}>
            Đóng
          </button>
        }
      >
        <div style={{ display: "grid", gap: "0.65rem" }}>
          <div className="modal-kv">
            <span className="modal-kv__label">Cổng vào tự động</span>
            <span style={{ fontSize: "0.9rem" }}>
              Tiến thẳng vào vạch dừng trước camera để quét biển số và khuôn mặt.
            </span>
          </div>
          <div className="modal-kv">
            <span className="modal-kv__label">Phân khu</span>
            <span style={{ fontSize: "0.9rem" }}>
              Khu Ô tô (Tầng 1, dãy A) · Khu Xe máy (Tầng 1, dãy B).
            </span>
          </div>
          <div className="modal-kv">
            <span className="modal-kv__label">Cổng ra &amp; Thanh toán</span>
            <span style={{ fontSize: "0.9rem" }}>
              Thanh toán trước trên điện thoại hoặc quét mã VietQR tại màn hình cổng ra.
            </span>
          </div>
        </div>
      </DetailModal>
    </>
  );
}

import { useEffect, useState } from "react";
import {
  ArrowRight,
  Bike,
  CalendarCheck,
  CarFront,
  Clock,
  LogIn,
  MapPin,
  QrCode,
  ShieldCheck,
  Sparkles,
  UserPlus,
} from "lucide-react";
import { ApiError, fetchPublicPricing, fetchPublicZonesSummary } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import type { PricingConfigResponse, ZoneSummaryResponse } from "../../types/api";
import { formatVnd } from "../../utils/labels";

function getBarClass(available: number, total: number): string {
  if (total === 0 || available === 0) return "capacity-bar__fill capacity-bar__fill--full";
  const ratio = available / total;
  if (ratio <= 0.25) return "capacity-bar__fill capacity-bar__fill--warn";
  return "capacity-bar__fill capacity-bar__fill--ok";
}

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
  const carUsedPct = carTotal > 0 ? Math.round(((carTotal - carFree) / carTotal) * 100) : 0;

  const motoTotal = motoZones.reduce((sum, z) => sum + z.total_slots, 0);
  const motoFree = motoZones.reduce((sum, z) => sum + z.available_slots, 0);
  const motoUsedPct = motoTotal > 0 ? Math.round(((motoTotal - motoFree) / motoTotal) * 100) : 0;

  const totalSlots = carTotal + motoTotal;
  const totalFree = carFree + motoFree;

  const carPrice = pricing.find((p) => p.vehicle_type === "car" && !isMonthlyPricing(p)) ?? pricing.find((p) => p.vehicle_type === "car");
  const motoPrice = pricing.find((p) => p.vehicle_type === "motorbike" && !isMonthlyPricing(p)) ?? pricing.find((p) => p.vehicle_type === "motorbike");
  const monthlyConfigs = pricing.filter(isMonthlyPricing);

  const handlePrimaryPortal = () => {
    if (role === "admin") navigate("/admin");
    else if (role === "operator") navigate("/operator");
    else navigate("/user");
  };

  return (
    <>
      {/* HERO SECTION */}
      <section className="landing-hero">
        <div style={{ position: "relative", zIndex: 1 }}>
          <span className="landing-hero__eyebrow">
            <Sparkles size={14} />
            <span>Bãi đỗ xe thông minh · Hoạt động 24/7</span>
          </span>
          <h1 className="landing-hero__title">
            Gửi xe nhanh gọn, đặt chỗ trước &amp; thanh toán VietQR tự động
          </h1>
          <p className="landing-hero__subtitle">
            Theo dõi chính xác số chỗ trống theo thời gian thực cho cả Ô tô và Xe máy. Đăng ký
            tài khoản kèm xác thực khuôn mặt chỉ trong 3 bước, vào ra tự động không cần giữ thẻ giấy.
          </p>
          <div className="hero-actions">
            {isAuthenticated ? (
              <button type="button" className="btn btn--lg btn--cta" onClick={handlePrimaryPortal}>
                <span>Vào bảng điều khiển của tôi</span>
                <ArrowRight size={17} />
              </button>
            ) : (
              <>
                <button type="button" className="btn btn--lg btn--cta" onClick={() => navigate("/register")}>
                  <UserPlus size={17} />
                  <span>Đăng ký khách hàng (3 bước)</span>
                </button>
                <button type="button" className="btn btn--lg btn--hero-outline" onClick={() => navigate("/login")}>
                  <LogIn size={17} />
                  <span>Đăng nhập tài khoản</span>
                </button>
              </>
            )}
            <button
              type="button"
              className="btn btn--lg btn--hero-outline"
              onClick={() => navigate("/guest/availability")}
            >
              <MapPin size={17} />
              <span>Xem khu vực trống</span>
            </button>
          </div>
        </div>

        {/* LIVE AVAILABILITY WIDGET */}
        <aside className="landing-hero__widget" aria-label="Tình trạng chỗ trống thời gian thực">
          <div className="landing-hero__widget-total">
            <div>
              <div style={{ fontSize: "0.86rem", color: "#e2e8f0", fontWeight: 700 }}>
                Chỗ trống toàn bãi hiện tại
              </div>
              <div style={{ fontSize: "0.78rem", color: "#94a3b8" }}>
                Đồng bộ trực tiếp từ hệ thống
              </div>
            </div>
            <div className="landing-hero__widget-num mono">
              {loading ? "—" : `${totalFree}/${totalSlots}`}
            </div>
          </div>

          <div style={{ display: "grid", gap: "0.45rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.9rem" }}>
              <strong style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                <CarFront size={16} />
                <span>Khu Ô tô</span>
              </strong>
              <span className="mono">
                {loading ? "..." : `Còn ${carFree}/${carTotal} ô trống`}
              </span>
            </div>
            <div className="capacity-bar" role="progressbar" aria-valuenow={carUsedPct} aria-valuemin={0} aria-valuemax={100}>
              <div className={getBarClass(carFree, carTotal)} style={{ width: `${carUsedPct}%` }} />
            </div>
          </div>

          <div style={{ display: "grid", gap: "0.45rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.9rem" }}>
              <strong style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                <Bike size={16} />
                <span>Khu Xe máy</span>
              </strong>
              <span className="mono">
                {loading ? "..." : `Còn ${motoFree}/${motoTotal} ô trống`}
              </span>
            </div>
            <div className="capacity-bar" role="progressbar" aria-valuenow={motoUsedPct} aria-valuemin={0} aria-valuemax={100}>
              <div className={getBarClass(motoFree, motoTotal)} style={{ width: `${motoUsedPct}%` }} />
            </div>
          </div>

          <div style={{ fontSize: "0.8rem", color: "#cbd5e1", display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
              <Clock size={14} /> Giữ chỗ: 15 phút
            </span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
              <QrCode size={14} /> VietQR · MB Bank
            </span>
          </div>
        </aside>
      </section>

      {error && <div className="alert alert--error">{error}</div>}

      {/* FEATURE / SERVICE CARDS */}
      <section aria-label="Tiện ích nổi bật">
        <div className="section-head" style={{ marginBottom: "1rem" }}>
          <div>
            <h2>Giải pháp đỗ xe hiện đại, an toàn và minh bạch</h2>
            <p className="muted">Tối ưu toàn bộ trải nghiệm từ lúc đặt chỗ đến khi xe rời bãi.</p>
          </div>
        </div>

        <div className="feature-grid">
          <article className="feature-card">
            <span className="feature-card__icon" aria-hidden="true">
              <CalendarCheck size={22} />
            </span>
            <h3>Đặt chỗ trước — Giữ ô 15 phút</h3>
            <p className="muted">
              Xem bản đồ ô trống trực quan theo từng tầng, chọn trước vị trí đỗ phù hợp với xe của bạn và không lo hết chỗ giờ cao điểm.
            </p>
          </article>

          <article className="feature-card">
            <span className="feature-card__icon" aria-hidden="true">
              <ShieldCheck size={22} />
            </span>
            <h3>Xác thực Biển số &amp; Khuôn mặt</h3>
            <p className="muted">
              Mỗi tài khoản gắn 1 phương tiện chính chủ và mẫu khuôn mặt mã hóa, đối soát song song 4 camera vào — ra bảo vệ phương tiện tối đa.
            </p>
          </article>

          <article className="feature-card">
            <span className="feature-card__icon" aria-hidden="true">
              <QrCode size={22} />
            </span>
            <h3>Thanh toán VietQR tự động mở barie</h3>
            <p className="muted">
              Quét mã VietQR (MB Bank) khóa cứng số tiền và nội dung chuyển khoản; hệ thống tự xác nhận giao dịch trong vài giây và mở barie cổng ra.
            </p>
          </article>
        </div>
      </section>

      {/* PUBLIC PRICING TIERS */}
      <section aria-label="Bảng giá gửi xe công khai">
        <div className="section-head" style={{ marginBottom: "1rem" }}>
          <div>
            <h2>Bảng giá gửi xe công khai</h2>
            <p className="muted">Đọc trực tiếp từ cấu hình giá đang áp dụng tại bãi xe, không phụ phí ẩn.</p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => navigate("/guest/pricing")}>
            <span>Xem bảng giá đầy đủ</span>
            <ArrowRight size={15} />
          </button>
        </div>

        <div className="pricing-grid">
          <article className="pricing-card">
            <div style={{ display: "grid", gap: "0.65rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <h3>Vé lượt tiêu chuẩn</h3>
                <StatusBadge tone="neutral">Linh hoạt</StatusBadge>
              </div>
              <div className="pricing-card__price mono">
                {motoPrice ? formatVnd(motoPrice.base_fee_vnd) : "Đang cập nhật"}
                <span className="muted" style={{ fontWeight: 500 }}>
                  {motoPrice ? ` / ${motoPrice.base_minutes} phút xe máy` : ""}
                </span>
              </div>
              <ul className="pricing-card__list">
                <li>
                  Xe máy:{" "}
                  <strong>
                    {motoPrice ? `${formatVnd(motoPrice.base_fee_vnd)} / ${motoPrice.base_minutes} phút đầu` : "Đang cập nhật"}
                  </strong>
                </li>
                <li>
                  Ô tô:{" "}
                  <strong>
                    {carPrice ? `${formatVnd(carPrice.base_fee_vnd)} / ${carPrice.base_minutes} phút đầu` : "Đang cập nhật"}
                  </strong>
                </li>
                <li>Áp dụng cho cả khách đặt chỗ trước và khách vãng lai.</li>
              </ul>
            </div>
            <button type="button" className="btn btn--secondary" onClick={() => navigate("/guest/availability")}>
              <MapPin size={15} />
              <span>Kiểm tra chỗ trống</span>
            </button>
          </article>

          <article className="pricing-card pricing-card--featured">
            <div style={{ display: "grid", gap: "0.65rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <h3>Phí tính theo giờ liên tục</h3>
                <StatusBadge tone="ok">Phổ biến</StatusBadge>
              </div>
              <div className="pricing-card__price mono">
                {carPrice ? formatVnd(carPrice.base_fee_vnd) : "Đang cập nhật"}
                <span className="muted" style={{ fontWeight: 500 }}>
                  {carPrice ? ` / ${carPrice.base_minutes} phút ô tô` : ""}
                </span>
              </div>
              <ul className="pricing-card__list">
                <li>
                  Ô tô phụ trội:{" "}
                  <strong>
                    {carPrice ? `+${formatVnd(carPrice.extra_unit_fee_vnd)} / ${carPrice.extra_unit_minutes} phút` : "Đang cập nhật"}
                  </strong>
                </li>
                <li>
                  Xe máy phụ trội:{" "}
                  <strong>
                    {motoPrice ? `+${formatVnd(motoPrice.extra_unit_fee_vnd)} / ${motoPrice.extra_unit_minutes} phút` : "Đang cập nhật"}
                  </strong>
                </li>
                <li>Tính phí liên tục theo thời gian gửi thực tế, thanh toán VietQR tự động.</li>
              </ul>
            </div>
            <button type="button" className="btn btn--cta" onClick={() => navigate("/register")}>
              <UserPlus size={15} />
              <span>Đăng ký &amp; Đặt chỗ ngay</span>
            </button>
          </article>

          <article className="pricing-card">
            <div style={{ display: "grid", gap: "0.65rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <h3>Vé tháng cư dân &amp; văn phòng</h3>
                <StatusBadge tone="info">0 đ / lượt</StatusBadge>
              </div>
              <div className="pricing-card__price mono">
                0 đ
                <span className="muted" style={{ fontWeight: 500 }}> / lượt qua cổng</span>
              </div>
              <ul className="pricing-card__list">
                {monthlyConfigs.length > 0 ? (
                  monthlyConfigs.map((cfg) => (
                    <li key={cfg.id}>
                      <strong>{cfg.name}</strong> — Tự động nhận diện &amp; mở barie ra không cần quét QR.
                    </li>
                  ))
                ) : (
                  <>
                    <li>Hỗ trợ tự động nhận diện biển số + khuôn mặt và mở barie ra ngay khi hợp lệ.</li>
                    <li>Hiển thị <strong>0 đ / lượt</strong> trong lịch sử gửi xe của khách hàng.</li>
                  </>
                )}
                <li>Quản trị viên kích hoạt gói vé tháng trực tiếp trong mục Bảng giá.</li>
              </ul>
            </div>
            <button type="button" className="btn btn--secondary" onClick={() => navigate("/login")}>
              <LogIn size={15} />
              <span>Đăng nhập tài khoản</span>
            </button>
          </article>
        </div>
      </section>

      {/* BOTTOM CTA BANNER */}
      <section className="cta-banner">
        <div>
          <h2 style={{ margin: "0 0 0.25rem" }}>Sẵn sàng gửi xe thông minh không cần thẻ giấy?</h2>
          <p className="muted">
            Hoàn tất đăng ký 3 bước (Tài khoản · 1 Phương tiện · Xác thực khuôn mặt) để sử dụng ngay hôm nay.
          </p>
        </div>
        <div className="hero-actions">
          <button type="button" className="btn btn--lg btn--cta" onClick={() => navigate("/register")}>
            <UserPlus size={17} />
            <span>Bắt đầu đăng ký</span>
          </button>
          <button type="button" className="btn btn--lg btn--secondary" onClick={() => navigate("/login")}>
            <LogIn size={17} />
            <span>Đã có tài khoản? Đăng nhập</span>
          </button>
        </div>
      </section>
    </>
  );
}

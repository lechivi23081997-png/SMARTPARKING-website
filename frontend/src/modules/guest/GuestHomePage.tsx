import { useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import {
  ArrowRight,
  Bike,
  Camera,
  CarFront,
  Check,
  ChevronDown,
  Clock,
  MapPin,
  QrCode,
  ScanFace,
  ShieldCheck,
  Volume2,
} from "lucide-react";
import { ApiError, fetchPublicPricing, fetchPublicZonesSummary } from "../../api/client";
import { DetailModal } from "../../components/DetailModal";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import type { PricingConfigResponse, ZoneSummaryResponse } from "../../types/api";
import { formatVnd } from "../../utils/labels";

interface ShowcaseSlot {
  code: string;
  zoneName: string;
  vehicleLabel: string;
  status: "available" | "occupied" | "reserved" | "blocked";
  statusLabel: string;
}

const FAQ_ITEMS = [
  {
    q: "Đặt chỗ trước giữ bao lâu?",
    a: "Hệ thống giữ ô đỗ trong vòng 15 phút kể từ lúc bạn xác nhận đặt chỗ. Khi xe tới cổng vào, camera sẽ tự động nhận diện biển số và gán đúng ô đã giữ.",
  },
  {
    q: "Thanh toán ra cổng mất bao lâu?",
    a: "Khi quét mã VietQR tại cổng ra hoặc trả trước trên điện thoại, hệ thống tự động đối soát giao dịch trong vài giây và mở barie ngay khi nhận được tiền.",
  },
  {
    q: "Khuôn mặt chưa khớp xử lý thế nào?",
    a: "Barie sẽ tạm giữ an toàn và hiển thị cảnh báo lên màn hình trực cổng. Nhân viên trực sẽ kiểm tra hình ảnh vào/ra đối chiếu thực tế trước khi xác nhận mở cổng.",
  },
  {
    q: "Liên hệ hỗ trợ sự cố ở đâu?",
    a: "Bạn có thể báo trực tiếp tại bốt trực cổng (hoạt động 24/7) hoặc yêu cầu hoàn tiền / kiểm tra giao dịch ngay trong mục Tài khoản trên website.",
  },
];

function isMonthlyPricing(cfg: PricingConfigResponse): boolean {
  const n = cfg.name.toLowerCase();
  return (n.includes("tháng") || n.includes("thang") || n.includes("monthly")) && cfg.base_fee_vnd === 0;
}

function buildShowcaseSlots(zone: ZoneSummaryResponse | undefined, prefix: string, vehicleLabel: string): ShowcaseSlot[] {
  const total = zone ? Math.min(Math.max(zone.total_slots, 4), 8) : 8;
  const occupied = zone?.occupied_slots ?? 0;
  const reserved = zone?.reserved_slots ?? 0;
  const blocked = zone?.blocked_slots ?? 0;
  const zoneName = zone?.name ?? (prefix === "A" ? "Khu Ô tô A" : "Khu Xe máy B");

  const list: ShowcaseSlot[] = [];
  for (let i = 0; i < total; i += 1) {
    let status: ShowcaseSlot["status"] = "available";
    let statusLabel = "Trống";
    if (i < occupied) {
      status = "occupied";
      statusLabel = "Có xe";
    } else if (i < occupied + reserved) {
      status = "reserved";
      statusLabel = "Đã đặt";
    } else if (i < occupied + reserved + blocked) {
      status = "blocked";
      statusLabel = "Bảo trì";
    }
    list.push({
      code: `${prefix}${String(i + 1).padStart(2, "0")}`,
      zoneName,
      vehicleLabel,
      status,
      statusLabel,
    });
  }
  return list;
}

function handleSpotlightMove(e: MouseEvent<HTMLElement>) {
  const rect = e.currentTarget.getBoundingClientRect();
  const x = ((e.clientX - rect.left) / rect.width) * 100;
  const y = ((e.clientY - rect.top) / rect.height) * 100;
  e.currentTarget.style.setProperty("--mouse-x", `${x.toFixed(1)}%`);
  e.currentTarget.style.setProperty("--mouse-y", `${y.toFixed(1)}%`);
}

function useRevealObserver() {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const root = containerRef.current;
    if (!root) return;
    const targets = Array.from(root.querySelectorAll<HTMLElement>(".reveal-section"));
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (prefersReduced || typeof IntersectionObserver === "undefined") {
      targets.forEach((el) => el.classList.add("is-visible"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        }
      },
      { threshold: 0.12, rootMargin: "0px 0px -30px 0px" },
    );

    targets.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, []);

  return containerRef;
}

export function GuestHomePage() {
  const { navigate } = useRouter();
  const { isAuthenticated, role } = useAuth();
  const rootRef = useRevealObserver();

  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [pricing, setPricing] = useState<PricingConfigResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [detailModal, setDetailModal] = useState<"car" | "motorbike" | null>(null);
  const [activeSpotCode, setActiveSpotCode] = useState<string | null>(null);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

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

  const totalSlots = carTotal + motoTotal;
  const totalFree = carFree + motoFree;

  const carPrice =
    pricing.find((p) => p.vehicle_type === "car" && !isMonthlyPricing(p)) ??
    pricing.find((p) => p.vehicle_type === "car");
  const motoPrice =
    pricing.find((p) => p.vehicle_type === "motorbike" && !isMonthlyPricing(p)) ??
    pricing.find((p) => p.vehicle_type === "motorbike");
  const monthlyConfigs = pricing.filter(isMonthlyPricing);

  const carShowcaseSlots = useMemo(
    () => buildShowcaseSlots(carZones[0], "A", "Ô tô"),
    [carZones],
  );
  const motoShowcaseSlots = useMemo(
    () => buildShowcaseSlots(motoZones[0], "B", "Xe máy"),
    [motoZones],
  );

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

  const renderShowcaseSpot = (slot: ShowcaseSlot) => (
    <button
      key={slot.code}
      type="button"
      className={`showcase-spot showcase-spot--${slot.status} ${activeSpotCode === slot.code ? "is-open" : ""}`}
      onClick={() => setActiveSpotCode((prev) => (prev === slot.code ? null : slot.code))}
      aria-label={`Ô ${slot.code} - ${slot.vehicleLabel} - ${slot.statusLabel}`}
    >
      <span className="showcase-spot__code mono">{slot.code}</span>
      <span className="showcase-spot__state">{slot.statusLabel}</span>
      <span className="spot-popover" role="tooltip">
        <strong style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
          <span className="mono">{slot.code}</span>
          <span style={{ color: slot.status === "available" ? "#15803d" : slot.status === "reserved" ? "#b45309" : slot.status === "occupied" ? "#b91c1c" : "#6f7988" }}>
            {slot.statusLabel}
          </span>
        </strong>
        <span className="muted" style={{ fontSize: "0.72rem" }}>
          {slot.zoneName} · {slot.vehicleLabel}
        </span>
        <span style={{ fontSize: "0.71rem", color: "#266df0", fontWeight: 600 }}>
          {slot.status === "available" ? "Sẵn sàng đặt chỗ giữ 15 phút" : "Theo dõi trạng thái trực tiếp"}
        </span>
      </span>
    </button>
  );

  return (
    <div ref={rootRef}>
      {/* 1. HERO & LIVE PRODUCT SHOWCASE */}
      <section className="attio-hero-band" aria-label="Giới thiệu Smart Parking">
        <div className="attio-hero-glow" aria-hidden="true" />
        <div className="attio-inner">
          <div className="attio-hero-content">
            <span className="attio-eyebrow">
              <span className="radar-dot" aria-hidden="true" />
              Hệ thống đang hoạt động ·{" "}
              <strong className="mono">
                {loading ? "Đang đồng bộ..." : `Còn ${totalFree} / ${totalSlots} chỗ trống`}
              </strong>
            </span>

            <h1 className="attio-hero-title">
              Đỗ xe thông minh, vào ra tự động
            </h1>

            <p className="attio-hero-subtitle">
              Kiểm tra chỗ trống trực tiếp, giữ ô 15 phút trên điện thoại và thanh toán VietQR tự mở barie 24/7.
            </p>

            <div className="attio-hero-actions">
              <button type="button" className="btn btn--lg btn--cta" onClick={handleBookNow}>
                <span>{isAuthenticated ? "Vào bảng điều khiển" : "Đặt chỗ ngay"}</span>
                <ArrowRight size={17} />
              </button>
              <button
                type="button"
                className="btn btn--lg btn--secondary"
                onClick={() => navigate("/guest/availability")}
              >
                <MapPin size={17} />
                <span>Xem sơ đồ bãi</span>
              </button>
            </div>
          </div>

          {error && (
            <div className="alert alert--error" style={{ maxWidth: "960px", margin: "0 auto 1rem" }}>
              {error}
            </div>
          )}

          {/* LIVE PRODUCT SHOWCASE CARD (14px radius, blue-tinted shadow, interactive 16-slot popover map) */}
          <div className="attio-showcase" aria-label="Sơ đồ bãi xe trực tiếp">
            <div className="attio-showcase__top">
              <button
                type="button"
                className="guest-bubble-card spring-card"
                onClick={() => setDetailModal("car")}
              >
                <span className="spring-pill">Xem giá ô tô</span>
                <div className="guest-bubble-card__top">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                    <CarFront size={16} style={{ color: "var(--cobalt)" }} />
                    Ô tô
                  </span>
                  <StatusBadge tone={carFree > 0 ? "ok" : "error"}>
                    {carFree > 0 ? "Còn chỗ" : "Hết chỗ"}
                  </StatusBadge>
                </div>
                <strong className="guest-bubble-card__num mono">
                  {loading ? "…" : `${carFree}/${carTotal}`} chỗ trống
                </strong>
                <span className="guest-bubble-card__hint">Bấm để xem khu vực &amp; biểu phí</span>
              </button>

              <button
                type="button"
                className="guest-bubble-card spring-card"
                onClick={() => setDetailModal("motorbike")}
              >
                <span className="spring-pill">Xem giá xe máy</span>
                <div className="guest-bubble-card__top">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                    <Bike size={16} style={{ color: "var(--cobalt)" }} />
                    Xe máy
                  </span>
                  <StatusBadge tone={motoFree > 0 ? "ok" : "error"}>
                    {motoFree > 0 ? "Còn chỗ" : "Hết chỗ"}
                  </StatusBadge>
                </div>
                <strong className="guest-bubble-card__num mono">
                  {loading ? "…" : `${motoFree}/${motoTotal}`} chỗ trống
                </strong>
                <span className="guest-bubble-card__hint">Bấm để xem khu vực &amp; biểu phí</span>
              </button>
            </div>

            <div className="attio-showcase__map-head">
              <span style={{ fontSize: "0.85rem", fontWeight: 600, color: "var(--text)" }}>
                Sơ đồ trực tiếp {totalSlots || 16} ô đỗ
              </span>
              <div className="legend-row" style={{ fontSize: "0.78rem" }}>
                <span><i className="legend-dot legend-dot--ok" />Trống</span>
                <span><i className="legend-dot legend-dot--warn" />Đã đặt</span>
                <span><i className="legend-dot legend-dot--error" />Có xe</span>
                <span style={{ color: "var(--text-subtle)" }}>Rê chuột/chạm vào từng ô</span>
              </div>
            </div>

            <div className="attio-showcase__zones">
              <div className="attio-zone-panel">
                <div className="attio-zone-panel__head">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                    <CarFront size={15} /> {carZones[0]?.name ?? "Khu Ô tô A"}
                  </span>
                  <span className="mono muted" style={{ fontSize: "0.78rem" }}>
                    Tầng {carZones[0]?.floor ?? "1"}
                  </span>
                </div>
                <div className="attio-spot-grid">{carShowcaseSlots.map(renderShowcaseSpot)}</div>
              </div>

              <div className="attio-zone-panel">
                <div className="attio-zone-panel__head">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                    <Bike size={15} /> {motoZones[0]?.name ?? "Khu Xe máy B"}
                  </span>
                  <span className="mono muted" style={{ fontSize: "0.78rem" }}>
                    Tầng {motoZones[0]?.floor ?? "G"}
                  </span>
                </div>
                <div className="attio-spot-grid">{motoShowcaseSlots.map(renderShowcaseSpot)}</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 2. DẢI CHỈ SỐ NĂNG LỰC (4 CỘT TRÊN NỀN PAPER #f4f5f6) */}
      <section className="attio-band attio-band--paper attio-band--tight" aria-label="Năng lực hệ thống">
        <div className="attio-inner">
          <div className="cap-grid">
            {[
              {
                icon: <Camera size={18} />,
                title: "4 Camera AI vào/ra",
                desc: "Chụp đối chiếu biển số và khuôn mặt ở cả hai cổng.",
                pill: "Tốc độ < 1s",
              },
              {
                icon: <ShieldCheck size={18} />,
                title: "Xác thực 2 lớp",
                desc: "Đối soát biển số + khuôn mặt trước khi mở barie rời bãi.",
                pill: "An toàn 2 lớp",
              },
              {
                icon: <QrCode size={18} />,
                title: "VietQR tự động",
                desc: "Khóa đúng số tiền và nội dung chuyển khoản từng lượt.",
                pill: "Không tiền mặt",
              },
              {
                icon: <Clock size={18} />,
                title: "Vận hành 24/7",
                desc: "Đồng bộ sơ đồ ô đỗ và lịch sử gửi xe liên tục.",
                pill: "Tự động 24/7",
              },
            ].map((item, idx) => (
              <article
                key={item.title}
                className="cap-card spring-card reveal-section"
                style={{ ["--reveal-delay" as string]: `${idx * 60}ms` }}
              >
                <span className="spring-pill">{item.pill}</span>
                <div className="cap-card__icon">{item.icon}</div>
                <h3 className="cap-card__title">{item.title}</h3>
                <p className="cap-card__desc">{item.desc}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* 3. LƯỚI BENTO CÔNG NGHỆ & TIỆN ÍCH (4 Ô BẤT ĐỐI XỨNG + MICRO-UI) */}
      <section className="attio-band" aria-label="Công nghệ và tiện ích">
        <div className="attio-inner">
          <div className="attio-section-head reveal-section">
            <span className="attio-eyebrow">Công nghệ &amp; Tiện ích</span>
            <h2 className="attio-section-title">Thiết kế gọn nhẹ cho trải nghiệm không chờ đợi</h2>
            <p className="attio-section-sub">
              Mọi thao tác từ lúc vào cổng, đặt chỗ đến thanh toán rời bãi đều tự động và minh bạch.
            </p>
          </div>

          <div className="attio-bento">
            <article
              className="attio-bento__tile attio-bento__tile--wide spring-card spotlight-card reveal-section"
              style={{ ["--reveal-delay" as string]: "0ms" }}
              onMouseMove={handleSpotlightMove}
            >
              <span className="spring-pill">AI Nhận diện</span>
              <div>
                <h3 className="attio-bento__title">Nhận diện biển số &amp; khuôn mặt</h3>
                <p className="attio-bento__desc">
                  Tự động đọc biển số và đối chiếu ảnh người lái lúc vào/ra để bảo vệ phương tiện an toàn.
                </p>
              </div>
              <div className="attio-micro-stage" aria-hidden="true">
                <div className="bento-plate-box mono">
                  51A-123.45
                  <span className="bento-scan-beam" />
                </div>
                <span className="bento-floating-tag">
                  <ScanFace size={12} style={{ verticalAlign: "-2px", marginRight: "4px" }} />
                  Khớp 99%
                </span>
              </div>
            </article>

            <article
              className="attio-bento__tile attio-bento__tile--narrow spring-card spotlight-card reveal-section"
              style={{ ["--reveal-delay" as string]: "60ms" }}
              onMouseMove={handleSpotlightMove}
            >
              <span className="spring-pill">Giữ ô 15 phút</span>
              <div>
                <h3 className="attio-bento__title">Đặt chỗ &amp; giữ ô tự động</h3>
                <p className="attio-bento__desc">
                  Chọn ô trống trực tiếp trên sơ đồ web, hệ thống giữ chỗ riêng chờ xe bạn vào bãi.
                </p>
              </div>
              <div className="attio-micro-stage" aria-hidden="true">
                <div className="bento-hold-grid mono">
                  <span className="bento-hold-cell">A01</span>
                  <span className="bento-hold-cell bento-hold-cell--target">A02</span>
                  <span className="bento-hold-cell">A03</span>
                  <span className="bento-hold-cell">A04</span>
                </div>
                <span className="bento-floating-tag">Đã giữ chỗ</span>
              </div>
            </article>

            <article
              className="attio-bento__tile attio-bento__tile--narrow spring-card spotlight-card reveal-section"
              style={{ ["--reveal-delay" as string]: "120ms" }}
              onMouseMove={handleSpotlightMove}
            >
              <span className="spring-pill">MB Bank VietQR</span>
              <div>
                <h3 className="attio-bento__title">Thanh toán VietQR tức thì</h3>
                <p className="attio-bento__desc">
                  Quét mã bằng mọi app ngân hàng, tự động đối soát và gửi lệnh mở barie cổng ra.
                </p>
              </div>
              <div className="attio-micro-stage" aria-hidden="true">
                <div className="bento-qr-ticket">
                  <QrCode size={30} style={{ color: "var(--cobalt)" }} />
                  <div style={{ display: "grid", gap: "0.1rem" }}>
                    <strong className="mono" style={{ fontSize: "0.86rem" }}>SP0001 51A12345</strong>
                    <span className="muted" style={{ fontSize: "0.75rem" }}>Tự mở barie sau khi nhận tiền</span>
                  </div>
                </div>
                <span className="bento-floating-tag">Đã thanh toán · Mở cổng</span>
              </div>
            </article>

            <article
              className="attio-bento__tile attio-bento__tile--wide spring-card spotlight-card reveal-section"
              style={{ ["--reveal-delay" as string]: "180ms" }}
              onMouseMove={handleSpotlightMove}
            >
              <span className="spring-pill">Hướng dẫn trực quan</span>
              <div>
                <h3 className="attio-bento__title">Kiosk &amp; giọng nói hướng dẫn</h3>
                <p className="attio-bento__desc">
                  Màn hình cổng ra hiển thị số tiền, mã QR lớn cùng thông báo giọng nói tiếng Việt rõ ràng.
                </p>
              </div>
              <div className="attio-micro-stage" style={{ gap: "1.25rem" }} aria-hidden="true">
                <Volume2 size={24} style={{ color: "var(--cobalt)" }} />
                <div className="bento-wave">
                  <span className="bento-wave-bar" />
                  <span className="bento-wave-bar" />
                  <span className="bento-wave-bar" />
                </div>
                <span className="muted" style={{ fontSize: "0.84rem", fontWeight: 500 }}>
                  “Mời xe di chuyển qua cổng.”
                </span>
              </div>
            </article>
          </div>
        </div>
      </section>

      {/* 4. QUY TRÌNH GỬI XE 3 BƯỚC TRỰC QUAN */}
      <section className="attio-band attio-band--paper" aria-label="Quy trình gửi xe 3 bước">
        <div className="attio-inner">
          <div className="attio-section-head reveal-section">
            <span className="attio-eyebrow">Quy trình đơn giản</span>
            <h2 className="attio-section-title">3 bước vào ra bãi nhanh chóng</h2>
          </div>

          <div className="attio-flow">
            {[
              {
                num: "1",
                title: "Vào bãi tự động",
                desc: "Dừng xe trước camera để đọc biển số và khuôn mặt, barie mở tự động.",
              },
              {
                num: "2",
                title: "Theo dõi & Đặt chỗ trên web",
                desc: "Xem vị trí ô đỗ, giữ chỗ trước 15 phút và tra cứu đường đi tới xe.",
              },
              {
                num: "3",
                title: "Quét VietQR & Ra cổng",
                desc: "Quét mã chuyển khoản đúng số tiền trên màn hình hoặc điện thoại để rời bãi.",
              },
            ].map((step, idx) => (
              <article
                key={step.num}
                className="attio-flow-step spring-card reveal-section"
                style={{ ["--reveal-delay" as string]: `${idx * 60}ms` }}
              >
                <span className="attio-flow-num mono">{step.num}</span>
                <h3 style={{ margin: 0, fontSize: "1.04rem", fontWeight: 600 }}>{step.title}</h3>
                <p className="muted" style={{ fontSize: "0.87rem" }}>{step.desc}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* 5. BẢNG GIÁ CÔNG KHAI MINH BẠCH (3 CỘT) */}
      <section className="attio-band" aria-label="Bảng giá công khai">
        <div className="attio-inner">
          <div className="attio-section-head reveal-section">
            <span className="attio-eyebrow">Biểu phí công khai</span>
            <h2 className="attio-section-title">Tính phí minh bạch theo thời gian thực</h2>
            <p className="attio-section-sub">
              Không phụ phí ẩn. Toàn bộ giá niêm yết được đồng bộ trực tiếp từ hệ thống quản trị bãi xe.
            </p>
          </div>

          <div className="attio-pricing">
            <article
              className="attio-price-card spring-card spotlight-card reveal-section"
              style={{ ["--reveal-delay" as string]: "0ms" }}
              onMouseMove={handleSpotlightMove}
            >
              <div style={{ display: "grid", gap: "0.9rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h3 style={{ margin: 0, fontSize: "1.05rem", fontWeight: 600 }}>Xe máy</h3>
                  <StatusBadge tone="neutral">Vé lượt</StatusBadge>
                </div>
                <div>
                  <div className="attio-price-amount mono">
                    {motoPrice ? formatVnd(motoPrice.base_fee_vnd) : "—"}
                  </div>
                  <span className="muted mono" style={{ fontSize: "0.82rem" }}>
                    {motoPrice ? `${motoPrice.base_minutes} phút đầu tiên` : "Đang cập nhật"}
                  </span>
                </div>
                <hr className="conduit-divider" />
                <ul className="conduit-features">
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>
                      Phụ trội:{" "}
                      <strong className="mono">
                        {motoPrice
                          ? `+${formatVnd(motoPrice.extra_unit_fee_vnd)} / ${motoPrice.extra_unit_minutes}p`
                          : "—"}
                      </strong>
                    </span>
                  </li>
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>Thanh toán VietQR nhanh tại cổng ra</span>
                  </li>
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>Lưu lịch sử gửi trên tài khoản</span>
                  </li>
                </ul>
              </div>
              <button
                type="button"
                className="btn btn--secondary"
                style={{ width: "100%" }}
                onClick={() => setDetailModal("motorbike")}
              >
                Xem khu vực xe máy
              </button>
            </article>

            <article
              className="attio-price-card attio-price-card--featured spring-card spotlight-card reveal-section"
              style={{ ["--reveal-delay" as string]: "60ms" }}
              onMouseMove={handleSpotlightMove}
            >
              <span className="spring-pill">Đặt chỗ 15p</span>
              <div style={{ display: "grid", gap: "0.9rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h3 style={{ margin: 0, fontSize: "1.05rem", fontWeight: 600 }}>Ô tô</h3>
                  <span className="attio-new-badge">Phổ biến</span>
                </div>
                <div>
                  <div className="attio-price-amount mono">
                    {carPrice ? formatVnd(carPrice.base_fee_vnd) : "—"}
                  </div>
                  <span className="muted mono" style={{ fontSize: "0.82rem" }}>
                    {carPrice ? `${carPrice.base_minutes} phút đầu tiên` : "Đang cập nhật"}
                  </span>
                </div>
                <hr className="conduit-divider" />
                <ul className="conduit-features">
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>
                      Phụ trội:{" "}
                      <strong className="mono">
                        {carPrice
                          ? `+${formatVnd(carPrice.extra_unit_fee_vnd)} / ${carPrice.extra_unit_minutes}p`
                          : "—"}
                      </strong>
                    </span>
                  </li>
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>Đặt chỗ trước giữ ô 15 phút</span>
                  </li>
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>Chỉ đường tìm xe ngay trên sơ đồ</span>
                  </li>
                </ul>
              </div>
              <button
                type="button"
                className="btn btn--cta"
                style={{ width: "100%" }}
                onClick={handleBookNow}
              >
                <span>Đặt chỗ ngay</span>
                <ArrowRight size={15} />
              </button>
            </article>

            <article
              className="attio-price-card spring-card spotlight-card reveal-section"
              style={{ ["--reveal-delay" as string]: "120ms" }}
              onMouseMove={handleSpotlightMove}
            >
              <div style={{ display: "grid", gap: "0.9rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h3 style={{ margin: 0, fontSize: "1.05rem", fontWeight: 600 }}>Đặt chỗ &amp; Vé tháng</h3>
                  <StatusBadge tone="info">0 đ / lượt</StatusBadge>
                </div>
                <div>
                  <div className="attio-price-amount mono">0 đ</div>
                  <span className="muted" style={{ fontSize: "0.82rem" }}>
                    mỗi lượt qua cổng cho vé tháng
                  </span>
                </div>
                <hr className="conduit-divider" />
                <ul className="conduit-features">
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>
                      {monthlyConfigs.length > 0
                        ? monthlyConfigs.map((cfg) => cfg.name).join(", ")
                        : "Hỗ trợ đăng ký gói tháng dài hạn"}
                    </span>
                  </li>
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>Barie tự mở khi khớp biển số &amp; khuôn mặt</span>
                  </li>
                  <li>
                    <Check size={14} style={{ color: "var(--cobalt)" }} />
                    <span>Không cần quét QR mỗi lần rời bãi</span>
                  </li>
                </ul>
              </div>
              <button
                type="button"
                className="btn btn--secondary"
                style={{ width: "100%" }}
                onClick={() => navigate("/login")}
              >
                Đăng nhập tài khoản
              </button>
            </article>
          </div>
        </div>
      </section>

      {/* 6. CÂU HỎI THƯỜNG GẶP (FAQ ACCORDION) */}
      <section className="attio-band attio-band--paper" aria-label="Câu hỏi thường gặp">
        <div className="attio-inner">
          <div className="attio-section-head reveal-section">
            <span className="attio-eyebrow">Hỏi đáp nhanh</span>
            <h2 className="attio-section-title">Câu hỏi thường gặp</h2>
          </div>

          <div className="faq-list reveal-section">
            {FAQ_ITEMS.map((item, idx) => {
              const isOpen = openFaq === idx;
              return (
                <div key={item.q} className={`faq-item ${isOpen ? "is-open" : ""}`}>
                  <button
                    type="button"
                    className="faq-trigger"
                    aria-expanded={isOpen}
                    onClick={() => setOpenFaq(isOpen ? null : idx)}
                  >
                    <span>{item.q}</span>
                    <ChevronDown size={18} className="faq-chevron" />
                  </button>
                  <div className="faq-panel">
                    <div className="faq-panel__inner">
                      <p className="faq-panel__content">{item.a}</p>
                    </div>
                  </div>
                </div>
              );
            })}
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
    </div>
  );
}

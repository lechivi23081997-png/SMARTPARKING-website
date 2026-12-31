import { useState, type ReactNode } from "react";
import {
  ArrowRight,
  CarFront,
  LogIn,
  LogOut,
  MapPin,
  Menu,
  Receipt,
  UserPlus,
  X,
} from "lucide-react";
import { GuestChatbot } from "../components/GuestChatbot";
import { useAuth } from "../context/AuthContext";
import { useRouter, type RoutePath } from "../context/RouterContext";
import { getRoleLabel } from "../utils/labels";

const GUEST_LINKS: { path: RoutePath; label: string; icon: ReactNode }[] = [
  { path: "/", label: "Trang chủ", icon: <CarFront size={16} /> },
  { path: "/guest/availability", label: "Chỗ trống", icon: <MapPin size={16} /> },
  { path: "/guest/pricing", label: "Bảng giá", icon: <Receipt size={16} /> },
];

export function GuestLayout({ children }: { children: ReactNode }) {
  const { path, navigate, switchArea } = useRouter();
  const { account, role, isAuthenticated, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);

  const isLanding = path === "/" || path === "/guest";
  const showChatbot = isLanding || path.startsWith("/guest/");

  const handleGoPortal = () => {
    if (role === "admin") navigate("/admin");
    else if (role === "operator") navigate("/monitor");
    else navigate("/user");
    setMenuOpen(false);
  };

  return (
    <div className="theme-root" data-theme="light">
      <div className="guest-shell">
        <header className="guest-header">
          <div className="container guest-header__row">
            <div className="brand-group">
              <button type="button" className="brand-btn" onClick={() => navigate("/")}>
                <span className="brand-mark" aria-hidden="true">
                  <CarFront size={19} />
                </span>
                <span>
                  <strong className="brand-name">Smart Parking</strong>
                  <span className="brand-sub">Bãi đỗ xe thông minh</span>
                </span>
              </button>
            </div>

            <button
              type="button"
              className="btn btn--ghost btn--sm mobile-only"
              onClick={() => setMenuOpen((prev) => !prev)}
              aria-expanded={menuOpen}
            >
              {menuOpen ? <X size={16} /> : <Menu size={16} />}
              <span>{menuOpen ? "Đóng" : "Menu"}</span>
            </button>

            <nav className={`guest-nav ${menuOpen ? "is-open" : ""}`} aria-label="Điều hướng chính">
              <div className="guest-nav__links">
                {GUEST_LINKS.map((item) => (
                  <button
                    key={item.path}
                    type="button"
                    className={`nav-link ${path === item.path ? "is-active" : ""}`}
                    onClick={() => {
                      navigate(item.path);
                      setMenuOpen(false);
                    }}
                  >
                    {item.icon}
                    <span>{item.label}</span>
                  </button>
                ))}
              </div>

              {isAuthenticated && account ? (
                <div className="filter-row">
                  <button type="button" className="btn btn--sm btn--cta" onClick={handleGoPortal}>
                    <span>Khu vực {getRoleLabel(account.role)}</span>
                    <ArrowRight size={15} />
                  </button>
                  <button type="button" className="btn btn--secondary btn--sm" onClick={() => void logout()}>
                    <LogOut size={15} />
                    <span>Đăng xuất</span>
                  </button>
                </div>
              ) : (
                <div className="filter-row">
                  <button
                    type="button"
                    className={`btn btn--secondary btn--sm ${path === "/login" ? "is-active" : ""}`}
                    onClick={() => {
                      navigate("/login");
                      setMenuOpen(false);
                    }}
                  >
                    <LogIn size={15} />
                    <span>Đăng nhập</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm btn--cta"
                    onClick={() => {
                      navigate("/register");
                      setMenuOpen(false);
                    }}
                  >
                    <UserPlus size={15} />
                    <span>Đăng ký ngay</span>
                  </button>
                </div>
              )}
            </nav>
          </div>
        </header>

        <main className={isLanding ? "guest-main guest-main--landing" : "container guest-main"}>
          {children}
        </main>

        <footer className="onyx-footer">
          <div className="container">
            <div className="onyx-footer__grid">
              <div className="onyx-footer__col">
                <div style={{ display: "flex", alignItems: "center", gap: "0.7rem", marginBottom: "0.85rem" }}>
                  <span
                    style={{
                      width: "32px",
                      height: "32px",
                      borderRadius: "8px",
                      background: "#ffffff",
                      color: "#000000",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      flexShrink: 0,
                    }}
                    aria-hidden="true"
                  >
                    <CarFront size={18} />
                  </span>
                  <strong style={{ fontSize: "1.02rem", color: "#ffffff" }}>Smart Parking</strong>
                </div>
                <p style={{ margin: 0, fontSize: "0.86rem", color: "#b5bdc9", lineHeight: 1.6, maxWidth: "30ch" }}>
                  Hệ thống quản lý bãi đỗ xe tự động với nhận diện AI, đặt chỗ trực tuyến và thanh toán VietQR.
                </p>
              </div>

              <div className="onyx-footer__col">
                <h4>Thông tin bãi xe</h4>
                <div className="onyx-footer__links" style={{ color: "#e4e7ec", fontSize: "0.87rem" }}>
                  <span>Khu Ô tô (Tầng 1 · Dãy A)</span>
                  <span>Khu Xe máy (Tầng G · Dãy B)</span>
                  <span>Làn vào/ra tích hợp camera AI</span>
                </div>
              </div>

              <div className="onyx-footer__col">
                <h4>Giờ mở cửa &amp; Hỗ trợ</h4>
                <div className="onyx-footer__links" style={{ color: "#e4e7ec", fontSize: "0.87rem" }}>
                  <span>Hoạt động liên tục 24/7</span>
                  <span>Trực cổng &amp; xử lý sự cố tại chỗ</span>
                  <span className="mono" style={{ color: "#b5bdc9" }}>MB Bank · VietQR tự động</span>
                </div>
              </div>

              <div className="onyx-footer__col">
                <h4>Điều hướng nhanh</h4>
                <div className="onyx-footer__links">
                  <button type="button" className="onyx-footer__link" onClick={() => navigate("/guest/availability")}>
                    Chỗ trống trực tiếp
                  </button>
                  <button type="button" className="onyx-footer__link" onClick={() => navigate("/guest/pricing")}>
                    Bảng giá công khai
                  </button>
                  <button type="button" className="onyx-footer__link" onClick={() => navigate("/login")}>
                    Đăng nhập
                  </button>
                  <button type="button" className="onyx-footer__link" onClick={() => switchArea("operator")}>
                    Cổng trực vận hành
                  </button>
                </div>
              </div>
            </div>

            <div className="onyx-footer__bottom">
              <span>© Smart Parking — Vận hành bãi đỗ xe thông minh 24/7</span>
              <span>An toàn · Minh bạch · Không tiền mặt</span>
            </div>
          </div>
        </footer>

        {showChatbot && <GuestChatbot />}
      </div>
    </div>
  );
}

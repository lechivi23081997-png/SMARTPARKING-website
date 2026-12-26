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

  const handleGoPortal = () => {
    if (role === "admin") navigate("/admin");
    else if (role === "operator") navigate("/operator");
    else navigate("/user");
    setMenuOpen(false);
  };

  return (
    <div className="theme-root" data-theme="light">
      <div className="guest-shell">
        <header className="guest-header guest-header--modern">
          <div className="container guest-header__row">
            <div className="brand-group">
              <button type="button" className="brand-btn" onClick={() => navigate("/")}>
                <span className="brand-mark" aria-hidden="true">
                  <CarFront size={20} />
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
                    <span>Vào khu vực {getRoleLabel(account.role)}</span>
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

        <main className="container guest-main">{children}</main>

        <footer className="guest-footer">
          <div className="container guest-footer__inner">
            <span>Smart Parking — Hệ thống quản lý bãi đỗ xe thông minh 24/7</span>
            <div className="filter-row">
              <button type="button" className="nav-link" style={{ padding: "0.25rem 0.5rem" }} onClick={() => navigate("/guest/availability")}>
                Chỗ trống
              </button>
              <button type="button" className="nav-link" style={{ padding: "0.25rem 0.5rem" }} onClick={() => navigate("/guest/pricing")}>
                Bảng giá
              </button>
              <button type="button" className="nav-link" style={{ padding: "0.25rem 0.5rem" }} onClick={() => navigate("/login")}>
                Đăng nhập
              </button>
              <button type="button" className="nav-link" style={{ padding: "0.25rem 0.5rem" }} onClick={() => switchArea("operator")}>
                Cổng trực vận hành
              </button>
            </div>
          </div>
        </footer>
      </div>
    </div>
  );
}

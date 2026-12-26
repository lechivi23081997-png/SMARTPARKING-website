import { useState, type ReactNode } from "react";
import { CarFront, LogOut, Menu, X } from "lucide-react";
import { AreaSwitcher } from "../components/AreaSwitcher";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { useRouter, type RoutePath } from "../context/RouterContext";
import type { AreaRole } from "../types/parking";
import { getRoleLabel } from "../utils/labels";

export interface NavItem {
  path: RoutePath;
  label: string;
  icon?: ReactNode;
}

interface WorkspaceLayoutProps {
  area: Exclude<AreaRole, "guest">;
  areaTitle: string;
  areaSubtitle: string;
  navItems: NavItem[];
  children: ReactNode;
}

export function WorkspaceLayout({
  area,
  areaTitle,
  areaSubtitle,
  navItems,
  children,
}: WorkspaceLayoutProps) {
  const { path, navigate } = useRouter();
  const { account, isAuthenticated, logout } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const themeMode = area === "operator" ? "dark" : "light";
  const currentNav = navItems.find((item) => item.path === path) ?? navItems[0];

  return (
    <div className="theme-root" data-theme={themeMode}>
      <div className="workspace-shell">
        {sidebarOpen && (
          <div
            className="sidebar-backdrop"
            onClick={() => setSidebarOpen(false)}
            aria-hidden="true"
          />
        )}

        <aside className={`sidebar ${sidebarOpen ? "is-open" : ""}`}>
          <div className="sidebar__brand" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <button
              type="button"
              className="brand-btn"
              onClick={() => {
                navigate("/");
                setSidebarOpen(false);
              }}
            >
              <span className="brand-mark" aria-hidden="true">
                <CarFront size={19} />
              </span>
              <div>
                <strong className="brand-name">{areaTitle}</strong>
                <span className="brand-sub">{areaSubtitle}</span>
              </div>
            </button>
            <button
              type="button"
              className="btn btn--ghost btn--sm mobile-only"
              onClick={() => setSidebarOpen(false)}
              aria-label="Đóng thanh điều hướng"
            >
              <X size={16} />
            </button>
          </div>

          <nav className="sidebar__nav" aria-label={`Điều hướng ${areaTitle}`}>
            {navItems.map((item) => {
              const active = path === item.path;
              return (
                <button
                  key={item.path}
                  type="button"
                  className={`sidebar__link ${active ? "is-active" : ""}`}
                  onClick={() => {
                    navigate(item.path);
                    setSidebarOpen(false);
                  }}
                >
                  {item.icon}
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>

          <div className="sidebar__footer">
            {isAuthenticated && account ? (
              <div style={{ display: "grid", gap: "0.5rem", width: "100%" }}>
                <StatusBadge tone={themeMode === "dark" ? "info" : "ok"}>
                  {getRoleLabel(account.role)}
                </StatusBadge>
                <p className="muted sidebar__note mono">{account.phone}</p>
                <button
                  type="button"
                  className="btn btn--secondary btn--sm"
                  style={{ width: "100%" }}
                  onClick={() => void logout()}
                >
                  <LogOut size={15} />
                  <span>Đăng xuất</span>
                </button>
              </div>
            ) : (
              <p className="muted sidebar__note">
                Vui lòng đăng nhập để sử dụng.
              </p>
            )}
          </div>
        </aside>

        <div className="workspace-main">
          <header className="topbar">
            <div className="topbar__left">
              <button
                type="button"
                className="btn btn--ghost btn--sm mobile-only"
                onClick={() => setSidebarOpen((prev) => !prev)}
                aria-expanded={sidebarOpen}
              >
                <Menu size={17} />
                <span>Menu</span>
              </button>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <h1 className="topbar__title">{currentNav.label}</h1>
              </div>
            </div>

            <div className="topbar__right">
              <AreaSwitcher />
            </div>
          </header>

          <main className="workspace-content">{children}</main>
        </div>
      </div>
    </div>
  );
}

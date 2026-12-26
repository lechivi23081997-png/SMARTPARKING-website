import { useEffect, type ReactNode } from "react";
import { useAuth } from "../context/AuthContext";
import { useRouter } from "../context/RouterContext";
import type { RoleCode } from "../types/api";
import { getRoleLabel } from "../utils/labels";
import { StatusBadge } from "./StatusBadge";

interface AuthGateProps {
  requiredRoles: RoleCode[];
  areaLabel: string;
  children: ReactNode;
}

export function AuthGate({
  requiredRoles,
  areaLabel,
  children,
}: AuthGateProps) {
  const { isAuthenticated, account, role, logout } = useAuth();
  const { navigate, switchArea } = useRouter();

  useEffect(() => {
    if (!isAuthenticated || !account) {
      navigate("/login");
    }
  }, [isAuthenticated, account, navigate]);

  if (!isAuthenticated || !account) {
    return (
      <section className="card" style={{ maxWidth: 480, margin: "1rem auto", width: "100%" }}>
        <h2>Yêu cầu đăng nhập</h2>
        <p className="muted" style={{ marginBottom: "1rem" }}>
          Vui lòng đăng nhập để truy cập khu vực {areaLabel}.
        </p>
        <div className="hero-actions">
          <button type="button" className="btn btn--cta" onClick={() => navigate("/login")}>
            Đi tới trang Đăng nhập
          </button>
          <button type="button" className="btn btn--secondary" onClick={() => navigate("/register")}>
            Đăng ký tài khoản mới
          </button>
        </div>
      </section>
    );
  }

  if (!role || !requiredRoles.includes(role)) {
    return (
      <section className="card" style={{ maxWidth: 520, margin: "1rem auto", width: "100%" }}>
        <div className="card__header">
          <div>
            <h2>Tài khoản chưa có quyền vào mục {areaLabel}</h2>
            <p className="muted">
              Số điện thoại <span className="mono">{account.phone}</span> thuộc nhóm{" "}
              <strong>{getRoleLabel(account.role)}</strong>.
            </p>
          </div>
          <StatusBadge tone="error">Không đủ quyền</StatusBadge>
        </div>
        <div className="hero-actions">
          {(role === "user" || role === "operator" || role === "admin") && (
            <button
              type="button"
              className="btn"
              onClick={() => switchArea(role)}
            >
              Về khu vực {getRoleLabel(role)}
            </button>
          )}
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => void logout()}
          >
            Đăng xuất để đổi tài khoản
          </button>
        </div>
      </section>
    );
  }

  return <>{children}</>;
}

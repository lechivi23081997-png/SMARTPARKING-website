import { useState, type FormEvent } from "react";
import { ArrowLeft, ArrowRight, Loader2, LogIn, LogOut } from "lucide-react";
import { ApiError } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import { useToast } from "../../context/ToastContext";
import { getRoleLabel } from "../../utils/labels";

export function LoginPage() {
  const { isAuthenticated, account, role, sessionNotice, login, logout, dismissSessionNotice } = useAuth();
  const { navigate } = useRouter();
  const toast = useToast();

  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const redirectByRole = (targetRole: string) => {
    if (targetRole === "admin") navigate("/admin");
    else if (targetRole === "operator") navigate("/monitor");
    else navigate("/user");
  };

  if (isAuthenticated && account) {
    return (
      <div className="auth-page-wrap auth-page-wrap--narrow">
        <section className="auth-card" style={{ display: "grid", gap: "1.1rem" }}>
          <div className="card__header" style={{ marginBottom: 0 }}>
            <div>
              <h2>Bạn đã đăng nhập</h2>
              <p className="muted">
                Tài khoản <strong className="mono">{account.phone}</strong> · Vai trò{" "}
                <strong>{getRoleLabel(account.role)}</strong>
              </p>
            </div>
            <StatusBadge tone="ok">Đang hoạt động</StatusBadge>
          </div>
          <div className="hero-actions">
            <button
              type="button"
              className="btn btn--cta"
              onClick={() => redirectByRole(role ?? account.role)}
            >
              <span>Vào bảng điều khiển {getRoleLabel(account.role)}</span>
              <ArrowRight size={16} />
            </button>
            <button type="button" className="btn btn--secondary" onClick={() => void logout()}>
              <LogOut size={16} />
              <span>Đăng xuất để đổi tài khoản</span>
            </button>
          </div>
        </section>
      </div>
    );
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    dismissSessionNotice();
    setSubmitting(true);
    try {
      const signedIn = await login(phone, password);
      toast.success(`Đăng nhập thành công (${getRoleLabel(signedIn.role)}).`);
      redirectByRole(signedIn.role);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể kết nối máy chủ. Vui lòng thử lại.";
      setError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-page-wrap auth-page-wrap--narrow">
      <div>
        <button type="button" className="nav-link" style={{ paddingLeft: 0 }} onClick={() => navigate("/")}>
          <ArrowLeft size={16} />
          <span>Quay về Trang chủ</span>
        </button>
      </div>

      <section className="auth-card">
        <div className="card__header">
          <div>
            <h2>Đăng nhập Smart Parking</h2>
            <p className="muted">
              Nhập số điện thoại và mật khẩu để truy cập tài khoản.
            </p>
          </div>
        </div>

        {sessionNotice && (
          <div className="alert alert--info" style={{ marginBottom: "1rem" }}>
            {sessionNotice}
          </div>
        )}

        {error && (
          <div className="alert alert--error" style={{ marginBottom: "1rem" }}>
            {error}
          </div>
        )}

        <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="login-phone">Số điện thoại</label>
            <input
              id="login-phone"
              className="input"
              type="tel"
              required
              minLength={8}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="Ví dụ: 0900000003"
              autoComplete="tel"
            />
          </div>

          <div className="field">
            <label htmlFor="login-password">Mật khẩu</label>
            <input
              id="login-password"
              className="input"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Nhập mật khẩu của bạn"
              autoComplete="current-password"
            />
          </div>

          <button className="btn btn--cta" type="submit" disabled={submitting} style={{ width: "100%", padding: "0.7rem 1rem" }}>
            {submitting ? <Loader2 size={17} className="spinner" /> : <LogIn size={17} />}
            <span>{submitting ? "Đang xác thực..." : "Đăng nhập"}</span>
          </button>
        </form>

        <div
          style={{
            marginTop: "1.25rem",
            paddingTop: "0.95rem",
            borderTop: "1px solid var(--border)",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "0.75rem",
            flexWrap: "wrap",
            fontSize: "0.86rem",
          }}
        >
          <span className="muted">Chưa có tài khoản?</span>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => navigate("/register")}>
            <span>Đăng ký tài khoản</span>
            <ArrowRight size={14} />
          </button>
        </div>
      </section>
    </div>
  );
}

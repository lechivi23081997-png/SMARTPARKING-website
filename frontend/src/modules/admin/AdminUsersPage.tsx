import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  ArrowLeftRight,
  KeyRound,
  Lock,
  RefreshCw,
  ScanFace,
  ShieldCheck,
  Unlock,
  UserPlus,
  Users,
} from "lucide-react";
import {
  adminClaimWalkInVehicle,
  adminCreateOperator,
  adminListPlateChanges,
  adminListUsersDetailed,
  adminResetPassword,
  adminReviewPlateChange,
  adminUpdateUserStatus,
  ApiError,
} from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { CardGridSkeleton, TableSkeleton } from "../../components/LoadingState";
import { MetricCard } from "../../components/MetricCard";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import type { AdminDetailedUserResponse, PlateChangeResponse } from "../../types/api";
import {
  formatDateTime,
  getAccountStatusMeta,
  getApprovalStatusMeta,
  getRoleLabel,
  getVehicleTypeLabel,
} from "../../utils/labels";

export function AdminUsersPage() {
  const { token, account: currentAdmin } = useAuth();
  const toast = useToast();

  const [users, setUsers] = useState<AdminDetailedUserResponse[]>([]);
  const [plateChanges, setPlateChanges] = useState<PlateChangeResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  const [resetTarget, setResetTarget] = useState<AdminDetailedUserResponse | null>(null);
  const [resetNewPass, setResetNewPass] = useState("");
  const [resetReason, setResetReason] = useState("");

  const [opPhone, setOpPhone] = useState("");
  const [opPassword, setOpPassword] = useState("");
  const [opFullName, setOpFullName] = useState("");

  const [claimVehId, setClaimVehId] = useState("");
  const [claimAccId, setClaimAccId] = useState("");
  const [claimReason, setClaimReason] = useState("");

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [u, pc] = await Promise.all([
        adminListUsersDetailed(token),
        adminListPlateChanges(token),
      ]);
      setUsers(u);
      setPlateChanges(pc);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tải danh sách người dùng.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const customerUsers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return users.filter((u) => {
      if (u.role !== "user") return false;
      if (statusFilter !== "all" && u.status !== statusFilter) return false;
      if (!q) return true;
      return (
        u.phone.toLowerCase().includes(q) ||
        u.full_name.toLowerCase().includes(q) ||
        (u.email ?? "").toLowerCase().includes(q) ||
        (u.vehicle_plate ?? "").toLowerCase().includes(q)
      );
    });
  }, [users, searchQuery, statusFilter]);

  const staffAccounts = useMemo(() => users.filter((u) => u.role === "admin" || u.role === "operator"), [users]);

  const totalCustomers = users.filter((u) => u.role === "user").length;
  const faceVerifiedCustomers = users.filter((u) => u.role === "user" && u.face_verified).length;
  const pendingPlateCount = plateChanges.filter((p) => p.status === "pending").length;

  const handleToggleLock = async (acc: AdminDetailedUserResponse) => {
    if (!token) return;
    if (currentAdmin && acc.id === currentAdmin.id) {
      setError("Không được phép khóa hoặc xóa tài khoản Quản trị viên đang đăng nhập.");
      return;
    }
    setError(null);
    setNotice(null);
    const nextStatus = acc.status === "active" ? "locked" : "active";
    try {
      await adminUpdateUserStatus(
        token,
        acc.id,
        nextStatus,
        nextStatus === "locked" ? "Quản trị viên khóa tài khoản" : "Quản trị viên mở khóa tài khoản",
      );
      const msg =
        nextStatus === "locked"
          ? `Đã khóa tài khoản ${acc.phone} và đăng xuất mọi phiên đang hoạt động.`
          : `Đã mở khóa tài khoản ${acc.phone}.`;
      setNotice(msg);
      toast.success(msg);
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể cập nhật trạng thái tài khoản.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleResetPassword = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !resetTarget) return;
    setError(null);
    setNotice(null);
    try {
      await adminResetPassword(token, resetTarget.id, {
        new_password: resetNewPass,
        reason: resetReason,
      });
      const msg = `Đã đặt lại mật khẩu cho ${resetTarget.full_name || resetTarget.phone}.`;
      setNotice(msg);
      toast.success(msg);
      setResetTarget(null);
      setResetNewPass("");
      setResetReason("");
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể đặt lại mật khẩu.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleCreateOperator = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      const op = await adminCreateOperator(token, {
        phone: opPhone,
        password: opPassword,
        full_name: opFullName,
      });
      setOpPhone("");
      setOpPassword("");
      setOpFullName("");
      const msg = `Đã thêm nhân viên trực cổng ${op.phone}.`;
      setNotice(msg);
      toast.success(msg);
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể tạo nhân viên trực cổng.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleReviewPlateChange = async (reqId: number, decision: "approved" | "rejected") => {
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      await adminReviewPlateChange(
        token,
        reqId,
        decision,
        decision === "approved" ? "Quản trị viên duyệt đổi biển số" : "Từ chối do thông tin chưa khớp",
      );
      const msg = decision === "approved" ? "Đã duyệt yêu cầu đổi biển số." : "Đã từ chối yêu cầu đổi biển số.";
      setNotice(msg);
      toast.success(msg);
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể xử lý yêu cầu đổi biển số.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleClaimWalkIn = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      const v = await adminClaimWalkInVehicle(token, {
        vehicle_id: Number(claimVehId),
        target_account_id: Number(claimAccId),
        ownership_verified: true,
        reason: claimReason,
      });
      setClaimVehId("");
      setClaimAccId("");
      setClaimReason("");
      setNotice(`Đã gắn xe biển số ${v.plate_number} vào tài khoản #${v.account_id}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể gắn xe khách vãng lai.");
    }
  };

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}
      {notice && <div className="alert alert--info">{notice}</div>}

      {loading ? (
        <CardGridSkeleton count={4} />
      ) : (
        <section className="metrics-grid">
          <MetricCard label="Khách hàng (User)" icon={<Users size={18} />} value={totalCustomers} />
          <MetricCard label="Đã xác thực khuôn mặt" icon={<ScanFace size={18} />} value={`${faceVerifiedCustomers}/${totalCustomers}`} />
          <MetricCard label="Tài khoản cố định (Admin/NV)" icon={<ShieldCheck size={18} />} value={staffAccounts.length} />
          <MetricCard label="Đổi biển số chờ duyệt" icon={<ArrowLeftRight size={18} />} value={pendingPlateCount} />
        </section>
      )}

      {resetTarget && (
        <section className="card" style={{ borderColor: "var(--accent)" }}>
          <form style={{ display: "grid", gap: "0.75rem" }} onSubmit={handleResetPassword}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
              <strong>
                Đặt lại mật khẩu cho {resetTarget.full_name || resetTarget.phone} ({getRoleLabel(resetTarget.role)})
              </strong>
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => setResetTarget(null)}>
                Đóng
              </button>
            </div>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="rst-pass">Mật khẩu mới (tối thiểu 8 ký tự)</label>
                <input
                  id="rst-pass"
                  className="input"
                  type="password"
                  required
                  minLength={8}
                  value={resetNewPass}
                  onChange={(e) => setResetNewPass(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="rst-reason">Lý do đặt lại</label>
                <input
                  id="rst-reason"
                  className="input"
                  required
                  minLength={3}
                  value={resetReason}
                  onChange={(e) => setResetReason(e.target.value)}
                />
              </div>
              <button className="btn" type="submit" style={{ alignSelf: "end" }}>
                Xác nhận đặt lại mật khẩu
              </button>
            </div>
          </form>
        </section>
      )}

      {/* PHẦN 1: QUẢN LÝ KHÁCH HÀNG (Hồ sơ cá nhân + 1 phương tiện + Trạng thái khuôn mặt) */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Quản lý Khách hàng ({customerUsers.length}/{totalCustomers})</h2>
            <p className="muted">
              Hiển thị thông tin cá nhân, 1 phương tiện duy nhất đã đăng ký và trạng thái xác thực khuôn mặt.
            </p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadAll()}>
            <RefreshCw size={14} />
            <span>Làm mới</span>
          </button>
        </div>

        <div className="form-grid" style={{ marginBottom: "1rem" }}>
          <div className="field">
            <label htmlFor="usr-search">Tìm theo họ tên, SĐT, email hoặc biển số</label>
            <input
              id="usr-search"
              className="input"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="VD: Nguyễn Văn A, 0900..., 51A-123.45"
            />
          </div>
          <div className="field">
            <label htmlFor="usr-status">Lọc trạng thái</label>
            <select
              id="usr-status"
              className="select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">Tất cả trạng thái</option>
              <option value="active">Đang hoạt động</option>
              <option value="locked">Đang khóa</option>
              <option value="suspended">Tạm ngưng</option>
            </select>
          </div>
        </div>

        {loading ? (
          <TableSkeleton rows={4} />
        ) : customerUsers.length === 0 ? (
          <EmptyState
            icon={<Users size={22} />}
            title="Không tìm thấy khách hàng phù hợp"
            description="Thử xóa bộ lọc tìm kiếm hoặc kiểm tra lại từ khóa biển số, số điện thoại."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Họ và tên</th>
                  <th>SĐT &amp; Email</th>
                  <th>Phương tiện (Tối đa 1 xe)</th>
                  <th>Xác thực khuôn mặt</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {customerUsers.map((u) => {
                  const statusMeta = getAccountStatusMeta(u.status);
                  return (
                    <tr key={u.id}>
                      <td>
                        <strong>{u.full_name || `Khách #${u.id}`}</strong>
                        <div className="muted" style={{ fontSize: "0.78rem" }}>
                          Đăng nhập gần nhất: {formatDateTime(u.last_login_at)}
                        </div>
                      </td>
                      <td>
                        <div className="mono"><strong>{u.phone}</strong></div>
                        <div className="muted" style={{ fontSize: "0.8rem" }}>{u.email ?? "Chưa có email"}</div>
                      </td>
                      <td>
                        {u.vehicle_plate ? (
                          <div>
                            <strong className="mono">{u.vehicle_plate}</strong>{" "}
                            <StatusBadge tone="info">{getVehicleTypeLabel(u.vehicle_type ?? "car")}</StatusBadge>
                          </div>
                        ) : (
                          <span className="muted">Chưa đăng ký xe</span>
                        )}
                      </td>
                      <td>
                        <StatusBadge tone={u.face_verified ? "ok" : "neutral"}>
                          {u.face_verified ? "Đã xác thực" : "Chưa xác thực"}
                        </StatusBadge>
                      </td>
                      <td><StatusBadge tone={statusMeta.tone}>{statusMeta.label}</StatusBadge></td>
                      <td>
                        <div className="filter-row">
                          <button
                            type="button"
                            className="btn btn--secondary btn--sm"
                            onClick={() => void handleToggleLock(u)}
                          >
                            {u.status === "active" ? <Lock size={13} /> : <Unlock size={13} />}
                            <span>{u.status === "active" ? "Khóa" : "Mở khóa"}</span>
                          </button>
                          <button
                            type="button"
                            className="btn btn--ghost btn--sm"
                            onClick={() => {
                              setResetTarget(u);
                              setResetNewPass("");
                              setResetReason(`Cấp lại mật khẩu cho khách hàng ${u.phone}`);
                            }}
                          >
                            <KeyRound size={13} />
                            <span>Đặt lại MK</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* PHẦN 2: TÀI KHOẢN CỐ ĐỊNH HỆ THỐNG (ADMIN & OPERATOR — CHẶN TỰ KHÓA/XÓA ADMIN) */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Tài khoản cố định Hệ thống — Quản trị viên &amp; Nhân viên trực cổng ({staffAccounts.length})</h2>
            <p className="muted">
              Tách biệt khỏi danh sách khách hàng. Tài khoản Quản trị viên đang đăng nhập được bảo vệ chống tự khóa hoặc tự xóa.
            </p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Họ tên</th>
                <th>SĐT đăng nhập</th>
                <th>Vai trò</th>
                <th>Trạng thái</th>
                <th>Đăng nhập gần nhất</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {staffAccounts.map((u) => {
                const isSelf = Boolean(currentAdmin && u.id === currentAdmin.id);
                const statusMeta = getAccountStatusMeta(u.status);
                return (
                  <tr key={u.id}>
                    <td><strong>{u.full_name || getRoleLabel(u.role)}</strong></td>
                    <td className="mono"><strong>{u.phone}</strong></td>
                    <td>
                      <StatusBadge tone={u.role === "admin" ? "warn" : "info"}>
                        {getRoleLabel(u.role)}
                      </StatusBadge>
                    </td>
                    <td><StatusBadge tone={statusMeta.tone}>{statusMeta.label}</StatusBadge></td>
                    <td>{formatDateTime(u.last_login_at)}</td>
                    <td>
                      {isSelf ? (
                        <StatusBadge tone="ok">Đang đăng nhập (Được bảo vệ)</StatusBadge>
                      ) : u.role === "admin" ? (
                        <span className="muted">Tài khoản quản trị được bảo vệ</span>
                      ) : (
                        <div className="filter-row">
                          <button
                            type="button"
                            className="btn btn--secondary btn--sm"
                            onClick={() => void handleToggleLock(u)}
                          >
                            {u.status === "active" ? "Khóa" : "Mở khóa"}
                          </button>
                          <button
                            type="button"
                            className="btn btn--ghost btn--sm"
                            onClick={() => {
                              setResetTarget(u);
                              setResetNewPass("");
                              setResetReason(`Cấp lại mật khẩu cho nhân viên ${u.phone}`);
                            }}
                          >
                            Đặt lại MK
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* PHẦN 3: DUYỆT ĐỔI BIỂN SỐ */}
      <section className="card">
        <h2>Yêu cầu đổi biển số xe ({plateChanges.length})</h2>
        {plateChanges.length === 0 ? (
          <p className="muted">Chưa có yêu cầu đổi biển số nào.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Biển số cũ → mới</th>
                  <th>Loại xe mới</th>
                  <th>Lý do</th>
                  <th>Trạng thái</th>
                  <th>Xử lý</th>
                </tr>
              </thead>
              <tbody>
                {plateChanges.map((req) => {
                  const meta = getApprovalStatusMeta(req.status);
                  return (
                    <tr key={req.id}>
                      <td className="mono">
                        {req.old_plate_number} → <strong>{req.new_plate_number}</strong>
                      </td>
                      <td>{getVehicleTypeLabel(req.new_vehicle_type)}</td>
                      <td>{req.reason}</td>
                      <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                      <td>
                        {req.status === "pending" && (
                          <div className="filter-row">
                            <button
                              type="button"
                              className="btn btn--sm"
                              onClick={() => void handleReviewPlateChange(req.id, "approved")}
                            >
                              Duyệt
                            </button>
                            <button
                              type="button"
                              className="btn btn--secondary btn--sm"
                              onClick={() => void handleReviewPlateChange(req.id, "rejected")}
                            >
                              Từ chối
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* PHẦN 4: THÊM NHÂN VIÊN TRỰC CỔNG & GẮN XE KHÁCH VÃNG LAI */}
      <section className="split-grid">
        <article className="card">
          <h2>Thêm nhân viên trực cổng</h2>
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleCreateOperator}>
            <div className="field">
              <label htmlFor="op-phone">Số điện thoại đăng nhập</label>
              <input
                id="op-phone"
                className="input"
                required
                minLength={8}
                value={opPhone}
                onChange={(e) => setOpPhone(e.target.value)}
                placeholder="VD: 0900000010"
              />
            </div>
            <div className="field">
              <label htmlFor="op-name">Họ và tên nhân viên</label>
              <input
                id="op-name"
                className="input"
                required
                value={opFullName}
                onChange={(e) => setOpFullName(e.target.value)}
                placeholder="Nguyễn Văn B"
              />
            </div>
            <div className="field">
              <label htmlFor="op-pass">Mật khẩu ban đầu (tối thiểu 8 ký tự)</label>
              <input
                id="op-pass"
                className="input"
                type="password"
                required
                minLength={8}
                value={opPassword}
                onChange={(e) => setOpPassword(e.target.value)}
              />
            </div>
            <button className="btn btn--cta" type="submit">
              <UserPlus size={15} />
              <span>Tạo tài khoản nhân viên</span>
            </button>
          </form>
        </article>

        <article className="card">
          <h2>Gắn xe khách vãng lai vào tài khoản khách hàng</h2>
          <p className="muted" style={{ marginBottom: "0.75rem" }}>
            Áp dụng sau khi đã đối chiếu giấy tờ sở hữu xe và xác nhận khách chưa có xe hoạt động nào khác.
          </p>
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleClaimWalkIn}>
            <div className="field">
              <label htmlFor="cl-vid">Mã xe vãng lai</label>
              <input
                id="cl-vid"
                className="input"
                type="number"
                min={1}
                required
                value={claimVehId}
                onChange={(e) => setClaimVehId(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="cl-aid">Chọn tài khoản khách hàng</label>
              <select
                id="cl-aid"
                className="select"
                required
                value={claimAccId}
                onChange={(e) => setClaimAccId(e.target.value)}
              >
                <option value="">-- Chọn khách hàng --</option>
                {users
                  .filter((u) => u.role === "user")
                  .map((u) => (
                    <option key={u.id} value={u.id}>
                      #{u.id} — {u.full_name || u.phone} ({u.phone})
                    </option>
                  ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="cl-reason">Ghi chú xác minh giấy tờ</label>
              <input
                id="cl-reason"
                className="input"
                required
                minLength={3}
                value={claimReason}
                onChange={(e) => setClaimReason(e.target.value)}
                placeholder="Đã kiểm tra đăng ký xe và CCCD"
              />
            </div>
            <button className="btn" type="submit">Xác nhận gắn xe</button>
          </form>
        </article>
      </section>
    </>
  );
}

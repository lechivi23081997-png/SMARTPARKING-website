import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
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
  adminCreateOperator,
  adminListUsersDetailed,
  adminResetPassword,
  adminUpdateUserStatus,
  ApiError,
} from "../../api/client";
import { DetailModal } from "../../components/DetailModal";
import { EmptyState } from "../../components/EmptyState";
import { CardGridSkeleton, TableSkeleton } from "../../components/LoadingState";
import { MetricCard } from "../../components/MetricCard";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import type { AdminDetailedUserResponse } from "../../types/api";
import {
  formatDateTime,
  getAccountStatusMeta,
  getRoleLabel,
  getVehicleTypeLabel,
} from "../../utils/labels";

export function AdminUsersPage() {
  const { token, account: currentAdmin } = useAuth();
  const toast = useToast();

  const [users, setUsers] = useState<AdminDetailedUserResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  // Modals
  const [selectedUser, setSelectedUser] = useState<AdminDetailedUserResponse | null>(null);
  const [resetNewPass, setResetNewPass] = useState("");
  const [resetReason, setResetReason] = useState("");
  const [addOpOpen, setAddOpOpen] = useState(false);

  const [opPhone, setOpPhone] = useState("");
  const [opPassword, setOpPassword] = useState("");
  const [opFullName, setOpFullName] = useState("");

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const u = await adminListUsersDetailed(token);
      setUsers(u);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tải danh sách khách hàng.");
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

  const staffAccounts = useMemo(
    () => users.filter((u) => u.role === "admin" || u.role === "operator"),
    [users],
  );

  const totalCustomers = users.filter((u) => u.role === "user").length;
  const faceVerifiedCustomers = users.filter((u) => u.role === "user" && u.face_verified).length;

  const handleToggleLock = async (acc: AdminDetailedUserResponse) => {
    if (!token) return;
    if (currentAdmin && acc.id === currentAdmin.id) {
      toast.warning("Không thể khóa tài khoản đang đăng nhập.");
      return;
    }
    const nextStatus = acc.status === "active" ? "locked" : "active";
    try {
      await adminUpdateUserStatus(
        token,
        acc.id,
        nextStatus,
        nextStatus === "locked" ? "Quản trị viên khóa tài khoản" : "Quản trị viên mở khóa tài khoản",
      );
      toast.success(
        nextStatus === "locked"
          ? `Đã khóa tài khoản ${acc.phone}.`
          : `Đã mở khóa tài khoản ${acc.phone}.`,
      );
      setSelectedUser(null);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể cập nhật trạng thái.");
    }
  };

  const handleResetPassword = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !selectedUser) return;
    try {
      await adminResetPassword(token, selectedUser.id, {
        new_password: resetNewPass,
        reason: resetReason || "Quản trị viên đặt lại mật khẩu",
      });
      toast.success(`Đã đặt lại mật khẩu cho ${selectedUser.phone}.`);
      setResetNewPass("");
      setResetReason("");
      setSelectedUser(null);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể đặt lại mật khẩu.");
    }
  };

  const handleCreateOperator = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    try {
      const op = await adminCreateOperator(token, {
        phone: opPhone,
        password: opPassword,
        full_name: opFullName,
      });
      setOpPhone("");
      setOpPassword("");
      setOpFullName("");
      setAddOpOpen(false);
      toast.success(`Đã thêm nhân viên ${op.phone}.`);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể tạo tài khoản nhân viên.");
    }
  };

  const isSelectedSelf = Boolean(selectedUser && currentAdmin && selectedUser.id === currentAdmin.id);

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}

      {loading ? (
        <CardGridSkeleton count={3} />
      ) : (
        <section className="metrics-grid">
          <MetricCard label="Khách hàng" icon={<Users size={15} />} value={totalCustomers} />
          <MetricCard label="Đã xác thực mặt" icon={<ScanFace size={15} />} value={`${faceVerifiedCustomers}/${totalCustomers}`} />
          <MetricCard label="Tài khoản nội bộ" icon={<ShieldCheck size={15} />} value={staffAccounts.length} />
        </section>
      )}

      {/* Danh sách khách hàng */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Khách hàng ({customerUsers.length}/{totalCustomers})</h2>
            <p className="muted">Bấm vào 1 dòng để xem chi tiết, khóa hoặc đặt lại mật khẩu.</p>
          </div>
          <div className="filter-row">
            <button type="button" className="btn btn--cta btn--sm" onClick={() => setAddOpOpen(true)}>
              <UserPlus size={14} /> Thêm nhân viên
            </button>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => void loadAll()}>
              <RefreshCw size={14} />
            </button>
          </div>
        </div>

        <div className="form-grid" style={{ marginBottom: "1rem" }}>
          <div className="field">
            <label htmlFor="usr-search">Tìm theo tên, SĐT hoặc biển số</label>
            <input
              id="usr-search"
              className="input"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="VD: 0900000003, 51A-123.45"
            />
          </div>
          <div className="field">
            <label htmlFor="usr-status">Trạng thái</label>
            <select
              id="usr-status"
              className="select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">Tất cả</option>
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
            title="Không tìm thấy khách hàng"
            description="Thử kiểm tra lại số điện thoại hoặc biển số xe."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Họ và tên</th>
                  <th>SĐT</th>
                  <th>Biển số xe</th>
                  <th>Khuôn mặt</th>
                  <th>Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {customerUsers.map((u) => {
                  const statusMeta = getAccountStatusMeta(u.status);
                  return (
                    <tr
                      key={u.id}
                      className="is-clickable"
                      onClick={() => {
                        setSelectedUser(u);
                        setResetNewPass("");
                        setResetReason(`Đặt lại mật khẩu cho ${u.phone}`);
                      }}
                    >
                      <td><strong>{u.full_name || `Khách #${u.id}`}</strong></td>
                      <td className="mono">{u.phone}</td>
                      <td>
                        {u.vehicle_plate ? (
                          <strong className="mono">{u.vehicle_plate}</strong>
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                      <td>
                        <StatusBadge tone={u.face_verified ? "ok" : "neutral"}>
                          {u.face_verified ? "Đã xác thực" : "Chưa có"}
                        </StatusBadge>
                      </td>
                      <td><StatusBadge tone={statusMeta.tone}>{statusMeta.label}</StatusBadge></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Tài khoản nội bộ (Admin & Nhân viên) */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Tài khoản nội bộ ({staffAccounts.length})</h2>
            <p className="muted">Quản trị viên và nhân viên trực cổng.</p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Họ tên</th>
                <th>SĐT</th>
                <th>Vai trò</th>
                <th>Trạng thái</th>
              </tr>
            </thead>
            <tbody>
              {staffAccounts.map((u) => {
                const statusMeta = getAccountStatusMeta(u.status);
                return (
                  <tr
                    key={u.id}
                    className="is-clickable"
                    onClick={() => {
                      setSelectedUser(u);
                      setResetNewPass("");
                      setResetReason(`Đặt lại mật khẩu cho ${u.phone}`);
                    }}
                  >
                    <td><strong>{u.full_name || getRoleLabel(u.role)}</strong></td>
                    <td className="mono">{u.phone}</td>
                    <td><StatusBadge tone={u.role === "admin" ? "warn" : "info"}>{getRoleLabel(u.role)}</StatusBadge></td>
                    <td><StatusBadge tone={statusMeta.tone}>{statusMeta.label}</StatusBadge></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* POP-UP: CHI TIẾT & CHỈNH SỬA KHÁCH HÀNG / NHÂN VIÊN */}
      <DetailModal
        open={Boolean(selectedUser)}
        title={selectedUser ? selectedUser.full_name || selectedUser.phone : "Chi tiết tài khoản"}
        subtitle={selectedUser ? `${getRoleLabel(selectedUser.role)} · ${selectedUser.phone}` : undefined}
        onClose={() => setSelectedUser(null)}
        size="md"
        footer={
          <>
            <button type="button" className="btn btn--secondary" onClick={() => setSelectedUser(null)}>
              Đóng
            </button>
            {selectedUser && !isSelectedSelf && selectedUser.role !== "admin" && (
              <button
                type="button"
                className="btn btn--danger"
                onClick={() => void handleToggleLock(selectedUser)}
              >
                {selectedUser.status === "active" ? <Lock size={14} /> : <Unlock size={14} />}
                <span>{selectedUser.status === "active" ? "Khóa tài khoản" : "Mở khóa"}</span>
              </button>
            )}
          </>
        }
      >
        {selectedUser && (
          <>
            <div className="modal-kv-grid">
              <div className="modal-kv">
                <span className="modal-kv__label">Số điện thoại</span>
                <strong className="modal-kv__value mono">{selectedUser.phone}</strong>
              </div>
              <div className="modal-kv">
                <span className="modal-kv__label">Trạng thái</span>
                <StatusBadge tone={getAccountStatusMeta(selectedUser.status).tone}>
                  {getAccountStatusMeta(selectedUser.status).label}
                </StatusBadge>
              </div>
              <div className="modal-kv">
                <span className="modal-kv__label">Email</span>
                <strong className="modal-kv__value" style={{ fontSize: "0.86rem" }}>
                  {selectedUser.email ?? "Chưa cập nhật"}
                </strong>
              </div>
              <div className="modal-kv">
                <span className="modal-kv__label">Đăng nhập gần nhất</span>
                <strong className="modal-kv__value mono" style={{ fontSize: "0.84rem" }}>
                  {formatDateTime(selectedUser.last_login_at)}
                </strong>
              </div>
              <div className="modal-kv">
                <span className="modal-kv__label">Phương tiện</span>
                <strong className="modal-kv__value mono">
                  {selectedUser.vehicle_plate
                    ? `${selectedUser.vehicle_plate} (${getVehicleTypeLabel(selectedUser.vehicle_type ?? "car")})`
                    : "Chưa đăng ký"}
                </strong>
              </div>
              <div className="modal-kv">
                <span className="modal-kv__label">Khuôn mặt</span>
                <StatusBadge tone={selectedUser.face_verified ? "ok" : "neutral"}>
                  {selectedUser.face_verified ? "Đã xác thực" : "Chưa xác thực"}
                </StatusBadge>
              </div>
            </div>

            {!isSelectedSelf && selectedUser.role !== "admin" && (
              <form className="locked-field" style={{ display: "grid", gap: "0.65rem" }} onSubmit={handleResetPassword}>
                <strong style={{ fontSize: "0.88rem" }}>
                  <KeyRound size={14} style={{ verticalAlign: "-2px", marginRight: "0.35rem" }} />
                  Đặt lại mật khẩu
                </strong>
                <div className="form-grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
                  <div className="field">
                    <label htmlFor="rst-pass">Mật khẩu mới</label>
                    <input
                      id="rst-pass"
                      className="input"
                      type="password"
                      required
                      minLength={8}
                      value={resetNewPass}
                      onChange={(e) => setResetNewPass(e.target.value)}
                      placeholder="Tối thiểu 8 ký tự"
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="rst-reason">Lý do</label>
                    <input
                      id="rst-reason"
                      className="input"
                      required
                      minLength={3}
                      value={resetReason}
                      onChange={(e) => setResetReason(e.target.value)}
                    />
                  </div>
                </div>
                <button className="btn btn--cta btn--sm" type="submit" style={{ justifySelf: "end" }}>
                  Cập nhật mật khẩu
                </button>
              </form>
            )}
          </>
        )}
      </DetailModal>

      {/* POP-UP: THÊM NHÂN VIÊN TRỰC CỔNG */}
      <DetailModal open={addOpOpen} title="Thêm nhân viên trực cổng" onClose={() => setAddOpOpen(false)} size="sm">
        <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleCreateOperator}>
          <div className="field">
            <label htmlFor="op-phone">Số điện thoại</label>
            <input
              id="op-phone"
              className="input mono"
              required
              minLength={8}
              value={opPhone}
              onChange={(e) => setOpPhone(e.target.value)}
              placeholder="VD: 0900000010"
            />
          </div>
          <div className="field">
            <label htmlFor="op-name">Họ và tên</label>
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
            <label htmlFor="op-pass">Mật khẩu ban đầu</label>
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
            <UserPlus size={15} /> Tạo tài khoản nhân viên
          </button>
        </form>
      </DetailModal>
    </>
  );
}

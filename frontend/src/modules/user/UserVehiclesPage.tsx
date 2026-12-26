import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import {
  Bell,
  CarFront,
  Check,
  KeyRound,
  Lock,
  RefreshCw,
  Save,
  Send,
  ShieldCheck,
  ShieldOff,
  Upload,
  UserCheck,
} from "lucide-react";
import {
  ApiError,
  changeMyPassword,
  createPlateChangeRequest,
  fetchMyBiometrics,
  fetchMyPlateChanges,
  fetchMyProfile,
  fetchMyVehicle,
  fetchNotifications,
  grantFaceConsent,
  markNotificationRead,
  registerMyVehicle,
  updateMyProfile,
  uploadFaceImage,
  withdrawFaceConsent,
} from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import type {
  FaceStatusResponse,
  NotificationResponse,
  PlateChangeResponse,
  ProfileResponse,
  VehicleResponse,
} from "../../types/api";
import {
  getApprovalStatusMeta,
  getNotificationCategoryLabel,
  getVehicleTypeLabel,
} from "../../utils/labels";

export function UserVehiclesPage() {
  const { token, account, clearSession } = useAuth();
  const toast = useToast();

  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [vehicle, setVehicle] = useState<VehicleResponse | null>(null);
  const [requests, setRequests] = useState<PlateChangeResponse[]>([]);
  const [biometrics, setBiometrics] = useState<FaceStatusResponse | null>(null);
  const [notifications, setNotifications] = useState<NotificationResponse[]>([]);

  const [fullNameInput, setFullNameInput] = useState("");
  const [addressInput, setAddressInput] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [uploadingFace, setUploadingFace] = useState(false);

  const [plateNumber, setPlateNumber] = useState("");
  const [vehicleType, setVehicleType] = useState<"car" | "motorbike">("car");
  const [brand, setBrand] = useState("");
  const [model, setModel] = useState("");

  const [newPlate, setNewPlate] = useState("");
  const [newType, setNewType] = useState<"car" | "motorbike">("car");
  const [reason, setReason] = useState("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [prof, veh, reqs, bio, notifs] = await Promise.all([
        fetchMyProfile(token),
        fetchMyVehicle(token).catch((err) => {
          if (err instanceof ApiError && err.status === 404) return null;
          throw err;
        }),
        fetchMyPlateChanges(token),
        fetchMyBiometrics(token),
        fetchNotifications(token),
      ]);
      setProfile(prof);
      setFullNameInput(prof.full_name);
      setAddressInput(prof.address ?? "");
      setVehicle(veh);
      setRequests(reqs);
      setBiometrics(bio);
      setNotifications(notifs);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tải thông tin tài khoản.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setNotice(null);
    setError(null);
    try {
      const updated = await updateMyProfile(token, {
        full_name: fullNameInput,
        address: addressInput,
      });
      setProfile(updated);
      toast.success("Đã cập nhật thông tin cá nhân.");
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể cập nhật thông tin.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setNotice(null);
    setError(null);
    try {
      await changeMyPassword(token, {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      toast.success("Đổi mật khẩu thành công. Vui lòng đăng nhập lại.");
      clearSession();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể đổi mật khẩu.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleConsentAction = async (action: "grant" | "withdraw") => {
    if (!token) return;
    setNotice(null);
    setError(null);
    try {
      if (action === "grant") {
        await grantFaceConsent(token, {
          consent_version: "v1.0",
          purpose: "Nhận diện khuôn mặt hỗ trợ xác thực tại cổng",
        });
        toast.success("Đã bật nhận diện khuôn mặt tại cổng.");
      } else {
        await withdrawFaceConsent(token, {
          consent_version: "v1.0",
          purpose: "Khách hàng hủy đồng ý nhận diện khuôn mặt",
        });
        toast.info("Đã tắt nhận diện khuôn mặt và đưa dữ liệu vào hàng đợi xóa.");
      }
      await loadData();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể cập nhật cài đặt khuôn mặt.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleFaceFileUpload = (e: ChangeEvent<HTMLInputElement>) => {
    if (!token) return;
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      toast.error("Chỉ hỗ trợ ảnh định dạng JPG, PNG hoặc WEBP.");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      toast.error("Dung lượng ảnh khuôn mặt tối đa 5 MB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = async () => {
      if (typeof reader.result !== "string") return;
      setUploadingFace(true);
      try {
        await uploadFaceImage(token, {
          face_image_base64: reader.result,
          capture_source: "upload",
        });
        toast.success("Đã cập nhật mẫu khuôn mặt mới.");
        await loadData();
      } catch (err) {
        toast.error(err instanceof ApiError ? err.detail : "Không thể tải ảnh khuôn mặt.");
      } finally {
        setUploadingFace(false);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleRegisterVehicle = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      await registerMyVehicle(token, {
        plate_number: plateNumber,
        vehicle_type: vehicleType,
        brand: brand.trim() || null,
        model: model.trim() || null,
      });
      setPlateNumber("");
      setBrand("");
      setModel("");
      toast.success("Đã đăng ký phương tiện thành công.");
      await loadData();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể đăng ký xe.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handlePlateChange = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !vehicle) return;
    setError(null);
    setNotice(null);
    try {
      await createPlateChangeRequest(token, {
        vehicle_id: vehicle.id,
        new_plate_number: newPlate,
        new_vehicle_type: newType,
        reason,
      });
      setNewPlate("");
      setReason("");
      const msg = "Đã gửi yêu cầu đổi biển số. Quản trị viên sẽ kiểm tra và duyệt sớm.";
      setNotice(msg);
      toast.success(msg);
      await loadData();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể gửi yêu cầu đổi biển số.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleMarkRead = async (notifId: number) => {
    if (!token) return;
    try {
      await markNotificationRead(token, notifId);
      setNotifications((prev) => prev.map((n) => (n.id === notifId ? { ...n, is_read: 1 } : n)));
    } catch {
      // ignore
    }
  };

  const unreadCount = notifications.filter((n) => n.is_read === 0).length;

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}
      {notice && <div className="alert alert--ok">{notice}</div>}

      {/* THÔNG TIN CÁ NHÂN & KHUÔN MẶT */}
      <section className="split-grid">
        <article className="card">
          <div className="card__header">
            <div>
              <h2>Thông tin cá nhân</h2>
              <p className="muted">
                SĐT đăng nhập: <strong className="mono">{account?.phone ?? "—"}</strong>
                {profile ? ` · ${profile.full_name}` : ""}
              </p>
            </div>
            <StatusBadge tone="ok">
              <UserCheck size={13} /> Hoạt động
            </StatusBadge>
          </div>
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleSaveProfile}>
            <div className="field">
              <label htmlFor="prof-fullname">Họ và tên</label>
              <input
                id="prof-fullname"
                className="input"
                value={fullNameInput}
                onChange={(e) => setFullNameInput(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="prof-address">Địa chỉ</label>
              <input
                id="prof-address"
                className="input"
                value={addressInput}
                onChange={(e) => setAddressInput(e.target.value)}
                placeholder="Số nhà, phường/xã, quận/huyện..."
              />
            </div>
            <button type="submit" className="btn">
              <Save size={15} />
              <span>Lưu thông tin</span>
            </button>
          </form>
        </article>

        <article className="card">
          <div className="card__header">
            <div>
              <h2>Nhận diện khuôn mặt tại cổng</h2>
              <p className="muted">Dùng để xác thực tự động khi xe đi ra khỏi bãi đỗ.</p>
            </div>
            <StatusBadge tone={biometrics?.has_active_consent ? "ok" : "neutral"}>
              {biometrics?.has_active_consent ? "Đang bật" : "Đang tắt"}
            </StatusBadge>
          </div>
          <p className="muted" style={{ marginBottom: "0.9rem" }}>
            Trạng thái mẫu khuôn mặt:{" "}
            <strong>{biometrics?.profile?.status === "active" ? "Đã đăng ký" : "Chưa đăng ký"}</strong>
          </p>
          <div className="hero-actions">
            {!biometrics?.has_active_consent ? (
              <button type="button" className="btn btn--sm" onClick={() => void handleConsentAction("grant")}>
                <ShieldCheck size={15} />
                <span>Đồng ý &amp; Bật nhận diện</span>
              </button>
            ) : (
              <>
                <label className="btn btn--sm" style={{ cursor: uploadingFace ? "wait" : "pointer" }}>
                  <Upload size={15} />
                  <span>{uploadingFace ? "Đang lưu ảnh..." : "Cập nhật ảnh khuôn mặt"}</span>
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    style={{ display: "none" }}
                    disabled={uploadingFace}
                    onChange={handleFaceFileUpload}
                  />
                </label>
                <button
                  type="button"
                  className="btn btn--secondary btn--sm"
                  onClick={() => void handleConsentAction("withdraw")}
                >
                  <ShieldOff size={15} />
                  <span>Tắt &amp; Xóa dữ liệu mặt</span>
                </button>
              </>
            )}
          </div>
        </article>
      </section>

      {/* PHƯƠNG TIỆN DUY NHẤT */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Phương tiện của tôi (1 xe duy nhất)</h2>
            <p className="muted">Mỗi tài khoản khách hàng sử dụng 1 phương tiện chính.</p>
          </div>
          <StatusBadge tone={vehicle ? "ok" : "warn"}>{vehicle ? "Đã đăng ký xe" : "Chưa có xe"}</StatusBadge>
        </div>

        {loading ? (
          <TableSkeleton rows={2} />
        ) : vehicle ? (
          <div style={{ display: "grid", gap: "1rem" }}>
            <div
              className="alert alert--info"
              style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}
            >
              <span>Mỗi tài khoản chỉ gắn 1 biển số đang hoạt động.</span>
              <button type="button" className="btn btn--secondary btn--sm" disabled>
                <Lock size={14} />
                <span>Tối đa 1 phương tiện</span>
              </button>
            </div>

            <div className="split-grid">
              <div className="metric-card" style={{ alignContent: "start" }}>
                <div className="metric-card__head">
                  <span className="metric-card__label">Biển số đang sử dụng</span>
                  <span className="metric-card__icon">
                    <CarFront size={18} />
                  </span>
                </div>
                <strong className="metric-card__value mono">{vehicle.plate_number}</strong>
                <span className="metric-card__hint">
                  {getVehicleTypeLabel(vehicle.vehicle_type)}
                  {[vehicle.brand, vehicle.model].filter(Boolean).length > 0
                    ? ` · ${[vehicle.brand, vehicle.model].filter(Boolean).join(" ")}`
                    : ""}
                </span>
              </div>

              <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handlePlateChange}>
                <h3>Yêu cầu đổi biển số xe</h3>
                <div className="field">
                  <label htmlFor="new-plate">Biển số mới</label>
                  <input
                    id="new-plate"
                    className="input mono"
                    required
                    minLength={4}
                    value={newPlate}
                    onChange={(e) => setNewPlate(e.target.value)}
                    placeholder="Ví dụ: 51G-999.88"
                  />
                </div>
                <div className="field">
                  <label htmlFor="new-type">Loại xe mới</label>
                  <select
                    id="new-type"
                    className="select"
                    value={newType}
                    onChange={(e) => setNewType(e.target.value as "car" | "motorbike")}
                  >
                    <option value="car">Ô tô</option>
                    <option value="motorbike">Xe máy</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="pc-reason">Lý do đổi biển</label>
                  <input
                    id="pc-reason"
                    className="input"
                    required
                    minLength={3}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="Đổi xe mới / Sang tên biển mới"
                  />
                </div>
                <button className="btn" type="submit">
                  <Send size={15} />
                  <span>Gửi yêu cầu đổi biển</span>
                </button>
              </form>
            </div>
          </div>
        ) : (
          <form className="form-grid" onSubmit={handleRegisterVehicle}>
            <div className="field">
              <label htmlFor="reg-plate">Biển số xe</label>
              <input
                id="reg-plate"
                className="input mono"
                required
                minLength={4}
                value={plateNumber}
                onChange={(e) => setPlateNumber(e.target.value)}
                placeholder="Ví dụ: 51A-123.45"
              />
            </div>
            <div className="field">
              <label htmlFor="reg-type">Loại xe</label>
              <select
                id="reg-type"
                className="select"
                value={vehicleType}
                onChange={(e) => setVehicleType(e.target.value as "car" | "motorbike")}
              >
                <option value="car">Ô tô</option>
                <option value="motorbike">Xe máy</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="reg-brand">Hãng xe</label>
              <input id="reg-brand" className="input" value={brand} onChange={(e) => setBrand(e.target.value)} placeholder="Toyota / Honda" />
            </div>
            <div className="field">
              <label htmlFor="reg-model">Dòng xe</label>
              <input id="reg-model" className="input" value={model} onChange={(e) => setModel(e.target.value)} placeholder="Vios / Vision" />
            </div>
            <button className="btn btn--cta" type="submit">
              <CarFront size={16} />
              <span>Đăng ký xe</span>
            </button>
          </form>
        )}
      </section>

      {/* ĐỔI MẬT KHẨU */}
      <details className="collapsible">
        <summary>
          <span style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem" }}>
            <KeyRound size={16} />
            <span>Đổi mật khẩu đăng nhập</span>
          </span>
        </summary>
        <div className="collapsible__body">
          <form className="form-grid" onSubmit={handleChangePassword}>
            <div className="field">
              <label htmlFor="pw-current">Mật khẩu hiện tại</label>
              <input
                id="pw-current"
                className="input"
                type="password"
                required
                minLength={8}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="pw-new">Mật khẩu mới</label>
              <input
                id="pw-new"
                className="input"
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </div>
            <button className="btn" type="submit">
              <KeyRound size={15} />
              <span>Cập nhật mật khẩu</span>
            </button>
          </form>
        </div>
      </details>

      {/* LỊCH SỬ ĐỔI BIỂN SỐ & THÔNG BÁO */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Thông báo ({unreadCount} mới) &amp; Đổi biển số ({requests.length})</h2>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadData()}>
            <RefreshCw size={14} />
            <span>Làm mới</span>
          </button>
        </div>

        {notifications.length > 0 && (
          <div className="table-scroll" style={{ marginBottom: "1rem" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Mục</th>
                  <th>Tiêu đề</th>
                  <th>Nội dung</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {notifications.slice(0, 10).map((n) => (
                  <tr key={n.id}>
                    <td>{getNotificationCategoryLabel(n.category)}</td>
                    <td><strong>{n.title}</strong></td>
                    <td style={{ whiteSpace: "normal", minWidth: "180px" }}>{n.message}</td>
                    <td>
                      <StatusBadge tone={n.is_read ? "neutral" : "info"}>{n.is_read ? "Đã đọc" : "Mới"}</StatusBadge>
                    </td>
                    <td>
                      {n.is_read === 0 && (
                        <button type="button" className="btn btn--ghost btn--sm" onClick={() => void handleMarkRead(n.id)}>
                          <Check size={14} />
                          <span>Đã xem</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {requests.length === 0 && notifications.length === 0 ? (
          <EmptyState
            icon={<Bell size={22} />}
            title="Chưa có thông báo hoặc yêu cầu đổi biển"
            description="Các cập nhật đặt chỗ, thanh toán và duyệt đổi biển số sẽ hiển thị tại đây."
          />
        ) : (
          requests.length > 0 && (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Biển cũ</th>
                    <th>Biển mới</th>
                    <th>Loại xe mới</th>
                    <th>Lý do</th>
                    <th>Trạng thái</th>
                    <th>Phản hồi quản trị</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => {
                    const meta = getApprovalStatusMeta(r.status);
                    return (
                      <tr key={r.id}>
                        <td className="mono">{r.old_plate_number}</td>
                        <td className="mono"><strong>{r.new_plate_number}</strong></td>
                        <td>{getVehicleTypeLabel(r.new_vehicle_type)}</td>
                        <td>{r.reason}</td>
                        <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                        <td>{r.review_note ?? "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )
        )}
      </section>
    </>
  );
}

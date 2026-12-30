import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  DatabaseBackup,
  Download,
  Loader2,
  Plus,
  RefreshCw,
} from "lucide-react";
import {
  adminClaimWalkInVehicle,
  adminCreateCamera,
  adminCreateDevice,
  adminDownloadReport,
  adminGetPaymentDetail,
  adminListAuditLogs,
  adminListCameras,
  adminListDeletionQueue,
  adminListDevices,
  adminListIncidents,
  adminListPayments,
  adminListPlateChanges,
  adminListSqliteBackups,
  adminListUsersDetailed,
  adminResolveIncident,
  adminReviewPlateChange,
  adminReviewRefund,
  adminTriggerSqliteBackup,
  adminUpdateCamera,
  ApiError,
  fetchSystemHealth,
  type AdminExportKind,
} from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import type {
  AdminDetailedUserResponse,
  AuditLogResponse,
  CameraResponse,
  DeviceResponse,
  FileDeletionQueueResponse,
  IncidentResponse,
  PaymentDetailResponse,
  PaymentResponse,
  PlateChangeResponse,
  SqliteBackupResponse,
} from "../../types/api";
import type { SystemHealthResponse } from "../../types/health";
import {
  formatDateTime,
  formatVnd,
  getApprovalStatusMeta,
  getDeletionStatusMeta,
  getDeviceStatusMeta,
  getDeviceTypeLabel,
  getLaneLabel,
  getPaymentMethodLabel,
  getPaymentStatusMeta,
  getRoleLabel,
  getVehicleTypeLabel,
} from "../../utils/labels";

const EXPORT_ITEMS: { kind: AdminExportKind; title: string; desc: string }[] = [
  { kind: "users", title: "Người dùng & Phương tiện", desc: "Tài khoản, họ tên, 1 xe đăng ký và trạng thái khuôn mặt" },
  { kind: "sessions", title: "Lịch sử gửi xe", desc: "Lượt vào/ra, ô đỗ, loại vé, thời lượng và tổng phí" },
  { kind: "payments", title: "Thanh toán & Hoàn tiền", desc: "Hóa đơn VietQR, giao dịch ngân hàng và hoàn tiền" },
  { kind: "bookings", title: "Danh sách đặt chỗ", desc: "Mã đặt chỗ, khung giờ, hạn giữ chỗ và trạng thái" },
  { kind: "gate-events", title: "Sự kiện cổng vào / ra", desc: "Nhật ký cảm biến, nhận diện biển số và lệnh mở barie" },
  { kind: "incidents", title: "Sự cố vận hành cổng", desc: "Cảnh báo từ nhân viên trực cổng và kết quả xử lý" },
  { kind: "audit-logs", title: "Nhật ký kiểm soát", desc: "Toàn bộ lịch sử thao tác nhạy cảm (chỉ ghi thêm, không chỉnh sửa)" },
];

export function AdminSystemPage() {
  const { token } = useAuth();
  const toast = useToast();

  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [devices, setDevices] = useState<DeviceResponse[]>([]);
  const [cameras, setCameras] = useState<CameraResponse[]>([]);
  const [payments, setPayments] = useState<PaymentResponse[]>([]);
  const [incidents, setIncidents] = useState<IncidentResponse[]>([]);
  const [backups, setBackups] = useState<SqliteBackupResponse[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<PaymentDetailResponse | null>(null);
  const [queue, setQueue] = useState<FileDeletionQueueResponse[]>([]);
  const [plateChanges, setPlateChanges] = useState<PlateChangeResponse[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogResponse[]>([]);
  const [users, setUsers] = useState<AdminDetailedUserResponse[]>([]);

  const [claimVehId, setClaimVehId] = useState("");
  const [claimAccId, setClaimAccId] = useState("");
  const [claimReason, setClaimReason] = useState("");

  const [downloading, setDownloading] = useState<AdminExportKind | null>(null);
  const [backupBusy, setBackupBusy] = useState(false);
  const [subTab, setSubTab] = useState<"incidents" | "plates" | "devices" | "refunds" | "exports" | "cleanup">("incidents");

  const [resolvingCode, setResolvingCode] = useState<string | null>(null);
  const [resolveNote, setResolveNote] = useState("");

  const [devCode, setDevCode] = useState("");
  const [devName, setDevName] = useState("");
  const [devType, setDevType] = useState<"camera" | "barrier" | "loop_sensor" | "edge_node">("camera");
  const [devLane, setDevLane] = useState<"in" | "out" | "both" | "none">("in");

  const [camDeviceId, setCamDeviceId] = useState("");
  const [camStreamUrl, setCamStreamUrl] = useState("rtsp://127.0.0.1:8554/gate-in");
  const [camResolution, setCamResolution] = useState("1280x720");
  const [camFps, setCamFps] = useState("15");
  const [camAiEnabled, setCamAiEnabled] = useState<0 | 1>(1);
  const [camConfidence, setCamConfidence] = useState("0.85");
  const [editingCameraId, setEditingCameraId] = useState<number | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [h, d, c, p, q, incs, baks, pcs, logs, usrs] = await Promise.all([
        fetchSystemHealth().catch(() => null),
        adminListDevices(token),
        adminListCameras(token),
        adminListPayments(token),
        adminListDeletionQueue(token),
        adminListIncidents(token, "all"),
        adminListSqliteBackups(token),
        adminListPlateChanges(token),
        adminListAuditLogs(token),
        adminListUsersDetailed(token),
      ]);
      setHealth(h);
      setDevices(d);
      setCameras(c);
      setPayments(p);
      setQueue(q);
      setIncidents(incs);
      setBackups(baks);
      setPlateChanges(pcs);
      setAuditLogs(logs);
      setUsers(usrs);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tải dữ liệu hệ thống.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleDownload = async (kind: AdminExportKind) => {
    if (!token) return;
    setError(null);
    setNotice(null);
    setDownloading(kind);
    try {
      const fname = await adminDownloadReport(token, kind);
      const msg = `Đã xuất và tải về tệp báo cáo: ${fname}`;
      setNotice(msg);
      toast.success(msg);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể tải báo cáo.";
      setError(msg);
      toast.error(msg);
    } finally {
      setDownloading(null);
    }
  };

  const handleTriggerBackup = async () => {
    if (!token) return;
    setError(null);
    setNotice(null);
    setBackupBusy(true);
    try {
      const res = await adminTriggerSqliteBackup(token);
      const msg = `Đã sao lưu cơ sở dữ liệu thành công: ${res.filename} (${Math.round(res.size_bytes / 1024)} KB — toàn vẹn OK).`;
      setNotice(msg);
      toast.success(msg);
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể thực hiện sao lưu cơ sở dữ liệu.";
      setError(msg);
      toast.error(msg);
    } finally {
      setBackupBusy(false);
    }
  };

  const handleResolveIncidentSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !resolvingCode) return;
    setError(null);
    setNotice(null);
    try {
      await adminResolveIncident(token, resolvingCode, resolveNote);
      const msg = `Đã đánh dấu xử lý xong sự cố ${resolvingCode}.`;
      setNotice(msg);
      toast.success(msg);
      setResolvingCode(null);
      setResolveNote("");
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể cập nhật sự cố.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleCreateDevice = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      const d = await adminCreateDevice(token, {
        device_code: devCode,
        name: devName,
        device_type: devType,
        lane_direction: devLane,
      });
      setDevCode("");
      setDevName("");
      setNotice(`Đã thêm thiết bị ${d.name} (${d.device_code}).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể thêm thiết bị.");
    }
  };

  const handleSaveCamera = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      if (editingCameraId !== null) {
        await adminUpdateCamera(token, editingCameraId, {
          stream_url: camStreamUrl,
          resolution: camResolution,
          fps: Number(camFps),
          ai_enabled: camAiEnabled,
          confidence_threshold: Number(camConfidence),
        });
        setNotice("Đã cập nhật cấu hình Camera AI.");
        setEditingCameraId(null);
      } else {
        await adminCreateCamera(token, {
          device_id: Number(camDeviceId),
          stream_url: camStreamUrl,
          resolution: camResolution,
          fps: Number(camFps),
          ai_enabled: camAiEnabled,
          confidence_threshold: Number(camConfidence),
        });
        setNotice("Đã thêm cấu hình Camera AI.");
        setCamDeviceId("");
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể lưu cấu hình Camera.");
    }
  };

  const handleStartEditCamera = (cam: CameraResponse) => {
    setEditingCameraId(cam.id);
    setCamDeviceId(String(cam.device_id));
    setCamStreamUrl(cam.stream_url);
    setCamResolution(cam.resolution);
    setCamFps(String(cam.fps));
    setCamAiEnabled(cam.ai_enabled === 1 ? 1 : 0);
    setCamConfidence(String(cam.confidence_threshold));
  };

  const handleInspectPayment = async (paymentId: number) => {
    if (!token) return;
    setError(null);
    try {
      const detail = await adminGetPaymentDetail(token, paymentId);
      setSelectedDetail(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể xem chi tiết hóa đơn.");
    }
  };

  const handleReviewRefund = async (refundId: number, approve: boolean) => {
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      await adminReviewRefund(
        token,
        refundId,
        approve,
        approve ? "Quản trị viên phê duyệt hoàn tiền" : "Từ chối yêu cầu hoàn tiền",
      );
      setNotice(approve ? "Đã duyệt hoàn tiền thành công." : "Đã từ chối yêu cầu hoàn tiền.");
      if (selectedDetail) {
        await handleInspectPayment(selectedDetail.payment.id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể xử lý hoàn tiền.");
    }
  };

  const handleReviewPlateChange = async (reqId: number, decision: "approved" | "rejected") => {
    if (!token) return;
    try {
      await adminReviewPlateChange(
        token,
        reqId,
        decision,
        decision === "approved" ? "Quản trị viên duyệt đổi biển số" : "Từ chối do thông tin chưa khớp",
      );
      toast.success(decision === "approved" ? "Đã duyệt đổi biển số." : "Đã từ chối yêu cầu.");
      await loadAll();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể xử lý yêu cầu.");
    }
  };

  const handleClaimWalkIn = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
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
      toast.success(`Đã gắn xe ${v.plate_number} vào tài khoản #${v.account_id}.`);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể gắn xe khách vãng lai.");
    }
  };

  const getDeviceName = (deviceId: number) =>
    devices.find((d) => d.id === deviceId)?.name ?? `Thiết bị #${deviceId}`;

  const openIncidentCount = incidents.filter((i) => i.status === "open").length;
  const pendingPlateCount = plateChanges.filter((p) => p.status === "pending").length;

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}
      {notice && <div className="alert alert--info">{notice}</div>}

      <section className="card" style={{ padding: "0.75rem 1rem" }}>
        <div className="admin-subtabs" role="tablist" aria-label="Công cụ quản trị nâng cao">
          {[
            { id: "incidents", label: `Sự cố cổng (${openIncidentCount})` },
            { id: "plates", label: `Đổi biển & Xe vãng lai (${pendingPlateCount})` },
            { id: "devices", label: `Thiết bị & Camera (${devices.length})` },
            { id: "refunds", label: `Hoàn tiền (${payments.length})` },
            { id: "exports", label: "Báo cáo & Sao lưu" },
            { id: "cleanup", label: `Xóa 7 ngày & Nhật ký (${queue.length})` },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={`btn btn--sm ${subTab === tab.id ? "btn--cta" : "btn--secondary"}`}
              onClick={() => setSubTab(tab.id as typeof subTab)}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </section>

      {subTab === "plates" && (
        <section className="split-grid">
          <article className="card">
            <h2>Duyệt đổi biển số ({plateChanges.length})</h2>
            {plateChanges.length === 0 ? (
              <p className="muted">Chưa có yêu cầu đổi biển số.</p>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Biển số cũ → mới</th>
                      <th>Loại xe</th>
                      <th>Trạng thái</th>
                      <th>Xử lý</th>
                    </tr>
                  </thead>
                  <tbody>
                    {plateChanges.map((req) => {
                      const meta = getApprovalStatusMeta(req.status);
                      return (
                        <tr key={req.id}>
                          <td className="mono">{req.old_plate_number} → <strong>{req.new_plate_number}</strong></td>
                          <td>{getVehicleTypeLabel(req.new_vehicle_type)}</td>
                          <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                          <td>
                            {req.status === "pending" && (
                              <div className="filter-row">
                                <button type="button" className="btn btn--sm" onClick={() => void handleReviewPlateChange(req.id, "approved")}>Duyệt</button>
                                <button type="button" className="btn btn--secondary btn--sm" onClick={() => void handleReviewPlateChange(req.id, "rejected")}>Từ chối</button>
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
          </article>

          <article className="card">
            <h2>Nhận xe khách vãng lai</h2>
            <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleClaimWalkIn}>
              <div className="field">
                <label htmlFor="cl-vid">Mã xe vãng lai</label>
                <input id="cl-vid" className="input mono" type="number" min={1} required value={claimVehId} onChange={(e) => setClaimVehId(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="cl-aid">Tài khoản khách hàng</label>
                <select id="cl-aid" className="select" required value={claimAccId} onChange={(e) => setClaimAccId(e.target.value)}>
                  <option value="">-- Chọn khách hàng --</option>
                  {users.filter((u) => u.role === "user").map((u) => (
                    <option key={u.id} value={u.id}>{u.full_name || u.phone} ({u.phone})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="cl-reason">Ghi chú xác minh</label>
                <input id="cl-reason" className="input" required minLength={3} value={claimReason} onChange={(e) => setClaimReason(e.target.value)} placeholder="Đã đối chiếu giấy tờ xe" />
              </div>
              <button className="btn btn--cta" type="submit">Xác nhận gắn xe</button>
            </form>
          </article>
        </section>
      )}

      {subTab === "exports" && (
        <>
          {/* =========================================================
              TRUNG TÂM XUẤT TOÀN BỘ BÁO CÁO CSV / ZIP
              ========================================================= */}
          <section className="card" style={{ display: "grid", gap: "1rem" }}>
        <div className="card__header" style={{ marginBottom: 0 }}>
          <div>
            <h2>Trung tâm Xuất Báo cáo CSV &amp; ZIP</h2>
            <p className="muted">
              Chỉ Quản trị viên có quyền tải dữ liệu. Toàn bộ tệp CSV dùng mã hóa UTF-8 BOM mở chuẩn tiếng Việt trong Excel.
            </p>
          </div>
          <button
            type="button"
            className="btn btn--cta"
            disabled={downloading !== null}
            onClick={() => void handleDownload("all.zip")}
          >
            {downloading === "all.zip" ? <Loader2 size={16} className="spinner" /> : <Archive size={16} />}
            <span>{downloading === "all.zip" ? "Đang tạo gói ZIP..." : "Tải toàn bộ gói báo cáo (.ZIP)"}</span>
          </button>
        </div>

        <div className="export-grid">
          {EXPORT_ITEMS.map((item) => (
            <div key={item.kind} className="export-card">
              <div>
                <strong>{item.title}</strong>
                <p className="muted" style={{ margin: "0.25rem 0 0", fontSize: "0.82rem" }}>
                  {item.desc}
                </p>
              </div>
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                disabled={downloading !== null}
                onClick={() => void handleDownload(item.kind)}
              >
                <Download size={14} />
                <span>{downloading === item.kind ? "Đang xuất..." : `Tải ${item.kind}.csv`}</span>
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* =========================================================
          SAO LƯU SQLITE TRỰC TUYẾN & TRẠNG THÁI MÁY CHỦ
          ========================================================= */}
      <section className="card" style={{ display: "grid", gap: "0.85rem" }}>
        <div className="card__header" style={{ marginBottom: 0 }}>
          <div>
            <h2>Máy chủ bãi xe &amp; Sao lưu cơ sở dữ liệu trực tuyến</h2>
            <p className="muted">
              {health
                ? `Cơ sở dữ liệu: ${health.dependencies.sqlite.status === "connected" ? "Hoạt động ổn định" : "Cần kiểm tra"} · Kết nối điều khiển cổng: ${
                    health.dependencies.mqtt.status === "reachable" || health.dependencies.mqtt.status === "connected"
                      ? "Đã kết nối"
                      : "Chưa kết nối thiết bị cổng"
                  }`
                : "Đang kiểm tra trạng thái máy chủ..."}
            </p>
          </div>
          <div className="filter-row">
            <button
              type="button"
              className="btn btn--sm"
              disabled={backupBusy}
              onClick={() => void handleTriggerBackup()}
            >
              {backupBusy ? <Loader2 size={14} className="spinner" /> : <DatabaseBackup size={14} />}
              <span>{backupBusy ? "Đang sao lưu..." : "Sao lưu dữ liệu ngay"}</span>
            </button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadAll()}>
              <RefreshCw size={14} />
              <span>Làm mới</span>
            </button>
          </div>
        </div>

        {backups.length > 0 && (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Tên bản sao lưu</th>
                  <th>Dung lượng</th>
                  <th>Thời gian tạo</th>
                  <th>Toàn vẹn</th>
                </tr>
              </thead>
              <tbody>
                {backups.slice(0, 6).map((b) => (
                  <tr key={b.filename}>
                    <td className="mono">{b.filename}</td>
                    <td className="mono">{Math.max(1, Math.round(b.size_bytes / 1024))} KB</td>
                    <td>{formatDateTime(b.created_at)}</td>
                    <td>
                      <StatusBadge tone={b.integrity_ok ? "ok" : "error"}>
                        {b.integrity_ok ? "Toàn vẹn OK" : "Lỗi"}
                      </StatusBadge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
          </section>
        </>
      )}

      {/* =========================================================
          XỬ LÝ SỰ CỐ TỪ NHÂN VIÊN TRỰC CỔNG
          ========================================================= */}
      {subTab === "incidents" && (
      <section className="card" style={{ display: "grid", gap: "0.85rem" }}>
        <div className="card__header" style={{ marginBottom: 0 }}>
          <div>
            <h2>Cảnh báo sự cố từ Trạm trực cổng ({openIncidentCount} đang mở)</h2>
            <p className="muted">Tiếp nhận và xác nhận xử lý các sự cố được nhân viên trực cổng báo về.</p>
          </div>
        </div>

        {resolvingCode && (
          <form className="alert alert--info form-grid" onSubmit={handleResolveIncidentSubmit}>
            <div className="field" style={{ gridColumn: "1 / -1" }}>
              <label htmlFor="res-note">Ghi chú kết quả xử lý sự cố {resolvingCode}</label>
              <input
                id="res-note"
                className="input"
                required
                minLength={3}
                value={resolveNote}
                onChange={(e) => setResolveNote(e.target.value)}
                placeholder="VD: Đã kiểm tra barie và khởi động lại bộ cảm biến"
              />
            </div>
            <div className="filter-row">
              <button type="submit" className="btn btn--sm">Xác nhận đã xử lý</button>
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => setResolvingCode(null)}>
                Hủy
              </button>
            </div>
          </form>
        )}

        {incidents.length === 0 ? (
          <EmptyState
            icon={<AlertTriangle size={22} />}
            title="Hiện chưa có sự cố cổng nào"
            description="Khi nhân viên trực cổng bấm Báo sự cố, cảnh báo sẽ xuất hiện ngay tại đây để Quản trị viên xác nhận xử lý."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Mã sự cố</th>
                  <th>Thời gian</th>
                  <th>Làn</th>
                  <th>Mức độ</th>
                  <th>Nội dung sự cố</th>
                  <th>Biển số</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => (
                  <tr key={inc.incident_code}>
                    <td className="mono"><strong>{inc.incident_code}</strong></td>
                    <td>{formatDateTime(inc.reported_at)}</td>
                    <td>{getLaneLabel(inc.lane_direction)}</td>
                    <td>
                      <StatusBadge tone={inc.severity === "high" ? "error" : inc.severity === "medium" ? "warn" : "info"}>
                        {inc.severity === "high" ? "Khẩn cấp" : inc.severity === "medium" ? "Trung bình" : "Thấp"}
                      </StatusBadge>
                    </td>
                    <td style={{ whiteSpace: "normal", minWidth: "220px" }}>
                      <strong>{inc.title}</strong>
                      <div className="muted" style={{ fontSize: "0.82rem" }}>{inc.description}</div>
                      {inc.resolution_note && (
                        <div style={{ fontSize: "0.82rem", color: "var(--ok-text)" }}>
                          Đã xử lý: {inc.resolution_note}
                        </div>
                      )}
                    </td>
                    <td className="mono">{inc.plate_number ?? "—"}</td>
                    <td>
                      <StatusBadge tone={inc.status === "resolved" ? "ok" : "error"}>
                        {inc.status === "resolved" ? "Đã xử lý" : "Đang mở"}
                      </StatusBadge>
                    </td>
                    <td>
                      {inc.status === "open" ? (
                        <button
                          type="button"
                          className="btn btn--sm"
                          onClick={() => {
                            setResolvingCode(inc.incident_code);
                            setResolveNote("");
                          }}
                        >
                          <CheckCircle2 size={14} />
                          <span>Đánh dấu đã xử lý</span>
                        </button>
                      ) : (
                        <span className="muted">{formatDateTime(inc.resolved_at)}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      )}

      {/* QUẢN LÝ THIẾT BỊ & 4 CAMERA AI */}
      {subTab === "devices" && (
      <>
      <section className="split-grid">
        <article className="card">
          <h2>Thêm thiết bị cổng / Camera</h2>
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleCreateDevice}>
            <div className="field">
              <label htmlFor="dev-code">Mã thiết bị</label>
              <input id="dev-code" className="input" required value={devCode} onChange={(e) => setDevCode(e.target.value)} placeholder="VD: CAM-IN-FACE-01" />
            </div>
            <div className="field">
              <label htmlFor="dev-name">Tên thiết bị</label>
              <input id="dev-name" className="input" required value={devName} onChange={(e) => setDevName(e.target.value)} placeholder="Camera gương mặt cổng vào" />
            </div>
            <div className="field">
              <label htmlFor="dev-type">Loại thiết bị</label>
              <select id="dev-type" className="select" value={devType} onChange={(e) => setDevType(e.target.value as "camera" | "barrier" | "loop_sensor" | "edge_node")}>
                <option value="camera">Camera AI</option>
                <option value="barrier">Barie</option>
                <option value="loop_sensor">Cảm biến làn</option>
                <option value="edge_node">Bộ xử lý cổng</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="dev-lane">Hướng làn</label>
              <select id="dev-lane" className="select" value={devLane} onChange={(e) => setDevLane(e.target.value as "in" | "out" | "both" | "none")}>
                <option value="in">Cổng vào</option>
                <option value="out">Cổng ra</option>
                <option value="both">Hai chiều</option>
                <option value="none">Chung</option>
              </select>
            </div>
            <button className="btn" type="submit">
              <Plus size={15} />
              <span>Thêm thiết bị</span>
            </button>
          </form>
        </article>

        <article className="card">
          <h2>Thiết bị đang hoạt động ({devices.length})</h2>
          {loading ? (
            <TableSkeleton rows={4} />
          ) : devices.length === 0 ? (
            <p className="muted">Chưa có thiết bị nào.</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Tên thiết bị</th>
                    <th>Loại</th>
                    <th>Làn</th>
                    <th>Trạng thái</th>
                  </tr>
                </thead>
                <tbody>
                  {devices.map((d) => {
                    const meta = getDeviceStatusMeta(d.status);
                    return (
                      <tr key={d.id}>
                        <td><strong>{d.name}</strong> <span className="muted mono">({d.device_code})</span></td>
                        <td>{getDeviceTypeLabel(d.device_type)}</td>
                        <td>{getLaneLabel(d.lane_direction)}</td>
                        <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </article>
      </section>

      <section className="split-grid">
        <article className="card">
          <div className="card__header">
            <h2>{editingCameraId !== null ? "Cập nhật Camera AI" : "Cấu hình Camera AI"}</h2>
            {editingCameraId !== null && (
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => setEditingCameraId(null)}>
                Hủy sửa
              </button>
            )}
          </div>
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleSaveCamera}>
            {editingCameraId === null && (
              <div className="field">
                <label htmlFor="cam-dev">Chọn thiết bị Camera</label>
                <select id="cam-dev" className="select" required value={camDeviceId} onChange={(e) => setCamDeviceId(e.target.value)}>
                  <option value="">-- Chọn camera --</option>
                  {devices
                    .filter((d) => d.device_type === "camera")
                    .map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name} ({getLaneLabel(d.lane_direction)})
                      </option>
                    ))}
                </select>
              </div>
            )}
            <div className="field">
              <label htmlFor="cam-url">Đường dẫn hình ảnh (RTSP / HTTP)</label>
              <input id="cam-url" className="input" required value={camStreamUrl} onChange={(e) => setCamStreamUrl(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="cam-res">Độ phân giải</label>
              <input id="cam-res" className="input" required value={camResolution} onChange={(e) => setCamResolution(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="cam-fps">Khung hình/giây (FPS)</label>
              <input id="cam-fps" className="input" type="number" min={1} max={60} required value={camFps} onChange={(e) => setCamFps(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="cam-ai">Nhận diện AI</label>
              <select id="cam-ai" className="select" value={camAiEnabled} onChange={(e) => setCamAiEnabled(Number(e.target.value) as 0 | 1)}>
                <option value={1}>Đang bật</option>
                <option value={0}>Đang tắt</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="cam-conf">Ngưỡng độ chính xác (0.0 – 1.0)</label>
              <input id="cam-conf" className="input" type="number" step="0.05" min={0} max={1} required value={camConfidence} onChange={(e) => setCamConfidence(e.target.value)} />
            </div>
            <button className="btn" type="submit">
              {editingCameraId !== null ? "Lưu thay đổi Camera" : "Thêm cấu hình Camera"}
            </button>
          </form>
        </article>

        <article className="card">
          <h2>Danh sách Camera AI ({cameras.length})</h2>
          {cameras.length === 0 ? (
            <p className="muted">Chưa có camera nào được cấu hình.</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Camera</th>
                    <th>Độ phân giải</th>
                    <th>Nhận diện AI</th>
                    <th>Thao tác</th>
                  </tr>
                </thead>
                <tbody>
                  {cameras.map((cam) => (
                    <tr key={cam.id}>
                      <td><strong>{getDeviceName(cam.device_id)}</strong></td>
                      <td className="mono">{cam.resolution} · {cam.fps}fps</td>
                      <td>
                        <StatusBadge tone={cam.ai_enabled === 1 ? "ok" : "neutral"}>
                          {cam.ai_enabled === 1 ? `Bật (${Math.round(cam.confidence_threshold * 100)}%)` : "Tắt"}
                        </StatusBadge>
                      </td>
                      <td>
                        <button type="button" className="btn btn--secondary btn--sm" onClick={() => handleStartEditCamera(cam)}>
                          Chỉnh sửa
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </article>
      </section>
      </>
      )}

      {/* ĐỐI SOÁT HÓA ĐƠN & HOÀN TIỀN */}
      {subTab === "refunds" && (
      <section className="card">
        <h2>Đối soát hóa đơn &amp; Hoàn tiền ({payments.length})</h2>
        {payments.length === 0 ? (
          <p className="muted">Chưa có hóa đơn thanh toán nào.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Mã hóa đơn</th>
                  <th>Số tiền</th>
                  <th>Phương thức</th>
                  <th>Trạng thái</th>
                  <th>Chi tiết</th>
                </tr>
              </thead>
              <tbody>
                {payments.map((p) => {
                  const meta = getPaymentStatusMeta(p.status);
                  return (
                    <tr key={p.id}>
                      <td className="mono"><strong>{p.payment_code}</strong></td>
                      <td className="mono">{formatVnd(p.amount_vnd)}</td>
                      <td>{getPaymentMethodLabel(p.method)}</td>
                      <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                      <td>
                        <button type="button" className="btn btn--secondary btn--sm" onClick={() => void handleInspectPayment(p.id)}>
                          Xem đối soát
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {selectedDetail && (
          <div className="alert" style={{ marginTop: "1rem" }}>
            <strong>Chi tiết hóa đơn {selectedDetail.payment.payment_code}:</strong>{" "}
            {selectedDetail.transactions.length} giao dịch ngân hàng, {selectedDetail.refunds.length} yêu cầu hoàn tiền.
            {selectedDetail.refunds.map((rf) => {
              const rfMeta = getApprovalStatusMeta(rf.status);
              return (
                <div key={rf.id} style={{ marginTop: "0.5rem", display: "flex", gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}>
                  <span className="mono">
                    {rf.refund_code}: {formatVnd(rf.amount_vnd)}
                  </span>
                  <StatusBadge tone={rfMeta.tone}>{rfMeta.label}</StatusBadge>
                  {rf.status === "requested" && (
                    <>
                      <button type="button" className="btn btn--sm" onClick={() => void handleReviewRefund(rf.id, true)}>
                        Duyệt hoàn tiền
                      </button>
                      <button type="button" className="btn btn--secondary btn--sm" onClick={() => void handleReviewRefund(rf.id, false)}>
                        Từ chối
                      </button>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>
      )}

      {subTab === "cleanup" && (
      <>
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Hàng chờ xóa ảnh sau 7 ngày ({queue.length})</h2>
            <p className="muted">Ảnh sự kiện cổng quá 7 ngày sẽ được hệ thống dọn tự động.</p>
          </div>
        </div>
        {queue.length === 0 ? (
          <p className="muted">Hiện không có tệp nào đang chờ dọn.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Đường dẫn tệp</th>
                  <th>Lý do</th>
                  <th>Số lần thử</th>
                  <th>Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {queue.map((item) => {
                  const meta = getDeletionStatusMeta(item.status);
                  return (
                    <tr key={item.id}>
                      <td className="mono">{item.file_path}</td>
                      <td>{item.reason}</td>
                      <td className="mono">{item.retry_count}/{item.max_retries}</td>
                      <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <div className="card__header">
          <div>
            <h2>Nhật ký hệ thống ({auditLogs.length})</h2>
            <p className="muted">Ghi nhận thao tác quản trị, đổi biển số, thanh toán và xử lý sự cố.</p>
          </div>
        </div>
        {auditLogs.length === 0 ? (
          <p className="muted">Chưa có nhật ký.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Thời điểm</th>
                  <th>Vai trò</th>
                  <th>Thao tác</th>
                  <th>Ghi chú</th>
                </tr>
              </thead>
              <tbody>
                {auditLogs.slice(0, 30).map((log) => (
                  <tr key={log.id}>
                    <td className="mono">{formatDateTime(log.created_at)}</td>
                    <td><StatusBadge tone="info">{getRoleLabel(log.actor_role)}</StatusBadge></td>
                    <td className="mono">{log.action}</td>
                    <td>{log.reason ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      </>
      )}
    </>
  );
}

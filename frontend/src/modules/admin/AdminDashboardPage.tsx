import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Archive,
  CarFront,
  Download,
  Eye,
  FileSpreadsheet,
  MapPin,
  RefreshCw,
  Wallet,
  X,
} from "lucide-react";
import {
  adminDownloadReport,
  adminGetOverview,
  adminListAuditLogs,
  adminListPayments,
  ApiError,
  fetchPublicZonesSummary,
  type AdminExportKind,
} from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { CardGridSkeleton } from "../../components/LoadingState";
import { MetricCard } from "../../components/MetricCard";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import { useToast } from "../../context/ToastContext";
import type {
  AdminOverviewResponse,
  AdminRecentSessionItem,
  AuditLogResponse,
  PaymentResponse,
  ZoneSummaryResponse,
} from "../../types/api";
import {
  formatDateTime,
  formatVnd,
  getPaymentMethodLabel,
  getPaymentStatusMeta,
  getRoleLabel,
  getSessionStatusMeta,
  getVehicleTypeLabel,
} from "../../utils/labels";

export function AdminDashboardPage() {
  const { token } = useAuth();
  const { navigate } = useRouter();
  const toast = useToast();

  const [overview, setOverview] = useState<AdminOverviewResponse | null>(null);
  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [payments, setPayments] = useState<PaymentResponse[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogResponse[]>([]);
  const [selectedPhotoSession, setSelectedPhotoSession] = useState<AdminRecentSessionItem | null>(null);
  const [downloading, setDownloading] = useState<AdminExportKind | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [ov, z, payRows, logs] = await Promise.all([
        adminGetOverview(token),
        fetchPublicZonesSummary(),
        adminListPayments(token),
        adminListAuditLogs(token),
      ]);
      setOverview(ov);
      setZones(z);
      setPayments(payRows);
      setAuditLogs(logs);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tải số liệu doanh thu & hóa đơn.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleQuickExport = async (kind: AdminExportKind) => {
    if (!token) return;
    setError(null);
    setNotice(null);
    setDownloading(kind);
    try {
      const filename = await adminDownloadReport(token, kind);
      const msg = `Đã tải xuống báo cáo ${filename}.`;
      setNotice(msg);
      toast.success(msg);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể xuất báo cáo.";
      setError(msg);
      toast.error(msg);
    } finally {
      setDownloading(null);
    }
  };

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}
      {notice && <div className="alert alert--info">{notice}</div>}

      {/* KPI tổng quan thời gian thực */}
      {loading || !overview ? (
        <CardGridSkeleton count={4} />
      ) : (
        <section className="metrics-grid">
          <MetricCard
            label="Xe đang gửi trong bãi"
            icon={<CarFront size={18} />}
            value={overview.active_sessions_count}
            hint={`${overview.occupied_slots} ô có xe · ${overview.reserved_slots} ô đặt trước`}
          />
          <MetricCard
            label="Ô trống & Tỷ lệ lấp đầy"
            icon={<MapPin size={18} />}
            value={`${overview.available_slots}/${overview.total_slots}`}
            hint={`Tỷ lệ lấp đầy: ${overview.occupancy_rate_pct}%`}
          />
          <MetricCard
            label="Doanh thu hôm nay / tháng"
            icon={<Wallet size={18} />}
            value={formatVnd(overview.today_revenue_vnd)}
            hint={`Tháng này: ${formatVnd(overview.month_revenue_vnd)} (${overview.total_payments_count} hóa đơn)`}
          />
          <MetricCard
            label="Sự cố & Cần duyệt"
            icon={<AlertTriangle size={18} />}
            value={overview.open_incidents_count}
            hint={`${overview.pending_plate_changes_count} đổi biển chờ duyệt · ${overview.total_users_count} tài khoản`}
          />
        </section>
      )}

      {/* Lối tắt xuất nhanh báo cáo CSV / ZIP từ SQLite */}
      <section className="card">
        <div className="card__header" style={{ marginBottom: 0 }}>
          <div>
            <h2>Xuất nhanh báo cáo dữ liệu (CSV / ZIP)</h2>
            <p className="muted">
              Xuất trực tiếp từ cơ sở dữ liệu bãi xe, định dạng UTF-8 BOM mở chuẩn tiếng Việt trên Excel.
            </p>
          </div>
          <div className="filter-row">
            <button
              type="button"
              className="btn btn--sm btn--cta"
              disabled={downloading !== null}
              onClick={() => void handleQuickExport("all.zip")}
            >
              <Archive size={15} />
              <span>{downloading === "all.zip" ? "Đang đóng gói ZIP..." : "Tải toàn bộ báo cáo (.ZIP)"}</span>
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              disabled={downloading !== null}
              onClick={() => void handleQuickExport("sessions")}
            >
              <Download size={14} />
              <span>CSV Lượt gửi xe</span>
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              disabled={downloading !== null}
              onClick={() => void handleQuickExport("payments")}
            >
              <Download size={14} />
              <span>CSV Thanh toán</span>
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              onClick={() => navigate("/admin/advanced")}
            >
              <FileSpreadsheet size={14} />
              <span>Quản trị nâng cao &amp; Sao lưu</span>
            </button>
          </div>
        </div>
      </section>

      {/* Danh sách hóa đơn VietQR */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Hóa đơn thanh toán VietQR ({payments.length})</h2>
            <p className="muted">Theo dõi số tiền, nội dung chuyển khoản và trạng thái thanh toán theo từng lượt gửi.</p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadAll()}>
            <RefreshCw size={14} />
            <span>Làm mới</span>
          </button>
        </div>
        {payments.length === 0 ? (
          <p className="muted">Chưa có hóa đơn thanh toán nào.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Nội dung chuyển khoản</th>
                  <th>Mã hóa đơn</th>
                  <th>Số tiền</th>
                  <th>Phương thức</th>
                  <th>Trạng thái</th>
                  <th>Thời gian thanh toán</th>
                </tr>
              </thead>
              <tbody>
                {payments.slice(0, 20).map((p) => {
                  const pMeta = getPaymentStatusMeta(p.status);
                  return (
                    <tr key={p.id}>
                      <td className="mono"><strong>{p.transfer_content ?? p.transfer_description ?? p.payment_code}</strong></td>
                      <td className="mono">{p.payment_code}</td>
                      <td className="mono"><strong>{formatVnd(p.amount_vnd)}</strong></td>
                      <td>{getPaymentMethodLabel(p.method)}</td>
                      <td><StatusBadge tone={pMeta.tone}>{pMeta.label}</StatusBadge></td>
                      <td>{formatDateTime(p.paid_at ?? p.created_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Lượt xe Ra — Vào gần nhất + Xem ảnh đối soát */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Lượt xe Ra — Vào gần nhất</h2>
            <p className="muted">Bấm vào ảnh hoặc nút 'Ảnh đối soát' để kiểm tra ảnh mặt &amp; biển số lúc vào và ra.</p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadAll()}>
            <RefreshCw size={14} />
            <span>Làm mới</span>
          </button>
        </div>

        {selectedPhotoSession && (
          <div className="alert" style={{ marginBottom: "1rem", display: "grid", gap: "0.75rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
              <strong>
                Ảnh đối soát lượt <span className="mono">{selectedPhotoSession.entry_plate_number}</span> · Ô{" "}
                {selectedPhotoSession.slot_code ?? "—"} ({selectedPhotoSession.session_code})
              </strong>
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                onClick={() => setSelectedPhotoSession(null)}
              >
                <X size={14} />
                <span>Đóng khung ảnh</span>
              </button>
            </div>
            <div className="compare-grid">
              <div className="compare-tile">
                <div className="compare-tile__label"><span>Mặt lúc VÀO</span></div>
                {selectedPhotoSession.entry_face_url ? (
                  <img className="compare-tile__img" src={selectedPhotoSession.entry_face_url} alt="Mặt lúc vào" />
                ) : (
                  <div className="compare-tile__empty">Không có ảnh</div>
                )}
              </div>
              <div className="compare-tile">
                <div className="compare-tile__label"><span>Mặt lúc RA</span></div>
                {selectedPhotoSession.exit_face_url ? (
                  <img className="compare-tile__img" src={selectedPhotoSession.exit_face_url} alt="Mặt lúc ra" />
                ) : (
                  <div className="compare-tile__empty">Xe chưa ra hoặc không có ảnh</div>
                )}
              </div>
              <div className="compare-tile">
                <div className="compare-tile__label"><span>Biển số lúc VÀO</span></div>
                {selectedPhotoSession.entry_plate_url ? (
                  <img className="compare-tile__img" src={selectedPhotoSession.entry_plate_url} alt="Biển số lúc vào" />
                ) : (
                  <div className="compare-tile__empty">Không có ảnh</div>
                )}
              </div>
              <div className="compare-tile">
                <div className="compare-tile__label"><span>Biển số lúc RA</span></div>
                {selectedPhotoSession.exit_plate_url ? (
                  <img className="compare-tile__img" src={selectedPhotoSession.exit_plate_url} alt="Biển số lúc ra" />
                ) : (
                  <div className="compare-tile__empty">Xe chưa ra hoặc không có ảnh</div>
                )}
              </div>
            </div>
          </div>
        )}

        {!overview || overview.recent_sessions.length === 0 ? (
          <EmptyState
            icon={<CarFront size={22} />}
            title="Chưa có lượt gửi xe nào"
            description="Lịch sử xe ra vào kèm 4 ảnh đối soát sẽ hiển thị ngay khi có phương tiện qua cổng."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Biển số</th>
                  <th>Ô đỗ</th>
                  <th>Loại vé</th>
                  <th>Giờ vào</th>
                  <th>Giờ ra</th>
                  <th>Tổng phí</th>
                  <th>Trạng thái</th>
                  <th>Ảnh đối soát</th>
                </tr>
              </thead>
              <tbody>
                {overview.recent_sessions.map((s) => {
                  const meta = getSessionStatusMeta(s.status);
                  const hasPhotos = Boolean(
                    s.entry_face_url || s.entry_plate_url || s.exit_face_url || s.exit_plate_url,
                  );
                  return (
                    <tr key={s.id}>
                      <td className="mono"><strong>{s.entry_plate_number}</strong></td>
                      <td className="mono">{s.slot_code ?? "—"}</td>
                      <td>
                        <StatusBadge tone={s.ticket_type === "monthly" ? "ok" : "info"}>
                          {s.ticket_type === "monthly" ? "Vé tháng" : "Vé lượt"}
                        </StatusBadge>
                      </td>
                      <td>{formatDateTime(s.check_in_at)}</td>
                      <td>{formatDateTime(s.check_out_at)}</td>
                      <td className="mono">
                        <strong>{s.ticket_type === "monthly" ? "0 đ" : formatVnd(s.total_fee_vnd)}</strong>
                      </td>
                      <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                      <td>
                        {hasPhotos ? (
                          <button
                            type="button"
                            className="btn btn--secondary btn--sm"
                            onClick={() => setSelectedPhotoSession(s)}
                          >
                            <Eye size={14} />
                            <span>Xem ảnh Vào/Ra</span>
                          </button>
                        ) : (
                          <span className="muted">—</span>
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

      {/* Tình trạng các khu vực */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Tình trạng sức chứa theo khu vực</h2>
            <p className="muted">Tổng hợp khu Ô tô và Xe máy theo thời gian thực.</p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => navigate("/admin/zones")}>
            Quản lý khu vực &amp; giá
          </button>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Khu vực</th>
                <th>Loại xe</th>
                <th>Tầng</th>
                <th>Trống</th>
                <th>Có xe</th>
                <th>Đã đặt</th>
                <th>Bảo trì</th>
                <th>Tổng ô</th>
              </tr>
            </thead>
            <tbody>
              {zones.map((z) => (
                <tr key={z.zone_id}>
                  <td><strong>{z.name}</strong></td>
                  <td>{getVehicleTypeLabel(z.vehicle_type)}</td>
                  <td>Tầng {z.floor}</td>
                  <td><StatusBadge tone={z.available_slots > 0 ? "ok" : "error"}>{z.available_slots}</StatusBadge></td>
                  <td>{z.occupied_slots}</td>
                  <td>{z.reserved_slots}</td>
                  <td>{z.blocked_slots}</td>
                  <td>{z.total_slots}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Nhật ký kiểm soát gần nhất */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Nhật ký kiểm soát gần nhất</h2>
            <p className="muted">Ghi nhận mọi thao tác quản trị, thanh toán, đổi biển số và xử lý sự cố.</p>
          </div>
          <div className="filter-row">
            <button type="button" className="btn btn--sm" onClick={() => navigate("/admin/users")}>
              Duyệt đổi biển ({overview?.pending_plate_changes_count ?? 0})
            </button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => navigate("/admin/advanced")}>
              Xử lý sự cố ({overview?.open_incidents_count ?? 0})
            </button>
          </div>
        </div>
        {auditLogs.length === 0 ? (
          <p className="muted">Chưa có hoạt động nào.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Thời điểm</th>
                  <th>Vai trò</th>
                  <th>Thao tác</th>
                  <th>Ghi chú / Lý do</th>
                </tr>
              </thead>
              <tbody>
                {auditLogs.slice(0, 10).map((log) => (
                  <tr key={log.id}>
                    <td>{formatDateTime(log.created_at)}</td>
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
  );
}

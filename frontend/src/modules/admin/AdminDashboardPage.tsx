import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Archive,
  CarFront,
  Download,
  MapPin,
  RefreshCw,
  Wallet,
} from "lucide-react";
import {
  adminDownloadReport,
  adminGetOverview,
  adminListPayments,
  ApiError,
  type AdminExportKind,
} from "../../api/client";
import { DetailModal } from "../../components/DetailModal";
import { EmptyState } from "../../components/EmptyState";
import { CardGridSkeleton } from "../../components/LoadingState";
import { MetricCard } from "../../components/MetricCard";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import type {
  AdminOverviewResponse,
  AdminRecentSessionItem,
  PaymentResponse,
} from "../../types/api";
import {
  formatDateTime,
  formatVnd,
  getPaymentMethodLabel,
  getPaymentStatusMeta,
  getSessionStatusMeta,
} from "../../utils/labels";

export function AdminDashboardPage() {
  const { token } = useAuth();
  const toast = useToast();

  const [overview, setOverview] = useState<AdminOverviewResponse | null>(null);
  const [payments, setPayments] = useState<PaymentResponse[]>([]);
  const [selectedPayment, setSelectedPayment] = useState<PaymentResponse | null>(null);
  const [selectedPhotoSession, setSelectedPhotoSession] = useState<AdminRecentSessionItem | null>(null);
  const [downloading, setDownloading] = useState<AdminExportKind | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [ov, payRows] = await Promise.all([
        adminGetOverview(token),
        adminListPayments(token),
      ]);
      setOverview(ov);
      setPayments(payRows);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tải số liệu doanh thu.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleQuickExport = async (kind: AdminExportKind) => {
    if (!token) return;
    setDownloading(kind);
    try {
      const filename = await adminDownloadReport(token, kind);
      toast.success(`Đã tải xuống ${filename}.`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể xuất báo cáo.");
    } finally {
      setDownloading(null);
    }
  };

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}

      {/* KPI tổng quan */}
      {loading || !overview ? (
        <CardGridSkeleton count={4} />
      ) : (
        <section className="metrics-grid">
          <MetricCard
            label="Doanh thu hôm nay"
            icon={<Wallet size={15} />}
            value={formatVnd(overview.today_revenue_vnd)}
            hint={`Tháng này: ${formatVnd(overview.month_revenue_vnd)}`}
          />
          <MetricCard
            label="Xe đang gửi"
            icon={<CarFront size={15} />}
            value={overview.active_sessions_count}
            hint={`${overview.occupied_slots} có xe · ${overview.reserved_slots} đặt trước`}
          />
          <MetricCard
            label="Chỗ trống"
            icon={<MapPin size={15} />}
            value={`${overview.available_slots}/${overview.total_slots}`}
            hint={`Lấp đầy ${overview.occupancy_rate_pct}%`}
          />
          <MetricCard
            label="Sự cố mở"
            icon={<AlertTriangle size={15} />}
            value={overview.open_incidents_count}
            hint={`${overview.pending_plate_changes_count} đổi biển chờ duyệt`}
          />
        </section>
      )}

      {/* Hóa đơn thanh toán (bấm từng dòng mở Pop-up) */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Hóa đơn thanh toán ({payments.length})</h2>
            <p className="muted">Bấm vào 1 hóa đơn để xem chi tiết giao dịch.</p>
          </div>
          <div className="filter-row">
            <button
              type="button"
              className="btn btn--cta btn--sm"
              disabled={downloading !== null}
              onClick={() => void handleQuickExport("all.zip")}
            >
              <Archive size={14} />
              <span>{downloading === "all.zip" ? "Đang tạo..." : "Tải báo cáo .ZIP"}</span>
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              disabled={downloading !== null}
              onClick={() => void handleQuickExport("payments")}
            >
              <Download size={14} />
              <span>CSV</span>
            </button>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => void loadAll()}>
              <RefreshCw size={14} />
            </button>
          </div>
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
                  <th className="col-num">Số tiền</th>
                  <th>Trạng thái</th>
                  <th>Thời gian</th>
                </tr>
              </thead>
              <tbody>
                {payments.slice(0, 25).map((p) => {
                  const pMeta = getPaymentStatusMeta(p.status);
                  return (
                    <tr key={p.id} className="is-clickable" onClick={() => setSelectedPayment(p)}>
                      <td className="mono"><strong>{p.transfer_content ?? p.transfer_description ?? p.payment_code}</strong></td>
                      <td className="mono">{p.payment_code}</td>
                      <td className="mono col-num"><strong>{formatVnd(p.amount_vnd)}</strong></td>
                      <td><StatusBadge tone={pMeta.tone}>{pMeta.label}</StatusBadge></td>
                      <td className="mono">{formatDateTime(p.paid_at ?? p.created_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Lượt xe ra vào gần nhất (bấm từng dòng mở Pop-up ảnh đối soát) */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Lượt xe gần nhất</h2>
            <p className="muted">Bấm vào 1 lượt xe để xem 4 ảnh đối soát vào/ra.</p>
          </div>
        </div>
        {!overview || overview.recent_sessions.length === 0 ? (
          <EmptyState
            icon={<CarFront size={22} />}
            title="Chưa có lượt gửi xe nào"
            description="Lịch sử vào/ra sẽ hiển thị khi có phương tiện qua cổng."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Biển số</th>
                  <th>Ô đỗ</th>
                  <th>Giờ vào</th>
                  <th className="col-num">Tổng phí</th>
                  <th>Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {overview.recent_sessions.map((s) => {
                  const meta = getSessionStatusMeta(s.status);
                  return (
                    <tr key={s.id} className="is-clickable" onClick={() => setSelectedPhotoSession(s)}>
                      <td className="mono"><strong>{s.entry_plate_number}</strong></td>
                      <td className="mono">{s.slot_code ?? "—"}</td>
                      <td className="mono">{formatDateTime(s.check_in_at)}</td>
                      <td className="mono col-num">
                        <strong>{s.ticket_type === "monthly" ? "0 đ" : formatVnd(s.total_fee_vnd)}</strong>
                      </td>
                      <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* POP-UP: CHI TIẾT HÓA ĐƠN */}
      <DetailModal
        open={Boolean(selectedPayment)}
        title={selectedPayment ? `Hóa đơn ${selectedPayment.payment_code}` : "Chi tiết hóa đơn"}
        subtitle="Thông tin thanh toán VietQR"
        onClose={() => setSelectedPayment(null)}
        size="sm"
        footer={
          <button type="button" className="btn btn--cta" onClick={() => setSelectedPayment(null)}>
            Đóng
          </button>
        }
      >
        {selectedPayment && (
          <div className="modal-kv-grid">
            <div className="modal-kv">
              <span className="modal-kv__label">Nội dung chuyển khoản</span>
              <strong className="modal-kv__value mono">
                {selectedPayment.transfer_content ?? selectedPayment.transfer_description ?? selectedPayment.payment_code}
              </strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Số tiền</span>
              <strong className="modal-kv__value mono">{formatVnd(selectedPayment.amount_vnd)}</strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Phương thức</span>
              <strong className="modal-kv__value">{getPaymentMethodLabel(selectedPayment.method)}</strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Trạng thái</span>
              <StatusBadge tone={getPaymentStatusMeta(selectedPayment.status).tone}>
                {getPaymentStatusMeta(selectedPayment.status).label}
              </StatusBadge>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Tạo lúc</span>
              <strong className="modal-kv__value mono" style={{ fontSize: "0.84rem" }}>
                {formatDateTime(selectedPayment.created_at)}
              </strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Thanh toán lúc</span>
              <strong className="modal-kv__value mono" style={{ fontSize: "0.84rem" }}>
                {formatDateTime(selectedPayment.paid_at)}
              </strong>
            </div>
          </div>
        )}
      </DetailModal>

      {/* POP-UP: ẢNH ĐỐI SOÁT VÀO / RA */}
      <DetailModal
        open={Boolean(selectedPhotoSession)}
        title={
          selectedPhotoSession
            ? `Ảnh đối soát — ${selectedPhotoSession.entry_plate_number}`
            : "Ảnh đối soát vào/ra"
        }
        subtitle={
          selectedPhotoSession
            ? `Ô ${selectedPhotoSession.slot_code ?? "—"} · ${selectedPhotoSession.session_code}`
            : undefined
        }
        onClose={() => setSelectedPhotoSession(null)}
        size="md"
        footer={
          <button type="button" className="btn btn--cta" onClick={() => setSelectedPhotoSession(null)}>
            Đóng
          </button>
        }
      >
        {selectedPhotoSession && (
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
                <div className="compare-tile__empty">Chưa có ảnh</div>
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
                <div className="compare-tile__empty">Chưa có ảnh</div>
              )}
            </div>
          </div>
        )}
      </DetailModal>
    </>
  );
}

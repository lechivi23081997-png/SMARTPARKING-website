import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import {
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Loader2,
  QrCode,
  Receipt,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import {
  ApiError,
  confirmPaymentDemo,
  createRefundRequest,
  createSessionPayment,
  fetchMySessions,
  fetchPublicPricing,
  fetchSessionQuote,
  reissuePaymentQr,
} from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { useAutoPolling } from "../../hooks/useAutoPolling";
import type {
  PaymentResponse,
  PricingConfigResponse,
  SessionQuoteResponse,
  SessionResponse,
} from "../../types/api";
import {
  formatDateTime,
  formatDuration,
  formatVnd,
  getSessionStatusMeta,
  getTicketTypeLabel,
} from "../../utils/labels";

const DEMO_CONFIRM_ENABLED =
  import.meta.env.DEV || import.meta.env.VITE_ENABLE_PAYMENT_DEMO === "true";

export function UserSessionsPage() {
  const { token } = useAuth();
  const toast = useToast();

  const [sessions, setSessions] = useState<SessionResponse[]>([]);
  const [pricing, setPricing] = useState<PricingConfigResponse[]>([]);
  const [quote, setQuote] = useState<SessionQuoteResponse | null>(null);
  const [activePayment, setActivePayment] = useState<PaymentResponse | null>(null);
  const activePaymentRef = useRef<PaymentResponse | null>(null);
  activePaymentRef.current = activePayment;
  const [copiedCode, setCopiedCode] = useState(false);
  const [qrImgFailed, setQrImgFailed] = useState(false);

  const [refundPaymentId, setRefundPaymentId] = useState("");
  const [refundAmount, setRefundAmount] = useState("");
  const [refundReason, setRefundReason] = useState("");

  const [loading, setLoading] = useState(true);
  const [confirmingDemo, setConfirmingDemo] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSessions = useCallback(
    async (silent = false) => {
      if (!token) return;
      if (!silent) {
        setLoading(true);
        setError(null);
      }
      try {
        const [list, priceRows] = await Promise.all([
          fetchMySessions(token),
          silent ? Promise.resolve(null) : fetchPublicPricing().catch(() => [] as PricingConfigResponse[]),
        ]);
        setSessions(list);
        if (priceRows) setPricing(priceRows);

        const current = activePaymentRef.current;
        if (current && current.status === "pending") {
          const matching = list.find((s) => s.id === current.session_id);
          if (matching && (matching.status === "paid_waiting_exit" || matching.status === "completed")) {
            setActivePayment({ ...current, status: "paid" });
            const msg = "Đã thanh toán trước — Bạn có 15 phút rời bãi, ra cổng chỉ cần xác thực biển số & khuôn mặt.";
            setNotice(msg);
            toast.success(msg);
          }
        }
      } catch (err) {
        if (!silent) {
          setError(err instanceof ApiError ? err.detail : "Không thể tải danh sách lượt gửi xe.");
        }
      } finally {
        if (!silent) {
          setLoading(false);
        }
      }
    },
    [token, toast],
  );

  useEffect(() => {
    void loadSessions(false);
  }, [loadSessions]);

  useAutoPolling(
    () => loadSessions(true),
    3000,
    Boolean(token && activePayment && activePayment.status === "pending"),
  );

  const handleQuote = async (sessionId: number) => {
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      const q = await fetchSessionQuote(token, sessionId);
      setQuote(q);
      toast.info(`Phí tạm tính hiện tại: ${formatVnd(q.remaining_vnd)}.`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể cập nhật tiền gửi xe.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleCreatePayment = async (sessionId: number) => {
    if (!token) return;
    setError(null);
    setNotice(null);
    setCopiedCode(false);
    try {
      const pay = await createSessionPayment(token, sessionId, "qr_bank");
      setActivePayment(pay);
      const memo = pay.transfer_content ?? pay.transfer_description ?? pay.payment_code;
      const msg = `Đã tạo mã VietQR khóa cứng ${formatVnd(pay.amount_vnd)} (${memo}).`;
      setNotice(msg);
      toast.success(msg);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể tạo mã thanh toán.";
      setError(msg);
      toast.error(msg);
    }
  };

  const lockedMemo =
    activePayment?.transfer_content || activePayment?.transfer_description || activePayment?.payment_code || "";

  const handleCopyTransferCode = async () => {
    if (!lockedMemo) return;
    try {
      await navigator.clipboard.writeText(lockedMemo);
      setCopiedCode(true);
      toast.success("Đã sao chép nội dung chuyển khoản.");
      window.setTimeout(() => setCopiedCode(false), 2500);
    } catch {
      toast.warning("Trình duyệt không hỗ trợ tự copy — vui lòng chép thủ công nội dung.");
    }
  };

  const handleConfirmDemoPayment = async () => {
    if (!token || !activePayment || !DEMO_CONFIRM_ENABLED) return;
    setError(null);
    setNotice(null);
    setConfirmingDemo(true);
    try {
      const res = await confirmPaymentDemo(token, activePayment.id);
      setActivePayment(res.payment);
      const msg = "Đã thanh toán trước — Bạn có 15 phút rời bãi, ra cổng chỉ cần xác thực biển số & khuôn mặt.";
      setNotice(msg);
      toast.success(msg);
      await loadSessions(true);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể xác nhận thanh toán cục bộ.";
      setError(msg);
      toast.error(msg);
    } finally {
      setConfirmingDemo(false);
    }
  };

  const handleReissueQr = async () => {
    if (!token || !activePayment) return;
    setError(null);
    setNotice(null);
    setCopiedCode(false);
    try {
      const fresh = await reissuePaymentQr(token, activePayment.id);
      setActivePayment(fresh);
      toast.success(`Đã cấp lại mã QR mới: ${fresh.transfer_description ?? fresh.payment_code}.`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Mã QR hiện tại vẫn còn hiệu lực.";
      setError(msg);
      toast.info(msg);
    }
  };

  const handleRefundSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      const rf = await createRefundRequest(token, {
        payment_id: Number(refundPaymentId),
        amount_vnd: Number(refundAmount),
        reason: refundReason,
      });
      setRefundPaymentId("");
      setRefundAmount("");
      setRefundReason("");
      const msg = `Đã gửi yêu cầu hoàn tiền (${rf.refund_code}), quản trị viên sẽ kiểm tra và duyệt sớm.`;
      setNotice(msg);
      toast.success(msg);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể gửi yêu cầu hoàn tiền.";
      setError(msg);
      toast.error(msg);
    }
  };

  const openSession = sessions.find(
    (s) => s.status === "active" || s.status === "paid_waiting_exit" || s.status === "exited_unpaid",
  );

  const carPrice = pricing.find((p) => p.vehicle_type === "car");
  const motoPrice = pricing.find((p) => p.vehicle_type === "motorbike");

  const qrImageUrl =
    activePayment?.qr_image_url ??
    (activePayment?.qr_payload && activePayment.qr_payload.startsWith("https://")
      ? activePayment.qr_payload
      : null);

  useEffect(() => {
    setQrImgFailed(false);
  }, [qrImageUrl]);

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}
      {notice && <div className="alert alert--ok">{notice}</div>}

      {/* NỔI BẬT LƯỢT XE ĐANG GỬI */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Xe đang gửi &amp; Thanh toán VietQR (MB Bank)</h2>
            <p className="muted">
              Mã QR khóa cứng chính xác số tiền và nội dung chuyển khoản gắn mã phiên + biển số. Thanh toán xong, bạn có 15 phút để đưa xe ra cổng.
            </p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadSessions(false)}>
            <RefreshCw size={14} />
            <span>Làm mới</span>
          </button>
        </div>

        {loading ? (
          <TableSkeleton rows={2} />
        ) : !openSession ? (
          <EmptyState
            icon={<QrCode size={22} />}
            title="Hiện chưa có lượt xe đang gửi trong bãi"
            description="Khi xe của bạn đi qua cổng vào, thông tin phiên gửi và nút tạo mã VietQR sẽ hiển thị tự động tại đây."
          />
        ) : (
          <div style={{ display: "grid", gap: "1rem" }}>
            <div className="metrics-grid">
              <div className="metric-card">
                <span className="metric-card__label">Biển số &amp; Vị trí</span>
                <strong className="metric-card__value mono">{openSession.entry_plate_number}</strong>
                <span className="metric-card__hint">
                  Ô {openSession.slot_code ?? `#${openSession.slot_id}`}
                  {openSession.floor ? ` · Tầng ${openSession.floor}` : ""} · {getTicketTypeLabel(openSession.ticket_type)}
                </span>
              </div>
              <div className="metric-card">
                <span className="metric-card__label">Giờ vào &amp; Thời lượng</span>
                <strong className="metric-card__value" style={{ fontSize: "1.05rem" }}>
                  {formatDateTime(openSession.check_in_at)}
                </strong>
                <span className="metric-card__hint">
                  Đã đỗ: {formatDuration(openSession.duration_minutes)}
                </span>
              </div>
              <div className="metric-card">
                <span className="metric-card__label">Tổng phí hiện tại</span>
                <strong className="metric-card__value mono">
                  {formatVnd(openSession.total_fee_vnd ?? openSession.final_fee_vnd ?? openSession.estimated_fee_vnd)}
                </strong>
                <span className="metric-card__hint">Mã phiên: {openSession.session_code}</span>
              </div>
              <div className="metric-card">
                <span className="metric-card__label">Trạng thái</span>
                <div style={{ marginTop: "0.25rem" }}>
                  <StatusBadge tone={getSessionStatusMeta(openSession.status).tone}>
                    {getSessionStatusMeta(openSession.status).label}
                  </StatusBadge>
                </div>
              </div>
            </div>

            <div className="hero-actions">
              <button
                type="button"
                className="btn btn--lg btn--cta"
                onClick={() => void handleCreatePayment(openSession.id)}
              >
                <QrCode size={17} />
                <span>Tạo mã QR thanh toán (MB Bank VietQR)</span>
              </button>
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => void handleQuote(openSession.id)}
              >
                <Clock size={16} />
                <span>Cập nhật phí tạm tính</span>
              </button>
            </div>
          </div>
        )}
      </section>

      {quote && (
        <section className="card">
          <h3>Chi tiết phí lượt gửi {quote.session_code}</h3>
          <p className="muted">
            Tổng tạm tính: <strong className="mono">{formatVnd(quote.estimated_fee_vnd)}</strong> · Đã trả:{" "}
            <strong className="mono">{formatVnd(quote.paid_sum_vnd)}</strong> · Còn cần thanh toán:{" "}
            <strong className="mono">{formatVnd(quote.remaining_vnd)}</strong>
          </p>
        </section>
      )}

      {/* KHUNG MÃ QR CHUYỂN KHOẢN ĐỘNG */}
      {activePayment && (
        <section className="card">
          <div className="qr-box">
            {activePayment.status === "paid" && (
              <div className="alert alert--ok" style={{ width: "100%", marginBottom: "0.5rem", display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                <CheckCircle2 size={18} />
                <strong>Đã thanh toán trước — Bạn có 15 phút rời bãi, ra cổng chỉ cần xác thực biển số &amp; khuôn mặt.</strong>
              </div>
            )}

            <div style={{ display: "flex", alignItems: "flex-start", gap: "1.35rem", flexWrap: "wrap", width: "100%" }}>
              {qrImageUrl && !qrImgFailed ? (
                <div
                  style={{
                    background: "#ffffff",
                    padding: "0.65rem",
                    borderRadius: "8px",
                    border: "1px solid var(--border)",
                    display: "inline-flex",
                  }}
                >
                  <img
                    src={qrImageUrl}
                    alt={`Mã VietQR ${lockedMemo}`}
                    style={{ width: "196px", height: "196px", objectFit: "contain" }}
                    onError={() => setQrImgFailed(true)}
                  />
                </div>
              ) : (
                (activePayment.qr_payload || lockedMemo) && (
                  <div
                    style={{
                      background: "#ffffff",
                      padding: "0.65rem",
                      borderRadius: "8px",
                      border: "1px solid var(--border)",
                      display: "inline-flex",
                    }}
                    aria-label="Mã QR thanh toán"
                  >
                    <QRCodeSVG value={activePayment.qr_payload || lockedMemo} size={172} level="M" />
                  </div>
                )
              )}

              <div style={{ flex: 1, minWidth: "260px", display: "grid", gap: "0.6rem" }}>
                <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
                  <h3 style={{ margin: 0 }}>Chuyển khoản VietQR ({activePayment.bank_code ?? "MB"} Bank)</h3>
                  <StatusBadge tone="info">Khóa cứng số tiền &amp; nội dung</StatusBadge>
                </div>

                <div>
                  <StatusBadge tone={activePayment.status === "paid" ? "ok" : "warn"}>
                    {activePayment.status === "paid"
                      ? "Đã thanh toán — Bạn có 15 phút đưa xe ra cổng"
                      : "Đang chờ nhận tiền (tự kiểm tra mỗi 3 giây)..."}
                  </StatusBadge>
                </div>

                <div className="locked-field">
                  <span className="muted">Ngân hàng / Tài khoản</span>
                  <strong>
                    {activePayment.bank_code ?? "MB"} Bank
                    {activePayment.bank_account_number ? ` · ${activePayment.bank_account_number}` : ""}
                    {activePayment.bank_account_name ? ` (${activePayment.bank_account_name})` : ""}
                  </strong>
                </div>

                <div className="locked-field">
                  <span className="muted">Số tiền chính xác (khóa cứng)</span>
                  <strong className="mono" style={{ fontSize: "1.15rem", color: "var(--accent)" }}>
                    {formatVnd(activePayment.amount_vnd)}
                  </strong>
                </div>

                <div className="locked-field">
                  <div>
                    <div className="muted" style={{ fontSize: "0.8rem" }}>
                      Nội dung chuyển khoản chính xác
                    </div>
                    <strong className="mono">{lockedMemo}</strong>
                  </div>
                  <button
                    type="button"
                    className="btn btn--secondary btn--sm"
                    onClick={() => void handleCopyTransferCode()}
                  >
                    {copiedCode ? <Check size={14} /> : <Copy size={14} />}
                    <span>{copiedCode ? "Đã sao chép" : "Sao chép"}</span>
                  </button>
                </div>
              </div>
            </div>

            <div className="hero-actions" style={{ marginTop: "0.6rem" }}>
              {DEMO_CONFIRM_ENABLED && activePayment.status === "pending" && (
                <button
                  type="button"
                  className="btn btn--cta"
                  disabled={confirmingDemo}
                  onClick={() => void handleConfirmDemoPayment()}
                >
                  {confirmingDemo ? <Loader2 size={15} className="spinner" /> : <CheckCircle2 size={15} />}
                  <span>
                    {confirmingDemo
                      ? "Đang xác nhận & gửi lệnh mở barie..."
                      : "Xác nhận đã thanh toán (Test cục bộ & Mở barie)"}
                  </span>
                </button>
              )}
              {activePayment.status !== "paid" && (
                <button type="button" className="btn btn--secondary" onClick={() => void handleReissueQr()}>
                  <RotateCcw size={15} />
                  <span>Tạo mã QR mới nếu hết hạn</span>
                </button>
              )}
            </div>
          </div>
        </section>
      )}

      {/* BẢNG GIÁ ĐỐI CHIẾU GỌN */}
      {pricing.length > 0 && (
        <section className="card">
          <h3 style={{ marginBottom: "0.75rem" }}>Biểu phí áp dụng</h3>
          <div className="pricing-strip">
            <div className="pricing-strip__item">
              <span className="muted">Ô tô (Vé lượt / theo giờ)</span>
              <strong className="mono">
                {carPrice
                  ? `${formatVnd(carPrice.base_fee_vnd)} (${carPrice.base_minutes}p đầu) · +${formatVnd(carPrice.extra_unit_fee_vnd)}/${carPrice.extra_unit_minutes}p`
                  : "Đang cập nhật"}
              </strong>
            </div>
            <div className="pricing-strip__item">
              <span className="muted">Xe máy (Vé lượt / theo giờ)</span>
              <strong className="mono">
                {motoPrice
                  ? `${formatVnd(motoPrice.base_fee_vnd)} (${motoPrice.base_minutes}p đầu) · +${formatVnd(motoPrice.extra_unit_fee_vnd)}/${motoPrice.extra_unit_minutes}p`
                  : "Đang cập nhật"}
              </strong>
            </div>
            <div className="pricing-strip__item">
              <span className="muted">Vé tháng hợp lệ</span>
              <strong className="mono">0 đ / lượt gửi</strong>
            </div>
          </div>
        </section>
      )}

      {/* LỊCH SỬ GỬI XE CHI TIẾT */}
      <section className="card">
        <h2>Lịch sử gửi xe chi tiết ({sessions.length} lượt)</h2>
        {loading ? (
          <TableSkeleton rows={3} />
        ) : sessions.length === 0 ? (
          <EmptyState
            icon={<Receipt size={22} />}
            title="Bạn chưa có lịch sử gửi xe nào"
            description="Toàn bộ các lượt vào/ra, thời lượng đỗ, loại vé và hóa đơn thanh toán sẽ lưu tại đây."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Trạng thái</th>
                  <th>Biển số</th>
                  <th>Ô đỗ</th>
                  <th>Loại vé</th>
                  <th>Thời gian vào</th>
                  <th>Thời gian ra</th>
                  <th className="col-num">Thời lượng</th>
                  <th className="col-num">Tổng phí</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {sessions.map((s) => {
                  const meta = getSessionStatusMeta(s.status);
                  const displayFee =
                    s.ticket_type === "monthly"
                      ? 0
                      : (s.total_fee_vnd ?? s.final_fee_vnd ?? s.estimated_fee_vnd);
                  return (
                    <tr key={s.id}>
                      <td>
                        <StatusBadge tone={meta.tone}>{meta.label}</StatusBadge>
                      </td>
                      <td className="mono"><strong>{s.entry_plate_number}</strong></td>
                      <td className="mono">{s.slot_code ?? `#${s.slot_id}`}</td>
                      <td>
                        <StatusBadge tone={s.ticket_type === "monthly" ? "ok" : "neutral"}>
                          {getTicketTypeLabel(s.ticket_type)}
                        </StatusBadge>
                      </td>
                      <td><span className="mono">{formatDateTime(s.check_in_at)}</span></td>
                      <td><span className="mono">{formatDateTime(s.check_out_at)}</span></td>
                      <td className="mono col-num">{formatDuration(s.duration_minutes)}</td>
                      <td className="mono col-num"><strong>{formatVnd(displayFee)}</strong></td>
                      <td>
                        {(s.status === "active" || s.status === "paid_waiting_exit" || s.status === "exited_unpaid") && (
                          <button
                            type="button"
                            className="btn btn--sm"
                            onClick={() => void handleCreatePayment(s.id)}
                          >
                            <QrCode size={14} />
                            <span>Thanh toán QR</span>
                          </button>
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

      <details className="collapsible">
        <summary>Yêu cầu hoàn tiền (nếu chuyển dư hoặc có sự cố giao dịch)</summary>
        <div className="collapsible__body">
          <form className="form-grid" onSubmit={handleRefundSubmit}>
            <div className="field">
              <label htmlFor="rf-pid">Mã số hóa đơn đã thanh toán</label>
              <input
                id="rf-pid"
                className="input"
                type="number"
                min={1}
                required
                value={refundPaymentId}
                onChange={(e) => setRefundPaymentId(e.target.value)}
                placeholder="Ví dụ: 1"
              />
            </div>
            <div className="field">
              <label htmlFor="rf-amt">Số tiền cần hoàn (VND)</label>
              <input
                id="rf-amt"
                className="input"
                type="number"
                min={1000}
                required
                value={refundAmount}
                onChange={(e) => setRefundAmount(e.target.value)}
                placeholder="Ví dụ: 10000"
              />
            </div>
            <div className="field">
              <label htmlFor="rf-reason">Lý do hoàn tiền</label>
              <input
                id="rf-reason"
                className="input"
                minLength={3}
                required
                value={refundReason}
                onChange={(e) => setRefundReason(e.target.value)}
                placeholder="Chuyển khoản thừa so với tiền thực tế"
              />
            </div>
            <button className="btn" type="submit">Gửi yêu cầu hoàn tiền</button>
          </form>
        </div>
      </details>
    </>
  );
}

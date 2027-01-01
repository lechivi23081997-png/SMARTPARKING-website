import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import {
  Check,
  CheckCircle2,
  Copy,
  Loader2,
  MapPin,
  QrCode,
  RefreshCw,
  RotateCcw,
  Search,
  UserCircle,
  X,
} from "lucide-react";
import {
  ApiError,
  cancelBooking,
  confirmPaymentDemo,
  createBooking,
  createSessionPayment,
  fetchMyBookings,
  fetchMySessions,
  fetchMyVehicle,
  fetchParkingSlots,
  fetchPublicPricing,
  fetchPublicZonesSummary,
  findParkedCar,
  reissuePaymentQr,
  updateMyParkedLocation,
} from "../../api/client";
import { DetailModal } from "../../components/DetailModal";
import { TableSkeleton } from "../../components/LoadingState";
import { SpotGrid } from "../../components/SpotGrid";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { useAutoPolling } from "../../hooks/useAutoPolling";
import type {
  BookingResponse,
  FindCarResponse,
  PaymentResponse,
  PricingConfigResponse,
  SessionResponse,
  SlotResponse,
  VehicleResponse,
  ZoneSummaryResponse,
} from "../../types/api";
import {
  formatDateTime,
  formatDuration,
  formatVnd,
  getBookingStatusMeta,
  getSessionStatusMeta,
  getTicketTypeLabel,
  getVehicleTypeLabel,
} from "../../utils/labels";
import { UserVehiclesPage } from "./UserVehiclesPage";

const DEMO_CONFIRM_ENABLED =
  import.meta.env.DEV || import.meta.env.VITE_ENABLE_PAYMENT_DEMO === "true";

export function UserOverviewPage() {
  const { token } = useAuth();
  const toast = useToast();

  const [vehicle, setVehicle] = useState<VehicleResponse | null>(null);
  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [pricing, setPricing] = useState<PricingConfigResponse[]>([]);
  const [bookings, setBookings] = useState<BookingResponse[]>([]);
  const [sessions, setSessions] = useState<SessionResponse[]>([]);

  const [activeZoneId, setActiveZoneId] = useState<number | null>(null);
  const [findPlateInput, setFindPlateInput] = useState("");
  const initializedFindPlateRef = useRef(false);
  const [foundCar, setFoundCar] = useState<FindCarResponse | null>(null);
  const [showRouteOverlay, setShowRouteOverlay] = useState(false);

  // Modals
  const [bookModalSlot, setBookModalSlot] = useState<SlotResponse | null>(null);
  const [bookingBusy, setBookingBusy] = useState(false);
  const [paymentModalOpen, setPaymentModalOpen] = useState(false);
  const [invoiceSession, setInvoiceSession] = useState<SessionResponse | null>(null);
  const [accountModalOpen, setAccountModalOpen] = useState(false);
  const [findModalOpen, setFindModalOpen] = useState(false);

  // Payment QR state inside Payment Modal
  const [activePayment, setActivePayment] = useState<PaymentResponse | null>(null);
  const activePaymentRef = useRef<PaymentResponse | null>(null);
  activePaymentRef.current = activePayment;
  const [copiedCode, setCopiedCode] = useState(false);
  const [qrImgFailed, setQrImgFailed] = useState(false);
  const [creatingQr, setCreatingQr] = useState(false);
  const [confirmingDemo, setConfirmingDemo] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editingLocation, setEditingLocation] = useState(false);

  const loadAll = useCallback(
    async (silent = false) => {
      if (!token) return;
      if (!silent) {
        setLoading(true);
        setError(null);
      }
      try {
        const [veh, zRows, sRows, bks, sess, prRows] = await Promise.all([
          fetchMyVehicle(token).catch((err) => {
            if (err instanceof ApiError && err.status === 404) return null;
            throw err;
          }),
          fetchPublicZonesSummary(),
          fetchParkingSlots(token),
          fetchMyBookings(token),
          fetchMySessions(token),
          silent ? Promise.resolve(null) : fetchPublicPricing().catch(() => [] as PricingConfigResponse[]),
        ]);
        setVehicle(veh);
        if (veh && !initializedFindPlateRef.current) {
          initializedFindPlateRef.current = true;
          setFindPlateInput(veh.plate_number);
        }
        setZones(zRows);
        setSlots(sRows);
        setBookings(bks);
        setSessions(sess);
        if (prRows) setPricing(prRows);

        const current = activePaymentRef.current;
        if (current && current.status === "pending") {
          const matching = sess.find((s) => s.id === current.session_id);
          if (matching && (matching.status === "paid_waiting_exit" || matching.status === "completed")) {
            setActivePayment({ ...current, status: "paid" });
            toast.success("Đã thanh toán thành công — Bạn có 15 phút rời bãi.");
          }
        }

        setActiveZoneId((prev) => {
          if (prev !== null && zRows.some((z) => z.zone_id === prev)) return prev;
          const openSess = sess.find((s) => s.status === "active" || s.status === "paid_waiting_exit");
          if (openSess) {
            const slotMatch = sRows.find((sl) => sl.id === openSess.slot_id);
            if (slotMatch) return slotMatch.zone_id;
          }
          if (veh) {
            const preferredZone = zRows.find((z) => z.vehicle_type === veh.vehicle_type);
            if (preferredZone) return preferredZone.zone_id;
          }
          return zRows[0]?.zone_id ?? null;
        });
      } catch (err) {
        if (!silent) {
          setError(err instanceof ApiError ? err.detail : "Không thể tải dữ liệu bãi xe.");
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
    void loadAll(false);
  }, [loadAll]);

  // 5s background sync on main view, faster 3s sync while waiting for VietQR bank transfer
  useAutoPolling(
    () => loadAll(true),
    activePayment && activePayment.status === "pending" ? 3000 : 5000,
    Boolean(token),
  );

  const openSession =
    sessions.find(
      (s) => s.status === "active" || s.status === "paid_waiting_exit" || s.status === "exited_unpaid",
    ) ?? null;
  const openSlot = openSession ? slots.find((s) => s.id === openSession.slot_id) ?? null : null;
  const activeBooking = bookings.find((b) => b.status === "confirmed" || b.status === "pending") ?? null;
  const activeBookingSlot = activeBooking ? slots.find((s) => s.id === activeBooking.slot_id) ?? null : null;

  const totalSlots = zones.reduce((acc, z) => acc + z.total_slots, 0);
  const totalAvailable = zones.reduce((acc, z) => acc + z.available_slots, 0);

  // Human-friendly 1-line status + 4-step progress tracker
  let stageLabel = "Chưa gửi xe";
  let stageTone: "neutral" | "warn" | "info" | "ok" | "error" = "neutral";
  let progressIdx = 0; // 0=idle, 1=booked, 2=entered, 3=paid, 4=exited

  if (openSession) {
    if (openSession.status === "paid_waiting_exit") {
      stageLabel = "Đã thanh toán — 15 phút ra cổng";
      stageTone = "ok";
      progressIdx = 3;
    } else if (openSession.status === "exited_unpaid") {
      stageLabel = "Cần thanh toán phí gửi xe";
      stageTone = "error";
      progressIdx = 2;
    } else {
      stageLabel = `Xe đã vào bãi — Ô ${openSlot?.code ?? openSession.slot_code ?? `#${openSession.slot_id}`}`;
      stageTone = "info";
      progressIdx = 2;
    }
  } else if (activeBooking) {
    stageLabel = `Đã đặt ô ${activeBookingSlot?.code ?? `#${activeBooking.slot_id}`}`;
    stageTone = "warn";
    progressIdx = 1;
  } else if (sessions.some((s) => s.status === "completed")) {
    progressIdx = 0;
  }

  const handleFindCar = async (e?: FormEvent) => {
    e?.preventDefault();
    if (!token) return;
    const plateToSearch = findPlateInput.trim();
    try {
      const res = await findParkedCar(token, plateToSearch || undefined);
      setFoundCar(res);
      if (res.found && res.zone_id && res.slot_id) {
        setActiveZoneId(res.zone_id);
        setShowRouteOverlay(true);
        setFindModalOpen(false);
        toast.success(res.message);
      } else {
        setShowRouteOverlay(false);
        toast.info(res.message);
      }
    } catch (err) {
      setShowRouteOverlay(false);
      toast.error(err instanceof ApiError ? err.detail : "Không thể tra cứu vị trí xe.");
    }
  };

  const handleSlotTap = async (slot: SlotResponse) => {
    if (!token) return;
    if (editingLocation) {
      try {
        const res = await updateMyParkedLocation(token, slot.id);
        setFoundCar(res);
        setShowRouteOverlay(true);
        setEditingLocation(false);
        if (res.zone_id) setActiveZoneId(res.zone_id);
        toast.success(res.message);
        await loadAll(true);
      } catch (err) {
        toast.error(err instanceof ApiError ? err.detail : "Không thể cập nhật vị trí ô đỗ.");
      }
      return;
    }

    if (!vehicle) {
      toast.warning("Vui lòng kiểm tra thông tin xe trong mục Tài khoản.");
      setAccountModalOpen(true);
      return;
    }
    const slotZone = zones.find((z) => z.zone_id === slot.zone_id);
    if (slotZone && slotZone.vehicle_type !== vehicle.vehicle_type) {
      toast.warning(`Xe của bạn là ${getVehicleTypeLabel(vehicle.vehicle_type)}, hãy chọn đúng khu vực.`);
      return;
    }
    setBookModalSlot(slot);
  };

  const handleConfirmQuickBooking = async () => {
    if (!token || !vehicle || !bookModalSlot) return;
    setBookingBusy(true);
    try {
      const start = new Date();
      const end = new Date(start.getTime() + 2 * 60 * 60 * 1000);
      await createBooking(token, {
        vehicle_id: vehicle.id,
        slot_id: bookModalSlot.id,
        reserved_start_at: start.toISOString(),
        reserved_end_at: end.toISOString(),
      });
      const bookedCode = bookModalSlot.code;
      setBookModalSlot(null);
      toast.success(`Đặt chỗ thành công ô ${bookedCode} — Giữ chỗ 15 phút.`);
      await loadAll(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể đặt chỗ tại ô này.");
    } finally {
      setBookingBusy(false);
    }
  };

  const handleCancelActiveBooking = async () => {
    if (!token || !activeBooking) return;
    try {
      await cancelBooking(token, activeBooking.id, "Khách hàng hủy đặt chỗ");
      toast.info("Đã hủy đặt chỗ.");
      await loadAll(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể hủy đặt chỗ.");
    }
  };

  const handleCreatePayment = async (sessionId: number) => {
    if (!token) return;
    setCreatingQr(true);
    setCopiedCode(false);
    try {
      const pay = await createSessionPayment(token, sessionId, "qr_bank");
      setActivePayment(pay);
      toast.success("Đã tạo mã VietQR thanh toán.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể tạo mã thanh toán.");
    } finally {
      setCreatingQr(false);
    }
  };

  const lockedMemo =
    activePayment?.transfer_content || activePayment?.transfer_description || activePayment?.payment_code || "";
  const qrImageUrl =
    activePayment?.qr_image_url ??
    (activePayment?.qr_payload && activePayment.qr_payload.startsWith("https://")
      ? activePayment.qr_payload
      : null);

  useEffect(() => {
    setQrImgFailed(false);
  }, [qrImageUrl]);

  const handleCopyTransferCode = async () => {
    if (!lockedMemo) return;
    try {
      await navigator.clipboard.writeText(lockedMemo);
      setCopiedCode(true);
      toast.success("Đã sao chép nội dung chuyển khoản.");
      window.setTimeout(() => setCopiedCode(false), 2500);
    } catch {
      toast.warning("Vui lòng sao chép thủ công nội dung chuyển khoản.");
    }
  };

  const handleConfirmDemoPayment = async () => {
    if (!token || !activePayment || !DEMO_CONFIRM_ENABLED) return;
    setConfirmingDemo(true);
    try {
      const res = await confirmPaymentDemo(token, activePayment.id);
      setActivePayment(res.payment);
      toast.success("Đã thanh toán trước — Bạn có 15 phút rời bãi.");
      await loadAll(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể xác nhận thanh toán thử.");
    } finally {
      setConfirmingDemo(false);
    }
  };

  const handleReissueQr = async () => {
    if (!token || !activePayment) return;
    try {
      const fresh = await reissuePaymentQr(token, activePayment.id);
      setActivePayment(fresh);
      toast.success("Đã tạo mã QR mới.");
    } catch (err) {
      toast.info(err instanceof ApiError ? err.detail : "Mã QR hiện tại vẫn còn hiệu lực.");
    }
  };

  const bookSlotZone = bookModalSlot ? zones.find((z) => z.zone_id === bookModalSlot.zone_id) ?? null : null;
  const bookSlotPrice = bookSlotZone
    ? pricing.find((p) => p.vehicle_type === bookSlotZone.vehicle_type) ?? null
    : null;

  const highlightedSlotId = foundCar?.found
    ? foundCar.slot_id ?? null
    : openSession?.slot_id ?? activeBooking?.slot_id ?? null;
  const highlightedPlate = foundCar?.found
    ? foundCar.plate_number
    : openSession?.entry_plate_number ?? vehicle?.plate_number ?? null;

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}

      {/* THẺ TRẠNG THÁI GỌN + 1 NÚT THANH TOÁN + CHỈ ĐƯỜNG + TÀI KHOẢN */}
      <section className="user-stage-card" aria-label="Trạng thái lượt gửi hiện tại">
        <div
          className="user-stage-card__main"
          role="button"
          tabIndex={0}
          onClick={() => setPaymentModalOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") setPaymentModalOpen(true);
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.55rem", flexWrap: "wrap" }}>
            <StatusBadge tone={stageTone}>{stageLabel}</StatusBadge>
            <span className="muted mono" style={{ fontSize: "0.8rem" }}>
              {totalAvailable} / {totalSlots} ô
            </span>
          </div>
          <h2 className="user-stage-card__title">
            {openSession
              ? `${openSession.entry_plate_number} · ${formatVnd(openSession.total_fee_vnd ?? openSession.estimated_fee_vnd)}`
              : vehicle
                ? `${vehicle.plate_number} · ${getVehicleTypeLabel(vehicle.vehicle_type)}`
                : "Chưa đăng ký xe"}
          </h2>
          <span className="muted" style={{ fontSize: "0.8rem" }}>
            {activeBooking && !openSession
              ? `Giữ chỗ đến ${formatDateTime(activeBooking.grace_expires_at)}`
              : "Chạm ô xanh lá để đặt chỗ hoặc bấm Thanh toán để xem lịch sử"}
          </span>
        </div>

        <div className="user-stage-card__actions">
          <button
            type="button"
            className="btn btn--cta"
            onClick={() => setPaymentModalOpen(true)}
          >
            <QrCode size={16} />
            <span>Thanh toán</span>
          </button>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => {
              if (openSession || activeBooking) {
                setShowRouteOverlay(true);
              }
              setFindModalOpen(true);
            }}
          >
            <MapPin size={16} />
            <span>Chỉ đường</span>
          </button>
          <button
            type="button"
            className="btn btn--ghost"
            onClick={() => setAccountModalOpen(true)}
            aria-label="Tài khoản"
            title="Hồ sơ & Xe của tôi"
          >
            <UserCircle size={18} />
            <span>Tài khoản</span>
          </button>
        </div>
      </section>

      {/* SƠ ĐỒ 16 Ô ĐỖ ĐƠN GIẢN */}
      <section className="card">
        <div className="card__header" style={{ marginBottom: "0.85rem" }}>
          <div>
            <h2>Sơ đồ bãi xe ({totalAvailable} / {totalSlots} ô)</h2>
            <p className="muted">Chạm vào ô xanh lá để đặt chỗ trước.</p>
          </div>
          <div className="filter-row">
            {openSession && (
              <button
                type="button"
                className={`btn btn--sm ${editingLocation ? "btn--cta" : "btn--secondary"}`}
                onClick={() => setEditingLocation((prev) => !prev)}
              >
                {editingLocation ? "Xong chọn ô" : "Cập nhật ô đỗ"}
              </button>
            )}
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadAll(false)}>
              <RefreshCw size={14} />
              <span>Làm mới</span>
            </button>
          </div>
        </div>

        {loading ? (
          <TableSkeleton rows={3} />
        ) : (
          <SpotGrid
            zones={zones}
            slots={slots}
            activeZoneId={activeZoneId}
            onChangeZone={setActiveZoneId}
            highlightedSlotId={highlightedSlotId}
            highlightedPlate={highlightedPlate}
            showRouteOverlay={showRouteOverlay || Boolean(openSession)}
            onSelectSlot={(slot) => void handleSlotTap(slot)}
            selectableStatuses={["available"]}
          />
        )}
      </section>

      {/* POP-UP 1: ĐẶT CHỖ (KHI BẤM Ô XANH) */}
      <DetailModal
        open={Boolean(bookModalSlot)}
        title={bookModalSlot ? `Đặt chỗ ô ${bookModalSlot.code}` : "Đặt chỗ"}
        subtitle="Giữ chỗ 15 phút kể từ lúc xác nhận"
        onClose={() => setBookModalSlot(null)}
        size="sm"
        footer={
          <>
            <button type="button" className="btn btn--secondary" onClick={() => setBookModalSlot(null)}>
              Hủy
            </button>
            <button
              type="button"
              className="btn btn--cta"
              disabled={bookingBusy}
              onClick={() => void handleConfirmQuickBooking()}
            >
              {bookingBusy ? "Đang giữ chỗ..." : "Xác nhận đặt chỗ"}
            </button>
          </>
        }
      >
        <div className="modal-kv-grid">
          <div className="modal-kv">
            <span className="modal-kv__label">Ô đỗ</span>
            <strong className="modal-kv__value mono">{bookModalSlot?.code ?? "—"}</strong>
          </div>
          <div className="modal-kv">
            <span className="modal-kv__label">Biển số mặc định</span>
            <strong className="modal-kv__value mono">{vehicle?.plate_number ?? "—"}</strong>
          </div>
          <div className="modal-kv">
            <span className="modal-kv__label">Khu vực</span>
            <strong className="modal-kv__value">{bookSlotZone?.name ?? "—"}</strong>
          </div>
          <div className="modal-kv">
            <span className="modal-kv__label">Đơn giá</span>
            <strong className="modal-kv__value mono">
              {bookSlotPrice ? formatVnd(bookSlotPrice.base_fee_vnd) : "Đang cập nhật"}
            </strong>
          </div>
        </div>
        {bookSlotPrice && (
          <p className="muted" style={{ fontSize: "0.84rem" }}>
            {formatVnd(bookSlotPrice.base_fee_vnd)} cho {bookSlotPrice.base_minutes} phút đầu, sau đó +{formatVnd(bookSlotPrice.extra_unit_fee_vnd)} / {bookSlotPrice.extra_unit_minutes} phút.
          </p>
        )}
      </DetailModal>

      {/* POP-UP 2: LƯỢT GỬI & THANH TOÁN (4 NẤC + VIETQR + LỊCH SỬ) */}
      <DetailModal
        open={paymentModalOpen}
        title="Lượt gửi & Thanh toán"
        subtitle="Tự động cập nhật trạng thái khi chuyển khoản"
        onClose={() => setPaymentModalOpen(false)}
        size="lg"
      >
        {/* 4-step live tracker */}
        <div className="progress-steps" aria-label="Tiến trình lượt gửi">
          {[
            { idx: 1, label: "Đã đặt chỗ" },
            { idx: 2, label: "Đã vào bãi" },
            { idx: 3, label: "Đã thanh toán" },
            { idx: 4, label: "Đã ra bãi" },
          ].map((step) => {
            const done = progressIdx > step.idx;
            const active = progressIdx === step.idx;
            return (
              <div
                key={step.idx}
                className={`progress-step ${done ? "is-done" : ""} ${active ? "is-active" : ""}`}
              >
                <span className="progress-step__dot mono">{done ? <Check size={12} /> : step.idx}</span>
                <span>{step.label}</span>
              </div>
            );
          })}
        </div>

        {/* Active booking quick info */}
        {activeBooking && !openSession && (
          <div className="locked-field">
            <div>
              <strong>Đã đặt ô <span className="mono">{activeBookingSlot?.code ?? `#${activeBooking.slot_id}`}</span></strong>
              <div className="muted" style={{ fontSize: "0.8rem" }}>
                Giữ chỗ đến {formatDateTime(activeBooking.grace_expires_at)}
              </div>
            </div>
            <div className="filter-row">
              <StatusBadge tone={getBookingStatusMeta(activeBooking.status).tone}>
                {getBookingStatusMeta(activeBooking.status).label}
              </StatusBadge>
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                onClick={() => void handleCancelActiveBooking()}
              >
                <X size={14} /> Hủy đặt chỗ
              </button>
            </div>
          </div>
        )}

        {/* Active session + QR */}
        {openSession ? (
          <div style={{ display: "grid", gap: "0.85rem" }}>
            <div className="modal-kv-grid">
              <div className="modal-kv">
                <span className="modal-kv__label">Biển số &amp; Ô đỗ</span>
                <strong className="modal-kv__value mono">
                  {openSession.entry_plate_number} · Ô {openSlot?.code ?? openSession.slot_code ?? `#${openSession.slot_id}`}
                </strong>
              </div>
              <div className="modal-kv">
                <span className="modal-kv__label">Phí cần thanh toán</span>
                <strong className="modal-kv__value mono">
                  {formatVnd(
                    activePayment && activePayment.session_id === openSession.id && activePayment.amount_vnd > 0
                      ? activePayment.amount_vnd
                      : (openSession.total_fee_vnd ?? openSession.final_fee_vnd ?? openSession.estimated_fee_vnd),
                  )}
                </strong>
              </div>
              <div className="modal-kv">
                <span className="modal-kv__label">Giờ vào</span>
                <strong className="modal-kv__value mono" style={{ fontSize: "0.86rem" }}>
                  {formatDateTime(openSession.check_in_at)}
                </strong>
              </div>
              <div className="modal-kv">
                <span className="modal-kv__label">Thời lượng</span>
                <strong className="modal-kv__value mono">
                  {formatDuration(openSession.duration_minutes)}
                </strong>
              </div>
            </div>

            {openSession.status !== "paid_waiting_exit" && (
              <div className="hero-actions">
                <button
                  type="button"
                  className="btn btn--cta"
                  disabled={creatingQr}
                  onClick={() => void handleCreatePayment(openSession.id)}
                >
                  {creatingQr ? <Loader2 size={15} className="spinner" /> : <QrCode size={15} />}
                  <span>{activePayment ? "Cập nhật mã QR" : "Tạo mã QR thanh toán"}</span>
                </button>
              </div>
            )}

            {activePayment && activePayment.session_id === openSession.id && (
              <div className="qr-box">
                <div style={{ display: "flex", gap: "1rem", alignItems: "flex-start", flexWrap: "wrap", width: "100%" }}>
                  {qrImageUrl && !qrImgFailed ? (
                    <div style={{ background: "#fff", padding: "0.55rem", borderRadius: "8px", border: "1px solid var(--border)" }}>
                      <img
                        src={qrImageUrl}
                        alt={`Mã VietQR ${lockedMemo}`}
                        style={{ width: "176px", height: "176px", objectFit: "contain", display: "block" }}
                        onError={() => setQrImgFailed(true)}
                      />
                    </div>
                  ) : (
                    <div style={{ background: "#fff", padding: "0.55rem", borderRadius: "8px", border: "1px solid var(--border)" }}>
                      <QRCodeSVG value={activePayment.qr_payload || lockedMemo} size={160} level="M" />
                    </div>
                  )}

                  <div style={{ flex: 1, minWidth: "220px", display: "grid", gap: "0.55rem" }}>
                    <StatusBadge tone={activePayment.status === "paid" ? "ok" : "warn"}>
                      {activePayment.status === "paid"
                        ? "Đã thanh toán — Có 15 phút rời bãi"
                        : "Đang chờ nhận tiền..."}
                    </StatusBadge>
                    <div className="locked-field">
                      <span className="muted">Số tiền</span>
                      <strong className="mono">{formatVnd(activePayment.amount_vnd)}</strong>
                    </div>
                    <div className="locked-field">
                      <div>
                        <div className="muted" style={{ fontSize: "0.75rem" }}>Nội dung chuyển khoản</div>
                        <strong className="mono">{lockedMemo}</strong>
                      </div>
                      <button type="button" className="btn btn--secondary btn--sm" onClick={() => void handleCopyTransferCode()}>
                        {copiedCode ? <Check size={13} /> : <Copy size={13} />}
                        <span>{copiedCode ? "Đã chép" : "Chép"}</span>
                      </button>
                    </div>
                    <div className="filter-row">
                      {DEMO_CONFIRM_ENABLED && activePayment.status === "pending" && (
                        <button
                          type="button"
                          className="btn btn--cta btn--sm"
                          disabled={confirmingDemo}
                          onClick={() => void handleConfirmDemoPayment()}
                        >
                          <CheckCircle2 size={14} />
                          <span>{confirmingDemo ? "Đang xử lý..." : "Xác nhận thanh toán thử"}</span>
                        </button>
                      )}
                      {activePayment.status !== "paid" && (
                        <button type="button" className="btn btn--secondary btn--sm" onClick={() => void handleReissueQr()}>
                          <RotateCcw size={13} />
                          <span>Đổi mã QR</span>
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="modal-kv" style={{ textAlign: "center", padding: "1rem" }}>
            <strong style={{ fontSize: "0.95rem" }}>Hiện chưa có xe đang gửi trong bãi</strong>
            <span className="muted">Mã thanh toán sẽ hiện ngay khi xe đi qua cổng vào.</span>
          </div>
        )}

        {/* History list inside Payment modal */}
        <div style={{ display: "grid", gap: "0.55rem" }}>
          <strong style={{ fontSize: "0.9rem" }}>Lịch sử gửi xe ({sessions.length})</strong>
          {sessions.length === 0 ? (
            <p className="muted">Chưa có lượt gửi xe nào.</p>
          ) : (
            <div className="history-list">
              {sessions.map((s) => {
                const meta = getSessionStatusMeta(s.status);
                const fee =
                  s.ticket_type === "monthly"
                    ? 0
                    : (s.total_fee_vnd ?? s.final_fee_vnd ?? s.estimated_fee_vnd);
                return (
                  <button
                    key={s.id}
                    type="button"
                    className="history-row"
                    onClick={() => setInvoiceSession(s)}
                  >
                    <div style={{ display: "grid", gap: "0.15rem" }}>
                      <strong>
                        <span className="mono">{s.entry_plate_number}</span> · Ô{" "}
                        <span className="mono">{s.slot_code ?? `#${s.slot_id}`}</span>
                      </strong>
                      <span className="muted mono" style={{ fontSize: "0.78rem" }}>
                        {formatDateTime(s.check_in_at)}
                      </span>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.65rem" }}>
                      <strong className="mono">{formatVnd(fee)}</strong>
                      <StatusBadge tone={meta.tone}>{meta.label}</StatusBadge>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </DetailModal>

      {/* POP-UP 3: HÓA ĐƠN CHI TIẾT */}
      <DetailModal
        open={Boolean(invoiceSession)}
        title={invoiceSession ? `Hóa đơn ${invoiceSession.session_code}` : "Hóa đơn chi tiết"}
        subtitle="Chi tiết lượt gửi xe"
        onClose={() => setInvoiceSession(null)}
        size="sm"
        footer={
          <button type="button" className="btn btn--cta" onClick={() => setInvoiceSession(null)}>
            Đóng
          </button>
        }
      >
        {invoiceSession && (
          <div className="modal-kv-grid">
            <div className="modal-kv">
              <span className="modal-kv__label">Biển số</span>
              <strong className="modal-kv__value mono">{invoiceSession.entry_plate_number}</strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Ô đỗ</span>
              <strong className="modal-kv__value mono">
                {invoiceSession.slot_code ?? `#${invoiceSession.slot_id}`}
              </strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Loại vé</span>
              <strong className="modal-kv__value">{getTicketTypeLabel(invoiceSession.ticket_type)}</strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Trạng thái</span>
              <StatusBadge tone={getSessionStatusMeta(invoiceSession.status).tone}>
                {getSessionStatusMeta(invoiceSession.status).label}
              </StatusBadge>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Giờ vào</span>
              <strong className="modal-kv__value mono" style={{ fontSize: "0.84rem" }}>
                {formatDateTime(invoiceSession.check_in_at)}
              </strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Giờ ra</span>
              <strong className="modal-kv__value mono" style={{ fontSize: "0.84rem" }}>
                {formatDateTime(invoiceSession.check_out_at)}
              </strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Thời lượng</span>
              <strong className="modal-kv__value mono">{formatDuration(invoiceSession.duration_minutes)}</strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Tổng tiền</span>
              <strong className="modal-kv__value mono">
                {formatVnd(
                  invoiceSession.ticket_type === "monthly"
                    ? 0
                    : (invoiceSession.total_fee_vnd ?? invoiceSession.final_fee_vnd ?? invoiceSession.estimated_fee_vnd),
                )}
              </strong>
            </div>
          </div>
        )}
      </DetailModal>

      {/* POP-UP 4: CHỈ ĐƯỜNG TÌM XE */}
      <DetailModal
        open={findModalOpen}
        title="Chỉ đường tìm xe"
        subtitle="Nhập biển số để định vị nhanh trên sơ đồ"
        onClose={() => setFindModalOpen(false)}
        size="sm"
      >
        <form onSubmit={(e) => void handleFindCar(e)} style={{ display: "grid", gap: "0.8rem" }}>
          <div className="field">
            <label htmlFor="find-car-plate">Biển số xe</label>
            <input
              id="find-car-plate"
              className="input mono"
              value={findPlateInput}
              onChange={(e) => setFindPlateInput(e.target.value)}
              placeholder={vehicle ? vehicle.plate_number : "VD: 51A-123.45"}
            />
          </div>
          <button type="submit" className="btn btn--cta" style={{ width: "100%" }}>
            <Search size={15} />
            <span>Tìm vị trí &amp; Chỉ đường</span>
          </button>
        </form>
      </DetailModal>

      {/* POP-UP 5: HỒ SƠ & XE CỦA TÔI */}
      <DetailModal
        open={accountModalOpen}
        title="Hồ sơ & Xe của tôi"
        subtitle="Quản lý thông tin cá nhân, biển số xe và mật khẩu"
        onClose={() => setAccountModalOpen(false)}
        size="lg"
      >
        <UserVehiclesPage />
      </DetailModal>
    </>
  );
}

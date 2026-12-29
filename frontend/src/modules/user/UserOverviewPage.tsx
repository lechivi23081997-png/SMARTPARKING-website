import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowRight,
  CalendarCheck,
  CarFront,
  MapPin,
  ParkingSquare,
  RefreshCw,
  Save,
  Search,
  X,
} from "lucide-react";
import {
  ApiError,
  cancelBooking,
  createBooking,
  fetchMyBookings,
  fetchMySessions,
  fetchMyVehicle,
  fetchParkingSlots,
  fetchPublicZonesSummary,
  findParkedCar,
  updateMyParkedLocation,
} from "../../api/client";
import { CardGridSkeleton, TableSkeleton } from "../../components/LoadingState";
import { MetricCard } from "../../components/MetricCard";
import { SpotGrid } from "../../components/SpotGrid";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import { useToast } from "../../context/ToastContext";
import { useAutoPolling } from "../../hooks/useAutoPolling";
import type {
  BookingResponse,
  FindCarResponse,
  SessionResponse,
  SlotResponse,
  VehicleResponse,
  ZoneSummaryResponse,
} from "../../types/api";
import {
  formatDateTime,
  formatVnd,
  getBookingStatusMeta,
  getSessionStatusMeta,
  getVehicleTypeLabel,
} from "../../utils/labels";

export function UserOverviewPage() {
  const { token } = useAuth();
  const { navigate } = useRouter();
  const toast = useToast();

  const [vehicle, setVehicle] = useState<VehicleResponse | null>(null);
  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [bookings, setBookings] = useState<BookingResponse[]>([]);
  const [sessions, setSessions] = useState<SessionResponse[]>([]);

  const [activeZoneId, setActiveZoneId] = useState<number | null>(null);
  const [findPlateInput, setFindPlateInput] = useState("");
  const initializedFindPlateRef = useRef(false);
  const [foundCar, setFoundCar] = useState<FindCarResponse | null>(null);
  const [showRouteOverlay, setShowRouteOverlay] = useState(false);
  const [editingLocation, setEditingLocation] = useState(false);

  // 1-tap Quick Booking from Green slot
  const [quickBookSlot, setQuickBookSlot] = useState<SlotResponse | null>(null);
  const [bookingBusy, setBookingBusy] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(
    async (silent = false) => {
      if (!token) return;
      if (!silent) {
        setLoading(true);
        setError(null);
      }
      try {
        const [veh, zRows, sRows, bks, sess] = await Promise.all([
          fetchMyVehicle(token).catch((err) => {
            if (err instanceof ApiError && err.status === 404) return null;
            throw err;
          }),
          fetchPublicZonesSummary(),
          fetchParkingSlots(token),
          fetchMyBookings(token),
          fetchMySessions(token),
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
    [token],
  );

  useEffect(() => {
    void loadAll(false);
  }, [loadAll]);

  useAutoPolling(() => loadAll(true), 5000, Boolean(token));

  const openSession =
    sessions.find((s) => s.status === "active" || s.status === "paid_waiting_exit") ?? null;
  const openSlot = openSession ? slots.find((s) => s.id === openSession.slot_id) ?? null : null;
  const openZone = openSlot ? zones.find((z) => z.zone_id === openSlot.zone_id) ?? null : null;
  const activeBooking = bookings.find((b) => b.status === "confirmed" || b.status === "pending") ?? null;
  const activeBookingSlot = activeBooking ? slots.find((s) => s.id === activeBooking.slot_id) ?? null : null;

  const handleFindCar = async (plateOverride?: string) => {
    if (!token) return;
    setError(null);
    setNotice(null);
    const plateToSearch = (plateOverride ?? findPlateInput).trim();
    try {
      const res = await findParkedCar(token, plateToSearch || undefined);
      setFoundCar(res);
      if (res.found && res.zone_id && res.slot_id) {
        setActiveZoneId(res.zone_id);
        setShowRouteOverlay(true);
        setNotice(res.message);
        toast.success(res.message);
      } else {
        setShowRouteOverlay(false);
        setNotice(res.message);
        toast.info(res.message);
      }
    } catch (err) {
      setShowRouteOverlay(false);
      const msg = err instanceof ApiError ? err.detail : "Không thể tra cứu vị trí xe.";
      setError(msg);
      toast.error(msg);
    }
  };

  const handleFindCarSubmit = (e: FormEvent) => {
    e.preventDefault();
    void handleFindCar();
  };

  const handleSlotTap = async (slot: SlotResponse) => {
    if (!token) return;
    if (editingLocation) {
      setError(null);
      setNotice(null);
      try {
        const res = await updateMyParkedLocation(token, slot.id);
        setFoundCar(res);
        setShowRouteOverlay(true);
        setEditingLocation(false);
        if (res.zone_id) setActiveZoneId(res.zone_id);
        setNotice(res.message);
        toast.success(res.message);
        await loadAll(true);
      } catch (err) {
        const msg = err instanceof ApiError ? err.detail : "Không thể cập nhật vị trí ô đỗ.";
        setError(msg);
        toast.error(msg);
      }
      return;
    }

    if (!vehicle) {
      toast.warning("Vui lòng kiểm tra thông tin phương tiện ở mục Tài khoản trước khi đặt chỗ.");
      return;
    }
    const slotZone = zones.find((z) => z.zone_id === slot.zone_id);
    if (slotZone && slotZone.vehicle_type !== vehicle.vehicle_type) {
      toast.warning(`Xe của bạn là ${getVehicleTypeLabel(vehicle.vehicle_type)}, vui lòng chọn ô thuộc khu vực phù hợp.`);
      return;
    }
    setQuickBookSlot(slot);
  };

  const handleConfirmQuickBooking = async () => {
    if (!token || !vehicle || !quickBookSlot) return;
    setBookingBusy(true);
    setError(null);
    setNotice(null);
    try {
      const start = new Date();
      const end = new Date(start.getTime() + 2 * 60 * 60 * 1000);
      await createBooking(token, {
        vehicle_id: vehicle.id,
        slot_id: quickBookSlot.id,
        reserved_start_at: start.toISOString(),
        reserved_end_at: end.toISOString(),
      });
      const bookedCode = quickBookSlot.code;
      setQuickBookSlot(null);
      const msg = `Đặt chỗ thành công ô ${bookedCode}! Ô đã chuyển màu vàng và giữ chỗ 15 phút.`;
      setNotice(msg);
      toast.success(msg);
      await loadAll(true);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể đặt chỗ tại ô này.";
      setError(msg);
      toast.error(msg);
    } finally {
      setBookingBusy(false);
    }
  };

  const handleCancelActiveBooking = async (bookingId: number) => {
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      await cancelBooking(token, bookingId, "Khách hàng hủy đặt chỗ");
      toast.info("Đã hủy đặt chỗ và trả lại ô trống.");
      await loadAll(true);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể hủy đặt chỗ.";
      setError(msg);
      toast.error(msg);
    }
  };

  const totalSlots = zones.reduce((acc, z) => acc + z.total_slots, 0);
  const totalAvailable = zones.reduce((acc, z) => acc + z.available_slots, 0);

  const highlightedSlotId = foundCar?.found
    ? foundCar.slot_id ?? null
    : openSession?.slot_id ?? activeBooking?.slot_id ?? null;
  const highlightedPlate = foundCar?.found
    ? foundCar.plate_number
    : openSession?.entry_plate_number ?? vehicle?.plate_number ?? null;

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}
      {notice && <div className="alert alert--ok">{notice}</div>}

      {/* THẺ TỔNG QUAN GỌN TRÊN MOBILE */}
      {loading ? (
        <CardGridSkeleton count={3} />
      ) : (
        <section className="metrics-grid" aria-label="Tình trạng xe của bạn">
          <MetricCard
            label="Trạng thái xe"
            icon={<CarFront size={18} />}
            value={
              openSession && openSlot
                ? `Đang đỗ ô ${openSlot.code}`
                : activeBooking && activeBookingSlot
                  ? `Đã đặt ô ${activeBookingSlot.code}`
                  : "Chưa vào bãi"
            }
            hint={
              vehicle
                ? `${vehicle.plate_number} · ${getVehicleTypeLabel(vehicle.vehicle_type)}`
                : "Chưa đăng ký phương tiện"
            }
          />
          <MetricCard
            label="Chỗ trống hiện tại"
            icon={<ParkingSquare size={18} />}
            value={`${totalAvailable} / ${totalSlots} ô`}
            hint={zones.map((z) => `${z.name}: ${z.available_slots}`).join(" · ") || "—"}
          />
          <MetricCard
            label="Phí tạm tính"
            icon={<CalendarCheck size={18} />}
            value={
              openSession
                ? formatVnd(openSession.total_fee_vnd ?? openSession.estimated_fee_vnd)
                : "0 đ"
            }
            hint={openSession ? "Bấm Gửi xe & Thanh toán để quét QR" : "Chạm vào ô màu xanh lá để đặt chỗ ngay"}
          />
        </section>
      )}

      {/* THẺ LƯỢT ĐANG GỬI HOẶC ĐẶT CHỖ HIỆN TẠI */}
      {openSession && (
        <section className="card" style={{ borderLeft: "4px solid var(--accent)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
            <div>
              <strong>Xe {openSession.entry_plate_number}</strong> đang gửi tại{" "}
              <strong className="mono">
                Ô {openSlot?.code ?? openSession.slot_code ?? `#${openSession.slot_id}`}
              </strong>
              {openZone ? ` — ${openZone.name}` : ""} · Vào lúc {formatDateTime(openSession.check_in_at)}
            </div>
            <div className="filter-row">
              <StatusBadge tone={getSessionStatusMeta(openSession.status).tone}>
                {getSessionStatusMeta(openSession.status).label}
              </StatusBadge>
              <button type="button" className="btn btn--sm btn--cta" onClick={() => navigate("/user/sessions")}>
                <span>Thanh toán VietQR</span>
                <ArrowRight size={14} />
              </button>
            </div>
          </div>
        </section>
      )}

      {activeBooking && !openSession && (
        <section className="card" style={{ borderLeft: "4px solid #d97706" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
            <div>
              <strong>Đặt chỗ đang giữ: {activeBooking.booking_code}</strong> —{" "}
              <strong className="mono">Ô {activeBookingSlot?.code ?? `#${activeBooking.slot_id}`}</strong> · Giữ chỗ đến{" "}
              {formatDateTime(activeBooking.grace_expires_at)}
            </div>
            <div className="filter-row">
              <StatusBadge tone={getBookingStatusMeta(activeBooking.status).tone}>
                {getBookingStatusMeta(activeBooking.status).label}
              </StatusBadge>
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                onClick={() => void handleCancelActiveBooking(activeBooking.id)}
              >
                <X size={14} />
                <span>Hủy đặt chỗ</span>
              </button>
            </div>
          </div>
        </section>
      )}

      {/* XÁC NHẬN ĐẶT CHỖ 1 CHẠM */}
      {quickBookSlot && (
        <section className="card" style={{ background: "#fefce8", border: "1px solid #facc15" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
            <div>
              <strong>Xác nhận đặt trước ô {quickBookSlot.code}</strong>
              <p className="muted" style={{ margin: "0.2rem 0 0" }}>
                Biển số {vehicle?.plate_number} · Giữ chỗ 15 phút kể từ bây giờ, ô sẽ chuyển sang màu vàng.
              </p>
            </div>
            <div className="filter-row">
              <button
                type="button"
                className="btn btn--cta btn--sm"
                disabled={bookingBusy}
                onClick={() => void handleConfirmQuickBooking()}
              >
                <CalendarCheck size={14} />
                <span>{bookingBusy ? "Đang giữ chỗ..." : `Đặt ngay ô ${quickBookSlot.code}`}</span>
              </button>
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => setQuickBookSlot(null)}>
                Đóng
              </button>
            </div>
          </div>
        </section>
      )}

      {/* SƠ ĐỒ BÃI XE 16 Ô (TỰ ĐỘNG 5S) & TÌM XE */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Sơ đồ 16 ô đỗ xe (Tự động 5 giây)</h2>
            <p className="muted">
              Chạm trực tiếp vào ô <strong>màu xanh lá (Trống)</strong> để đặt chỗ 1 chạm, hoặc nhập biển số để tìm xe nhanh.
            </p>
          </div>
          <div className="filter-row">
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadAll(false)}>
              <RefreshCw size={14} />
              <span>Làm mới</span>
            </button>
          </div>
        </div>

        <form className="form-grid" onSubmit={handleFindCarSubmit} style={{ marginBottom: "1rem" }}>
          <div className="field">
            <label htmlFor="find-car-plate">Biển số tìm xe nhanh</label>
            <input
              id="find-car-plate"
              className="input mono"
              value={findPlateInput}
              onChange={(e) => setFindPlateInput(e.target.value)}
              placeholder={vehicle ? vehicle.plate_number : "Nhập biển số xe..."}
            />
          </div>
          <button type="submit" className="btn btn--cta">
            <Search size={15} />
            <span>Tìm xe &amp; Chỉ đường</span>
          </button>
          {openSession && (
            <button
              type="button"
              className={`btn ${editingLocation ? "" : "btn--secondary"}`}
              onClick={() => {
                setEditingLocation((prev) => !prev);
                setQuickBookSlot(null);
              }}
            >
              <Save size={15} />
              <span>{editingLocation ? "Xong chọn ô" : "Đổi ô đỗ thực tế"}</span>
            </button>
          )}
          <button type="button" className="btn btn--secondary" onClick={() => navigate("/user/booking")}>
            <MapPin size={15} />
            <span>Đặt lịch theo giờ</span>
          </button>
        </form>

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
    </>
  );
}

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CalendarCheck, CarFront, Loader2, RefreshCw, XCircle } from "lucide-react";
import {
  ApiError,
  cancelBooking,
  createBooking,
  fetchMyBookings,
  fetchMyVehicle,
  fetchParkingSlots,
  fetchPublicPricing,
  fetchPublicZonesSummary,
} from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import { SpotGrid } from "../../components/SpotGrid";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import { useToast } from "../../context/ToastContext";
import { useAutoPolling } from "../../hooks/useAutoPolling";
import type {
  BookingResponse,
  PricingConfigResponse,
  SlotResponse,
  VehicleResponse,
  ZoneSummaryResponse,
} from "../../types/api";
import {
  formatDateTime,
  formatVnd,
  getBookingStatusMeta,
  getVehicleTypeLabel,
} from "../../utils/labels";

function toLocalInputValue(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function UserBookingPage() {
  const { token } = useAuth();
  const { navigate } = useRouter();
  const toast = useToast();

  const [vehicle, setVehicle] = useState<VehicleResponse | null>(null);
  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [pricing, setPricing] = useState<PricingConfigResponse[]>([]);
  const [bookings, setBookings] = useState<BookingResponse[]>([]);
  const [activeZoneId, setActiveZoneId] = useState<number | null>(null);
  const [selectedSlotId, setSelectedSlotId] = useState<number | null>(null);

  const [startAt, setStartAt] = useState(() => toLocalInputValue(new Date(Date.now() + 5 * 60_000)));
  const [endAt, setEndAt] = useState(() => toLocalInputValue(new Date(Date.now() + 125 * 60_000)));
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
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
        const [veh, zoneRows, slotRows, priceRows, bkRows] = await Promise.all([
          fetchMyVehicle(token).catch((err) => {
            if (err instanceof ApiError && err.status === 404) return null;
            throw err;
          }),
          fetchPublicZonesSummary(),
          fetchParkingSlots(token),
          fetchPublicPricing().catch(() => [] as PricingConfigResponse[]),
          fetchMyBookings(token),
        ]);
        setVehicle(veh);
        setZones(zoneRows);
        setSlots(slotRows);
        setPricing(priceRows);
        setBookings(bkRows);

        setActiveZoneId((prev) => {
          const matchingZones = veh
            ? zoneRows.filter((z) => z.vehicle_type === veh.vehicle_type)
            : zoneRows;
          if (prev !== null && matchingZones.some((z) => z.zone_id === prev)) return prev;
          return matchingZones[0]?.zone_id ?? zoneRows[0]?.zone_id ?? null;
        });
      } catch (err) {
        if (!silent) {
          setError(err instanceof ApiError ? err.detail : "Không thể tải danh sách ô đỗ.");
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [token],
  );

  useEffect(() => {
    void loadAll(false);
  }, [loadAll]);

  useAutoPolling(() => loadAll(true), 5000, Boolean(token));

  const selectedSlot = selectedSlotId ? slots.find((s) => s.id === selectedSlotId) : null;
  const eligibleZones = vehicle ? zones.filter((z) => z.vehicle_type === vehicle.vehicle_type) : zones;

  const carPrice = pricing.find((p) => p.vehicle_type === "car");
  const motoPrice = pricing.find((p) => p.vehicle_type === "motorbike");

  const handleBook = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !vehicle || !selectedSlotId) return;
    setError(null);
    setNotice(null);
    setSubmitting(true);
    try {
      const created = await createBooking(token, {
        vehicle_id: vehicle.id,
        slot_id: selectedSlotId,
        reserved_start_at: new Date(startAt).toISOString(),
        reserved_end_at: new Date(endAt).toISOString(),
      });
      const pickedCode = selectedSlot?.code ?? "";
      const msg = `Đặt chỗ thành công ô ${pickedCode} (Mã ${created.booking_code}). Vui lòng đến cổng trong vòng 15 phút kể từ giờ hẹn.`;
      setNotice(msg);
      toast.success(msg);
      setSelectedSlotId(null);
      await loadAll(true);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể đặt chỗ.";
      setError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = async (bookingId: number) => {
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      await cancelBooking(token, bookingId);
      setNotice("Đã hủy đặt chỗ thành công.");
      toast.info("Đã hủy đặt chỗ thành công.");
      await loadAll(true);
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể hủy đặt chỗ.";
      setError(msg);
      toast.error(msg);
    }
  };

  const getSlotCode = (slotId: number) => slots.find((s) => s.id === slotId)?.code ?? `Ô #${slotId}`;

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}
      {notice && <div className="alert alert--ok">{notice}</div>}

      {/* BẢNG GIÁ THAM CHIẾU TỪ API */}
      <section className="card">
        <div className="card__header" style={{ marginBottom: "0.85rem" }}>
          <div>
            <h2>Bảng giá gửi xe tham chiếu</h2>
            <p className="muted">Đọc trực tiếp từ biểu phí đang hiệu lực tại bãi xe (giữ chỗ đặt trước 15 phút).</p>
          </div>
          <StatusBadge tone="info">Minh bạch chi phí</StatusBadge>
        </div>

        <div className="pricing-strip">
          <div className="pricing-strip__item">
            <span className="muted">Vé lượt (Khung đầu)</span>
            <strong className="mono">
              Ô tô: {carPrice ? `${formatVnd(carPrice.base_fee_vnd)} / ${carPrice.base_minutes}p` : "Đang cập nhật"}
            </strong>
            <span className="mono" style={{ fontSize: "0.85rem" }}>
              Xe máy: {motoPrice ? `${formatVnd(motoPrice.base_fee_vnd)} / ${motoPrice.base_minutes}p` : "Đang cập nhật"}
            </span>
          </div>

          <div className="pricing-strip__item">
            <span className="muted">Đơn giá theo giờ / phụ trội</span>
            <strong className="mono">
              Ô tô: {carPrice ? `+${formatVnd(carPrice.extra_unit_fee_vnd)} / ${carPrice.extra_unit_minutes}p` : "Đang cập nhật"}
            </strong>
            <span className="mono" style={{ fontSize: "0.85rem" }}>
              Xe máy: {motoPrice ? `+${formatVnd(motoPrice.extra_unit_fee_vnd)} / ${motoPrice.extra_unit_minutes}p` : "Đang cập nhật"}
            </span>
          </div>

          <div className="pricing-strip__item">
            <span className="muted">Vé tháng hợp lệ</span>
            <strong className="mono">0 đ / lượt gửi</strong>
            <span className="muted" style={{ fontSize: "0.82rem" }}>
              Tự động nhận diện tại cổng ra và mở barie không cần quét QR.
            </span>
          </div>
        </div>
      </section>

      {/* CHỌN Ô ĐỖ TRỰC QUAN & ĐẶT CHỖ */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Chọn ô đỗ &amp; Đặt chỗ ngay</h2>
            <p className="muted">
              Bấm trực tiếp vào ô màu xanh lá (Trống) trên sơ đồ, chọn khung giờ và xác nhận đặt chỗ.
            </p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadAll(false)}>
            <RefreshCw size={14} />
            <span>Làm mới sơ đồ</span>
          </button>
        </div>

        {loading ? (
          <TableSkeleton rows={3} />
        ) : !vehicle ? (
          <EmptyState
            icon={<CarFront size={22} />}
            title="Bạn chưa đăng ký phương tiện"
            description="Cần đăng ký 1 biển số xe chính chủ trước khi thực hiện đặt chỗ trước."
            action={
              <button type="button" className="btn btn--cta btn--sm" onClick={() => navigate("/user/vehicles")}>
                Đăng ký phương tiện ngay
              </button>
            }
          />
        ) : (
          <>
            <form className="form-grid" onSubmit={handleBook} style={{ marginBottom: "1.3rem" }}>
              <div className="field">
                <label>Xe áp dụng</label>
                <input
                  className="input"
                  disabled
                  value={`${vehicle.plate_number} — ${getVehicleTypeLabel(vehicle.vehicle_type)}`}
                />
              </div>
              <div className="field">
                <label>Ô đỗ đã chọn</label>
                <input
                  className="input"
                  disabled
                  value={selectedSlot ? `Ô ${selectedSlot.code}` : "Bấm chọn 1 ô xanh bên dưới"}
                />
              </div>
              <div className="field">
                <label htmlFor="bk-start">Giờ dự kiến vào</label>
                <input
                  id="bk-start"
                  className="input"
                  type="datetime-local"
                  required
                  value={startAt}
                  onChange={(e) => setStartAt(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="bk-end">Giờ dự kiến ra</label>
                <input
                  id="bk-end"
                  className="input"
                  type="datetime-local"
                  required
                  value={endAt}
                  onChange={(e) => setEndAt(e.target.value)}
                />
              </div>
              <button className="btn btn--lg btn--cta" type="submit" disabled={!selectedSlotId || submitting}>
                {submitting ? <Loader2 size={16} className="spinner" /> : <CalendarCheck size={16} />}
                <span>{submitting ? "Đang đặt chỗ..." : "Đặt chỗ ngay"}</span>
              </button>
            </form>

            <SpotGrid
              zones={eligibleZones}
              slots={slots}
              activeZoneId={activeZoneId}
              onChangeZone={setActiveZoneId}
              selectedSlotId={selectedSlotId}
              onSelectSlot={(slot) => setSelectedSlotId(slot.id)}
              selectableStatuses={["available"]}
            />
          </>
        )}
      </section>

      {/* LỊCH SỬ ĐẶT CHỖ */}
      <section className="card">
        <h2>Đặt chỗ của tôi ({bookings.length})</h2>
        {bookings.length === 0 ? (
          <EmptyState
            icon={<CalendarCheck size={22} />}
            title="Chưa có lịch đặt chỗ nào"
            description="Chọn một ô màu xanh lá trên sơ đồ phía trên để giữ chỗ trước 15 phút."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Mã đặt chỗ</th>
                  <th>Vị trí</th>
                  <th>Giờ hẹn vào</th>
                  <th>Hạn giữ chỗ (15 phút)</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {bookings.map((b) => {
                  const meta = getBookingStatusMeta(b.status);
                  return (
                    <tr key={b.id}>
                      <td className="mono">{b.booking_code}</td>
                      <td className="mono"><strong>{getSlotCode(b.slot_id)}</strong></td>
                      <td>{formatDateTime(b.reserved_start_at)}</td>
                      <td>{formatDateTime(b.grace_expires_at)}</td>
                      <td>
                        <StatusBadge tone={meta.tone}>{meta.label}</StatusBadge>
                      </td>
                      <td>
                        {(b.status === "pending" || b.status === "confirmed") && (
                          <button
                            type="button"
                            className="btn btn--secondary btn--sm"
                            onClick={() => void handleCancel(b.id)}
                          >
                            <XCircle size={14} />
                            <span>Hủy đặt chỗ</span>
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
    </>
  );
}

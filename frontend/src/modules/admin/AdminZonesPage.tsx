import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CalendarCheck, Plus, RefreshCw, Wrench } from "lucide-react";
import {
  adminCreatePricing,
  adminCreateSlot,
  adminCreateZone,
  adminListBookings,
  adminUpdateSlotStatus,
  ApiError,
  fetchParkingSlots,
  fetchPublicPricing,
  fetchPublicZonesSummary,
} from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import type {
  AdminBookingItemResponse,
  PricingConfigResponse,
  SlotResponse,
  ZoneSummaryResponse,
} from "../../types/api";
import {
  formatDateTime,
  formatVnd,
  getBookingStatusMeta,
  getSlotStatusMeta,
  getSlotTypeLabel,
  getVehicleTypeLabel,
} from "../../utils/labels";

export function AdminZonesPage() {
  const { token } = useAuth();
  const toast = useToast();

  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [pricing, setPricing] = useState<PricingConfigResponse[]>([]);
  const [bookings, setBookings] = useState<AdminBookingItemResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [zoneCode, setZoneCode] = useState("");
  const [zoneName, setZoneName] = useState("");
  const [zoneType, setZoneType] = useState<"car" | "motorbike">("car");
  const [zoneFloor, setZoneFloor] = useState("1");

  const [slotZoneId, setSlotZoneId] = useState("");
  const [slotCode, setSlotCode] = useState("");
  const [slotType, setSlotType] = useState<"standard" | "ev" | "disabled" | "vip">("standard");

  const [prZoneId, setPrZoneId] = useState("");
  const [prType, setPrType] = useState<"car" | "motorbike">("car");
  const [prName, setPrName] = useState("");
  const [prBaseMin, setPrBaseMin] = useState("60");
  const [prBaseFee, setPrBaseFee] = useState("20000");
  const [prExtraMin, setPrExtraMin] = useState("30");
  const [prExtraFee, setPrExtraFee] = useState("10000");

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [z, s, p, b] = await Promise.all([
        fetchPublicZonesSummary(),
        fetchParkingSlots(token),
        fetchPublicPricing(),
        adminListBookings(token),
      ]);
      setZones(z);
      setSlots(s);
      setPricing(p);
      setBookings(b);
      if (z.length > 0 && !slotZoneId) {
        setSlotZoneId(String(z[0].zone_id));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tải dữ liệu khu vực, bảng giá và đặt chỗ.");
    } finally {
      setLoading(false);
    }
  }, [token, slotZoneId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreateZone = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      const z = await adminCreateZone(token, {
        code: zoneCode,
        name: zoneName,
        vehicle_type: zoneType,
        floor: zoneFloor,
      });
      setZoneCode("");
      setZoneName("");
      setNotice(`Đã thêm khu vực ${z.name} (${z.code}).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tạo khu vực.");
    }
  };

  const handleCreateSlot = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      const s = await adminCreateSlot(token, {
        zone_id: Number(slotZoneId),
        code: slotCode,
        slot_type: slotType,
      });
      setSlotCode("");
      setNotice(`Đã thêm ô đỗ ${s.code}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể thêm ô đỗ.");
    }
  };

  const handleToggleSlotStatus = async (slot: SlotResponse, nextStatus: "available" | "maintenance") => {
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      await adminUpdateSlotStatus(
        token,
        slot.id,
        nextStatus,
        nextStatus === "maintenance" ? `Chuyển ô ${slot.code} sang bảo trì` : `Mở lại ô ${slot.code} hoạt động`,
      );
      const msg = `Đã cập nhật trạng thái ô ${slot.code} thành ${nextStatus === "maintenance" ? "Bảo trì" : "Trống"}.`;
      setNotice(msg);
      toast.success(msg);
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể đổi trạng thái ô đỗ.";
      setError(msg);
      toast.error(msg);
    }
  };

  const applyPricingPreset = (kind: "car_single" | "moto_single" | "car_monthly" | "moto_monthly") => {
    if (kind === "car_single") {
      setPrType("car");
      setPrName("Vé lượt Ô tô (theo giờ)");
      setPrBaseMin("60");
      setPrBaseFee("20000");
      setPrExtraMin("30");
      setPrExtraFee("10000");
    } else if (kind === "moto_single") {
      setPrType("motorbike");
      setPrName("Vé lượt Xe máy (theo giờ)");
      setPrBaseMin("120");
      setPrBaseFee("5000");
      setPrExtraMin("60");
      setPrExtraFee("2000");
    } else if (kind === "car_monthly") {
      setPrType("car");
      setPrName("Vé tháng Ô tô (miễn phí lượt)");
      setPrBaseMin("60");
      setPrBaseFee("0");
      setPrExtraMin("60");
      setPrExtraFee("0");
    } else {
      setPrType("motorbike");
      setPrName("Vé tháng Xe máy (miễn phí lượt)");
      setPrBaseMin("60");
      setPrBaseFee("0");
      setPrExtraMin("60");
      setPrExtraFee("0");
    }
  };

  const handleCreatePricing = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setNotice(null);
    try {
      const cfg = await adminCreatePricing(token, {
        zone_id: prZoneId.trim() ? Number(prZoneId) : null,
        vehicle_type: prType,
        name: prName,
        base_minutes: Number(prBaseMin),
        base_fee_vnd: Number(prBaseFee),
        extra_unit_minutes: Number(prExtraMin),
        extra_unit_fee_vnd: Number(prExtraFee),
        effective_from: new Date().toISOString(),
      });
      setPrName("");
      const msg = `Đã áp dụng bảng giá mới: ${cfg.name}.`;
      setNotice(msg);
      toast.success(msg);
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể lưu bảng giá.";
      setError(msg);
      toast.error(msg);
    }
  };

  const getZoneName = (zoneId: number | null) => {
    if (zoneId === null) return "Toàn bãi (Mặc định)";
    const found = zones.find((z) => z.zone_id === zoneId);
    return found ? found.name : `Khu #${zoneId}`;
  };

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}
      {notice && <div className="alert alert--info">{notice}</div>}

      <section className="split-grid">
        <article className="card">
          <h2>Thêm khu vực đỗ xe</h2>
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleCreateZone}>
            <div className="field">
              <label htmlFor="z-code">Mã khu vực (VD: CAR-C, MOTO-D)</label>
              <input id="z-code" className="input" required value={zoneCode} onChange={(e) => setZoneCode(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="z-name">Tên khu vực</label>
              <input id="z-name" className="input" required value={zoneName} onChange={(e) => setZoneName(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="z-type">Loại xe</label>
              <select id="z-type" className="select" value={zoneType} onChange={(e) => setZoneType(e.target.value as "car" | "motorbike")}>
                <option value="car">Ô tô</option>
                <option value="motorbike">Xe máy</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="z-floor">Tầng</label>
              <input id="z-floor" className="input" required value={zoneFloor} onChange={(e) => setZoneFloor(e.target.value)} />
            </div>
            <button className="btn" type="submit">
              <Plus size={15} />
              <span>Thêm khu vực</span>
            </button>
          </form>
        </article>

        <article className="card">
          <h2>Thêm ô đỗ mới</h2>
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleCreateSlot}>
            <div className="field">
              <label htmlFor="s-zone">Thuộc khu vực</label>
              <select id="s-zone" className="select" required value={slotZoneId} onChange={(e) => setSlotZoneId(e.target.value)}>
                {zones.map((z) => (
                  <option key={z.zone_id} value={z.zone_id}>
                    {z.name} ({getVehicleTypeLabel(z.vehicle_type)})
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="s-code">Ký hiệu ô đỗ (VD: A09)</label>
              <input id="s-code" className="input" required value={slotCode} onChange={(e) => setSlotCode(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="s-type">Loại ô</label>
              <select id="s-type" className="select" value={slotType} onChange={(e) => setSlotType(e.target.value as "standard" | "ev" | "disabled" | "vip")}>
                <option value="standard">Tiêu chuẩn</option>
                <option value="ev">Sạc điện</option>
                <option value="disabled">Ưu tiên</option>
                <option value="vip">VIP</option>
              </select>
            </div>
            <button className="btn" type="submit" disabled={zones.length === 0}>
              <Plus size={15} />
              <span>Thêm ô đỗ</span>
            </button>
          </form>
        </article>
      </section>

      {/* Thiết lập bảng giá (Vé lượt / theo giờ / vé tháng) */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Thiết lập bảng giá (Vé lượt, theo giờ &amp; Vé tháng)</h2>
            <p className="muted">Chọn nhanh mẫu gói giá hoặc tùy chỉnh đơn giá theo khu vực và loại xe.</p>
          </div>
          <div className="filter-row">
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => applyPricingPreset("car_single")}>
              Mẫu Vé lượt Ô tô
            </button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => applyPricingPreset("moto_single")}>
              Mẫu Vé lượt Xe máy
            </button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => applyPricingPreset("car_monthly")}>
              Mẫu Vé tháng Ô tô
            </button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => applyPricingPreset("moto_monthly")}>
              Mẫu Vé tháng Xe máy
            </button>
          </div>
        </div>

        <form className="form-grid" onSubmit={handleCreatePricing}>
          <div className="field">
            <label htmlFor="pr-zone">Áp dụng cho khu vực</label>
            <select id="pr-zone" className="select" value={prZoneId} onChange={(e) => setPrZoneId(e.target.value)}>
              <option value="">Toàn bãi (Mặc định)</option>
              {zones.map((z) => (
                <option key={z.zone_id} value={z.zone_id}>{z.name}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="pr-type">Loại xe</label>
            <select id="pr-type" className="select" value={prType} onChange={(e) => setPrType(e.target.value as "car" | "motorbike")}>
              <option value="car">Ô tô</option>
              <option value="motorbike">Xe máy</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="pr-name">Tên gói giá</label>
            <input id="pr-name" className="input" required value={prName} onChange={(e) => setPrName(e.target.value)} placeholder="Bảng giá Ô tô tiêu chuẩn" />
          </div>
          <div className="field">
            <label htmlFor="pr-bm">Thời gian đầu (phút)</label>
            <input id="pr-bm" className="input" type="number" min={0} required value={prBaseMin} onChange={(e) => setPrBaseMin(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="pr-bf">Phí mở đầu (VND)</label>
            <input id="pr-bf" className="input" type="number" min={0} required value={prBaseFee} onChange={(e) => setPrBaseFee(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="pr-em">Mỗi khung thêm (phút)</label>
            <input id="pr-em" className="input" type="number" min={1} required value={prExtraMin} onChange={(e) => setPrExtraMin(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="pr-ef">Phí tính thêm (VND)</label>
            <input id="pr-ef" className="input" type="number" min={0} required value={prExtraFee} onChange={(e) => setPrExtraFee(e.target.value)} />
          </div>
          <button className="btn" type="submit" style={{ alignSelf: "end" }}>Lưu bảng giá</button>
        </form>

        <div className="table-scroll" style={{ marginTop: "1rem" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Tên gói giá</th>
                <th>Phạm vi</th>
                <th>Loại xe</th>
                <th>Phí mở đầu</th>
                <th>Phí tính thêm</th>
              </tr>
            </thead>
            <tbody>
              {pricing.map((p) => (
                <tr key={p.id}>
                  <td><strong>{p.name}</strong></td>
                  <td>{getZoneName(p.zone_id)}</td>
                  <td>{getVehicleTypeLabel(p.vehicle_type)}</td>
                  <td className="mono">{formatVnd(p.base_fee_vnd)} / {p.base_minutes} phút</td>
                  <td className="mono">+{formatVnd(p.extra_unit_fee_vnd)} / {p.extra_unit_minutes} phút</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Danh sách ô đỗ + bật/tắt bảo trì */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Danh sách ô đỗ ({slots.length})</h2>
            <p className="muted">Có thể chuyển nhanh ô trống sang trạng thái Bảo trì khi sửa chữa mặt bằng.</p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadAll()}>
            <RefreshCw size={14} />
            <span>Làm mới</span>
          </button>
        </div>
        {loading ? (
          <TableSkeleton rows={4} />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Ô đỗ</th>
                  <th>Khu vực</th>
                  <th>Loại ô</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {slots.map((s) => {
                  const meta = getSlotStatusMeta(s.status);
                  const canToggle = s.status === "available" || s.status === "maintenance" || s.status === "blocked";
                  return (
                    <tr key={s.id}>
                      <td className="mono"><strong>{s.code}</strong></td>
                      <td>{getZoneName(s.zone_id)}</td>
                      <td>{getSlotTypeLabel(s.slot_type)}</td>
                      <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                      <td>
                        {canToggle ? (
                          <button
                            type="button"
                            className="btn btn--secondary btn--sm"
                            onClick={() =>
                              void handleToggleSlotStatus(
                                s,
                                s.status === "available" ? "maintenance" : "available",
                              )
                            }
                          >
                            <Wrench size={13} />
                            <span>{s.status === "available" ? "Chuyển bảo trì" : "Mở lại ô trống"}</span>
                          </button>
                        ) : (
                          <span className="muted">Đang sử dụng</span>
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

      {/* Danh sách đặt chỗ (Bookings) */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Danh sách đặt chỗ trước ({bookings.length})</h2>
            <p className="muted">Theo dõi toàn bộ lượt đặt chỗ trước của khách hàng và thời hạn giữ chỗ 15 phút.</p>
          </div>
        </div>
        {bookings.length === 0 ? (
          <EmptyState
            icon={<CalendarCheck size={22} />}
            title="Chưa có lịch đặt chỗ nào"
            description="Toàn bộ các lượt đặt chỗ trước của khách hàng sẽ hiển thị và cập nhật trạng thái tại đây."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Mã đặt chỗ</th>
                  <th>Biển số</th>
                  <th>Ô đỗ</th>
                  <th>Khung giờ giữ chỗ</th>
                  <th>Hạn đến (15p)</th>
                  <th>Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {bookings.map((b) => {
                  const meta = getBookingStatusMeta(b.status);
                  return (
                    <tr key={b.id}>
                      <td className="mono"><strong>{b.booking_code}</strong></td>
                      <td className="mono">{b.plate_number ?? `Xe #${b.vehicle_id}`}</td>
                      <td className="mono">{b.slot_code ?? `#${b.slot_id}`}</td>
                      <td>
                        {formatDateTime(b.reserved_start_at)} → {formatDateTime(b.reserved_end_at)}
                      </td>
                      <td>{formatDateTime(b.grace_expires_at)}</td>
                      <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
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

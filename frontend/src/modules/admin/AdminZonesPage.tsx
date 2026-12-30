import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Plus, RefreshCw, Wrench } from "lucide-react";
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
import { DetailModal } from "../../components/DetailModal";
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

  // Modals
  const [selectedSlot, setSelectedSlot] = useState<SlotResponse | null>(null);
  const [addZoneOpen, setAddZoneOpen] = useState(false);
  const [addSlotOpen, setAddSlotOpen] = useState(false);
  const [addPricingOpen, setAddPricingOpen] = useState(false);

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
      setError(err instanceof ApiError ? err.detail : "Không thể tải dữ liệu bãi đỗ xe.");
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
    try {
      const z = await adminCreateZone(token, {
        code: zoneCode,
        name: zoneName,
        vehicle_type: zoneType,
        floor: zoneFloor,
      });
      setZoneCode("");
      setZoneName("");
      setAddZoneOpen(false);
      toast.success(`Đã thêm khu vực ${z.name}.`);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể tạo khu vực.");
    }
  };

  const handleCreateSlot = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    try {
      const s = await adminCreateSlot(token, {
        zone_id: Number(slotZoneId),
        code: slotCode,
        slot_type: slotType,
      });
      setSlotCode("");
      setAddSlotOpen(false);
      toast.success(`Đã thêm ô đỗ ${s.code}.`);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể thêm ô đỗ.");
    }
  };

  const handleToggleSlotStatus = async (slot: SlotResponse, nextStatus: "available" | "maintenance") => {
    if (!token) return;
    try {
      await adminUpdateSlotStatus(
        token,
        slot.id,
        nextStatus,
        nextStatus === "maintenance" ? `Chuyển ô ${slot.code} sang bảo trì` : `Mở lại ô ${slot.code} hoạt động`,
      );
      toast.success(`Đã cập nhật ô ${slot.code} → ${nextStatus === "maintenance" ? "Bảo trì" : "Trống"}.`);
      setSelectedSlot(null);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể đổi trạng thái ô đỗ.");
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
      setAddPricingOpen(false);
      toast.success(`Đã áp dụng bảng giá: ${cfg.name}.`);
      await loadAll();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể lưu bảng giá.");
    }
  };

  const getZoneName = (zoneId: number | null) => {
    if (zoneId === null) return "Toàn bãi";
    return zones.find((z) => z.zone_id === zoneId)?.name ?? `Khu #${zoneId}`;
  };

  const selectedSlotMeta = selectedSlot ? getSlotStatusMeta(selectedSlot.status) : null;
  const selectedSlotCanToggle =
    selectedSlot &&
    (selectedSlot.status === "available" ||
      selectedSlot.status === "maintenance" ||
      selectedSlot.status === "blocked");

  return (
    <>
      {error && <div className="alert alert--error">{error}</div>}

      {/* Tổng quan sức chứa theo khu vực + nút thêm mở Pop-up */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Sơ đồ &amp; Khu vực ({slots.length} ô)</h2>
            <p className="muted">Bấm vào từng ô đỗ để xem chi tiết hoặc chuyển bảo trì.</p>
          </div>
          <div className="filter-row">
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => setAddZoneOpen(true)}>
              <Plus size={14} /> Thêm khu
            </button>
            <button type="button" className="btn btn--cta btn--sm" onClick={() => setAddSlotOpen(true)}>
              <Plus size={14} /> Thêm ô đỗ
            </button>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => void loadAll()}>
              <RefreshCw size={14} />
            </button>
          </div>
        </div>

        <div className="metrics-grid" style={{ marginBottom: "1rem" }}>
          {zones.map((z) => (
            <div key={z.zone_id} className="metric-card">
              <div className="metric-card__top">
                <span className="metric-card__label">{z.name} · Tầng {z.floor}</span>
                <StatusBadge tone={z.available_slots > 0 ? "ok" : "error"}>
                  {z.available_slots} trống
                </StatusBadge>
              </div>
              <strong className="metric-card__value mono">
                {z.available_slots}/{z.total_slots}
              </strong>
              <span className="metric-card__hint">
                {getVehicleTypeLabel(z.vehicle_type)} · Có xe {z.occupied_slots} · Đặt {z.reserved_slots}
              </span>
            </div>
          ))}
        </div>

        {loading ? (
          <TableSkeleton rows={3} />
        ) : (
          <div className="admin-slot-grid">
            {slots.map((s) => {
              const meta = getSlotStatusMeta(s.status);
              return (
                <button
                  key={s.id}
                  type="button"
                  className={`spot-tile spot-tile--${s.status}`}
                  onClick={() => setSelectedSlot(s)}
                  data-admin-slot={s.code}
                >
                  <div className="spot-tile__top">
                    <span className="mono spot-tile__code">{s.code}</span>
                    <StatusBadge tone={meta.tone}>{meta.label}</StatusBadge>
                  </div>
                  <span className="spot-tile__plate">{getZoneName(s.zone_id)}</span>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Bảng giá hiện hành */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Bảng giá ({pricing.length})</h2>
            <p className="muted">Đơn giá áp dụng tự động khi xe rời bãi.</p>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => setAddPricingOpen(true)}>
            <Plus size={14} /> Thêm bảng giá
          </button>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Gói giá</th>
                <th>Loại xe</th>
                <th>Phạm vi</th>
                <th className="col-num">Phí đầu</th>
                <th className="col-num">Phí thêm</th>
              </tr>
            </thead>
            <tbody>
              {pricing.map((p) => (
                <tr key={p.id}>
                  <td><strong>{p.name}</strong></td>
                  <td>{getVehicleTypeLabel(p.vehicle_type)}</td>
                  <td>{getZoneName(p.zone_id)}</td>
                  <td className="mono col-num">{formatVnd(p.base_fee_vnd)} / {p.base_minutes}p</td>
                  <td className="mono col-num">+{formatVnd(p.extra_unit_fee_vnd)} / {p.extra_unit_minutes}p</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Đặt chỗ gần đây */}
      <section className="card">
        <div className="card__header">
          <div>
            <h2>Đặt chỗ trước ({bookings.length})</h2>
            <p className="muted">Theo dõi khách giữ chỗ 15 phút.</p>
          </div>
        </div>
        {bookings.length === 0 ? (
          <p className="muted">Chưa có đặt chỗ nào.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Mã đặt chỗ</th>
                  <th>Biển số</th>
                  <th>Ô đỗ</th>
                  <th>Hạn giữ chỗ</th>
                  <th>Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {bookings.slice(0, 15).map((b) => {
                  const meta = getBookingStatusMeta(b.status);
                  return (
                    <tr key={b.id}>
                      <td className="mono"><strong>{b.booking_code}</strong></td>
                      <td className="mono">{b.plate_number ?? `#${b.vehicle_id}`}</td>
                      <td className="mono">{b.slot_code ?? `#${b.slot_id}`}</td>
                      <td className="mono">{formatDateTime(b.grace_expires_at)}</td>
                      <td><StatusBadge tone={meta.tone}>{meta.label}</StatusBadge></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* POP-UP: CHI TIẾT & CHỈNH SỬA Ô ĐỖ */}
      <DetailModal
        open={Boolean(selectedSlot)}
        title={selectedSlot ? `Chi tiết ô ${selectedSlot.code}` : "Chi tiết ô đỗ"}
        subtitle={selectedSlot ? getZoneName(selectedSlot.zone_id) : undefined}
        onClose={() => setSelectedSlot(null)}
        size="sm"
        footer={
          <>
            <button type="button" className="btn btn--secondary" onClick={() => setSelectedSlot(null)}>
              Đóng
            </button>
            {selectedSlot && selectedSlotCanToggle && (
              <button
                type="button"
                className="btn btn--cta"
                onClick={() =>
                  void handleToggleSlotStatus(
                    selectedSlot,
                    selectedSlot.status === "available" ? "maintenance" : "available",
                  )
                }
              >
                <Wrench size={14} />
                <span>{selectedSlot.status === "available" ? "Chuyển bảo trì" : "Mở lại ô trống"}</span>
              </button>
            )}
          </>
        }
      >
        {selectedSlot && selectedSlotMeta && (
          <div className="modal-kv-grid">
            <div className="modal-kv">
              <span className="modal-kv__label">Ký hiệu ô</span>
              <strong className="modal-kv__value mono">{selectedSlot.code}</strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Trạng thái</span>
              <StatusBadge tone={selectedSlotMeta.tone}>{selectedSlotMeta.label}</StatusBadge>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Khu vực</span>
              <strong className="modal-kv__value">{getZoneName(selectedSlot.zone_id)}</strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Loại ô</span>
              <strong className="modal-kv__value">{getSlotTypeLabel(selectedSlot.slot_type)}</strong>
            </div>
          </div>
        )}
      </DetailModal>

      {/* POP-UP: THÊM KHU VỰC */}
      <DetailModal open={addZoneOpen} title="Thêm khu vực mới" onClose={() => setAddZoneOpen(false)} size="sm">
        <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleCreateZone}>
          <div className="field">
            <label htmlFor="z-code">Mã khu vực (VD: CAR-C)</label>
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
          <button className="btn btn--cta" type="submit">Lưu khu vực</button>
        </form>
      </DetailModal>

      {/* POP-UP: THÊM Ô ĐỖ */}
      <DetailModal open={addSlotOpen} title="Thêm ô đỗ mới" onClose={() => setAddSlotOpen(false)} size="sm">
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
            <input id="s-code" className="input mono" required value={slotCode} onChange={(e) => setSlotCode(e.target.value)} />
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
          <button className="btn btn--cta" type="submit" disabled={zones.length === 0}>Lưu ô đỗ</button>
        </form>
      </DetailModal>

      {/* POP-UP: THÊM BẢNG GIÁ */}
      <DetailModal open={addPricingOpen} title="Thêm bảng giá mới" onClose={() => setAddPricingOpen(false)} size="md">
        <div className="filter-row">
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => applyPricingPreset("car_single")}>Vé lượt Ô tô</button>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => applyPricingPreset("moto_single")}>Vé lượt Xe máy</button>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => applyPricingPreset("car_monthly")}>Vé tháng Ô tô</button>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => applyPricingPreset("moto_monthly")}>Vé tháng Xe máy</button>
        </div>
        <form className="form-grid" onSubmit={handleCreatePricing}>
          <div className="field">
            <label htmlFor="pr-zone">Khu vực</label>
            <select id="pr-zone" className="select" value={prZoneId} onChange={(e) => setPrZoneId(e.target.value)}>
              <option value="">Toàn bãi</option>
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
            <input id="pr-name" className="input" required value={prName} onChange={(e) => setPrName(e.target.value)} placeholder="Vé lượt Ô tô" />
          </div>
          <div className="field">
            <label htmlFor="pr-bm">Thời gian đầu (phút)</label>
            <input id="pr-bm" className="input mono" type="number" min={0} required value={prBaseMin} onChange={(e) => setPrBaseMin(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="pr-bf">Phí đầu (VND)</label>
            <input id="pr-bf" className="input mono" type="number" min={0} required value={prBaseFee} onChange={(e) => setPrBaseFee(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="pr-em">Mỗi khung thêm (phút)</label>
            <input id="pr-em" className="input mono" type="number" min={1} required value={prExtraMin} onChange={(e) => setPrExtraMin(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="pr-ef">Phí thêm (VND)</label>
            <input id="pr-ef" className="input mono" type="number" min={0} required value={prExtraFee} onChange={(e) => setPrExtraFee(e.target.value)} />
          </div>
          <button className="btn btn--cta" type="submit" style={{ alignSelf: "end" }}>Lưu bảng giá</button>
        </form>
      </DetailModal>
    </>
  );
}

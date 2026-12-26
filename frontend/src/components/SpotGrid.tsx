import { ArrowRight, Compass, MapPin } from "lucide-react";
import type { SlotResponse, ZoneSummaryResponse } from "../types/api";
import { getSlotStatusMeta, getSlotTypeLabel, getVehicleTypeLabel } from "../utils/labels";
import { EmptyState } from "./EmptyState";
import { StatusBadge } from "./StatusBadge";

interface SpotGridProps {
  zones: ZoneSummaryResponse[];
  slots: SlotResponse[];
  activeZoneId?: number | null;
  onChangeZone?: (zoneId: number) => void;
  selectedSlotId?: number | null;
  highlightedSlotId?: number | null;
  highlightedPlate?: string | null;
  showRouteOverlay?: boolean;
  onSelectSlot?: (slot: SlotResponse) => void;
  selectableStatuses?: string[];
  plateBySlotId?: Map<number, string>;
}

export function SpotGrid({
  zones,
  slots,
  activeZoneId,
  onChangeZone,
  selectedSlotId,
  highlightedSlotId,
  highlightedPlate,
  showRouteOverlay = false,
  onSelectSlot,
  selectableStatuses,
  plateBySlotId,
}: SpotGridProps) {
  if (zones.length === 0) {
    return (
      <EmptyState
        icon={<MapPin size={22} />}
        title="Chưa có khu vực đỗ xe hoạt động"
        description="Hệ thống sẽ tự hiển thị bản đồ ô đỗ ngay khi quản trị viên kích hoạt khu vực."
      />
    );
  }

  const currentZone =
    zones.find((z) => z.zone_id === activeZoneId) ??
    (highlightedSlotId
      ? zones.find((z) => slots.some((s) => s.id === highlightedSlotId && s.zone_id === z.zone_id))
      : undefined) ??
    zones[0];

  const zoneSlots = slots.filter((s) => s.zone_id === currentZone.zone_id);
  const splitIdx = Math.max(1, Math.ceil(zoneSlots.length / 2));
  const topRow = zoneSlots.slice(0, splitIdx);
  const bottomRow = zoneSlots.slice(splitIdx);
  const cols = Math.max(1, topRow.length);

  const highlightedTopIdx = topRow.findIndex((s) => s.id === highlightedSlotId);
  const highlightedBottomIdx = bottomRow.findIndex((s) => s.id === highlightedSlotId);
  const hasHighlightedInZone = highlightedTopIdx >= 0 || highlightedBottomIdx >= 0;
  const targetSlot = hasHighlightedInZone
    ? zoneSlots.find((s) => s.id === highlightedSlotId) ?? null
    : null;

  let routePoints = "";
  let targetX = 0;
  let targetY = 160;
  let directionHint = "";

  if (showRouteOverlay && hasHighlightedInZone && targetSlot) {
    const isTop = highlightedTopIdx >= 0;
    const colIdx = isTop ? highlightedTopIdx : highlightedBottomIdx;
    const activeCols = isTop ? Math.max(1, topRow.length) : Math.max(1, bottomRow.length);
    targetX = Math.round(((colIdx + 0.5) / activeCols) * 920 + 40);
    targetY = isTop ? 108 : 212;
    routePoints = `28,160 ${targetX},160 ${targetX},${targetY}`;
    directionHint = `Từ Lối vào ${currentZone.name} (Tầng ${currentZone.floor}) đi thẳng trục chính rồi rẽ ${isTop ? "trái (hàng trên)" : "phải (hàng dưới)"} vào ô ${targetSlot.code}.`;
  }

  const renderTile = (slot: SlotResponse) => {
    const meta = getSlotStatusMeta(slot.status);
    const isSelected = selectedSlotId === slot.id;
    const isHighlighted = highlightedSlotId === slot.id;
    const isClickable =
      Boolean(onSelectSlot) &&
      (!selectableStatuses || selectableStatuses.includes(slot.status));
    const displayPlate =
      (isHighlighted && highlightedPlate) || plateBySlotId?.get(slot.id) || null;

    return (
      <button
        key={slot.id}
        type="button"
        className={`spot-tile spot-tile--${slot.status} ${isSelected ? "is-selected" : ""} ${isHighlighted ? "is-highlighted" : ""}`}
        onClick={() => isClickable && onSelectSlot?.(slot)}
        disabled={Boolean(onSelectSlot) && !isClickable}
        data-slot-code={slot.code}
      >
        <div className="spot-tile__top">
          <span className="mono spot-tile__code">{slot.code}</span>
          <StatusBadge tone={isHighlighted ? "info" : meta.tone}>
            {isHighlighted ? "Xe của bạn" : meta.label}
          </StatusBadge>
        </div>
        <span className="spot-tile__plate mono">
          {displayPlate ?? getSlotTypeLabel(slot.slot_type)}
        </span>
      </button>
    );
  };

  return (
    <div>
      {zones.length > 1 && onChangeZone && (
        <div className="zone-tabs" role="tablist" aria-label="Chọn khu vực bãi xe">
          {zones.map((z) => {
            const active = z.zone_id === currentZone.zone_id;
            return (
              <button
                key={z.zone_id}
                type="button"
                role="tab"
                aria-selected={active}
                className={`zone-tab ${active ? "is-active" : ""}`}
                onClick={() => onChangeZone(z.zone_id)}
              >
                <span>{z.name}</span>
                <span className="mono" style={{ fontSize: "0.78rem", opacity: 0.9 }}>
                  ({z.available_slots}/{z.total_slots} trống)
                </span>
              </button>
            );
          })}
        </div>
      )}

      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "0.75rem",
          flexWrap: "wrap",
          marginBottom: "0.8rem",
        }}
      >
        <div>
          <strong>{currentZone.name}</strong>{" "}
          <span className="muted">
            · Tầng {currentZone.floor} · {getVehicleTypeLabel(currentZone.vehicle_type)}
          </span>
        </div>
        <div className="legend-row">
          <span><i className="legend-dot legend-dot--ok" />Trống</span>
          <span><i className="legend-dot legend-dot--error" />Có xe</span>
          <span><i className="legend-dot legend-dot--warn" />Đã đặt</span>
          <span><i className="legend-dot legend-dot--neutral" />Bảo trì</span>
        </div>
      </div>

      <div className="lot-map-shell">
        <div
          className="lot-map-row"
          style={{ gridTemplateColumns: `repeat(${cols}, minmax(108px, 1fr))` }}
        >
          {topRow.map(renderTile)}
        </div>

        <div className="lot-map-aisle">
          <span className="lot-map-entrance">
            <MapPin size={12} />
            <span>Lối vào · Tầng {currentZone.floor}</span>
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
            <span>Làn di chuyển trung tâm</span>
            <ArrowRight size={14} />
          </span>
          <span className="muted">Hướng ra cổng</span>
        </div>

        {bottomRow.length > 0 && (
          <div
            className="lot-map-row"
            style={{ gridTemplateColumns: `repeat(${Math.max(1, bottomRow.length)}, minmax(108px, 1fr))` }}
          >
            {bottomRow.map(renderTile)}
          </div>
        )}

        {showRouteOverlay && routePoints && (
          <svg
            className="lot-route-svg"
            viewBox="0 0 1000 320"
            preserveAspectRatio="none"
            aria-label="Đường chỉ dẫn tới ô đỗ xe"
          >
            <polyline className="lot-route-glow" points={routePoints} />
            <polyline className="lot-route-line" points={routePoints} />
            <circle cx="28" cy="160" r="10" fill="#16a34a" stroke="#ffffff" strokeWidth="3" />
            <circle cx={targetX} cy={targetY} r="11" fill="#2563eb" stroke="#ffffff" strokeWidth="3" />
          </svg>
        )}
      </div>

      {showRouteOverlay && directionHint && (
        <div className="route-banner">
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <Compass size={18} style={{ flexShrink: 0 }} />
            <span>
              <strong>Chỉ đường tìm xe:</strong> {directionHint}
            </span>
          </div>
          {highlightedPlate && <StatusBadge tone="info">{highlightedPlate}</StatusBadge>}
        </div>
      )}
    </div>
  );
}

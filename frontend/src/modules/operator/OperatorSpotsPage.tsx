import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Map as MapIcon, RefreshCw } from "lucide-react";
import {
  ApiError,
  fetchGateIncidents,
  fetchGateSessions,
  fetchParkingSlots,
  fetchPublicZonesSummary,
} from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useAutoPolling } from "../../hooks/useAutoPolling";
import type { IncidentResponse, SessionResponse, SlotResponse, ZoneSummaryResponse } from "../../types/api";
import { getSlotStatusMeta, getSlotTypeLabel, getVehicleTypeLabel } from "../../utils/labels";

export function OperatorSpotsPage() {
  const { token } = useAuth();
  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [openSessions, setOpenSessions] = useState<SessionResponse[]>([]);
  const [openIncidents, setOpenIncidents] = useState<IncidentResponse[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(
    async (silent = false) => {
      if (!token) return;
      if (!silent) setLoading(true);
      setError(null);
      try {
        const [zRows, sRows, sessRows, incRows] = await Promise.all([
          fetchPublicZonesSummary(),
          fetchParkingSlots(token),
          fetchGateSessions(token, "open"),
          fetchGateIncidents(token, "open"),
        ]);
        setZones(zRows);
        setSlots(sRows);
        setOpenSessions(sessRows);
        setOpenIncidents(incRows);
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : "Không thể tải bản đồ ô đỗ.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [token],
  );

  useEffect(() => {
    void loadData(false);
  }, [loadData]);

  useAutoPolling(() => loadData(true), 5000, autoRefresh && Boolean(token));

  const plateBySlotId = useMemo(() => {
    const map = new Map<number, string>();
    for (const s of openSessions) {
      map.set(s.slot_id, s.entry_plate_number);
    }
    return map;
  }, [openSessions]);

  return (
    <section className="card">
      <div className="card__header">
        <div>
          <h2>Bản đồ ô đỗ thời gian thực</h2>
          <p className="muted">
            Theo dõi trực tiếp các ô đang trống, có xe đỗ, đã đặt trước hoặc bảo trì (tự cập nhật 5 giây).
          </p>
        </div>
        <div className="filter-row">
          <button
            type="button"
            className={`btn btn--sm ${autoRefresh ? "" : "btn--secondary"}`}
            onClick={() => setAutoRefresh((prev) => !prev)}
          >
            Tự cập nhật (5s): {autoRefresh ? "BẬT" : "TẮT"}
          </button>
          <select
            className="select"
            style={{ width: "auto" }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="all">Tất cả trạng thái</option>
            <option value="available">Trống</option>
            <option value="occupied">Có xe</option>
            <option value="reserved">Đã đặt</option>
            <option value="blocked">Bảo trì</option>
          </select>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadData(false)}>
            <RefreshCw size={14} />
            <span>Làm mới</span>
          </button>
        </div>
      </div>

      {openIncidents.length > 0 && (
        <div className="alert alert--error" style={{ marginBottom: "1rem", display: "flex", alignItems: "center", gap: "0.55rem" }}>
          <AlertTriangle size={17} style={{ flexShrink: 0 }} />
          <span>
            <strong>Cảnh báo:</strong> Hiện có {openIncidents.length} sự cố cổng chưa được xử lý (mới nhất:{" "}
            <span className="mono">{openIncidents[0].incident_code}</span> — {openIncidents[0].title}).
          </span>
        </div>
      )}

      <div className="legend-row" style={{ marginBottom: "1rem" }}>
        <span><i className="legend-dot legend-dot--ok" />Trống</span>
        <span><i className="legend-dot legend-dot--error" />Có xe</span>
        <span><i className="legend-dot legend-dot--warn" />Đã đặt</span>
        <span><i className="legend-dot legend-dot--neutral" />Bảo trì</span>
      </div>

      {error && <div className="alert alert--error">{error}</div>}

      {loading ? (
        <TableSkeleton rows={4} />
      ) : zones.length === 0 ? (
        <EmptyState
          icon={<MapIcon size={22} />}
          title="Chưa có khu vực đỗ xe nào"
          description="Quản trị viên cần tạo khu vực và ô đỗ trước khi vận hành."
        />
      ) : (
        <div className="zone-list">
          {zones.map((zone) => {
            const zoneSlots = slots.filter(
              (s) =>
                s.zone_id === zone.zone_id &&
                (statusFilter === "all" ||
                  (statusFilter === "blocked"
                    ? s.status === "blocked" || s.status === "maintenance"
                    : s.status === statusFilter)),
            );
            return (
              <div key={zone.zone_id} className="zone-block">
                <div className="zone-block__header">
                  <div>
                    <h3>{zone.name}</h3>
                    <p className="muted">Tầng {zone.floor} · {getVehicleTypeLabel(zone.vehicle_type)}</p>
                  </div>
                  <StatusBadge tone={zone.available_slots > 0 ? "ok" : "error"}>
                    Còn trống {zone.available_slots}/{zone.total_slots}
                  </StatusBadge>
                </div>
                <div className="spot-grid">
                  {zoneSlots.map((slot) => {
                    const meta = getSlotStatusMeta(slot.status);
                    const parkedPlate = plateBySlotId.get(slot.id);
                    return (
                      <div key={slot.id} className={`spot-tile spot-tile--${slot.status}`}>
                        <div className="spot-tile__top">
                          <span className="mono spot-tile__code">{slot.code}</span>
                          <StatusBadge tone={meta.tone}>{meta.label}</StatusBadge>
                        </div>
                        <span className="spot-tile__plate mono">
                          {parkedPlate ?? getSlotTypeLabel(slot.slot_type)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

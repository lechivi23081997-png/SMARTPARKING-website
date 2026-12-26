import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, ClipboardList, Edit3, RefreshCw, X } from "lucide-react";
import { ApiError, fetchGateDevices, fetchGateEvents, fetchGateIncidents } from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useAutoPolling } from "../../hooks/useAutoPolling";
import type { DeviceResponse, GateEventResponse, IncidentResponse } from "../../types/api";
import { formatDateTime, getGateEventLabel, getLaneLabel } from "../../utils/labels";

function toSnapshotUrl(relPath: string | null | undefined): string | null {
  if (!relPath) return null;
  const norm = relPath.replace(/\\/g, "/");
  if (norm.startsWith("gates/")) {
    const fname = norm.slice("gates/".length);
    if (fname && !fname.includes("/") && !fname.includes("..")) {
      return `/api/v1/gates/snapshots/${fname}`;
    }
  }
  return null;
}

function parseEventPayload(raw: string | null | undefined): Record<string, unknown> {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

export function OperatorLogsPage() {
  const { token } = useAuth();
  const [events, setEvents] = useState<GateEventResponse[]>([]);
  const [devices, setDevices] = useState<DeviceResponse[]>([]);
  const [incidents, setIncidents] = useState<IncidentResponse[]>([]);
  const [activeTab, setActiveTab] = useState<"events" | "plate_fixes" | "incidents">("events");
  const [laneFilter, setLaneFilter] = useState<"all" | "in" | "out">("all");
  const [previewImgUrl, setPreviewImgUrl] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(
    async (silent = false) => {
      if (!token) return;
      if (!silent) setLoading(true);
      setError(null);
      try {
        const [evList, devList, incList] = await Promise.all([
          fetchGateEvents(token),
          fetchGateDevices(token),
          fetchGateIncidents(token, "all"),
        ]);
        setEvents(evList);
        setDevices(devList);
        setIncidents(incList);
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : "Không thể tải nhật ký vận hành cổng.");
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

  const deviceNameById = useMemo(() => {
    const map = new Map<number, string>();
    for (const d of devices) map.set(d.id, d.name);
    return map;
  }, [devices]);

  const filteredEvents = useMemo(() => {
    if (laneFilter === "all") return events;
    return events.filter((ev) => ev.lane_direction === laneFilter);
  }, [events, laneFilter]);

  const plateFixEvents = useMemo(() => {
    return events.filter((ev) => {
      const payload = parseEventPayload(ev.payload_json);
      return payload.type === "plate_correction";
    });
  }, [events]);

  return (
    <section className="card" style={{ display: "grid", gap: "1rem" }}>
      <div className="card__header" style={{ marginBottom: 0 }}>
        <div>
          <h2>Nhật ký đối soát Ra — Vào, Sửa biển số &amp; Sự cố</h2>
          <p className="muted">
            Lưu đầy đủ ảnh chụp 4 camera, lịch sử sửa tay biển số và cảnh báo sự cố cổng (tự cập nhật 5 giây).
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
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadData(false)}>
            <RefreshCw size={14} />
            <span>Làm mới</span>
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="zone-tabs" style={{ marginBottom: 0 }}>
        <button
          type="button"
          className={`zone-tab ${activeTab === "events" ? "is-active" : ""}`}
          onClick={() => setActiveTab("events")}
        >
          Lịch sử xe Ra — Vào ({events.length})
        </button>
        <button
          type="button"
          className={`zone-tab ${activeTab === "plate_fixes" ? "is-active" : ""}`}
          onClick={() => setActiveTab("plate_fixes")}
        >
          Lịch sử sửa tay biển số ({plateFixEvents.length})
        </button>
        <button
          type="button"
          className={`zone-tab ${activeTab === "incidents" ? "is-active" : ""}`}
          onClick={() => setActiveTab("incidents")}
        >
          Cảnh báo sự cố ({incidents.length})
        </button>
      </div>

      {error && <div className="alert alert--error">{error}</div>}

      {previewImgUrl && (
        <div className="alert" style={{ display: "grid", gap: "0.5rem" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong>Xem ảnh camera đã lưu</strong>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => setPreviewImgUrl(null)}>
              <X size={14} />
              <span>Đóng ảnh</span>
            </button>
          </div>
          <img
            src={previewImgUrl}
            alt="Ảnh camera đối soát"
            style={{ maxHeight: "320px", width: "auto", maxWidth: "100%", borderRadius: "8px" }}
          />
        </div>
      )}

      {loading ? (
        <TableSkeleton rows={4} />
      ) : activeTab === "events" ? (
        <>
          <div className="filter-row">
            <select
              className="select"
              style={{ width: "auto" }}
              value={laneFilter}
              onChange={(e) => setLaneFilter(e.target.value as "all" | "in" | "out")}
            >
              <option value="all">Tất cả làn</option>
              <option value="in">Chỉ cổng vào</option>
              <option value="out">Chỉ cổng ra</option>
            </select>
          </div>
          {filteredEvents.length === 0 ? (
            <EmptyState
              icon={<ClipboardList size={22} />}
              title="Chưa có sự kiện cổng nào"
              description="Khi xe đi qua Cổng vào hoặc Cổng ra, ảnh chụp và trạng thái cảm biến sẽ xuất hiện tại đây."
            />
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Thời gian</th>
                    <th>Làn</th>
                    <th>Biển số</th>
                    <th>Hoạt động</th>
                    <th>Ảnh đối soát</th>
                    <th>Thiết bị</th>
                    <th>Trạng thái</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredEvents.map((ev) => {
                    const payload = parseEventPayload(ev.payload_json);
                    const faceUrl = toSnapshotUrl(
                      (payload.entry_face_path as string | undefined) ?? (payload.exit_face_path as string | undefined),
                    );
                    const plateUrl = toSnapshotUrl(
                      (payload.entry_plate_path as string | undefined) ??
                        (payload.exit_plate_path as string | undefined) ??
                        ev.snapshot_image_path,
                    );
                    return (
                      <tr key={ev.id}>
                        <td>{formatDateTime(ev.occurred_at)}</td>
                        <td>{getLaneLabel(ev.lane_direction)}</td>
                        <td className="mono"><strong>{ev.detected_plate ?? "—"}</strong></td>
                        <td>{getGateEventLabel(ev.event_type)}</td>
                        <td>
                          {faceUrl || plateUrl ? (
                            <div className="snapshot-thumb-row">
                              {faceUrl && (
                                <img
                                  className="snapshot-thumb"
                                  src={faceUrl}
                                  alt="Mặt"
                                  title="Bấm xem ảnh khuôn mặt"
                                  onClick={() => setPreviewImgUrl(faceUrl)}
                                />
                              )}
                              {plateUrl && (
                                <img
                                  className="snapshot-thumb"
                                  src={plateUrl}
                                  alt="Biển số"
                                  title="Bấm xem ảnh biển số"
                                  onClick={() => setPreviewImgUrl(plateUrl)}
                                />
                              )}
                            </div>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                        <td>{deviceNameById.get(ev.device_id) ?? `Thiết bị #${ev.device_id}`}</td>
                        <td>
                          <StatusBadge tone={ev.sensor_confirmed === 1 ? "ok" : "neutral"}>
                            {ev.sensor_confirmed === 1 ? "Đã qua cổng" : "Ghi nhận"}
                          </StatusBadge>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : activeTab === "plate_fixes" ? (
        plateFixEvents.length === 0 ? (
          <EmptyState
            icon={<Edit3 size={22} />}
            title="Chưa có thao tác sửa tay biển số"
            description="Lịch sử sửa biển số tại cổng khi AI nhận diện sai ký tự sẽ được lưu vết đầy đủ tại đây."
          />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Thời gian</th>
                  <th>Làn</th>
                  <th>Biển số AI đọc</th>
                  <th>Biển số đã sửa</th>
                  <th>Lý do</th>
                </tr>
              </thead>
              <tbody>
                {plateFixEvents.map((ev) => {
                  const p = parseEventPayload(ev.payload_json);
                  return (
                    <tr key={ev.id}>
                      <td>{formatDateTime(ev.occurred_at)}</td>
                      <td>{getLaneLabel(ev.lane_direction)}</td>
                      <td className="mono">{String(p.old_plate ?? "—")}</td>
                      <td className="mono"><strong>{String(p.corrected_plate ?? ev.detected_plate ?? "—")}</strong></td>
                      <td>{String(p.reason ?? "—")}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )
      ) : incidents.length === 0 ? (
        <EmptyState
          icon={<AlertTriangle size={22} />}
          title="Chưa có báo cáo sự cố nào"
          description="Mọi sự cố vận hành được báo từ Trạm 4 Camera sẽ hiển thị cùng trạng thái xử lý của Quản trị viên."
        />
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Mã sự cố</th>
                <th>Thời gian</th>
                <th>Làn</th>
                <th>Mức độ</th>
                <th>Tiêu đề &amp; Mô tả</th>
                <th>Biển số</th>
                <th>Trạng thái</th>
              </tr>
            </thead>
            <tbody>
              {incidents.map((inc) => (
                <tr key={inc.incident_code}>
                  <td className="mono"><strong>{inc.incident_code}</strong></td>
                  <td>{formatDateTime(inc.reported_at)}</td>
                  <td>{getLaneLabel(inc.lane_direction)}</td>
                  <td>
                    <StatusBadge tone={inc.severity === "high" ? "error" : inc.severity === "medium" ? "warn" : "info"}>
                      {inc.severity === "high" ? "Khẩn cấp" : inc.severity === "medium" ? "Trung bình" : "Thấp"}
                    </StatusBadge>
                  </td>
                  <td style={{ whiteSpace: "normal", minWidth: "220px" }}>
                    <strong>{inc.title}</strong>
                    <div className="muted" style={{ fontSize: "0.82rem" }}>{inc.description}</div>
                    {inc.resolution_note && (
                      <div style={{ fontSize: "0.82rem", color: "#4ade80" }}>
                        Admin xử lý: {inc.resolution_note}
                      </div>
                    )}
                  </td>
                  <td className="mono">{inc.plate_number ?? "—"}</td>
                  <td>
                    <StatusBadge tone={inc.status === "resolved" ? "ok" : "error"}>
                      {inc.status === "resolved" ? "Đã xử lý" : "Đang mở"}
                    </StatusBadge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

import { useCallback, useEffect, useState } from "react";
import { MapPin, RefreshCw, UserPlus } from "lucide-react";
import { ApiError, fetchPublicZonesSummary } from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import { StatusBadge } from "../../components/StatusBadge";
import { useRouter } from "../../context/RouterContext";
import type { ZoneSummaryResponse } from "../../types/api";
import { getVehicleTypeLabel } from "../../utils/labels";

export function GuestAvailabilityPage() {
  const { navigate } = useRouter();
  const [zones, setZones] = useState<ZoneSummaryResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadZones = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchPublicZonesSummary();
      setZones(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể tải tình trạng chỗ trống.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadZones();
  }, [loadZones]);

  return (
    <section className="card">
      <div className="card__header">
        <div>
          <h2>Tình trạng chỗ trống theo khu vực</h2>
          <p className="muted">
            Số chỗ trống được cập nhật theo thời gian thực. Đăng nhập tài khoản khách hàng để xem từng ô cụ thể và đặt chỗ trước.
          </p>
        </div>
        <div className="hero-actions">
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => void loadZones()}>
            <RefreshCw size={15} />
            <span>Làm mới</span>
          </button>
          <button type="button" className="btn btn--sm btn--cta" onClick={() => navigate("/register")}>
            <UserPlus size={15} />
            <span>Đăng ký &amp; Đặt chỗ</span>
          </button>
        </div>
      </div>

      {error && <div className="alert alert--error" style={{ marginBottom: "1rem" }}>{error}</div>}

      {loading ? (
        <TableSkeleton rows={3} />
      ) : zones.length === 0 ? (
        <EmptyState
          icon={<MapPin size={22} />}
          title="Hiện chưa có khu vực đỗ xe đang mở"
          description="Vui lòng thử làm mới sau ít phút hoặc liên hệ ban quản lý bãi xe."
        />
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Khu vực</th>
                <th>Tầng</th>
                <th>Loại xe</th>
                <th>Chỗ trống</th>
                <th className="col-num">Đang có xe</th>
                <th className="col-num">Đã đặt</th>
                <th className="col-num">Tổng ô</th>
              </tr>
            </thead>
            <tbody>
              {zones.map((z) => (
                <tr key={z.zone_id}>
                  <td>
                    <strong>{z.name}</strong> <span className="muted mono">({z.code})</span>
                  </td>
                  <td>Tầng {z.floor}</td>
                  <td>{getVehicleTypeLabel(z.vehicle_type)}</td>
                  <td>
                    <StatusBadge tone={z.available_slots > 0 ? "ok" : "error"}>
                      {z.available_slots > 0 ? `${z.available_slots} chỗ trống` : "Hết chỗ"}
                    </StatusBadge>
                  </td>
                  <td className="mono col-num">{z.occupied_slots}</td>
                  <td className="mono col-num">{z.reserved_slots}</td>
                  <td className="mono col-num">{z.total_slots}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

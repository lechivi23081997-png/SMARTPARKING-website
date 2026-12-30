import { useEffect, useState } from "react";
import { Receipt } from "lucide-react";
import { ApiError, fetchPublicPricing } from "../../api/client";
import { EmptyState } from "../../components/EmptyState";
import { TableSkeleton } from "../../components/LoadingState";
import type { PricingConfigResponse } from "../../types/api";
import { formatVnd, getVehicleTypeLabel } from "../../utils/labels";

export function GuestPricingPage() {
  const [configs, setConfigs] = useState<PricingConfigResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchPublicPricing(controller.signal)
      .then((rows) => {
        setConfigs(rows);
        setError(null);
      })
      .catch((err) => {
        if ((err as { name?: string }).name === "AbortError") return;
        setError(err instanceof ApiError ? err.detail : "Không thể tải bảng giá.");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, []);

  return (
    <section className="card">
      <div className="card__header">
        <div>
          <h2>Bảng giá gửi xe công khai</h2>
          <p className="muted">
            Tính phí liên tục theo thời gian gửi xe thực tế. Đặt chỗ trước được giữ chỗ trong 15 phút.
          </p>
        </div>
      </div>

      {error && <div className="alert alert--error" style={{ marginBottom: "1rem" }}>{error}</div>}

      {loading ? (
        <TableSkeleton rows={3} />
      ) : configs.length === 0 ? (
        <EmptyState
          icon={<Receipt size={22} />}
          title="Chưa có bảng giá đang áp dụng"
          description="Quản trị viên chưa thiết lập cấu hình bảng giá hiệu lực."
        />
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Gói giá</th>
                <th>Loại xe</th>
                <th className="col-num">Thời gian đầu</th>
                <th className="col-num">Phí mở đầu</th>
                <th className="col-num">Phí phụ trội</th>
                <th className="col-num">Giữ chỗ</th>
              </tr>
            </thead>
            <tbody>
              {configs.map((cfg) => (
                <tr key={cfg.id}>
                  <td><strong>{cfg.name}</strong></td>
                  <td>{getVehicleTypeLabel(cfg.vehicle_type)}</td>
                  <td className="mono col-num">{cfg.base_minutes} phút</td>
                  <td className="mono col-num"><strong>{formatVnd(cfg.base_fee_vnd)}</strong></td>
                  <td className="mono col-num">
                    +{formatVnd(cfg.extra_unit_fee_vnd)} / {cfg.extra_unit_minutes} phút
                  </td>
                  <td className="mono col-num">{cfg.grace_period_minutes} phút</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

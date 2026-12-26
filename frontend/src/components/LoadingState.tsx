import { Loader2 } from "lucide-react";

export function LoadingSpinner({ label = "Đang tải dữ liệu..." }: { label?: string }) {
  return (
    <div className="loading-inline" role="status" aria-live="polite">
      <Loader2 size={18} className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function TableSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="skeleton-stack" role="status" aria-label="Đang tải bảng dữ liệu">
      <div className="skeleton-bar skeleton-bar--lg" />
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="skeleton-bar"
          style={{ width: idx % 2 === 0 ? "100%" : "88%", height: "28px" }}
        />
      ))}
    </div>
  );
}

export function CardGridSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="metrics-grid" role="status" aria-label="Đang tải chỉ số">
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="metric-card">
          <div className="skeleton-bar" style={{ width: "55%", height: "13px" }} />
          <div className="skeleton-bar" style={{ width: "75%", height: "26px", marginTop: "0.25rem" }} />
          <div className="skeleton-bar" style={{ width: "65%", height: "12px", marginTop: "0.2rem" }} />
        </div>
      ))}
    </div>
  );
}

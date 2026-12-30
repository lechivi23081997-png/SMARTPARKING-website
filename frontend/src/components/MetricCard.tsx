import type { ReactNode } from "react";

interface MetricCardProps {
  label: string;
  value: string | number;
  hint?: string;
  icon?: ReactNode;
}

export function MetricCard({ label, value, hint, icon }: MetricCardProps) {
  return (
    <div className="metric-card">
      <div className="metric-card__top">
        <span className="metric-card__label">{label}</span>
        {icon && (
          <span className="metric-card__icon" aria-hidden="true">
            {icon}
          </span>
        )}
      </div>
      <strong className="metric-card__value mono">{value}</strong>
      {hint && <span className="metric-card__hint">{hint}</span>}
    </div>
  );
}

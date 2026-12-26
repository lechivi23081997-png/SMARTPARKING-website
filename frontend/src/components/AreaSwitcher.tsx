import type { ReactNode } from "react";
import { Home, QrCode, ShieldCheck, User, Video } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useRouter } from "../context/RouterContext";
import type { AreaRole } from "../types/parking";

const AREAS: { id: AreaRole; label: string; icon: ReactNode }[] = [
  { id: "guest", label: "Trang chủ", icon: <Home size={14} /> },
  { id: "user", label: "Khách hàng", icon: <User size={14} /> },
  { id: "operator", label: "Giám sát cổng", icon: <Video size={14} /> },
  { id: "kiosk", label: "Màn hình QR", icon: <QrCode size={14} /> },
  { id: "admin", label: "Quản trị", icon: <ShieldCheck size={14} /> },
];

export function AreaSwitcher() {
  const { area, switchArea } = useRouter();
  const { isAuthenticated, role } = useAuth();

  // Show only areas permitted for the currently signed-in role so users never hit dead-end 403 screens
  const visibleAreas =
    isAuthenticated && role === "user"
      ? AREAS.filter((item) => item.id === "guest" || item.id === "user" || item.id === "kiosk")
      : isAuthenticated && role === "operator"
        ? AREAS.filter((item) => item.id === "guest" || item.id === "operator" || item.id === "kiosk")
        : AREAS;

  return (
    <div className="area-switcher" role="group" aria-label="Chuyển khu vực sử dụng">
      {visibleAreas.map((item) => {
        const active = item.id === area;
        return (
          <button
            key={item.id}
            type="button"
            className={`area-switcher__btn ${active ? "is-active" : ""}`}
            onClick={() => switchArea(item.id)}
            aria-pressed={active}
          >
            {item.icon}
            <span>{item.label}</span>
          </button>
        );
      })}
    </div>
  );
}

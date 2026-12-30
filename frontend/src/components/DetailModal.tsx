import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";

export interface DetailModalProps {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg";
  theme?: "light" | "dark";
}

export function DetailModal({
  open,
  title,
  subtitle,
  onClose,
  children,
  footer,
  size = "md",
  theme = "light",
}: DetailModalProps) {
  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className={`detail-modal-backdrop ${theme === "dark" ? "detail-modal-backdrop--dark" : ""}`}
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className={`detail-modal detail-modal--${size} ${theme === "dark" ? "detail-modal--dark" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="detail-modal__handle" aria-hidden="true" />
        <header className="detail-modal__header">
          <div style={{ minWidth: 0 }}>
            <h2 className="detail-modal__title">{title}</h2>
            {subtitle && <p className="detail-modal__subtitle">{subtitle}</p>}
          </div>
          <button
            type="button"
            className="detail-modal__close"
            onClick={onClose}
            aria-label="Đóng"
          >
            <X size={18} />
          </button>
        </header>

        <div className="detail-modal__body">{children}</div>

        {footer && <footer className="detail-modal__footer">{footer}</footer>}
      </div>
    </div>
  );
}

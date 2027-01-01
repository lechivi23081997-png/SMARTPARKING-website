import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

const modalStack: symbol[] = [];
let savedBodyOverflow: string | null = null;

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
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    const token = Symbol("detail-modal");
    if (modalStack.length === 0) {
      savedBodyOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
    }
    modalStack.push(token);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && modalStack[modalStack.length - 1] === token) {
        e.stopPropagation();
        onCloseRef.current();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      const idx = modalStack.lastIndexOf(token);
      if (idx !== -1) {
        modalStack.splice(idx, 1);
      }
      if (modalStack.length === 0 && savedBodyOverflow !== null) {
        document.body.style.overflow = savedBodyOverflow;
        savedBodyOverflow = null;
      }
    };
  }, [open]);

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

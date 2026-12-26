import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from "lucide-react";

export type ToastTone = "success" | "error" | "info" | "warning";

interface ToastItem {
  id: number;
  tone: ToastTone;
  message: string;
}

interface ToastContextValue {
  showToast: (message: string, tone?: ToastTone, durationMs?: number) => void;
  success: (message: string) => void;
  error: (message: string) => void;
  info: (message: string) => void;
  warning: (message: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

let nextToastId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: number) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const showToast = useCallback(
    (message: string, tone: ToastTone = "info", durationMs = 4500) => {
      const id = nextToastId++;
      setToasts((prev) => [...prev.slice(-3), { id, tone, message }]);
      if (durationMs > 0) {
        window.setTimeout(() => {
          setToasts((prev) => prev.filter((item) => item.id !== id));
        }, durationMs);
      }
    },
    [],
  );

  const value = useMemo<ToastContextValue>(
    () => ({
      showToast,
      success: (msg) => showToast(msg, "success"),
      error: (msg) => showToast(msg, "error", 6000),
      info: (msg) => showToast(msg, "info"),
      warning: (msg) => showToast(msg, "warning", 5500),
    }),
    [showToast],
  );

  const renderIcon = (tone: ToastTone) => {
    if (tone === "success") return <CheckCircle2 size={18} />;
    if (tone === "error") return <AlertCircle size={18} />;
    if (tone === "warning") return <AlertTriangle size={18} />;
    return <Info size={18} />;
  };

  return (
    <ToastContext.Provider value={value}>
      {children}
      {toasts.length > 0 && (
        <div className="toast-viewport" role="region" aria-label="Thông báo hệ thống" aria-live="polite">
          {toasts.map((item) => (
            <div key={item.id} className={`toast toast--${item.tone}`} role="status">
              <span className="toast__icon" aria-hidden="true">
                {renderIcon(item.tone)}
              </span>
              <span className="toast__body">{item.message}</span>
              <button
                type="button"
                className="toast__close"
                aria-label="Đóng thông báo"
                onClick={() => dismiss(item.id)}
              >
                <X size={16} />
              </button>
            </div>
          ))}
        </div>
      )}
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error("useToast must be used inside ToastProvider");
  }
  return ctx;
}

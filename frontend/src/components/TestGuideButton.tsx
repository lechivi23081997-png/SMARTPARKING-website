import { useState } from "react";
import { HelpCircle } from "lucide-react";
import { useRouter } from "../context/RouterContext";
import { DetailModal } from "./DetailModal";

const HIDE_TEST_GUIDE = import.meta.env.VITE_HIDE_TEST_GUIDE === "true";

export function TestGuideButton() {
  const { area } = useRouter();
  const [open, setOpen] = useState(false);

  if (HIDE_TEST_GUIDE) return null;

  const isDark = area === "operator" || area === "kiosk";

  return (
    <>
      <button
        type="button"
        className={`test-guide-fab ${isDark ? "test-guide-fab--dark" : ""}`}
        onClick={() => setOpen(true)}
        aria-label="Cách test"
      >
        <HelpCircle size={15} />
        <span>Cách test</span>
      </button>

      <DetailModal
        open={open}
        title="Hướng dẫn tự test nhanh (4 bước)"
        subtitle="Mở song song 2–3 tab để xem đồng bộ trực tiếp"
        onClose={() => setOpen(false)}
        size="md"
        theme={isDark ? "dark" : "light"}
        footer={
          <button type="button" className="btn btn--cta" onClick={() => setOpen(false)}>
            Đã hiểu, đóng lại
          </button>
        }
      >
        <ol className="test-guide-list">
          <li>
            <strong>Tab Khách (#/user):</strong> Đăng nhập <span className="mono">0900000003</span>, bấm 1 ô <strong>xanh lá</strong> rồi bấm <strong>Xác nhận đặt chỗ</strong> (ô chuyển sang vàng).
          </li>
          <li>
            <strong>Tab Bảo vệ (#/monitor):</strong> Đăng nhập <span className="mono">0900000002</span>, xem ô vừa đặt tự chuyển vàng, sau đó bấm <strong>Cho xe vào</strong> (ô chuyển sang đỏ).
          </li>
          <li>
            <strong>Thanh toán VietQR:</strong> Bấm <strong>Cho xe ra</strong> ở tab Bảo vệ hoặc bấm nút <strong>Thanh toán</strong> ở tab Khách để hiện mã QR (hoặc mở <strong>#/gate-qr</strong>).
          </li>
          <li>
            <strong>Rời bãi:</strong> Thanh toán xong, bấm <strong>Xác nhận xe đã qua cổng ra</strong> ở tab Bảo vệ để ô quay về màu xanh lá.
          </li>
        </ol>

        <div className="test-guide-legend">
          <div className="test-guide-legend__item">
            <span className="legend-dot legend-dot--ok" />
            <strong>Xanh lá:</strong> Ô trống
          </div>
          <div className="test-guide-legend__item">
            <span className="legend-dot legend-dot--warn" />
            <strong>Vàng:</strong> Đã đặt trước
          </div>
          <div className="test-guide-legend__item">
            <span className="legend-dot legend-dot--error" />
            <strong>Đỏ:</strong> Đang có xe
          </div>
        </div>
      </DetailModal>
    </>
  );
}

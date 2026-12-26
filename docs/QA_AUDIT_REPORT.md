# Smart Parking System — Báo cáo Tổng Kiểm thử & Nâng cấp UI/UX (Phase 5 QA Audit)

- **Ngày nghiệm thu:** 16/12/2026
- **Phạm vi:** Tổng rà soát 4 Phase trước, nâng cấp toàn diện hệ thống thiết kế UI/UX, loại bỏ điểm stub/mock còn sót và diễn tập kiểm thử toàn trình (Full-Stack E2E QA).
- **Ràng buộc đã bảo toàn:** 5 tài liệu Database Design v1.6 (`docs/database/*`), 25 bảng / 13 triggers SQLite WAL (`0001`–`0003`), kiến trúc Single-Writer (`--workers 1`), không phá vỡ tính năng Phase 1–4.

---

## 1. Các lỗi & điểm tồn đọng đã phát hiện và sửa triệt để trong quá trình Audit

| # | Vị trí | Vấn đề phát hiện | Cách khắc phục & Xác minh |
| :-: | :--- | :--- | :--- |
| 1 | `frontend/src/modules/user/UserOverviewPage.tsx` | Nút *"Cập nhật mẫu khuôn mặt"* gọi `registerFaceMetadata` với chuỗi `shaStub` giả thay vì tải ảnh thật. | Chuyển sang luồng tải ảnh thật `POST /api/v1/biometrics/upload-face` (`uploadFaceImage`), mã hóa & lưu thật vào `storage/biometrics/`. Đã xác minh HTTP `201` trong E2E. |
| 2 | `frontend/src/styles/global.css` | Class `.btn--danger` dùng trên nút *"Báo sự cố / Gọi quản lý"* của Operator chưa có style màu đỏ riêng. | Bổ sung token `--danger` / `--danger-hover` trong `tokens.css` và style `.btn--danger` hoàn chỉnh cho cả Light & Dark theme. |
| 3 | `frontend/src/modules/guest/GuestHomePage.tsx` & `UserBookingPage.tsx` | Thẻ Vé tháng có số tiền cứng minh họa (`150.000 đ` / `1.200.000 đ`) và ghi chú cũ chưa đọc từ API bảng giá. | Đồng bộ đọc trực tiếp `/api/v1/public/pricing`, hiển thị gói vé tháng thực tế từ Admin (nếu có) và quy tắc `0 đ / lượt` nhất quán với Backend. |
| 4 | `frontend/src/layouts/GuestLayout.tsx` & `components/AreaSwitcher.tsx` | Nút vào cổng User trên Header trỏ `/user/booking` thay vì `/user`; `AreaSwitcher` hiện nút *"Quản trị"* cho Operator gây rơi vào màn hình 403. | Điều hướng User về `/user` (Tổng quan & Tìm xe); `AreaSwitcher` lọc động khu vực theo đúng vai trò đang đăng nhập (`user`, `operator`, `admin`). |
| 5 | `frontend/src/App.tsx` | Nhãn menu Admin #4 vẫn ghi *"Thiết bị, Camera & Hóa đơn"* dù Phase 4 đã tích hợp Báo cáo CSV/ZIP và Sự cố. | Cập nhật thành *"Báo cáo, Thiết bị & Sự cố"* kèm bộ icon đồng nhất cho toàn bộ sidebar. |
| 6 | `frontend/src/layouts/AppLayout.tsx` | Tệp layout cũ từ Giai đoạn 01 không còn nơi nào import (dead code). | Đã kiểm tra 0 tham chiếu và dọn sạch khỏi mã nguồn. |

---

## 2. Kết quả Nâng cấp UI/UX Design System (Phần A)

1. **Typography & Design Tokens (`frontend/index.html`, `frontend/src/styles/tokens.css`, `frontend/src/styles/global.css`):**
   - Tích hợp Google Fonts **Be Vietnam Pro** (tối ưu dấu tiếng Việt, weights 400–800) và **JetBrains Mono** cho biển số, mã ô đỗ, đơn giá VND và mã hóa đơn.
   - Tách biến CSS hệ thống cho **Light Theme** (Guest, User, Admin — nền sáng dịu `#f1f5f9`, thẻ trắng nổi bằng `box-shadow` mềm thay viền đậm) và **Dark Theme** (Operator Control Room — `#080e1c` / `#111b2e`).
   - Đồng bộ bo góc (`10px`–`18px`), khoảng thở (`padding`/`gap`), và hiệu ứng chuyển tiếp mượt `150ms–220ms cubic-bezier(0.2, 0.8, 0.2, 1)` tôn trọng `prefers-reduced-motion`.
2. **Bộ Icon đồng nhất (`lucide-react`):**
   - Đã cài đặt `lucide-react` (`0 vulnerabilities`) và thay thế toàn bộ ký tự/nút thô (`←`, `→`, `✓`, `"P"`, SVG rời) bằng icon sắc nét trên toàn bộ Guest, Auth, User, Operator và Admin.
3. **Phản hồi trực quan đầy đủ:**
   - **Toast Notification (`frontend/src/context/ToastContext.tsx`):** Thông báo nổi góc phải trên (`success`, `error`, `info`, `warning`) tự đóng + nút đóng thủ công, hoàn toàn không dùng `window.alert()`.
   - **Loading Skeleton & Spinner (`frontend/src/components/LoadingState.tsx`):** Shimmer skeleton cho lưới KPI (`CardGridSkeleton`), bảng dữ liệu (`TableSkeleton`) và nút đang xử lý (`Loader2`).
   - **Empty State (`frontend/src/components/EmptyState.tsx`):** Icon + tiêu đề + hướng dẫn hành động thay cho dòng chữ trống đơn điệu.

---

## 3. Kết quả Kiểm thử Tự động & Diễn tập Toàn trình (Phần B)

### 3.1 Kiểm thử tự động (Automated Suites)
- **Backend (`cd backend && pytest -v`):** **PASS 47/47 (100%)** — bao gồm Schema v1.6 (23+2 bảng, 13 triggers), Auth/RBAC, Booking/Walk-in, Payment/SePay/MQTT, Biometrics/Retention, Phase 1–4.
- **Frontend (`cd frontend && npm run typecheck && npm run build`):** **PASS (0 lỗi TypeScript/Vite)** — 2274 modules transformed (`dist/assets/index-*.css` 32.37 kB, `index-*.js` 472.60 kB).

### 3.2 Diễn tập Live Full-Stack E2E (qua Vite Proxy `127.0.0.1:5173` → FastAPI `127.0.0.1:8000`)
| Luồng nghiệp vụ | Kết quả | Bằng chứng kiểm chứng |
| :--- | :---: | :--- |
| **1. Khách vãng lai (Guest)** | **PASS** | 8 tuyến SPA (`/`, `/guest/availability`, `/guest/pricing`, `/login`, `/register`, `/user`, `/operator`, `/admin`) trả `HTTP 200`; `index.html` nạp đúng `Be Vietnam Pro` & `JetBrains Mono`; `/public/zones-summary` trả 2 khu / 16 ô trống (không lộ biển số); `/public/pricing` trả biểu phí sống. |
| **2. Đăng ký User 3 bước & giới hạn 1 xe** | **PASS** | Chặn tự đăng ký role `admin` (`HTTP 403`); `POST /auth/register-complete` tạo User mới `"Nguyễn Thị Kiểm Thử"` + xe `51K-999.88` + ảnh mặt thật (`HTTP 201`); chặn tạo xe thứ 2 (`HTTP 409`); cập nhật ảnh mặt thật qua `/biometrics/upload-face` (`HTTP 201`). |
| **3. User xem sơ đồ, lưu vị trí & tìm xe** | **PASS** | Xem đủ 16 ô thời gian thực; cập nhật vị trí ô đỗ sang `A03` (`PUT /parking/my-location`); tra cứu `GET /parking/find-car?plate=51K-999.88` trả chính xác `found=true`, `slot_code="A03"`. |
| **4. Operator 4 Camera, sửa biển số & QR mở barie** | **PASS** | Cam 1–2 vào bãi mở phiên + `face_match_status="matched"` + lệnh barie vào; sửa tay biển số ghi nhận audit log; Cam 3–4 đối soát ra trả đủ 4 URL ảnh (tất cả `HTTP 200`) + mã VietQR khóa cứng; webhook thanh toán chuyển `paid_waiting_exit` + phát lệnh barie ra; hoàn tất ra giải phóng `A03`; báo sự cố (`HTTP 201`). |
| **5. Admin quản trị, CSV UTF-8 BOM, ZIP & Backup** | **PASS** | Chặn tự khóa Admin đang đăng nhập (`HTTP 409`); danh sách chi tiết hiện đúng tên tiếng Việt, xe `51K-999.88` và `face_verified=true`; xử lý xong sự cố; cả 7 tệp `.csv` có BOM `\xef\xbb\xbf` và giữ nguyên dấu tiếng Việt `"Nguyễn Thị Kiểm Thử"`; `all.zip` chứa đủ 8 tệp; backup SQLite trực tuyến `integrity_ok=true`. |
| **Server Logs (0 lỗi 5xx bất thường)** | **PASS** | Nhật ký Uvicorn không ghi nhận bất kỳ lỗi `500`/exception nào trong toàn bộ phiên diễn tập. |

### 3.3 Ghi nhận trung thực về công cụ `/browser` (Chrome DevTools MCP)
- Agent đã khởi chạy cả Backend (`:8000`) + Frontend (`:5173`) và gọi subagent `browser` để diễn tập trực tiếp trên Google Chrome.
- Kết quả trả về từ `chrome_devtools` MCP: **BLOCKED** do Chrome trên máy Windows chưa bật cờ remote debugging (`chrome://inspect/#remote-debugging`, thiếu tệp `C:\Users\ADMIN\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`).
- Khuyến nghị: Khi chủ dự án muốn kiểm tra trực quan trên trình duyệt, chạy đồng thời Backend + Frontend theo `README.md` và mở `http://127.0.0.1:5173` (hoặc bật `chrome://inspect/#remote-debugging` nếu muốn agent tự động điều khiển Chrome).

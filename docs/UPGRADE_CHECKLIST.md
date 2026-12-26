# Smart Parking System — Upgrade Checklist (4 Phases)

Tài liệu theo dõi tiến độ nâng cấp hệ thống Smart Parking theo lộ trình 4 Phase.

---

## Phase 1 — Giao diện Trang chủ, Auth độc lập, Tài khoản cố định & Đăng ký User 3 bước

- [x] Tạo file `docs/UPGRADE_CHECKLIST.md` theo dõi xuyên suốt 4 Phase.
- [x] Thiết kế lại Trang chủ công khai (`GuestHomePage.tsx`, `GuestLayout.tsx`) theo phong cách hiện đại, phân cấp chữ rõ ràng, thẻ sức chứa chỗ trống theo thời gian thực, bảng giá công khai (vé lượt, phí theo giờ, vé tháng) và nút CTA nổi bật đi tới Đăng nhập / Đăng ký.
- [x] Tách riêng hoàn toàn 2 màn hình `/login` và `/register` trong hệ thống định tuyến (`RouterContext.tsx`, `App.tsx`), loại bỏ kiểu gộp chung trong `AuthGate.tsx`, đảm bảo điều hướng mượt theo role (User, Operator, Admin).
- [x] Ghim cố định 1 tài khoản **Admin** và 1 tài khoản **Operator** qua cấu hình `.env`/mặc định (`config.py`, `create_admin.py`, khởi động `main.py`) và ghi rõ thông tin đăng nhập mặc định trong `README.md`.
- [x] Khóa tuyệt đối việc đăng ký role `admin` hoặc `operator` tại API đăng ký công khai (`auth.py`, `auth_service.py`) — mọi yêu cầu tự đăng ký chỉ được cấp quyền `user`.
- [x] Xây dựng luồng đăng ký User bắt buộc hoàn tất 3 bước tại `/register`:
  1. Thông tin cá nhân (họ tên, số điện thoại, email, mật khẩu).
  2. Đăng ký 1 phương tiện duy nhất (biển số xe, loại xe).
  3. Xác thực khuôn mặt (chụp trực tiếp từ Webcam hoặc tải ảnh lên) và lưu qua module `biometrics` (`biometrics.py`, `face_biometric_service.py`).
- [x] Giới hạn mỗi User tối đa 1 phương tiện đang hoạt động ở cả Backend (`vehicle_service.py`, `vehicles.py`) và Frontend (`UserVehiclesPage.tsx`) kèm ghi chú *"Mỗi tài khoản hiện chỉ hỗ trợ 1 phương tiện. Tính năng thêm phương tiện sẽ mở ở phiên bản sau."*
- [x] Bổ sung kiểm thử tự động trong `backend/tests/` cho: chặn đăng ký role Admin/Operator, luồng đăng ký User đầy đủ 3 bước (kèm xe + sinh trắc học), và chặn tạo xe thứ 2.
- [x] Xác minh `cd backend && pytest` pass 100% (36/36), `cd frontend && npm run build` 0 lỗi (57 modules), kiểm chứng live HTTP SPA & Vite proxy cho `/`, `/login`, `/register` (HTTP 200) và commit mốc `"hoan thanh phase 1"`. *(Ghi chú: Chrome remote debugging `chrome://inspect/#remote-debugging` chưa được bật trên máy khi chạy tự động nên cần người dùng bật Chrome nếu muốn agent chụp ảnh trực tiếp trong Chrome.)*

---

## Phase 2 — Nâng cấp Trải nghiệm User, Sơ đồ Tìm xe & Thanh toán QR

- [x] Nâng cấp Dashboard User (`UserOverviewPage.tsx`), sơ đồ ô đỗ thời gian thực (`SpotGrid.tsx`, `AreaSwitcher.tsx`) hiển thị trạng thái xe của User, tổng số xe đang đỗ, ô trống theo khu vực, phân màu xanh lá/đỏ/vàng/xám và tự động cập nhật theo `useAutoPolling.ts`.
- [x] Triển khai lưu/cập nhật vị trí ô đỗ (`PUT /api/v1/parking/my-location`) và chức năng **Tìm xe nhanh (Find My Car)** (`GET /api/v1/parking/find-car`): tự chuyển đúng khu vực, làm nổi bật ô xe đang đỗ và vẽ đường chỉ dẫn SVG trực quan từ lối vào đến đúng ô đỗ trên sơ đồ bãi xe.
- [x] Chuẩn hóa `UserBookingPage.tsx` và `UserSessionsPage.tsx`: hiển thị bảng giá minh bạch (vé lượt, đơn giá theo giờ, vé tháng) ngay trong luồng User và bảng lịch sử gửi xe đầy đủ (trạng thái, biển số, ô đỗ, loại vé lượt/vé tháng, giờ vào, giờ ra, thời lượng đỗ, tổng phí — vé tháng hợp lệ hiển thị `0 đ`).
- [x] Hoàn thiện thanh toán VietQR động khóa cứng chính xác số tiền & nội dung chuyển khoản gắn mã hóa đơn + mã phiên + biển số (`payment_service.py`, `payments.py`), bổ sung xác nhận cục bộ (`POST /api/v1/payments/{id}/confirm-demo`) tự động cập nhật trạng thái đã trả và phát tín hiệu mở barie ra qua `mqtt_outbox`.
- [x] Bổ sung kiểm thử tự động Phase 2 (`backend/tests/test_phase2_user_experience.py`), xác minh `cd backend && pytest` pass 100% (39/39), `cd frontend && npm run build` 0 lỗi (58 modules), kiểm chứng live HTTP E2E qua Vite proxy và commit mốc `"hoan thanh phase 2"`. *(Ghi chú: Chrome remote debugging `chrome://inspect/#remote-debugging` chưa bật trên máy khi agent thử kết nối Chrome; toàn bộ luồng live HTTP SPA + API qua Vite proxy đã kiểm chứng thành công.)*

---

## Phase 3 — Trạm Giám sát & Test 4 Camera Nhận diện (Cách A — Webcam / Ảnh mẫu / Kịch bản mẫu)

- [x] Nâng cấp giao diện Trạm giám sát (`OperatorMonitorPage.tsx`, `CameraCaptureCard.tsx`) chia rõ **Cổng vào** (Cam 1 Gương mặt + Cam 2 Biển số) và **Cổng ra** (Cam 3 Gương mặt + Cam 4 Biển số), hỗ trợ đầy đủ 3 chế độ test Cách A: **Webcam máy tính**, **Upload ảnh mẫu**, và **Kịch bản mẫu** đồng bộ `edge-pi/simulator.py`.
- [x] Triển khai Backend AI & Đối soát 2 chiều (`gate_camera_service.py`, `gates.py`, `gate_event_service.py`, `schemas/gate.py`): lưu ảnh chụp 4 luồng vào `storage/gates/` (`GET /api/v1/gates/snapshots/{filename}`), nhận diện Cổng vào (`POST /api/v1/gates/verify-entry`) kiểm tra khớp khuôn mặt + phân loại vé + phát lệnh mở barie vào; Cổng ra (`POST /api/v1/gates/verify-exit`) đối soát song song ảnh mặt & biển số lúc vào cạnh lúc ra, vé tháng tự mở barie ra, vé lượt hiện VietQR khóa cứng số tiền và mở barie sau thanh toán.
- [x] Triển khai xử lý ngoại lệ & Nhật ký vận hành: **Sửa tay biển số tại cổng** (`POST /api/v1/gates/correct-plate`, đối soát lại + ghi audit log), **Báo sự cố / Gọi quản lý** (`POST/GET /api/v1/gates/incidents`), **Mở / Đóng barie khẩn cấp** (`POST /api/v1/gates/manual-override` hỗ trợ `open` & `close`), và nâng cấp `OperatorLogsPage.tsx` + `OperatorSpotsPage.tsx` xem ảnh đối soát, lịch sử sửa biển số và cảnh báo sự cố.
- [x] Bổ sung kiểm thử tự động Phase 3 (`backend/tests/test_phase3_gate_cameras.py`), xác minh `cd backend && pytest` pass 100% (43/43), `cd frontend && npm run build` 0 lỗi (59 modules) và commit mốc `"hoan thanh phase 3"`.

---

## Phase 4 — Chuẩn hóa Trang Admin & Xuất Toàn bộ Báo cáo CSV/ZIP từ SQLite

- [x] Sắp xếp lại 4 trang quản trị Admin (`AdminDashboardPage.tsx`, `AdminUsersPage.tsx`, `AdminZonesPage.tsx`, `AdminSystemPage.tsx`): KPI thời gian thực (xe đang gửi, ô trống & tỷ lệ lấp đầy, doanh thu ngày/tháng, sự cố mở), ảnh đối soát lượt ra/vào, quản lý Khách hàng (1 xe + trạng thái khuôn mặt) tách riêng tài khoản cố định Admin/Operator, chặn tự xóa/khóa Admin đang đăng nhập (`409 CANNOT_LOCK_SELF_ADMIN` ở cả Backend & Frontend), quản lý khu vực/ô đỗ/bảo trì/bảng giá/đặt chỗ, quản lý 4 camera & xử lý sự cố từ Operator.
- [x] Xây dựng bộ API xuất báo cáo `.csv` (UTF-8 BOM cho Excel tiếng Việt) và gói tổng hợp `.zip` đọc trực tiếp từ SQLite (`report_export_service.py`, `admin.py`, bảo vệ chặt bằng `require_roles("admin")`): `users`, `sessions`, `payments`, `bookings`, `gate-events`, `audit-logs`, `incidents` và tải toàn bộ `all.zip`.
- [x] Bổ sung kích hoạt sao lưu SQLite WAL trực tuyến (`POST /api/v1/admin/backup`, `GET /api/v1/admin/backups`, xác minh `PRAGMA integrity_check == ok`) và Trung tâm Xuất báo cáo CSV/ZIP ngay trên giao diện Admin.
- [x] Bổ sung kiểm thử tự động Phase 4 (`backend/tests/test_phase4_admin_reports.py`), xác minh `cd backend && pytest` pass 100% (47/47), `cd frontend && npm run build` 0 lỗi (59 modules), kiểm chứng live HTTP E2E qua Vite proxy và commit mốc `"hoan thanh phase 4"`. *(Ghi chú: Chrome remote debugging `chrome://inspect/#remote-debugging` chưa được bật trên máy khi agent thử kết nối Chrome; toàn bộ luồng live HTTP SPA + Phase 3 & Phase 4 API qua Vite proxy đã kiểm chứng thành công.)*

---

## Phase 5 — Tổng Kiểm thử Toàn trình (Full QA Audit) & Nâng cấp UI/UX Toàn diện

- [x] Chuẩn hóa Design System (`frontend/index.html`, `frontend/src/styles/tokens.css`, `frontend/src/styles/global.css`): font **Be Vietnam Pro** + **JetBrains Mono**, nền sáng dịu + thẻ trắng đổ bóng mềm cho Light Theme và Dark Theme chuẩn cho Operator, bo góc đồng nhất (`10px`–`18px`), khoảng thở rộng rãi và chuyển tiếp mượt `150ms–220ms ease`.
- [x] Cài đặt `lucide-react` và thay thế toàn bộ ký tự/nút thô bằng hệ thống icon đồng nhất trên Guest, Auth (`/login`, `/register`), User, Operator và Admin.
- [x] Bổ sung hệ thống phản hồi trực quan đầy đủ: **Toast Notification** (`ToastContext.tsx`), **Loading Skeleton & Spinner** (`LoadingState.tsx`), **Empty State** (`EmptyState.tsx`), không dùng `alert()` mặc định.
- [x] Rà soát toàn bộ codebase & sửa triệt để các tồn đọng: thay thế `shaStub` ở `UserOverviewPage.tsx` bằng tải ảnh khuôn mặt thật (`uploadFaceImage`), bổ sung `.btn--danger`, bỏ dữ liệu giá tháng cứng ở Guest/User, tinh chỉnh `AreaSwitcher` theo vai trò và xóa `AppLayout.tsx` thừa.
- [x] Xác minh `cd backend && pytest` pass 100% (47/47), `cd frontend && npm run build` 0 lỗi (2274 modules), diễn tập đầy đủ 5 luồng Live Full-Stack E2E qua Vite proxy (bao gồm UTF-8 BOM tiếng Việt trong CSV/ZIP & backup SQLite), xuất báo cáo `docs/QA_AUDIT_REPORT.md` và commit mốc `"hoan thanh phase 5 - full audit va nang cap UI UX"`. *(Ghi chú: Chrome remote debugging chưa bật trên máy khi agent thử kết nối Chrome DevTools MCP; toàn bộ 5 luồng Live E2E qua Vite proxy đã pass 100%.)*

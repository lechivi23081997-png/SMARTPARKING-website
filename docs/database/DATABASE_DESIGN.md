# Thiết kế tổng thể Database SQLite – Smart Parking System (v1.6)

## 1. Bối cảnh và mục tiêu thiết kế

Tài liệu này mô tả thiết kế cơ sở dữ liệu quan hệ trên **SQLite** cho hệ thống **Smart Parking System**, phục vụ máy chủ trung tâm **Raspberry Pi 5 (4GB RAM, Raspberry Pi OS 64-bit)** với **FastAPI + SQLAlchemy 2.x + Alembic**.

- **Phạm vi dữ liệu:** 15 nhóm dữ liệu nghiệp vụ được chuẩn hóa thành **23 bảng vật lý** trên SQLite.
- **Backend-only writer:** Chỉ tiến trình FastAPI (Backend) được phép đọc/ghi trực tiếp vào file SQLite.
- **Đăng nhập bằng số điện thoại:** `accounts.phone` (`NOT NULL`, `UNIQUE` trên tài khoản chưa xóa) + `password_hash`.
- **Không dùng cảm biến riêng từng slot:** Thiết bị chỉ ở cấp cổng/làn (`camera`, `barrier`, `loop_sensor`, `edge_node`).

---

## 2. Danh sách đầy đủ 23 bảng vật lý (thuộc 15 nhóm dữ liệu)

| STT Nhóm | Nhóm dữ liệu | STT Bảng | Tên bảng vật lý | Mục đích chính |
|---|---|---|---|---|
| 1 | Accounts & Roles | 1 | `roles` | Danh mục vai trò RBAC (`user`, `operator`, `admin`). |
| 1 | Accounts & Roles | 2 | `accounts` | Tài khoản đăng nhập bằng `phone` + `password_hash`, hỗ trợ soft delete. |
| 2 | User Profiles | 3 | `user_profiles` | Thông tin cá nhân (1-1 với `accounts`), không lưu trùng `phone`. |
| 3 | Vehicles | 4 | `vehicles` | Xe User (`account_id IS NOT NULL`, một User tối đa 1 xe active) và xe khách vãng lai (`account_id IS NULL`). |
| 3 | Vehicles | 5 | `vehicle_plate_change_requests` | Yêu cầu đổi biển số/loại xe, Admin duyệt và lưu lịch sử. |
| 4 | Face Profiles & Consent | 6 | `face_profiles` | Metadata Face Embedding mã hóa (1-1 với `accounts`), cấm dùng khi `revoked`. |
| 4 | Face Profiles & Consent | 7 | `face_consents` | Sổ cái bất biến ghi nhận `granted` / `withdrawn`. |
| 4 | Face Profiles & Consent | 8 | `file_deletion_queue` | Hàng đợi xóa file vật lý (`.enc`, ảnh cổng, ảnh `parking_session`) có retry, idempotent và cảnh báo `failed`. |
| 5 | Parking Zones & Slots | 9 | `parking_zones` | Khu vực đỗ xe (`A`, `B`, `M`). |
| 5 | Parking Zones & Slots | 10 | `parking_slots` | Ô đỗ vật lý (`available`, `occupied`, `reserved`, `blocked`, `maintenance`). |
| 6 | Parking Map & Elements | 11 | `parking_maps` | Sơ đồ bãi xe 2D (tối đa 1 bản đồ active mỗi tầng). |
| 6 | Parking Map & Elements | 12 | `parking_map_elements` | Phần tử tọa độ trên bản đồ, ràng buộc `slot_id` theo `element_type`. |
| 7 | Bookings | 13 | `bookings` | Đặt chỗ theo khung giờ, grace period 15 phút, Composite FK tới `vehicles`. |
| 8 | Parking Sessions | 14 | `parking_sessions` | Phiên gửi xe, snapshot giá, tách `estimated_fee_vnd` và `final_fee_vnd`. |
| 9 | Pricing Configurations | 15 | `pricing_configs` | Cấu hình giá theo khu vực/loại xe, ưu tiên giá khu vực trước giá mặc định. |
| 10 | Payments & Transactions | 16 | `payments` | Hóa đơn thanh toán (hỗ trợ cấp lại QR mới khi hết hạn). |
| 10 | Payments & Transactions | 17 | `payment_transactions` | Chi tiết các lần thử/verify/webhook, `UNIQUE(provider, provider_tx_id)`. |
| 11 | Refunds | 18 | `refunds` | Yêu cầu & xử lý hoàn tiền tách biệt, giới hạn không vượt tiền đã trả. |
| 12 | Devices & Cameras | 19 | `devices` | Thiết bị cổng/làn (`camera`, `barrier`, `loop_sensor`, `edge_node`). |
| 12 | Devices & Cameras | 20 | `cameras` | Cấu hình chi tiết camera AI (1-0..1 với `devices`). |
| 13 | Gate Events | 21 | `gate_events` | Sự kiện cổng có `device_event_id` chống trùng MQTT và ràng buộc `sensor_confirmed`. |
| 14 | Notifications | 22 | `notifications` | Thông báo `in_app` cho người dùng và cảnh báo hệ thống cho Admin. |
| 15 | Audit Logs | 23 | `audit_logs` | Nhật ký bất biến (append-only, chặn UPDATE/DELETE bằng Trigger). |

---

## 3. Khóa ngoại tổ hợp (Composite FK) & Quan hệ cốt lõi

- `accounts` (1) — (N) `vehicles` (một tài khoản có thể có nhiều bản ghi `vehicles` theo lịch sử, nhưng tối đa 1 phương tiện `is_active = 1` qua Partial Unique Index `uq_vehicles_one_active_per_account`; xe khách vãng lai có `vehicles.account_id IS NULL`).
- **Booking – Vehicle – Account:** `vehicles` có `UNIQUE(id, account_id)`; `bookings` dùng `FOREIGN KEY (vehicle_id, account_id) REFERENCES vehicles(id, account_id) ON DELETE RESTRICT`. Do `bookings.account_id` là `NOT NULL`, xe khách vãng lai (`account_id IS NULL`) không thể tạo booking.
- **Plate Change – Vehicle – Account:** `vehicle_plate_change_requests` dùng `FOREIGN KEY (vehicle_id, requested_by_account_id) REFERENCES vehicles(id, account_id) ON DELETE RESTRICT` (chỉ áp dụng cho xe có tài khoản).
- **Session – Vehicle – Account (Hỗ trợ Walk-in đầy đủ):** `parking_sessions` khai báo đồng thời FK độc lập `FOREIGN KEY (vehicle_id) REFERENCES vehicles(id) ON DELETE RESTRICT` (luôn kiểm tra `vehicle_id` tồn tại kể cả khi `account_id IS NULL`) và Composite FK `FOREIGN KEY (vehicle_id, account_id) REFERENCES vehicles(id, account_id) ON DELETE RESTRICT` (`MATCH SIMPLE`).
  - **Xe đã đăng ký (`vehicles.account_id IS NOT NULL`):** Cho phép vào không cần booking (Walk-in cho User) nếu còn chỗ; `parking_sessions.account_id` bắt buộc lấy đúng `vehicles.account_id`.
  - **Xe khách vãng lai (`vehicles.account_id IS NULL`):** Định danh bằng biển số (tái sử dụng bản ghi `vehicles` active cùng biển số nếu khách quay lại, không tạo bản ghi trùng) hoặc quy trình Operator xác minh; `parking_sessions.account_id` để `NULL`. Nếu bãi hết chỗ, từ chối mở barie; khi mở barie chỉ xác nhận phiên/giải phóng slot sau khi có tín hiệu cảm biến và xác nhận vị trí đỗ thực tế.
  - **Chuyển xe vãng lai sang User:** Nếu xe `account_id IS NULL` muốn liên kết sang tài khoản User mới/hiện có, không tạo bản ghi `vehicles` thứ hai; bắt buộc xác minh quyền sở hữu biển số, kiểm tra User chưa có xe active khác, xe không có phiên/booking xung đột, có Admin phê duyệt, cập nhật `vehicles.account_id` trong `BEGIN IMMEDIATE`, ghi `audit_logs` (`before_json`/`after_json`) và giữ nguyên lịch sử `parking_sessions` cũ.
- **Session – Booking:** `bookings` có `UNIQUE(id, vehicle_id, slot_id)`; `parking_sessions` dùng `FOREIGN KEY (booking_id, vehicle_id, slot_id) REFERENCES bookings(id, vehicle_id, slot_id) ON DELETE RESTRICT` (chỉ kiểm tra khi `booking_id IS NOT NULL`).

---

## 4. Phí tạm tính, Phí cuối cùng & Quy trình thanh toán

- **`parking_sessions.estimated_fee_vnd`:** Phí tạm tính từ `check_in_at` đến thời điểm khách yêu cầu thanh toán trước khi ra khỏi bãi (**Trigger SQLite chỉ cho phép cập nhật khi `OLD.status = 'active'`**).
- **`parking_sessions.final_fee_vnd`:** Phí cuối cùng (`NULL` khi xe chưa ra; **Backend transaction `BEGIN IMMEDIATE` chỉ cho phép chốt sau khi có xác nhận cảm biến cổng ra `sensor_confirmed = 1` hoặc quy trình ngoại lệ có kiểm soát**; Trigger SQLite khóa mọi chỉnh sửa khi phiên đã `completed`).
- **Trần thanh toán hợp lệ & bảo vệ khi đổi phí phiên:** Trigger trên `payments` đảm bảo tổng `SUM(amount_vnd)` các khoản `paid` không vượt quá `COALESCE(final_fee_vnd, estimated_fee_vnd)`. Ngược lại, trigger/transaction khi `UPDATE` phí trên `parking_sessions` không cho phép đặt phí mới thấp hơn tổng `payments` đã `paid` (nếu thanh toán vượt phí cuối cùng, tạo yêu cầu `refunds` để Admin duyệt; không tự động sửa hoặc xóa lịch sử `payments`).
- **Quyết toán khi xe ra & Ngoại lệ thanh toán:** Khi `confirm_exit_by_sensor` tính `final_fee_vnd` (tính liên tục theo thời gian thực tế, không reset lúc 00:00, không áp dụng minimum fee, daily cap hay overnight fee riêng trong MVP):
  - Nếu tổng đã trả `== final_fee_vnd` -> `completed`.
  - Nếu tổng đã trả `< final_fee_vnd` (thanh toán thiếu hoặc xe gửi quá thời gian đã trả trước) -> chuyển `exited_unpaid` / yêu cầu thanh toán phần phí phát sinh còn thiếu.
  - Nếu tổng đã trả `> final_fee_vnd` (thanh toán vượt phí cuối cùng) -> tạo yêu cầu hoàn tiền (`refunds`) để Admin duyệt; không tự động hạ phí âm thầm hay sửa/xóa lịch sử `payments`.
  - Chuyển sai số tiền: Operator kiểm tra, Admin duyệt phương án xử lý; Operator không được tự xác nhận thanh toán thành công; mọi ngoại lệ phải có lý do và `audit_logs`.

---

## 5. Quy tắc chọn cấu hình giá (`pricing_configs`)

Khi tạo `parking_sessions` trong `BEGIN IMMEDIATE`, Backend chọn cấu hình giá hiệu lực theo thứ tự ưu tiên:
1. **Ưu tiên 1 (Giá riêng khu vực):** `zone_id = :slot_zone_id`, `vehicle_type = :vehicle_type`, `is_active = 1`, `effective_from <= :now_utc`, `(effective_to IS NULL OR effective_to > :now_utc)`.
2. **Ưu tiên 2 (Giá mặc định):** Nếu không có bản ghi ở Ưu tiên 1, chọn `zone_id IS NULL`, `vehicle_type = :vehicle_type`, `is_active = 1`, `effective_from <= :now_utc`, `(effective_to IS NULL OR effective_to > :now_utc)`.
3. Nếu không tìm thấy cấu hình nào: từ chối tạo phiên và ghi cảnh báo (không tự bịa giá).

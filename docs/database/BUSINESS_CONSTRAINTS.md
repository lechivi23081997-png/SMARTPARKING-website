# Ràng buộc nghiệp vụ & Quyền hạn (Business Constraints – v1.6)

## 1. Ma trận phân quyền theo vai trò

| Vai trò | Phạm vi được phép | Giới hạn bắt buộc |
|---|---|---|
| **Guest** | Xem thông tin chung, bảng giá công khai, tổng hợp số chỗ trống theo `parking_zones`. | **Không** được xem chi tiết từng `parking_slots` (`A-01`, biển số, trạng thái từng ô). |
| **User** | Đăng nhập bằng `phone` + mật khẩu; quản lý hồ sơ; đăng ký tối đa 1 xe active; gửi yêu cầu đổi biển số/loại xe cho xe của mình; quản lý Face Profile & Consent; tạo/hủy `bookings`; vào bãi dạng Walk-in nếu còn chỗ; xem `parking_sessions`; thanh toán & yêu cầu `refunds`; nhận thông báo in-app. | Chỉ xem và thao tác trên dữ liệu thuộc `account_id` của chính mình (cưỡng chế ở API, transaction và Composite FK). |
| **Operator** | Giám sát cổng, xem `parking_slots` thời gian thực, xử lý check-in/check-out, xác minh xe khách vãng lai, thao tác barie thủ công, kiểm tra trường hợp chuyển sai số tiền, xử lý ngoại lệ xe có phiên `exited_unpaid` (có lý do + `audit_logs`), xem `gate_events`. | **Không** được chỉnh sửa `pricing_configs`, `roles`, `accounts.role_id`, `parking_maps`, `parking_map_elements`; **không** được tự xác nhận thanh toán thành công. |
| **Admin** | Toàn quyền quản trị: phê duyệt đổi biển số/loại xe, cấu hình giá, quản lý `parking_zones`/`parking_slots`/`parking_maps`, khóa/xóa mềm tài khoản, duyệt phương án xử lý chuyển sai tiền & duyệt `refunds`, xử lý ngoại lệ `exited_unpaid` và cảnh báo `file_deletion_queue` lỗi, xem `audit_logs`. | Mọi thao tác nhạy cảm phải ghi vào `audit_logs` kèm `actor_account_id` và `before_json`/`after_json`. |

---

## 2. Sáu quyết định nghiệp vụ đã chốt (v1.6)

1. **Minimum Fee:** Không áp dụng phí tối thiểu trong MVP (`pricing_configs.minimum_fee_vnd = NULL`).
2. **Daily Cap:** Không áp dụng trần phí ngày trong MVP (`pricing_configs.daily_max_fee_vnd = NULL`).
3. **Overnight Pricing:** Tính phí liên tục theo thời gian gửi thực tế, không reset phí lúc `00:00`, không áp dụng phí qua đêm riêng (`pricing_configs.overnight_fee_vnd = NULL`).
4. **Walk-in:** Cho phép cả **User có tài khoản + xe đăng ký nhưng không có booking** và **khách vãng lai chưa có tài khoản (`vehicles.account_id IS NULL`)**:
   - Nếu còn chỗ, Backend tạo phiên Walk-in; nếu hết chỗ, **từ chối yêu cầu mở barie**.
   - Xe khách vãng lai được định danh bằng biển số (hoặc quy trình Operator xác minh), không bắt buộc đăng ký tài khoản.
   - Phân biệt rạch ròi: xe đã đăng ký (`vehicles.account_id IS NOT NULL`) vs xe khách vãng lai (`vehicles.account_id IS NULL`); không tự động giải phóng slot chỉ vì đã gửi lệnh mở barie; chỉ xác nhận xe qua khi có tín hiệu cảm biến và xác nhận vị trí đỗ thực tế.
5. **Ngoại lệ thanh toán (`Payment Exceptions`):**
   - QR hết hạn (`expired`): tạo `payments`/QR mới, không tái sử dụng hóa đơn hết hạn.
   - Chuyển sai số tiền: Operator kiểm tra, Admin duyệt phương án xử lý.
   - Thanh toán thiếu: yêu cầu thanh toán phần còn thiếu.
   - Xe gửi quá thời gian đã trả trước: tính phần phí phát sinh tại thời điểm xác nhận ra.
   - Thanh toán vượt phí cuối cùng: tạo yêu cầu hoàn tiền (`refunds`), Admin duyệt.
   - Không tự ý sửa hoặc xóa lịch sử `payments`; Operator không được tự xác nhận thanh toán thành công; mọi ngoại lệ phải có lý do và `audit_logs`; trạng thái `payments`, `refunds` và `parking_sessions` độc lập.
6. **Retention (Thời hạn lưu trữ dữ liệu):**
   - Ảnh sự kiện cổng vào/ra (`gate_events.snapshot_image_path`, `parking_sessions.entry_image_path`, `exit_image_path`): **7 ngày**. Khi hết hạn 7 ngày, job tạo tác vụ xóa riêng trong `file_deletion_queue` cho từng đường dẫn (`entity_type = 'gate_event'` hoặc `'parking_session'`, tạo riêng cho ảnh vào và ảnh ra). Worker chỉ xóa file vật lý theo cơ chế idempotent (file đã mất vẫn đánh dấu `completed`) và cập nhật trạng thái queue, **không** xóa bản ghi `parking_sessions` hay các trường lịch sử khác.
   - `gate_events`: **12 tháng**.
   - `audit_logs`: **tối thiểu 24 tháng**. Trong MVP giữ nguyên append-only (cấm `UPDATE`/`DELETE` qua Trigger), **không tự động DELETE** và **không tạo job tự động xóa `audit_logs` sau 24 tháng** (chính sách lưu trữ dài hạn sau mốc này sẽ xem xét ở giai đoạn vận hành sau).
   - Face Embedding (`face_profiles`): chỉ sử dụng khi consent còn hiệu lực; rút consent -> ngừng sử dụng ngay và đưa file vào `file_deletion_queue`.
   - `payment_transactions` và dữ liệu tài chính: lưu theo yêu cầu kế toán và pháp luật áp dụng.
   - Tài khoản đã xóa (`status = 'deleted'`): bảo toàn lịch sử cần thiết, xử lý dữ liệu cá nhân theo chính sách xóa và yêu cầu pháp luật.
   - Các dữ liệu chưa có mốc thời gian cố định (như ảnh đại diện, ảnh minh chứng đổi biển số sau duyệt, lịch sử booking cũ): chưa tự đặt thời hạn tự động xóa.

---

## 3. Quy tắc ràng buộc kỹ thuật & Nơi thực thi

1. **Đăng nhập bằng số điện thoại (`accounts.phone`):** `phone TEXT NOT NULL`, `uq_accounts_active_phone`; không có `username`, không lặp `phone` trong `user_profiles`.
2. **Vehicles & tính duy nhất biển số:**
   - `vehicles.account_id` cho phép `NULL` (xe khách vãng lai).
   - Xe có tài khoản (`account_id IS NOT NULL`): một `accounts` có thể có nhiều bản ghi lịch sử, tối đa 1 xe `is_active = 1` qua `uq_vehicles_one_active_per_account ON vehicles(account_id) WHERE is_active = 1 AND account_id IS NOT NULL`.
   - Biển số xe `is_active = 1` duy nhất toàn hệ thống qua `uq_vehicles_active_plate ON vehicles(plate_number) WHERE is_active = 1`. Khi xe khách vãng lai quay lại, Backend tái sử dụng bản ghi `vehicles` hiện có thay vì tạo bản ghi trùng.
   - **Quy trình chuyển xe khách vãng lai (`account_id IS NULL`) thành xe User:**
     - Không tạo bản ghi `vehicles` thứ hai cùng biển số; không tự động gắn xe chỉ dựa trên việc đăng ký tài khoản.
     - Phải xác minh quyền sở hữu biển số, kiểm tra User chưa có xe `is_active = 1` khác (`uq_vehicles_one_active_per_account`), kiểm tra xe không có `parking_sessions` đang mở (`active`, `paid_waiting_exit`, `exited_unpaid`) hoặc `bookings` xung đột, và phải được **Admin phê duyệt**.
     - Trong `BEGIN IMMEDIATE`: cập nhật `vehicles.account_id` ngay trên bản ghi hiện có, ghi `audit_logs` đầy đủ `actor_account_id`, `reason`, `before_json` và `after_json`. Nếu không đạt điều kiện -> từ chối, không tạo bản ghi trùng. Lịch sử `parking_sessions` trước đây của xe vẫn được bảo toàn nguyên vẹn.
3. **Quan hệ sở hữu Booking – Plate Change – Session:**
   - `bookings`: `bookings.account_id NOT NULL` + Composite FK `(vehicle_id, account_id) -> vehicles(id, account_id) ON DELETE RESTRICT` -> xe khách vãng lai (`account_id IS NULL`) và xe của User khác không thể đặt chỗ.
   - `vehicle_plate_change_requests`: Composite FK `(vehicle_id, requested_by_account_id) -> vehicles(id, account_id) ON DELETE RESTRICT`.
   - `parking_sessions`: FK độc lập `vehicle_id -> vehicles(id)` + Composite FK `(vehicle_id, account_id) -> vehicles(id, account_id)`; Backend `BEGIN IMMEDIATE` đảm bảo `parking_sessions.account_id` khớp `vehicles.account_id` (`NULL` cho khách vãng lai, `account_id` cho xe User).
   - `parking_sessions` gắn `booking_id`: Composite FK `(booking_id, vehicle_id, slot_id) -> bookings(id, vehicle_id, slot_id)`.
4. **Booking & Grace Period:** Chống trùng khung giờ và không đặt vào slot đang có session `active`/`paid_waiting_exit`; quá `grace_expires_at` (15 phút) chuyển `expired`.
5. **Chặn xe `exited_unpaid` tạo phiên mới:** Mặc định chặn; ngoại lệ chỉ do Operator/Admin xử lý có lý do và `audit_logs` (`EXITED_UNPAID_OVERRIDE`). Mỗi xe tối đa 1 phiên đang trong bãi (`uq_sessions_one_active_per_vehicle`).
6. **Phí phiên & Bảo vệ thanh toán/hoàn tiền:**
   - Chọn `pricing_configs` theo thứ tự: `zone_id` đang hiệu lực -> mặc định `zone_id IS NULL` cùng `vehicle_type`; snapshot toàn bộ vào `parking_sessions`.
   - `trg_sessions_fee_floor_upd`: chỉ sửa `estimated_fee_vnd` khi `OLD.status = 'active'`; khóa mọi chỉnh sửa khi `OLD.status = 'completed'`; không cho đặt phí mới thấp hơn tổng `payments` đã `paid`. Backend `BEGIN IMMEDIATE` chỉ chốt `final_fee_vnd` sau xác nhận cảm biến (`sensor_confirmed = 1`) hoặc ngoại lệ có kiểm soát.
   - `trg_payments_cap_ins/upd`: chỉ kiểm tra khi `NEW.status = 'paid'`, loại trừ `NEW.id` khi UPDATE.
   - `trg_refunds_cap_ins/upd`: kiểm tra cả `INSERT` và `UPDATE` (loại trừ `NEW.id`), tổng tiền hoàn không vượt `payments.amount_vnd`.
7. **Cảm biến cổng, Consent & Append-only:**
   - `gate_events`: `CHECK (sensor_confirmed = 0 OR event_type = 'vehicle_passed_confirmed')`, `UNIQUE (device_id, device_event_id)`.
   - `face_consents` & `audit_logs`: Trigger chặn `UPDATE` và `DELETE`. Rút consent đưa file vào `file_deletion_queue`; lỗi chạm `max_retries` báo Admin qua `audit_logs` + `notifications`.

---

## 4. Bảng kiểm thử thiết kế bắt buộc (19 Test Cases)

| STT | Kịch bản kiểm thử | Tầng kiểm tra | Kết quả kỳ vọng |
|---|---|---|---|
| 1 | User tạo xe và tạo booking bằng xe thuộc chính tài khoản đó | API + `BEGIN IMMEDIATE` + Composite FK | Hợp lệ, tạo booking thành công. |
| 2 | User A cố tình booking bằng `vehicle_id` của User B | API + Composite FK `(vehicle_id, account_id)` | Bị chặn. |
| 3 | Tạo bản ghi xe khách vãng lai trong `vehicles` với `account_id IS NULL` | `vehicles` + `uq_vehicles_one_active_per_account` | Hợp lệ, không vi phạm unique index. |
| 4 | Tạo `parking_session` cho xe khách vãng lai (`account_id IS NULL`, `vehicle_id` hợp lệ) | FK `vehicle_id` + Composite FK (`MATCH SIMPLE`) | Hợp lệ. |
| 5 | Tạo `parking_session` với `vehicle_id` không tồn tại (kể cả khi `account_id IS NULL`) | FK độc lập `vehicle_id -> vehicles(id)` | Bị chặn (`FOREIGN KEY constraint failed`). |
| 6 | Hai bản ghi xe `is_active = 1` (kể cả walk-in và registered) có cùng `plate_number` | `uq_vehicles_active_plate` | Bị chặn. |
| 7 | Xe khách vãng lai quay lại lần 2 với cùng biển số | Backend `BEGIN IMMEDIATE` lookup + `uq_vehicles_active_plate` | Tái sử dụng bản ghi `vehicles` hiện có, không tạo bản ghi trùng. |
| 8 | Xe khách vãng lai (`vehicles.account_id IS NULL`) tạo `bookings` | Composite FK `bookings(vehicle_id, account_id)` (`account_id NOT NULL`) | Bị chặn ở tầng DB. |
| 9 | Xe User đã đăng ký không có booking vào bãi dạng Walk-in khi còn chỗ | Backend `BEGIN IMMEDIATE` + slot check | Hợp lệ, tạo `parking_session` với `account_id = vehicle.account_id`. |
| 10 | Bãi hết chỗ trống, xe Walk-in yêu cầu vào cổng | Backend `BEGIN IMMEDIATE` | Từ chối tạo phiên và từ chối gửi lệnh mở barie. |
| 11 | `INSERT` payment `pending` với `amount_vnd` lớn hơn phí phiên | `trg_payments_cap_ins` (`NEW.status = 'paid'`) | Không bị trigger giới hạn thanh toán từ chối. |
| 12 | `INSERT` hoặc `UPDATE` payment sang `paid` khiến tổng vượt phí phiên | `trg_payments_cap_ins/upd` | Bị chặn (`PAYMENT_EXCEEDS_SESSION_FEE`). |
| 13 | `INSERT` hoặc `UPDATE` refund khiến tổng hoàn vượt số tiền `payments` đã trả | `trg_refunds_cap_ins/upd` (loại trừ `NEW.id`) | Bị chặn (`REFUND_EXCEEDS_PAID_AMOUNT`). |
| 14 | Job retention dọn ảnh cổng quá 7 ngày (`gate_events`, `parking_sessions`) | `file_deletion_queue` (`entity_type = 'parking_session'`/`'gate_event'`) + Trigger `audit_logs` | Tạo tác vụ riêng cho `entry_image_path` và `exit_image_path`; xóa file vật lý idempotent; không xóa bản ghi `parking_sessions`, không xóa dữ liệu tài chính hay `audit_logs` (tối thiểu 24 tháng, không tự động xóa trong MVP). |
| 15 | Chuyển xe khách vãng lai (`account_id IS NULL`) sang User khi xác minh hợp lệ và User chưa có xe active | Backend `BEGIN IMMEDIATE` + Admin duyệt | Cập nhật `vehicles.account_id` trên bản ghi hiện có thành công. |
| 16 | Chuyển xe khách vãng lai sang User khi User đã có xe active khác | `uq_vehicles_one_active_per_account` + transaction validation | Từ chối chuyển, không tạo bản ghi trùng. |
| 17 | Chuyển xe khách vãng lai đang có phiên `active`/`paid_waiting_exit`/`exited_unpaid` hoặc booking xung đột | Backend `BEGIN IMMEDIATE` | Từ chối chuyển theo quy trình bảo vệ trạng thái phiên/booking. |
| 18 | Chuyển xe khách vãng lai khi biển số chưa được xác minh quyền sở hữu hoặc chưa có Admin duyệt | Backend RBAC & quy trình xác minh | Từ chối chuyển. |
| 19 | Chuyển xe khách vãng lai sang User thành công | `vehicles` + `audit_logs` + `parking_sessions` | Có `audit_logs` đầy đủ (`actor_account_id`, `reason`, `before_json`, `after_json`), không tạo bản ghi `vehicles` thứ hai, lịch sử `parking_sessions` cũ giữ nguyên. |

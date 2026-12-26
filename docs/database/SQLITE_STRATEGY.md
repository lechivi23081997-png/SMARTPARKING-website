# Chiến lược triển khai SQLite trên Raspberry Pi 5 (4GB RAM – v1.6)

## 1. Kiến trúc Single-Writer & Phân tách PRAGMA

- **Backend (FastAPI) là tiến trình duy nhất được phép ghi vào SQLite** (Uvicorn chạy `--workers 1` trên Pi 5).
- Frontend, Simulator, Nginx và Edge AI/GPIO Runtime không mở kết nối trực tiếp tới file `.db`.

### 1.1. PRAGMA thiết lập MỘT LẦN khi khởi tạo Database
Chạy khi bootstrap/tạo file `.db` lần đầu (vì `journal_mode` được lưu bền vững trong header của file SQLite, không cần gọi lặp lại trên mọi connection):
```sql
PRAGMA journal_mode = WAL;
```

### 1.2. PRAGMA thiết lập TRÊN TỪNG CONNECTION (`@event.listens_for(Engine, "connect")`)
```sql
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
PRAGMA synchronous = FULL;
PRAGMA temp_store = MEMORY;
PRAGMA cache_size = -16000;
```

### 1.3. Đánh giá `synchronous = NORMAL` vs `FULL` khi Raspberry Pi mất điện đột ngột
- **Trade-off của `synchronous = NORMAL` trong chế độ WAL:** SQLite không gọi `fsync()` trên mỗi lần `COMMIT` vào file `-wal` (chỉ `fsync` khi checkpoint). Ưu điểm là ghi nhanh và giảm hao mòn thẻ nhớ SD; nhược điểm là **nếu Raspberry Pi 5 mất điện đột ngột, một số transaction vừa commit gần nhất trong `-wal` có thể bị mất** (dù file `.db` không bị hỏng cấu trúc).
- **Phương án đề xuất:** Vì hệ thống lưu dữ liệu thanh toán (`payments`, `payment_transactions`, `refunds`) và `audit_logs` tài chính/an ninh, **đề xuất giữ `PRAGMA synchronous = FULL;` làm mặc định** để ưu tiên an toàn đồng bộ ghi từng commit. Tuy nhiên, mức bảo vệ thực tế khi mất điện vẫn **phụ thuộc vào thiết bị lưu trữ** (thẻ microSD, ổ SSD NVMe/USB) và khả năng thực thi trung thực lệnh đồng bộ ghi dữ liệu (`fsync`/flush cache) của bộ điều khiển phần cứng; do đó **UPS và backup độc lập vẫn là biện pháp bắt buộc** để bảo vệ dữ liệu.

---

## 2. Chuẩn hóa Timestamp trên SQLAlchemy và SQLite

- Toàn bộ cột thời gian dùng `TEXT` chuẩn **ISO-8601 UTC cố định 20 ký tự `YYYY-MM-DDTHH:MM:SSZ`**.
- **Không** dùng `CURRENT_TIMESTAMP`; trong SQL/Trigger chỉ dùng `strftime('%Y-%m-%dT%H:%M:%SZ', 'now')`.
- SQLAlchemy 2.x dùng `UTCDateTime(TypeDecorator)` và `utc_now()` (`datetime.now(timezone.utc).replace(microsecond=0)`).

---

## 3. Composite FK, Partial Unique Indexes & Triggers

### 3.1. Foreign Keys & Composite Foreign Keys
1. `bookings(vehicle_id, account_id)` -> `vehicles(id, account_id) ON DELETE RESTRICT`.
2. `vehicle_plate_change_requests(vehicle_id, requested_by_account_id)` -> `vehicles(id, account_id) ON DELETE RESTRICT`.
3. `parking_sessions(vehicle_id)` -> `vehicles(id) ON DELETE RESTRICT` (FK độc lập luôn kiểm tra `vehicle_id` tồn tại kể cả khi `account_id IS NULL`) kết hợp Composite FK `parking_sessions(vehicle_id, account_id)` -> `vehicles(id, account_id) ON DELETE RESTRICT` (`MATCH SIMPLE`; Backend `BEGIN IMMEDIATE` bảo đảm `parking_sessions.account_id` luôn khớp `vehicles.account_id` — `NULL` cho khách vãng lai, `account_id` cho xe đã đăng ký).
4. `parking_sessions(booking_id, vehicle_id, slot_id)` -> `bookings(id, vehicle_id, slot_id) ON DELETE RESTRICT` (kiểm tra khi `booking_id IS NOT NULL`).
5. **Partial Unique Index trên `vehicles`:** `uq_vehicles_one_active_per_account ON vehicles(account_id) WHERE is_active = 1 AND account_id IS NOT NULL` (chỉ giới hạn 1 xe active cho tài khoản User, không ảnh hưởng xe khách vãng lai `account_id IS NULL`); đồng thời `uq_vehicles_active_plate ON vehicles(plate_number) WHERE is_active = 1` đảm bảo không trùng biển số active và xe khách vãng lai quay lại tái sử dụng bản ghi cũ.

### 3.2. SQLite Triggers (`BEFORE INSERT` & `BEFORE UPDATE`)

1. **Chống trùng khung giờ `bookings` (`trg_bookings_no_overlap_ins/upd`)** và **Chống chồng lấn `pricing_configs` (`trg_pricing_no_overlap_ins/upd`)**.
2. **Ngăn tổng thanh toán thành công vượt phí phiên (`trg_payments_cap_ins/upd`):**
   Chỉ kích hoạt kiểm tra khi `NEW.status = 'paid'` (hóa đơn ở trạng thái `pending`, `processing`, `failed`, `expired`, `cancelled` không bị tính vào tổng đã thanh toán):
   ```sql
   -- Áp dụng cho BEFORE INSERT và BEFORE UPDATE OF status, amount_vnd, session_id ON payments
   -- Điều kiện kích hoạt: WHEN NEW.status = 'paid'
   SELECT CASE
     WHEN NEW.status = 'paid' AND (
       COALESCE((SELECT SUM(amount_vnd) FROM payments
                 WHERE session_id = NEW.session_id
                   AND status = 'paid'
                   AND (NEW.id IS NULL OR id != NEW.id)), 0) + NEW.amount_vnd
     ) > (
       SELECT COALESCE(final_fee_vnd, estimated_fee_vnd)
       FROM parking_sessions WHERE id = NEW.session_id
     )
     THEN RAISE(ABORT, 'PAYMENT_EXCEEDS_SESSION_FEE')
   END;
   ```
3. **Ngăn tổng tiền hoàn vượt quá số tiền thực trả (`trg_refunds_cap_ins/upd`):**
   Áp dụng cho cả `BEFORE INSERT` và `BEFORE UPDATE`, loại trừ chính `NEW.id` khi UPDATE:
   ```sql
   SELECT CASE
     WHEN NOT EXISTS (
       SELECT 1 FROM payments WHERE id = NEW.payment_id AND status = 'paid'
     ) THEN RAISE(ABORT, 'PAYMENT_NOT_PAID')
     WHEN NEW.status IN ('requested','approved','processing','completed') AND (
       COALESCE((SELECT SUM(amount_vnd) FROM refunds
                 WHERE payment_id = NEW.payment_id
                   AND status IN ('requested','approved','processing','completed')
                   AND (NEW.id IS NULL OR id != NEW.id)), 0) + NEW.amount_vnd
     ) > (SELECT amount_vnd FROM payments WHERE id = NEW.payment_id)
     THEN RAISE(ABORT, 'REFUND_EXCEEDS_PAID_AMOUNT')
   END;
   ```
4. **Bảo vệ phí phiên khi thay đổi (`trg_sessions_fee_floor_upd`):**
   - **Tầng SQLite Trigger (`BEFORE UPDATE OF estimated_fee_vnd, final_fee_vnd ON parking_sessions`):** Khóa sửa phí khi `OLD.status = 'completed'`; chỉ cho phép sửa `estimated_fee_vnd` khi `OLD.status = 'active'`; và chặn đặt phí mới thấp hơn tổng `payments` đã `paid`:
   ```sql
   SELECT CASE
     WHEN OLD.status = 'completed'
     THEN RAISE(ABORT, 'SESSION_COMPLETED_FEE_IMMUTABLE')
     WHEN NEW.estimated_fee_vnd != OLD.estimated_fee_vnd AND OLD.status != 'active'
     THEN RAISE(ABORT, 'ESTIMATED_FEE_ONLY_EDITABLE_WHEN_ACTIVE')
     WHEN COALESCE(NEW.final_fee_vnd, NEW.estimated_fee_vnd) < COALESCE(
       (SELECT SUM(amount_vnd) FROM payments
        WHERE session_id = NEW.id AND status = 'paid'), 0
     )
     THEN RAISE(ABORT, 'FEE_BELOW_PAID_SUM')
   END;
   ```
   - **Tầng Backend (`BEGIN IMMEDIATE`):** Kiểm tra điều kiện chỉ chốt `final_fee_vnd` sau khi có xác nhận cảm biến cổng ra (`gate_events.sensor_confirmed = 1`) hoặc quy trình ngoại lệ có kiểm soát; nếu tổng đã trả vượt `final_fee_vnd` thì tạo yêu cầu `refunds` để Admin duyệt, không tự động sửa/xóa lịch sử `payments`.
5. **Bảo vệ `audit_logs` & `face_consents` Append-Only:**
   - `trg_audit_logs_no_update` (`BEFORE UPDATE`) và `trg_audit_logs_no_delete` (`BEFORE DELETE`) gọi `RAISE(ABORT, 'AUDIT_LOG_IMMUTABLE')`.
   - `trg_face_consents_no_update` (`BEFORE UPDATE`) và `trg_face_consents_no_delete` (`BEFORE DELETE`) gọi `RAISE(ABORT, 'FACE_CONSENT_IMMUTABLE')` (rút consent phải `INSERT` bản ghi `withdrawn` mới).

---

## 4. Chống trùng MQTT (`gate_events`) & Xóa Face Embedding (`file_deletion_queue`)

- **`gate_events`:** `UNIQUE (device_id, device_event_id)` chống xử lý lặp MQTT message; `CHECK (sensor_confirmed = 0 OR event_type = 'vehicle_passed_confirmed')`. Khi xác nhận xe ra, transaction `BEGIN IMMEDIATE` kiểm tra `check_out_at IS NULL` để không bao giờ giải phóng slot hoặc đóng phiên hai lần.
- **`file_deletion_queue` (Xóa Face Embedding & Ảnh quá hạn idempotent):**
  - Hỗ trợ `entity_type` gồm `face_profile`, `gate_event`, **`parking_session`**, `plate_change_request`, `user_profile`.
  - Khi rút consent: ghi hàng đợi trong `BEGIN IMMEDIATE`, đặt `face_profiles.status = 'revoked'` và xóa path ngay lập tức (không bao giờ dùng lại embedding đã `revoked`).
  - Khi dọn ảnh `parking_sessions` quá 7 ngày: tạo tác vụ xóa riêng cho `entry_image_path` và `exit_image_path` (`entity_type = 'parking_session'`).
  - Tác vụ nền chỉ xóa file vật lý ngoài `storage/` theo cơ chế **idempotent** (nếu file đã không tồn tại trên đĩa vẫn đánh dấu `status = 'completed'`), **không xóa bản ghi `parking_sessions`** hay các trường lịch sử khác; retry khi mất điện/lỗi I/O và cảnh báo Admin nếu chạm `max_retries` (`FILE_DELETION_FAILED`).

---

## 5. Bảo toàn dữ liệu, Retention, `exited_unpaid` & Backup / Restore

- **Chặn `exited_unpaid` mặc định:** Truy vấn `idx_sessions_vehicle_unpaid` trong `BEGIN IMMEDIATE` khi xe vào cổng; từ chối mở phiên mới nếu còn `exited_unpaid` (trừ trường hợp Operator/Admin thực hiện ngoại lệ có lý do + `audit_logs`).
- **Chuyển xe khách vãng lai (`account_id IS NULL`) thành xe User:** Thực hiện trong `BEGIN IMMEDIATE` sau khi xác minh quyền sở hữu và có Admin duyệt: kiểm tra User chưa có xe `is_active = 1`, kiểm tra xe không có phiên/booking xung đột, `UPDATE vehicles SET account_id = :uid` ngay trên bản ghi hiện có (không tạo bản ghi trùng), ghi `audit_logs` (`before_json`/`after_json`) và giữ nguyên lịch sử `parking_sessions` cũ.
- **Chính sách Retention thực thi:**
  - Job định kỳ đưa ảnh sự kiện cổng vào/ra quá **7 ngày** (`gate_events.snapshot_image_path`, `parking_sessions.entry_image_path`, `exit_image_path`) vào `file_deletion_queue` để dọn dẹp đĩa trên Pi 5.
  - `gate_events` lưu **12 tháng**; `audit_logs` lưu **tối thiểu 24 tháng** — trong MVP giữ nguyên append-only (`trg_audit_logs_no_update`, `trg_audit_logs_no_delete`), **không tự động DELETE** và không tạo job tự động xóa `audit_logs` sau 24 tháng.
  - `payment_transactions` và dữ liệu tài chính lưu theo yêu cầu kế toán và pháp luật áp dụng (không bị xóa bởi job dọn ảnh).
- **Soft Delete mặc định & `ON DELETE RESTRICT`:** Giữ nguyên lịch sử cần thiết khi tài khoản đã xóa và xử lý dữ liệu cá nhân theo chính sách xóa & pháp luật áp dụng.
- **Online Backup:** Dùng `sqlite3.Connection.backup()` (hoặc `sqlite3 .backup`) kết hợp `PRAGMA wal_checkpoint(TRUNCATE);` định kỳ; kiểm tra `PRAGMA integrity_check;` sau mỗi lần restore.

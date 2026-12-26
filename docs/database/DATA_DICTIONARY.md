# Từ điển dữ liệu (Data Dictionary) – SQLite (23 bảng – v1.6)

Quy ước chung trên SQLite:
- **Khóa chính (`id`):** `INTEGER PRIMARY KEY AUTOINCREMENT`.
- **Thời gian:** `TEXT` định dạng chuẩn duy nhất **ISO-8601 UTC 20 ký tự: `YYYY-MM-DDTHH:MM:SSZ`** (do SQLAlchemy `UTCDateTime` hoặc `strftime('%Y-%m-%dT%H:%M:%SZ', 'now')` tạo ra). Không dùng `CURRENT_TIMESTAMP`.
- **Tiền tệ:** `INTEGER` đơn vị VNĐ.
- **Boolean:** `INTEGER` với `CHECK (col IN (0, 1))`.
- **Toàn vẹn lịch sử (`ON DELETE`):** Mọi bảng tài khoản, giao dịch, phiên gửi, thanh toán, hoàn tiền, lịch sử đổi biển số và audit log dùng `ON DELETE RESTRICT`.

---

## 1. `roles`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã vai trò |
| `code` | `TEXT` | `NOT NULL, UNIQUE, CHECK (code IN ('user','operator','admin'))` | Mã vai trò |
| `name` | `TEXT` | `NOT NULL` | Tên hiển thị |
| `description` | `TEXT` | `NULL` | Mô tả quyền hạn |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo (UTC) |

## 2. `accounts`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã tài khoản |
| `role_id` | `INTEGER` | `NOT NULL, FK -> roles(id) ON DELETE RESTRICT` | Vai trò RBAC |
| `phone` | `TEXT` | `NOT NULL` | Số điện thoại đăng nhập (chuẩn hóa duy nhất) |
| `email` | `TEXT` | `NULL` | Email liên hệ tùy chọn |
| `password_hash` | `TEXT` | `NOT NULL` | Mật khẩu đã băm |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('active','locked','suspended','deleted'))` | Trạng thái tài khoản |
| `last_login_at` | `TEXT` | `NULL` | Lần đăng nhập cuối |
| `deleted_at` | `TEXT` | `NULL` | Thời điểm soft delete |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Partial Unique Indexes:**
  - `uq_accounts_active_phone ON accounts(phone) WHERE status != 'deleted'`
  - `uq_accounts_active_email ON accounts(email) WHERE email IS NOT NULL AND status != 'deleted'`
- **Index:** `idx_accounts_role_status (role_id, status)`.

## 3. `user_profiles`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã hồ sơ |
| `account_id` | `INTEGER` | `NOT NULL, UNIQUE, FK -> accounts(id) ON DELETE RESTRICT` | Liên kết 1-1 tài khoản |
| `full_name` | `TEXT` | `NOT NULL` | Họ và tên |
| `address` | `TEXT` | `NULL` | Địa chỉ |
| `avatar_path` | `TEXT` | `NULL` | Đường dẫn ảnh đại diện ngoài DB |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

## 4. `vehicles`
Quản lý cả xe đã đăng ký của User (`account_id IS NOT NULL`, tối đa 1 xe active/tài khoản) và xe khách vãng lai chưa có tài khoản (`account_id IS NULL`).

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã phương tiện |
| `account_id` | `INTEGER` | `NULL, FK -> accounts(id) ON DELETE RESTRICT` | Chủ sở hữu (`NULL` đối với xe khách vãng lai) |
| `plate_number` | `TEXT` | `NOT NULL` | Biển số chuẩn hóa |
| `vehicle_type` | `TEXT` | `NOT NULL, CHECK (vehicle_type IN ('car','motorbike'))` | Loại xe |
| `brand` | `TEXT` | `NULL` | Hãng xe |
| `model` | `TEXT` | `NULL` | Dòng xe |
| `color` | `TEXT` | `NULL` | Màu sắc |
| `is_active` | `INTEGER` | `NOT NULL DEFAULT 1, CHECK (is_active IN (0,1))` | Hiệu lực đăng ký / sử dụng |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Table Constraint:** `CONSTRAINT uq_vehicles_id_account UNIQUE (id, account_id)` (phục vụ Composite FK từ `bookings`, `vehicle_plate_change_requests` và `parking_sessions`).
- **Partial Unique Indexes:**
  - `uq_vehicles_one_active_per_account ON vehicles(account_id) WHERE is_active = 1 AND account_id IS NOT NULL` (chỉ áp dụng cho xe có tài khoản).
  - `uq_vehicles_active_plate ON vehicles(plate_number) WHERE is_active = 1` (duy nhất toàn hệ thống cho cả xe đã đăng ký và xe khách vãng lai; khách vãng lai quay lại tái sử dụng bản ghi hiện có).

## 5. `vehicle_plate_change_requests`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã yêu cầu |
| `vehicle_id` | `INTEGER` | `NOT NULL, FK -> vehicles(id) ON DELETE RESTRICT` | Xe cần đổi |
| `requested_by_account_id` | `INTEGER` | `NOT NULL, FK -> accounts(id) ON DELETE RESTRICT` | User gửi yêu cầu |
| `old_plate_number` | `TEXT` | `NOT NULL` | Biển số cũ |
| `old_vehicle_type` | `TEXT` | `NOT NULL, CHECK (old_vehicle_type IN ('car','motorbike'))` | Loại xe cũ |
| `new_plate_number` | `TEXT` | `NOT NULL` | Biển số mới |
| `new_vehicle_type` | `TEXT` | `NOT NULL, CHECK (new_vehicle_type IN ('car','motorbike'))` | Loại xe mới |
| `reason` | `TEXT` | `NOT NULL` | Lý do thay đổi |
| `evidence_image_path` | `TEXT` | `NULL` | Ảnh minh chứng ngoài DB |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('pending','approved','rejected','cancelled'))` | Trạng thái duyệt |
| `reviewed_by_account_id` | `INTEGER` | `NULL, FK -> accounts(id) ON DELETE RESTRICT` | Admin xử lý |
| `review_note` | `TEXT` | `NULL` | Ghi chú của Admin |
| `reviewed_at` | `TEXT` | `NULL` | Thời điểm duyệt |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |

- **Partial Unique Index:** `uq_plate_req_pending_vehicle ON vehicle_plate_change_requests(vehicle_id) WHERE status = 'pending'`.
- **Composite Foreign Key:** `FOREIGN KEY (vehicle_id, requested_by_account_id) REFERENCES vehicles(id, account_id) ON DELETE RESTRICT` (bảo đảm User gửi yêu cầu phải là chủ sở hữu của `vehicle_id`).
- **Index:** `idx_plate_req_status_created (status, created_at)`.

## 6. `face_profiles`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã hồ sơ khuôn mặt |
| `account_id` | `INTEGER` | `NOT NULL, UNIQUE, FK -> accounts(id) ON DELETE RESTRICT` | 1 User tối đa 1 Face Profile |
| `embedding_file_path` | `TEXT` | `NULL` | Đường dẫn file `.enc` ngoài DB (NULL khi đã thu hồi) |
| `embedding_sha256` | `TEXT` | `NULL` | Checksum file `.enc` |
| `encryption_key_id` | `TEXT` | `NULL` | Mã khóa mã hóa |
| `embedding_model_version` | `TEXT` | `NOT NULL` | Phiên bản model AI |
| `sample_image_path` | `TEXT` | `NULL` | Ảnh tham chiếu ngoài DB |
| `sample_image_sha256` | `TEXT` | `NULL` | Checksum ảnh mẫu |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('pending_verification','active','revoked','deleted'))` | Trạng thái sử dụng |
| `embedding_deleted_at` | `TEXT` | `NULL` | Thời điểm worker xóa xong file vật lý |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

## 7. `face_consents`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã consent |
| `account_id` | `INTEGER` | `NOT NULL, FK -> accounts(id) ON DELETE RESTRICT` | Tài khoản |
| `face_profile_id` | `INTEGER` | `NULL, FK -> face_profiles(id) ON DELETE RESTRICT` | Hồ sơ khuôn mặt |
| `consent_version` | `TEXT` | `NOT NULL` | Phiên bản điều khoản |
| `action` | `TEXT` | `NOT NULL, CHECK (action IN ('granted','withdrawn'))` | Chấp thuận hoặc thu hồi |
| `purpose` | `TEXT` | `NOT NULL` | Mục đích xử lý |
| `consented_at` | `TEXT` | `NOT NULL` | Thời điểm xác nhận (UTC) |
| `expires_at` | `TEXT` | `NULL` | Thời hạn |
| `ip_address` | `TEXT` | `NULL` | IP nguồn |
| `user_agent` | `TEXT` | `NULL` | Thiết bị/trình duyệt |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm ghi |

- **Index:** `idx_face_consents_account_time (account_id, consented_at DESC)`.
- **Triggers Append-Only:** `trg_face_consents_no_update` (`BEFORE UPDATE`) và `trg_face_consents_no_delete` (`BEFORE DELETE`) gọi `RAISE(ABORT, 'FACE_CONSENT_IMMUTABLE')`. Rút consent phải `INSERT` bản ghi `action = 'withdrawn'` mới.

## 8. `file_deletion_queue` *(Mới bổ sung)*
Hàng đợi bền vững xử lý xóa file vật lý ngoài DB (Face Embedding `.enc`, ảnh mẫu, ảnh quá hạn) có retry khi lỗi I/O hoặc mất điện.

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã tác vụ xóa |
| `entity_type` | `TEXT` | `NOT NULL, CHECK (entity_type IN ('face_profile','gate_event','parking_session','plate_change_request','user_profile'))` | Loại thực thể nguồn |
| `entity_id` | `INTEGER` | `NOT NULL` | ID bản ghi nguồn |
| `file_path` | `TEXT` | `NOT NULL` | Đường dẫn tương đối cần xóa dưới `storage/` |
| `reason` | `TEXT` | `NOT NULL` | Lý do (`consent_withdrawn`, `retention_cleanup`) |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending', CHECK (status IN ('pending','processing','completed','failed'))` | Trạng thái xử lý |
| `retry_count` | `INTEGER` | `NOT NULL DEFAULT 0, CHECK (retry_count >= 0)` | Số lần đã thử lại |
| `max_retries` | `INTEGER` | `NOT NULL DEFAULT 5, CHECK (max_retries > 0)` | Số lần thử tối đa |
| `next_retry_at` | `TEXT` | `NOT NULL` | Thời điểm thử lại kế tiếp (UTC) |
| `last_error` | `TEXT` | `NULL` | Thông báo lỗi gần nhất |
| `completed_at` | `TEXT` | `NULL` | Thời điểm xóa xong |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm xếp hàng |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Indexes:**
  - `idx_deletion_queue_poll (status, next_retry_at)`
  - `uq_deletion_queue_pending_path ON file_deletion_queue(file_path) WHERE status IN ('pending','processing')`

## 9. `parking_zones`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã khu vực |
| `code` | `TEXT` | `NOT NULL, UNIQUE` | Mã khu vực (`A`, `B`, `M`) |
| `name` | `TEXT` | `NOT NULL` | Tên khu vực |
| `vehicle_type` | `TEXT` | `NOT NULL, CHECK (vehicle_type IN ('car','motorbike'))` | Loại phương tiện |
| `floor` | `TEXT` | `NOT NULL` | Tầng |
| `description` | `TEXT` | `NULL` | Mô tả |
| `is_active` | `INTEGER` | `NOT NULL DEFAULT 1, CHECK (is_active IN (0,1))` | Trạng thái hoạt động |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

## 10. `parking_slots`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã ô đỗ |
| `zone_id` | `INTEGER` | `NOT NULL, FK -> parking_zones(id) ON DELETE RESTRICT` | Khu vực |
| `code` | `TEXT` | `NOT NULL, UNIQUE` | Mã ô (`A-01`) |
| `slot_type` | `TEXT` | `NOT NULL DEFAULT 'standard', CHECK (slot_type IN ('standard','ev','disabled','vip'))` | Loại ô |
| `status` | `TEXT` | `NOT NULL DEFAULT 'available', CHECK (status IN ('available','occupied','reserved','blocked','maintenance'))` | Trạng thái vận hành |
| `is_active` | `INTEGER` | `NOT NULL DEFAULT 1, CHECK (is_active IN (0,1))` | Ô còn dùng trong bãi |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Index:** `idx_parking_slots_zone_status (zone_id, status, is_active)`.

## 11. `parking_maps`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã bản đồ |
| `name` | `TEXT` | `NOT NULL` | Tên sơ đồ |
| `floor` | `TEXT` | `NOT NULL` | Tên tầng / mặt bằng |
| `width_px` | `INTEGER` | `NOT NULL, CHECK (width_px > 0)` | Chiều rộng canvas |
| `height_px` | `INTEGER` | `NOT NULL, CHECK (height_px > 0)` | Chiều cao canvas |
| `background_image_path` | `TEXT` | `NULL` | Ảnh nền ngoài DB |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` | Phiên bản sơ đồ |
| `is_active` | `INTEGER` | `NOT NULL DEFAULT 1, CHECK (is_active IN (0,1))` | Bản đồ đang dùng |
| `created_by_account_id` | `INTEGER` | `NOT NULL, FK -> accounts(id) ON DELETE RESTRICT` | Admin tạo |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Partial Unique Index:** `uq_parking_maps_one_active_per_floor ON parking_maps(floor) WHERE is_active = 1`.

## 12. `parking_map_elements`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã phần tử |
| `map_id` | `INTEGER` | `NOT NULL, FK -> parking_maps(id) ON DELETE CASCADE` | Thuộc bản đồ |
| `slot_id` | `INTEGER` | `NULL, FK -> parking_slots(id) ON DELETE RESTRICT` | Ô đỗ liên kết |
| `element_type` | `TEXT` | `NOT NULL, CHECK (element_type IN ('slot','lane','gate_in','gate_out','wall','pillar','label'))` | Loại phần tử |
| `label` | `TEXT` | `NULL` | Nhãn |
| `x` | `REAL` | `NOT NULL` | Tọa độ X |
| `y` | `REAL` | `NOT NULL` | Tọa độ Y |
| `width` | `REAL` | `NOT NULL, CHECK (width > 0)` | Chiều rộng |
| `height` | `REAL` | `NOT NULL, CHECK (height > 0)` | Chiều cao |
| `rotation_deg` | `REAL` | `NOT NULL DEFAULT 0` | Góc xoay |
| `metadata_json` | `TEXT` | `NULL` | JSON phụ trợ |

- **Table CHECK:** `CHECK ((element_type = 'slot' AND slot_id IS NOT NULL) OR (element_type != 'slot' AND slot_id IS NULL))`.
- **Partial Unique Index:** `uq_map_elements_slot_per_map ON parking_map_elements(map_id, slot_id) WHERE slot_id IS NOT NULL`.

## 13. `pricing_configs`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã cấu hình giá |
| `zone_id` | `INTEGER` | `NULL, FK -> parking_zones(id) ON DELETE RESTRICT` | Khu vực (NULL = mặc định theo loại xe) |
| `vehicle_type` | `TEXT` | `NOT NULL, CHECK (vehicle_type IN ('car','motorbike'))` | Loại xe |
| `name` | `TEXT` | `NOT NULL` | Tên gói giá |
| `base_minutes` | `INTEGER` | `NOT NULL, CHECK (base_minutes >= 0)` | Block đầu (phút) |
| `base_fee_vnd` | `INTEGER` | `NOT NULL, CHECK (base_fee_vnd >= 0)` | Phí block đầu |
| `extra_unit_minutes` | `INTEGER` | `NOT NULL, CHECK (extra_unit_minutes > 0)` | Block thêm (phút) |
| `extra_unit_fee_vnd` | `INTEGER` | `NOT NULL, CHECK (extra_unit_fee_vnd >= 0)` | Phí mỗi block thêm |
| `grace_period_minutes` | `INTEGER` | `NOT NULL DEFAULT 15, CHECK (grace_period_minutes >= 0)` | Ân hạn 15 phút |
| `minimum_fee_vnd` | `INTEGER` | `NULL, CHECK (minimum_fee_vnd IS NULL OR minimum_fee_vnd >= 0)` | Không áp dụng trong MVP (`NULL`) |
| `daily_max_fee_vnd` | `INTEGER` | `NULL, CHECK (daily_max_fee_vnd IS NULL OR daily_max_fee_vnd >= 0)` | Không áp dụng trong MVP (`NULL`) |
| `overnight_fee_vnd` | `INTEGER` | `NULL, CHECK (overnight_fee_vnd IS NULL OR overnight_fee_vnd >= 0)` | Không áp dụng phí qua đêm riêng trong MVP (`NULL`, tính liên tục) |
| `effective_from` | `TEXT` | `NOT NULL` | Bắt đầu hiệu lực (UTC) |
| `effective_to` | `TEXT` | `NULL` | Kết thúc hiệu lực (UTC) |
| `is_active` | `INTEGER` | `NOT NULL DEFAULT 1, CHECK (is_active IN (0,1))` | Trạng thái kích hoạt |
| `created_by_account_id` | `INTEGER` | `NOT NULL, FK -> accounts(id) ON DELETE RESTRICT` | Admin tạo |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |

- **Table CHECK:** `CHECK (effective_to IS NULL OR effective_to > effective_from)`.
- **Partial Unique Index:** `uq_pricing_one_open_active ON pricing_configs(vehicle_type, COALESCE(zone_id, 0)) WHERE is_active = 1 AND effective_to IS NULL`.
- **Index:** `idx_pricing_lookup (vehicle_type, zone_id, is_active, effective_from, effective_to)`.
- **Triggers:** `BEFORE INSERT` / `BEFORE UPDATE` ngăn chồng lấn khoảng `[effective_from, COALESCE(effective_to, '9999-12-31T23:59:59Z'))` giữa các bản ghi `is_active = 1` cùng `(vehicle_type, COALESCE(zone_id, 0))` (loại trừ `id = NEW.id` khi UPDATE).

## 14. `bookings`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã booking |
| `booking_code` | `TEXT` | `NOT NULL, UNIQUE` | Mã tra cứu |
| `account_id` | `INTEGER` | `NOT NULL, FK -> accounts(id) ON DELETE RESTRICT` | Người đặt |
| `vehicle_id` | `INTEGER` | `NOT NULL` | Xe đặt chỗ |
| `slot_id` | `INTEGER` | `NOT NULL, FK -> parking_slots(id) ON DELETE RESTRICT` | Ô đỗ |
| `reserved_start_at` | `TEXT` | `NOT NULL` | Giờ bắt đầu giữ chỗ (UTC) |
| `reserved_end_at` | `TEXT` | `NOT NULL, CHECK (reserved_end_at > reserved_start_at)` | Giờ kết thúc dự kiến (UTC) |
| `grace_expires_at` | `TEXT` | `NOT NULL` | Hạn cuối xe phải vào (`reserved_start_at + 15 phút`, UTC) |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('pending','confirmed','checked_in','expired','cancelled','no_show'))` | Trạng thái |
| `cancelled_at` | `TEXT` | `NULL` | Thời điểm hủy |
| `cancel_reason` | `TEXT` | `NULL` | Lý do hủy |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Composite Foreign Key:** `FOREIGN KEY (vehicle_id, account_id) REFERENCES vehicles(id, account_id) ON DELETE RESTRICT` (bảo đảm xe phải thuộc đúng `account_id` tạo booking).
- **Table Constraint:** `CONSTRAINT uq_bookings_id_vehicle_slot UNIQUE (id, vehicle_id, slot_id)` (phục vụ Composite FK từ `parking_sessions`).
- **Indexes:**
  - `idx_bookings_slot_window (slot_id, status, reserved_start_at, reserved_end_at)`
  - `idx_bookings_account_created (account_id, created_at DESC)`
  - `idx_bookings_grace_expiry (status, grace_expires_at)`
- **Triggers:** `BEFORE INSERT` / `BEFORE UPDATE` chống trùng khoảng thời gian trên cùng `slot_id` (loại trừ `id = NEW.id` khi UPDATE).

## 15. `parking_sessions`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã phiên |
| `session_code` | `TEXT` | `NOT NULL, UNIQUE` | Mã phiên |
| `vehicle_id` | `INTEGER` | `NOT NULL` | Phương tiện |
| `account_id` | `INTEGER` | `NULL` | Chủ xe (lấy theo `vehicles.account_id` với xe đã đăng ký; `NULL` đối với xe khách vãng lai) |
| `booking_id` | `INTEGER` | `NULL, UNIQUE` | Booking liên kết |
| `slot_id` | `INTEGER` | `NOT NULL, FK -> parking_slots(id) ON DELETE RESTRICT` | Ô đỗ |
| `pricing_config_id` | `INTEGER` | `NOT NULL, FK -> pricing_configs(id) ON DELETE RESTRICT` | Cấu hình giá nguồn |
| `snapshot_pricing_name` | `TEXT` | `NOT NULL` | Snapshot tên gói giá |
| `snapshot_base_minutes` | `INTEGER` | `NOT NULL` | Snapshot block đầu |
| `snapshot_base_fee_vnd` | `INTEGER` | `NOT NULL` | Snapshot phí block đầu |
| `snapshot_extra_unit_minutes` | `INTEGER` | `NOT NULL` | Snapshot block thêm |
| `snapshot_extra_unit_fee_vnd` | `INTEGER` | `NOT NULL` | Snapshot phí block thêm |
| `snapshot_minimum_fee_vnd` | `INTEGER` | `NULL` | Snapshot phí tối thiểu |
| `snapshot_daily_max_fee_vnd` | `INTEGER` | `NULL` | Snapshot trần ngày |
| `snapshot_overnight_fee_vnd` | `INTEGER` | `NULL` | Snapshot qua đêm |
| `snapshot_pricing_json` | `TEXT` | `NOT NULL` | Snapshot JSON đầy đủ |
| `entry_plate_number` | `TEXT` | `NOT NULL` | Biển số lúc vào |
| `entry_image_path` | `TEXT` | `NULL` | Ảnh xe vào ngoài DB |
| `exit_image_path` | `TEXT` | `NULL` | Ảnh xe ra ngoài DB |
| `check_in_at` | `TEXT` | `NOT NULL` | Thời điểm cảm biến xác nhận vào (UTC) |
| `check_out_at` | `TEXT` | `NULL` | Thời điểm cảm biến xác nhận ra (UTC) |
| `estimated_fee_vnd` | `INTEGER` | `NOT NULL DEFAULT 0, CHECK (estimated_fee_vnd >= 0)` | Phí tạm tính khi lập hóa đơn trước khi rời bãi |
| `final_fee_vnd` | `INTEGER` | `NULL, CHECK (final_fee_vnd IS NULL OR final_fee_vnd >= 0)` | Phí cuối cùng chốt khi cảm biến xác nhận rời bãi |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('active','paid_waiting_exit','exited_unpaid','completed','cancelled','disputed'))` | Trạng thái phiên |
| `created_by_operator_id` | `INTEGER` | `NULL, FK -> accounts(id) ON DELETE RESTRICT` | Operator xử lý vào |
| `closed_by_operator_id` | `INTEGER` | `NULL, FK -> accounts(id) ON DELETE RESTRICT` | Operator xử lý ra |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Foreign Keys & Composite Foreign Keys:**
  - `FOREIGN KEY (vehicle_id) REFERENCES vehicles(id) ON DELETE RESTRICT` (FK độc lập bảo đảm `vehicle_id` luôn tồn tại trong `vehicles`, kể cả khi `account_id IS NULL`).
  - `FOREIGN KEY (vehicle_id, account_id) REFERENCES vehicles(id, account_id) ON DELETE RESTRICT` (SQLite `MATCH SIMPLE`: kiểm tra khớp chủ sở hữu khi `account_id IS NOT NULL`; kết hợp kiểm tra transaction Backend bảo đảm `parking_sessions.account_id` khớp `vehicles.account_id` cho cả xe đã đăng ký và xe khách vãng lai).
  - `FOREIGN KEY (booking_id, vehicle_id, slot_id) REFERENCES bookings(id, vehicle_id, slot_id) ON DELETE RESTRICT` (khi `booking_id IS NOT NULL`, bắt buộc khớp tuyệt đối `vehicle_id` và `slot_id` của `bookings`).
- **Triggers bảo vệ phí phiên (`trg_sessions_fee_floor_upd`) & Transaction Backend:**
  - **Tầng SQLite Trigger:** Chặn `UPDATE` lên `estimated_fee_vnd` / `final_fee_vnd` khi `OLD.status = 'completed'` (`SESSION_COMPLETED_FEE_IMMUTABLE`); chặn `UPDATE` `estimated_fee_vnd` khi `OLD.status != 'active'` (`ESTIMATED_FEE_ONLY_EDITABLE_WHEN_ACTIVE`); chặn cập nhật `COALESCE(NEW.final_fee_vnd, NEW.estimated_fee_vnd)` thấp hơn tổng `SUM(amount_vnd)` các khoản `payments` đã `paid` (`FEE_BELOW_PAID_SUM`).
  - **Tầng Backend (`BEGIN IMMEDIATE`):** Đảm bảo `final_fee_vnd` chỉ được chốt sau khi có xác nhận cảm biến cổng ra (`gate_events.sensor_confirmed = 1`) hoặc quy trình ngoại lệ có kiểm soát; nếu tổng đã trả vượt `final_fee_vnd` thì tạo yêu cầu `refunds` để Admin duyệt, không tự động sửa/xóa lịch sử `payments`.
- **Partial Unique Index:** `uq_sessions_one_active_per_vehicle ON parking_sessions(vehicle_id) WHERE status IN ('active','paid_waiting_exit')`.
- **Indexes:**
  - `idx_sessions_slot_active (slot_id, status)`
  - `idx_sessions_vehicle_unpaid (vehicle_id, status)` (tối ưu kiểm tra `exited_unpaid` khi xe quay lại)
  - `idx_sessions_status_checkin (status, check_in_at DESC)`

## 16. `payments`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã thanh toán |
| `payment_code` | `TEXT` | `NOT NULL, UNIQUE` | Mã hóa đơn |
| `session_id` | `INTEGER` | `NOT NULL, FK -> parking_sessions(id) ON DELETE RESTRICT` | Phiên gửi xe |
| `account_id` | `INTEGER` | `NULL, FK -> accounts(id) ON DELETE RESTRICT` | Người thanh toán |
| `amount_vnd` | `INTEGER` | `NOT NULL, CHECK (amount_vnd >= 0)` | Số tiền |
| `method` | `TEXT` | `NOT NULL, CHECK (method IN ('qr_bank','cash','wallet','manual'))` | Phương thức |
| `qr_payload` | `TEXT` | `NULL` | Dữ liệu QR |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('pending','processing','paid','failed','expired','cancelled'))` | Trạng thái thanh toán |
| `paid_at` | `TEXT` | `NULL` | Thời điểm thanh toán (UTC) |
| `expires_at` | `TEXT` | `NULL` | Hạn QR (UTC) |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Partial Unique Index:** `uq_payments_one_pending_per_session ON payments(session_id) WHERE status IN ('pending','processing')` (tối đa 1 hóa đơn đang chờ trên mỗi phiên; hết hạn phải đánh dấu `expired` trước khi tạo mới).
- **Index:** `idx_payments_session_status (session_id, status)`.
- **Triggers (`BEFORE INSERT` / `BEFORE UPDATE` khi `NEW.status = 'paid'`):** Đảm bảo tổng `SUM(amount_vnd)` các hóa đơn `paid` của cùng `session_id` (loại trừ `NEW.id` khi UPDATE) không vượt quá `COALESCE(final_fee_vnd, estimated_fee_vnd)` của `parking_sessions`.

## 17. `payment_transactions`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã giao dịch |
| `payment_id` | `INTEGER` | `NOT NULL, FK -> payments(id) ON DELETE RESTRICT` | Hóa đơn |
| `provider` | `TEXT` | `NOT NULL` | Nhà cung cấp |
| `provider_tx_id` | `TEXT` | `NULL` | Mã giao dịch từ cổng (duy nhất theo từng `provider`) |
| `idempotency_key` | `TEXT` | `NOT NULL, UNIQUE` | Khóa chống ghi trùng |
| `amount_vnd` | `INTEGER` | `NOT NULL, CHECK (amount_vnd >= 0)` | Số tiền |
| `tx_type` | `TEXT` | `NOT NULL, CHECK (tx_type IN ('charge','verify','webhook'))` | Loại giao dịch |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('initiated','success','failed','timeout'))` | Trạng thái |
| `raw_response_json` | `TEXT` | `NULL` | Phản hồi thô |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm ghi |

- **Partial Unique Index:** `uq_tx_provider_tx ON payment_transactions(provider, provider_tx_id) WHERE provider_tx_id IS NOT NULL`.

## 18. `refunds`

| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã hoàn tiền |
| `refund_code` | `TEXT` | `NOT NULL, UNIQUE` | Mã tra cứu |
| `payment_id` | `INTEGER` | `NOT NULL, FK -> payments(id) ON DELETE RESTRICT` | Thanh toán gốc |
| `requested_by_account_id` | `INTEGER` | `NOT NULL, FK -> accounts(id) ON DELETE RESTRICT` | Người yêu cầu |
| `approved_by_account_id` | `INTEGER` | `NULL, FK -> accounts(id) ON DELETE RESTRICT` | Admin duyệt |
| `amount_vnd` | `INTEGER` | `NOT NULL, CHECK (amount_vnd > 0)` | Số tiền hoàn |
| `reason` | `TEXT` | `NOT NULL` | Lý do hoàn tiền |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('requested','approved','processing','completed','rejected','failed'))` | Trạng thái hoàn tiền |
| `provider_refund_id` | `TEXT` | `NULL` | Mã tham chiếu hoàn |
| `processed_at` | `TEXT` | `NULL` | Thời điểm hoàn tất |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

- **Index:** `idx_refunds_payment_status (payment_id, status)`.
- **Triggers (`BEFORE INSERT` & `BEFORE UPDATE`):** Kiểm tra `payments.status = 'paid'` và tổng `SUM(amount_vnd)` các refund (`status IN ('requested','approved','processing','completed')` và `(NEW.id IS NULL OR id != NEW.id)`) không vượt quá `payments.amount_vnd`.

## 19. `devices` & 20. `cameras`

### `devices`
| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã thiết bị |
| `device_code` | `TEXT` | `NOT NULL, UNIQUE` | Mã định danh |
| `name` | `TEXT` | `NOT NULL` | Tên thiết bị |
| `device_type` | `TEXT` | `NOT NULL, CHECK (device_type IN ('camera','barrier','loop_sensor','edge_node'))` | Loại thiết bị cấp cổng/làn |
| `zone_id` | `INTEGER` | `NULL, FK -> parking_zones(id) ON DELETE RESTRICT` | Khu vực gắn thiết bị |
| `lane_direction` | `TEXT` | `NOT NULL DEFAULT 'none', CHECK (lane_direction IN ('in','out','both','none'))` | Hướng làn |
| `mqtt_topic` | `TEXT` | `NULL` | Topic MQTT |
| `status` | `TEXT` | `NOT NULL, CHECK (status IN ('online','offline','maintenance','error'))` | Trạng thái |
| `last_heartbeat_at` | `TEXT` | `NULL` | Heartbeat cuối (UTC) |
| `firmware_version` | `TEXT` | `NULL` | Phiên bản |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

### `cameras`
| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã camera |
| `device_id` | `INTEGER` | `NOT NULL, UNIQUE, FK -> devices(id) ON DELETE CASCADE` | Liên kết 1-1 thiết bị |
| `stream_url` | `TEXT` | `NOT NULL` | Nguồn RTSP / USB / Pi Camera |
| `resolution` | `TEXT` | `NOT NULL` | Độ phân giải |
| `fps` | `INTEGER` | `NOT NULL, CHECK (fps > 0)` | Tốc độ khung hình |
| `ai_enabled` | `INTEGER` | `NOT NULL DEFAULT 1, CHECK (ai_enabled IN (0,1))` | Bật/tắt Edge AI |
| `confidence_threshold` | `REAL` | `NOT NULL DEFAULT 0.85, CHECK (confidence_threshold >= 0.0 AND confidence_threshold <= 1.0)` | Ngưỡng tin cậy |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo |
| `updated_at` | `TEXT` | `NOT NULL` | Thời điểm cập nhật |

## 21. `gate_events`, 22. `notifications`, 23. `audit_logs`

### 21. `gate_events`
| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã sự kiện |
| `device_id` | `INTEGER` | `NOT NULL, FK -> devices(id) ON DELETE RESTRICT` | Thiết bị |
| `device_event_id` | `TEXT` | `NOT NULL` | Mã sự kiện duy nhất do thiết bị/Pi tạo để chống trùng MQTT |
| `session_id` | `INTEGER` | `NULL, FK -> parking_sessions(id) ON DELETE RESTRICT` | Phiên liên quan |
| `operator_account_id` | `INTEGER` | `NULL, FK -> accounts(id) ON DELETE RESTRICT` | Operator (nếu thủ công) |
| `lane_direction` | `TEXT` | `NOT NULL, CHECK (lane_direction IN ('in','out'))` | Hướng làn |
| `event_type` | `TEXT` | `NOT NULL, CHECK (event_type IN ('plate_detected','face_detected','entry_requested','exit_requested','barrier_open_commanded','vehicle_passed_confirmed','barrier_closed','sensor_timeout','access_denied','manual_override'))` | Loại sự kiện |
| `detected_plate` | `TEXT` | `NULL` | Biển số AI đọc |
| `ai_confidence` | `REAL` | `NULL` | Độ tin cậy |
| `snapshot_image_path` | `TEXT` | `NULL` | Ảnh chụp sự kiện ngoài DB |
| `sensor_confirmed` | `INTEGER` | `NOT NULL DEFAULT 0, CHECK (sensor_confirmed IN (0,1))` | `1` chỉ khi cảm biến xác nhận xe qua |
| `payload_json` | `TEXT` | `NULL` | Payload chi tiết |
| `occurred_at` | `TEXT` | `NOT NULL` | Thời điểm tại thiết bị (UTC) |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm ghi DB (UTC) |

- **Table CHECK:** `CHECK (sensor_confirmed = 0 OR event_type = 'vehicle_passed_confirmed')`.
- **Unique Constraint:** `CONSTRAINT uq_gate_events_device_event UNIQUE (device_id, device_event_id)`.
- **Indexes:** `idx_gate_events_time (occurred_at DESC)`, `idx_gate_events_session (session_id)`.

### 22. `notifications`
| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã thông báo |
| `account_id` | `INTEGER` | `NOT NULL, FK -> accounts(id) ON DELETE RESTRICT` | Người nhận |
| `channel` | `TEXT` | `NOT NULL DEFAULT 'in_app', CHECK (channel = 'in_app')` | Kênh thông báo (`in_app`) |
| `category` | `TEXT` | `NOT NULL, CHECK (category IN ('booking','session','payment','plate_change','system'))` | Phân loại |
| `title` | `TEXT` | `NOT NULL` | Tiêu đề |
| `message` | `TEXT` | `NOT NULL` | Nội dung |
| `reference_type` | `TEXT` | `NULL` | Đối tượng tham chiếu |
| `reference_id` | `TEXT` | `NULL` | ID tham chiếu |
| `is_read` | `INTEGER` | `NOT NULL DEFAULT 0, CHECK (is_read IN (0,1))` | Đã đọc |
| `read_at` | `TEXT` | `NULL` | Thời điểm đọc (UTC) |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm tạo (UTC) |

- **Index:** `idx_notifications_account_unread (account_id, is_read, created_at DESC)`.

### 23. `audit_logs`
| Cột | Kiểu SQLite | Ràng buộc | Mô tả |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | Mã nhật ký |
| `actor_account_id` | `INTEGER` | `NULL, FK -> accounts(id) ON DELETE RESTRICT` | Người thao tác (NULL = job hệ thống) |
| `actor_role` | `TEXT` | `NOT NULL` | Vai trò lúc thao tác |
| `action` | `TEXT` | `NOT NULL` | Hành động |
| `entity_type` | `TEXT` | `NOT NULL` | Bảng tác động |
| `entity_id` | `TEXT` | `NOT NULL` | ID bản ghi |
| `before_json` | `TEXT` | `NULL` | Trạng thái trước |
| `after_json` | `TEXT` | `NULL` | Trạng thái sau |
| `reason` | `TEXT` | `NULL` | Lý do |
| `ip_address` | `TEXT` | `NULL` | IP nguồn |
| `created_at` | `TEXT` | `NOT NULL` | Thời điểm ghi (UTC) |

- **Indexes:** `idx_audit_entity (entity_type, entity_id)`, `idx_audit_actor_time (actor_account_id, created_at DESC)`.
- **Triggers Append-Only:** `trg_audit_logs_no_update` (`BEFORE UPDATE`) và `trg_audit_logs_no_delete` (`BEFORE DELETE`) gọi `RAISE(ABORT, 'AUDIT_LOG_IMMUTABLE')`. Thời hạn lưu tối thiểu 24 tháng; trong MVP không tự động xóa `audit_logs`.

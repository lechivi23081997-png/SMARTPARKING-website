# Thiết kế Service Layer & Kiến trúc Backend – Smart Parking System (Giai đoạn 03C.1)

## 1. Kết quả khảo sát Backend hiện tại

Đã khảo sát toàn bộ thư mục `backend/` sau giai đoạn 03B.2:
- **`app/core/`:**
  - `config.py`: Đọc cấu hình qua `pydantic-settings` (`SQLITE_DB_PATH`, `CORS_ORIGINS`, `MQTT_HOST`, `MQTT_PORT`).
  - `database.py`: Cấu hình SQLite `Engine` với 5 PRAGMA per-connection (`foreign_keys=ON`, `busy_timeout=5000`, `synchronous=FULL`, `temp_store=MEMORY`, `cache_size=-16000`), `bootstrap_sqlite_wal()` chạy 1 lần, `begin_immediate(session)`, `get_db()`, và `check_sqlite_status()`.
  - `types.py`: `UTCDateTime` dùng SQLite `TEXT` (20 ký tự `YYYY-MM-DDTHH:MM:SSZ`), `utc_now()`, `format_utc_iso()`.
  - `mqtt.py`: Helper khởi tạo client `paho-mqtt` v2 và probe TCP `check_mqtt_status()`.
- **`app/models/`:** Đã có đủ **23 SQLAlchemy 2.x models** trong 9 module (`accounts.py`, `vehicles.py`, `biometrics.py`, `parking.py`, `pricing.py`, `operations.py`, `billing.py`, `devices.py`, `system.py`) và đăng ký tại `__init__.py`.
- **`app/api/`:** Mới có `v1/router.py` và `v1/health.py` (`GET /api/v1/health`).
- **`app/schemas/`, `app/services/`, `app/repositories/`:** Đang là package rỗng sẵn sàng triển khai từ 03C.2.
- **`app/main.py`:** Khởi tạo FastAPI, CORS middleware và gắn `api_v1_router`.
- **`alembic/` & `tests/`:** Đã có `0001_initial_schema.py` (23 bảng, 31 named indexes, 13 triggers, seed 3 `roles`) và `tests/test_database_schema.py` (6 unittest pass).
- **Dependencies hiện có (`.venv` Python 3.12.7):** `fastapi 0.165.0`, `sqlalchemy 2.1.9`, `alembic 1.20.1`, `pydantic 2.14.4`, `pydantic-settings 2.16.3`, `paho-mqtt 2.2.0`, `cryptography 51.0.0`, `uvicorn 0.55.0`. *(Ghi chú: ở 03C.2 khi triển khai Auth sẽ bổ sung `argon2-cffi` cho Argon2id và `PyJWT` cho JWT 24 giờ khi được phê duyệt; không cài thêm package trong 03C.1).*

---

## 2. Kiến trúc Backend đề xuất & Cấu trúc thư mục

### 2.1. Phân tầng trách nhiệm
1. **API Layer (`app/api/v1/`):** Nhận HTTP request, xác thực token/RBAC qua `deps.py`, validate input bằng Pydantic `schemas/`, gọi Service tương ứng và trả response. **Tuyệt đối không chứa business logic hoặc truy vấn ORM trực tiếp.**
2. **Service Layer (`app/services/`):** Chứa toàn bộ nghiệp vụ, kiểm tra quy tắc phân quyền theo đối tượng, điều phối `begin_immediate(db)` cho thao tác ghi, ánh xạ lỗi DB trigger sang Domain Exception, ghi `AuditLogService` và `NotificationService`.
3. **Repository Layer (`app/repositories/`):** Đóng gói các truy vấn SQLAlchemy 2.x (`select`, `insert`, `update`), không tự gọi `commit()` để Service kiểm soát ranh giới transaction.
4. **Core & Workers (`app/core/`, `app/workers/`):** Bảo mật mật khẩu/JWT, chuẩn hóa ngoại lệ, quản lý lưu trữ file ngoài DB (`storage/`), và tác vụ nền (hết hạn booking grace period, xóa file trong `file_deletion_queue`, dọn ảnh retention 7 ngày).

### 2.2. Cấu trúc thư mục mục tiêu (`backend/app/`)

```text
backend/app/
├── main.py
├── core/
│   ├── config.py
│   ├── database.py
│   ├── mqtt.py
│   ├── types.py
│   ├── exceptions.py          # DomainError, ConflictError, ForbiddenError, NotFoundError...
│   ├── security.py            # Password hashing (Argon2id), JWT 24h (không refresh token), session revocation
│   └── storage.py             # Quản lý đường dẫn tương đối & kiểm tra path traversal trong storage/
├── models/                    # (Giữ nguyên 23 models hiện tại)
├── schemas/                   # Pydantic v2 request/response schemas theo module
│   ├── auth.py
│   ├── profile.py
│   ├── vehicle.py
│   ├── biometric.py
│   ├── parking.py
│   ├── pricing.py
│   ├── booking.py
│   ├── session.py
│   ├── billing.py
│   ├── device.py
│   └── system.py
├── repositories/              # Truy vấn SQLAlchemy thuần, không chứa commit()
│   ├── base.py
│   ├── account_repo.py
│   ├── vehicle_repo.py
│   ├── biometric_repo.py
│   ├── parking_repo.py
│   ├── pricing_repo.py
│   ├── booking_repo.py
│   ├── session_repo.py
│   ├── billing_repo.py
│   ├── device_repo.py
│   └── system_repo.py
├── services/                  # 17 Service nghiệp vụ
│   ├── auth_service.py
│   ├── user_profile_service.py
│   ├── vehicle_service.py
│   ├── plate_change_service.py
│   ├── face_biometric_service.py
│   ├── parking_slot_service.py
│   ├── booking_service.py
│   ├── walkin_service.py
│   ├── parking_session_service.py
│   ├── pricing_service.py
│   ├── payment_service.py
│   ├── refund_service.py
│   ├── gate_event_service.py
│   ├── device_camera_service.py
│   ├── notification_service.py
│   ├── audit_log_service.py
│   └── file_retention_service.py
├── workers/                   # Tác vụ nền chạy trong FastAPI lifespan (Single-Writer)
│   ├── booking_expiry_worker.py
│   ├── file_deletion_worker.py
│   └── mqtt_outbox_worker.py  # Đọc và phát lại lệnh MQTT bền vững sau restart/timeout
└── api/v1/
    ├── deps.py                # get_db, get_current_account, require_roles(...)
    ├── router.py
    ├── health.py
    ├── auth.py
    ├── users.py
    ├── vehicles.py
    ├── biometrics.py
    ├── parking.py
    ├── bookings.py
    ├── sessions.py
    ├── pricing.py
    ├── payments.py
    ├── refunds.py
    ├── gates.py
    ├── devices.py
    └── admin.py
```

---

## 3. Đặc tả 17 Service & Repository

### 3.1. Authentication & Account Service (`auth_service.py`)
- **Trách nhiệm:** Đăng ký tài khoản User (`phone` + `password`), đăng nhập (`phone` + `password`), cấp/xác thực **JWT thời hạn 24 giờ (không dùng refresh token)**, đăng xuất/thu hồi session, đổi mật khẩu, Admin tạo tài khoản Operator, Admin reset mật khẩu và Admin khóa/mở khóa/soft-delete tài khoản.
- **Model liên quan:** `Role`, `Account`, `UserProfile`, `AuditLog`.
- **Repository:** `AccountRepository` (tìm theo `phone` active, tạo `Account`, cập nhật `status`/`last_login_at`/`deleted_at`).
- **Business rules:**
  - `phone` chuẩn hóa duy nhất (`uq_accounts_active_phone`); không tạo tài khoản Admin mặc định hay mật khẩu cứng trong code.
  - Băm mật khẩu bắt buộc dùng **Argon2id**.
  - **JWT & Thu hồi session bền vững qua Backend restart (không refresh token, không RAM-only):**
    - Access token có `exp = iat + 24h` và `jti` duy nhất.
    - **Không dùng RAM-only** làm nguồn thu hồi duy nhất (vì mất dữ liệu khi FastAPI/Pi 5 restart). Để phù hợp kiến trúc SQLite Single-Writer, **đề xuất bổ sung schema (chờ phê duyệt trước 03C.2, chưa sửa 23 bảng hiện tại):**
      - Bảng `revoked_tokens(jti TEXT PK, account_id INTEGER FK -> accounts.id, expires_at TEXT NOT NULL, revoked_at TEXT NOT NULL)` để lưu token bị thu hồi khi `logout` (dọn bản ghi quá `expires_at` định kỳ).
      - Cột `accounts.token_revoked_before TEXT NULL` để thu hồi hàng loạt toàn bộ token cũ (`iat < token_revoked_before`) khi đổi mật khẩu, Admin reset mật khẩu hoặc khóa/soft-delete tài khoản, kết hợp kiểm tra `accounts.status == 'active'` trên mỗi request xác thực.
- **Input / Output:** `RegisterRequest(phone, password, full_name, email?)`, `LoginRequest(phone, password)`, `AdminCreateOperatorRequest(phone, password, full_name)`, `AdminResetPasswordRequest(new_password, reason)` -> `TokenResponse(access_token, token_type="bearer", expires_in=86400, account)`.
- **Transaction & Concurrency:** `begin_immediate` khi đăng ký (tạo `Account` + `UserProfile` + `AuditLog`), tạo Operator, reset mật khẩu, khóa/mở khóa/soft-delete.
- **Phân quyền:** Public (Register/Login); User/Operator/Admin (đăng xuất, đổi mật khẩu, xem tài khoản mình); Admin (tạo tài khoản Operator, reset mật khẩu tài khoản khác, khóa/mở khóa/soft-delete có `AuditLog`).
- **Lỗi:** `409 Conflict` (trùng `phone`/`email`), `401 Unauthorized` (sai SĐT/mật khẩu, token hết hạn hoặc đã bị thu hồi), `403 Forbidden` (tài khoản bị khóa/xóa).
- **Test cases:** Đăng ký thành công; trùng `phone` bị chặn; Argon2id verify đúng/sai; JWT `exp` đúng 24h và không có refresh token; thu hồi session sau `logout` / đổi mật khẩu / reset mật khẩu / khóa tài khoản; Admin tạo Operator thành công.

### 3.2. User Profile Service (`user_profile_service.py`)
- **Trách nhiệm:** Đọc và cập nhật thông tin cá nhân (`full_name`, `address`, `avatar_path`).
- **Model liên quan:** `UserProfile`, `Account`, `FileDeletionQueue`.
- **Repository:** `AccountRepository` (hoặc `UserProfileRepository`).
- **Business rules:** Mỗi `Account` có đúng 1 `UserProfile`; không lưu `phone` trong `user_profiles`; khi đổi `avatar_path`, đưa ảnh cũ vào `file_deletion_queue`.
- **Input / Output:** `ProfileUpdateRequest(full_name?, address?)` -> `ProfileResponse`.
- **Transaction & Concurrency:** `begin_immediate` khi cập nhật hồ sơ/ảnh đại diện.
- **Phân quyền:** User/Operator/Admin sửa hồ sơ chính mình; Admin xem danh sách hồ sơ.
- **Lỗi:** `404 Not Found` nếu chưa có hồ sơ.
- **Test cases:** Cập nhật hồ sơ; thay ảnh đại diện đưa ảnh cũ vào `file_deletion_queue`.

### 3.3. Vehicle Service (`vehicle_service.py`)
- **Trách nhiệm:** Đăng ký phương tiện mới cho User (1 User tối đa 1 xe active), xem thông tin xe, tra cứu xe theo biển số (bao gồm xe khách vãng lai `account_id IS NULL`), quy trình Admin chuyển xe khách vãng lai sang User.
- **Model liên quan:** `Vehicle`, `Booking`, `ParkingSession`, `AuditLog`.
- **Repository:** `VehicleRepository`, `BookingRepository`, `SessionRepository`.
- **Business rules:** Chuẩn hóa biển số chữ hoa; 1 tài khoản User tối đa 1 xe `is_active = 1` (`uq_vehicles_one_active_per_account`); biển số `is_active = 1` duy nhất toàn hệ thống (`uq_vehicles_active_plate`). Khi chuyển xe khách vãng lai (`account_id IS NULL`) sang User: phải xác minh quyền sở hữu, kiểm tra User chưa có xe active khác, xe không có phiên (`active`, `paid_waiting_exit`, `exited_unpaid`) hoặc `bookings` xung đột, bắt buộc Admin duyệt, cập nhật ngay trên bản ghi hiện có và ghi `AuditLog` (`before_json`/`after_json`).
- **Input / Output:** `VehicleCreateRequest(plate_number, vehicle_type, brand?, model?, color?)`, `ClaimWalkInVehicleRequest(vehicle_id, target_account_id, reason)` -> `VehicleResponse`.
- **Transaction & Concurrency:** `begin_immediate` cho đăng ký xe và chuyển quyền sở hữu xe vãng lai.
- **Phân quyền:** User (đăng ký/xem xe của mình); Operator (tra cứu xe tại cổng); Admin (phê duyệt chuyển xe vãng lai sang User, xem toàn bộ).
- **Lỗi:** `409 Conflict` (User đã có xe active, trùng biển số active, xe có phiên/booking xung đột), `403 Forbidden`.
- **Test cases:** User đăng ký xe #1 thành công, xe #2 bị chặn; trùng biển số bị chặn; chuyển xe vãng lai thành công có audit log và giữ nguyên `parking_sessions` cũ; từ chối nếu User đã có xe hoặc xe có phiên mở.

### 3.4. Vehicle Plate Change Service (`plate_change_service.py`)
- **Trách nhiệm:** Tiếp nhận yêu cầu đổi biển số/loại xe từ User và xử lý phê duyệt/từ chối của Admin.
- **Model liên quan:** `VehiclePlateChangeRequest`, `Vehicle`, `ParkingSession`, `Booking`, `AuditLog`, `Notification`.
- **Repository:** `VehicleRepository`, `PlateChangeRepository`, `SessionRepository`, `BookingRepository`.
- **Business rules:** Chỉ chủ xe (`fk_plate_req_vehicle_owner`) mới được gửi yêu cầu; tối đa 1 yêu cầu `pending` mỗi xe (`uq_plate_req_pending_vehicle`); khi Admin duyệt (`approved`), cập nhật cả `vehicles.plate_number` và `vehicles.vehicle_type`, chặn duyệt nếu `new_plate_number` trùng xe active khác hoặc xe đang có `parking_sessions` mở / `bookings` xung đột `new_vehicle_type`; gửi `Notification` cho User và ghi `AuditLog`.
- **Input / Output:** `PlateChangeCreateRequest(vehicle_id, new_plate_number, new_vehicle_type, reason)`, `PlateChangeReviewRequest(decision, review_note?)` -> `PlateChangeResponse`.
- **Transaction & Concurrency:** `begin_immediate` khi tạo yêu cầu và khi Admin duyệt/từ chối.
- **Phân quyền:** User (tạo/hủy yêu cầu của chính mình); Operator (không được duyệt); Admin (duyệt/từ chối).
- **Lỗi:** `403 Forbidden` (User tạo cho xe người khác), `409 Conflict` (đang có yêu cầu `pending`, biển mới bị trùng, xe đang gửi).
- **Test cases:** User gửi yêu cầu cho xe người khác bị chặn; 2 yêu cầu `pending` bị chặn; Admin duyệt cập nhật cả biển số & loại xe + audit + notification; Admin từ chối giữ nguyên xe cũ.

### 3.5. Face Consent & Biometric Service (`face_biometric_service.py`)
- **Trách nhiệm:** Quản lý chấp thuận/thu hồi consent sinh trắc học (`face_consents`), đăng ký metadata Face Embedding mã hóa (`.enc`), xác thực điều kiện được phép dùng nhận diện khuôn mặt.
- **Model liên quan:** `FaceProfile`, `FaceConsent`, `FileDeletionQueue`, `AuditLog`.
- **Repository:** `BiometricRepository`.
- **Business rules:** 1 User tối đa 1 `FaceProfile`; `face_consents` là append-only (rút consent phải `INSERT` bản ghi `withdrawn` mới); **không sử dụng Face Embedding nếu `face_profiles.status != 'active'` hoặc consent mới nhất không phải `granted`**; khi rút consent trong `begin_immediate`: chuyển `face_profiles.status = 'revoked'`, xóa path khỏi `face_profiles`, đưa `.enc` và `sample_image_path` vào `file_deletion_queue` và ghi `AuditLog`.
- **Input / Output:** `ConsentGrantRequest(consent_version, purpose)`, `FaceRegisterMetadata(...)` -> `FaceStatusResponse`.
- **Transaction & Concurrency:** `begin_immediate` khi cấp/rút consent và cập nhật `FaceProfile`.
- **Phân quyền:** User (cấp/rút consent, đăng ký/xóa khuôn mặt của mình); Operator (không xem vector/ảnh); Admin (xem trạng thái metadata & cảnh báo lỗi xóa file).
- **Lỗi:** `403 Forbidden` (chưa cấp consent), `409 Conflict` (trạng thái `revoked`).
- **Test cases:** Cấp consent -> đăng ký profile -> rút consent: `face_consents` không sửa/xóa được, `face_profiles.status` thành `revoked`, `file_deletion_queue` có tác vụ xóa, truy vấn đối chiếu trả về từ chối dùng embedding đã `revoked`.

### 3.6. Parking Slot & Allocation Service (`parking_slot_service.py`)
- **Trách nhiệm:** Quản lý khu vực (`ParkingZone`), ô đỗ (`ParkingSlot`), sơ đồ mặt bằng (`ParkingMap`, `ParkingMapElement`), tổng hợp sức chứa cho Guest và thuật toán tìm/khóa/giải phóng slot cho Booking & Walk-in.
- **Model liên quan:** `ParkingZone`, `ParkingSlot`, `ParkingMap`, `ParkingMapElement`, `Booking`, `ParkingSession`.
- **Repository:** `ParkingRepository`, `BookingRepository`, `SessionRepository`.
- **Business rules:** Guest chỉ nhận tổng hợp số chỗ theo `zone` (ẩn hoàn toàn danh sách `ParkingSlot`); mỗi tầng tối đa 1 bản đồ `is_active = 1`; `ParkingMapElement` `slot_id` phải khớp `element_type = 'slot'`; phân bổ slot walk-in phải loại trừ slot `occupied`, `blocked`, `maintenance` hoặc đang có `Booking` sắp tới trong vùng xung đột; Operator chỉ được đổi trạng thái vận hành tạm thời (hoặc qua cổng), **không** được sửa cấu trúc `ParkingMap`/`ParkingMapElement`.
- **Input / Output:** `ZoneSummaryResponse`, `SlotGridResponse`, `SlotAllocateInput(vehicle_type, zone_id?)` -> `ParkingSlot`.
- **Transaction & Concurrency:** Luôn gọi trong `begin_immediate` của `BookingService` / `WalkInService` / `ParkingSessionService`.
- **Phân quyền:** Guest (chỉ xem `ZoneSummaryResponse`); User (xem slot trống để đặt chỗ); Operator (xem map thời gian thực, đặt `blocked`/`maintenance` nếu được phép vận hành); Admin (CRUD zone, slot, map, map elements).
- **Lỗi:** `409 Conflict` (hết chỗ, thêm map active thứ 2 trên cùng tầng, phần tử map sai `slot_id`).
- **Test cases:** Guest không thấy `slot_id`/biển số; hết chỗ trả lỗi không cấp slot; 1 tầng tối đa 1 map active.

### 3.7. Booking Service (`booking_service.py`)
- **Trách nhiệm:** Tạo đặt chỗ trước theo khung giờ, hủy đặt chỗ, kiểm tra đặt chỗ hợp lệ khi xe vào cổng, job hết hạn booking sau grace period 15 phút.
- **Model liên quan:** `Booking`, `Vehicle`, `ParkingSlot`, `ParkingSession`, `Notification`, `AuditLog`.
- **Repository:** `BookingRepository`, `VehicleRepository`, `ParkingRepository`, `SessionRepository`.
- **Business rules:** Chỉ User có tài khoản + xe `account_id IS NOT NULL` thuộc chính mình mới được đặt chỗ (xe khách vãng lai `account_id IS NULL` bị chặn); không đặt vào slot đang `occupied`/`blocked`/`maintenance` hoặc đang có `ParkingSession` (`active`, `paid_waiting_exit`) hoặc trùng `[reserved_start_at, reserved_end_at)`; `grace_expires_at = reserved_start_at + 15 phút`; quá `grace_expires_at` chưa check-in -> chuyển `expired`, giải phóng slot (nếu đang `reserved` cho booking đó) và gửi `Notification`.
- **Input / Output:** `BookingCreateRequest(vehicle_id, slot_id, reserved_start_at, reserved_end_at)` -> `BookingResponse`.
- **Transaction & Concurrency:** `begin_immediate` + trigger `trg_bookings_no_overlap_ins/upd`.
- **Phân quyền:** User (tạo/xem/hủy booking của mình); Operator (xem booking tại cổng); Admin (xem/hủy mọi booking có audit).
- **Lỗi:** `403 Forbidden` (đặt bằng xe người khác), `409 Conflict` (trùng khung giờ, slot đang có xe/bảo trì, xe vãng lai).
- **Test cases:** Đặt chỗ hợp lệ; trùng giờ bị chặn; đặt vào slot đang có session bị chặn; xe vãng lai bị chặn; hết hạn sau 15 phút chuyển `expired`.

### 3.8. Walk-in Service (`walkin_service.py`)
- **Trách nhiệm:** Tiếp nhận xe vào bãi không có booking cho cả **User đã đăng ký xe** và **khách vãng lai chưa có tài khoản (`account_id IS NULL`)**.
- **Model liên quan:** `Vehicle`, `ParkingSlot`, `ParkingSession`, `PricingConfig`, `GateEvent`, `AuditLog`.
- **Repository:** `VehicleRepository`, `ParkingRepository`, `SessionRepository`, `PricingRepository`.
- **Business rules:**
  - Tra cứu `plate_number` active: nếu là xe User -> lấy `account_id = vehicle.account_id`; nếu chưa có trong hệ thống -> tạo `Vehicle` mới với `account_id = NULL` (hoặc tái sử dụng `Vehicle` vãng lai active cũ nếu quay lại, tuyệt đối không tạo bản ghi trùng).
  - Kiểm tra xe không còn phiên `active`/`paid_waiting_exit` và **không còn phiên `exited_unpaid`** (nếu còn `exited_unpaid`, từ chối mở phiên mới trừ khi Operator/Admin thực hiện override có lý do + `AuditLog`).
  - Xin cấp phát slot từ `ParkingSlotService`: **nếu hết chỗ -> từ chối mở barie**; nếu còn chỗ -> cho phép gửi lệnh mở barie và chỉ tạo `ParkingSession` + khóa `ParkingSlot` thành `occupied` sau khi có xác nhận cảm biến + xác nhận vị trí đỗ thực tế theo luồng cổng.
- **Input / Output:** `WalkInEntryRequest(plate_number, vehicle_type, device_id, operator_verified?)` -> `WalkInDecisionResponse`.
- **Transaction & Concurrency:** `begin_immediate` để chống 2 xe vào cùng nhận 1 slot cuối cùng và chống tạo 2 bản ghi `Vehicle` cùng biển số.
- **Phân quyền:** Operator (xác minh xe vãng lai, xử lý ngoại lệ `exited_unpaid` có lý do); Admin (toàn quyền + audit).
- **Lỗi:** `409 Conflict` (hết chỗ, xe đang có phiên mở, xe còn nợ `exited_unpaid`).
- **Test cases:** User không booking vào được khi còn chỗ; khách vãng lai tạo xe `account_id=NULL` và quay lại không trùng bản ghi; hết chỗ từ chối mở barie; nợ `exited_unpaid` bị chặn trừ khi Operator/Admin override có audit.

### 3.9. Parking Session Service (`parking_session_service.py`)
- **Trách nhiệm:** Quản lý trọn vòng đời phiên gửi xe: check-in (gắn snapshot bảng giá), tính `estimated_fee_vnd` khi trả trước, chốt `final_fee_vnd` và giải phóng slot khi cảm biến cổng ra xác nhận (`check_out_at`).
- **Model liên quan:** `ParkingSession`, `Booking`, `ParkingSlot`, `PricingConfig`, `Payment`, `GateEvent`, `AuditLog`.
- **Repository:** `SessionRepository`, `BookingRepository`, `ParkingRepository`, `PricingRepository`, `BillingRepository`.
- **Business rules:**
  - Mỗi xe tối đa 1 phiên đang trong bãi (`uq_sessions_one_active_per_vehicle`); nếu gắn `booking_id`, bắt buộc khớp `(booking_id, vehicle_id, slot_id)`; snapshot toàn bộ giá từ `PricingService` tại lúc check-in.
  - **Phí tạm tính (`estimated_fee_vnd`) khi xe tới cổng ra:** Khi xe đang `active` và có yêu cầu thanh toán hoặc tới cổng ra (trước khi cảm biến xác nhận qua), Backend tính phí từ `check_in_at` tới thời điểm hiện tại dựa trên `snapshot_*` và cập nhật `estimated_fee_vnd` (chỉ được sửa khi `status = 'active'`).
  - **Xử lý chênh lệch nếu thời gian thực tế kéo dài sau khi đã thanh toán (`paid_waiting_exit`):** Nếu khách đã trả trước nhưng ở lại quá thời gian dự kiến khiến phí tính tới lúc tới cổng ra vượt `paid_sum`, Backend tính phần phí phát sinh (`current_fee - paid_sum`), giữ barie đóng và yêu cầu thanh toán bổ sung QR (hoặc Operator xử lý ngoại lệ có lý do + `AuditLog`).
  - **Chốt `final_fee_vnd` và giải phóng slot:** **Tuyệt đối không giải phóng `ParkingSlot` trước khi có xác nhận cảm biến xe đã qua cổng (`GateEvent.sensor_confirmed = 1`).** Chỉ sau khi cảm biến cổng ra xác nhận xe đã đi qua (`check_out_at` trước đó là `NULL`), Backend mới chốt chính thức `final_fee_vnd` từ `check_in_at` đến `check_out_at` và giải phóng `ParkingSlot` về `available`:
    - `paid_sum == final_fee_vnd` -> `completed`.
    - `paid_sum < final_fee_vnd` (thanh toán thiếu / ra ngoài theo ngoại lệ Operator) -> chuyển `exited_unpaid`, ghi nhận khoản còn thiếu (`final_fee_vnd - paid_sum`); mặc định chặn xe tạo phiên mới cho tới khi thanh toán phần còn thiếu (trừ trường hợp Operator/Admin xử lý `EXITED_UNPAID_OVERRIDE` có `AuditLog`).
    - `paid_sum > final_fee_vnd` -> tạo yêu cầu `Refund` cho Admin duyệt.
- **Input / Output:** `SessionCheckInInput`, `SessionQuoteResponse`, `SessionCheckOutInput` -> `ParkingSessionResponse`.
- **Transaction & Concurrency:** `begin_immediate` + trigger `trg_sessions_fee_floor_upd`.
- **Phân quyền:** User (xem phiên của mình); Operator (xem/xử lý cổng vào ra); Admin (xem/đối soát ngoại lệ).
- **Lỗi:** `409 Conflict` (xe đã có phiên active, sửa phí sau `completed`, chốt `final_fee_vnd` khi chưa có xác nhận cảm biến).
- **Test cases:** Snapshot giá độc lập với sửa giá sau này; `paid_waiting_exit` không giải phóng slot; cảm biến cổng ra xác nhận chuyển `completed` hoặc `exited_unpaid`; trigger chặn hạ phí dưới `paid_sum`.

### 3.10. Pricing Service (`pricing_service.py`)
- **Trách nhiệm:** Quản lý cấu hình bảng giá và thuật toán tính phí liên tục (MVP: không minimum fee, không daily cap, không overnight fee riêng, không reset lúc 00:00).
- **Model liên quan:** `PricingConfig`, `ParkingZone`, `AuditLog`.
- **Repository:** `PricingRepository`.
- **Business rules:** Chọn giá theo thứ tự: giá hiệu lực theo `zone_id` -> giá mặc định `zone_id IS NULL` cùng `vehicle_type`; chống chồng lấn thời gian hiệu lực (`uq_pricing_one_open_active` + trigger); trong MVP luôn giữ `minimum_fee_vnd = NULL`, `daily_max_fee_vnd = NULL`, `overnight_fee_vnd = NULL`.
- **Input / Output:** `PricingConfigCreateRequest`, `calculate_fee(snapshot, check_in_at, end_at) -> int`.
- **Transaction & Concurrency:** `begin_immediate` khi Admin tạo/đóng gói giá + ghi `AuditLog`.
- **Phân quyền:** Guest/User (xem bảng giá hiện hành); Operator (chỉ đọc, **cấm sửa**); Admin (tạo/ngừng hiệu lực cấu hình giá).
- **Lỗi:** `403 Forbidden` (Operator/User sửa giá), `409 Conflict` (chồng lấn khoảng thời gian hiệu lực).
- **Test cases:** Ưu tiên giá khu vực trước giá mặc định; tính phí qua đêm liên tục qua mốc 00:00 không reset; Operator sửa giá bị 403; chồng lấn thời gian bị chặn.

### 3.11. Payment Service (`payment_service.py`)
- **Trách nhiệm:** Tạo hóa đơn thanh toán trong phạm vi MVP (**Mock Payment** và **QR Bank Transfer**), cấp lại QR mới khi hóa đơn cũ hết hạn (`expired`), ghi nhận `PaymentTransaction` (idempotent webhook/verify), xử lý ngoại lệ chuyển sai số tiền (Operator kiểm tra, Admin duyệt), cung cấp chi tiết hóa đơn & lịch sử giao dịch cho Admin.
- **Model liên quan:** `Payment`, `PaymentTransaction`, `ParkingSession`, `Refund`, `AuditLog`, `Notification`.
- **Repository:** `BillingRepository`, `SessionRepository`.
- **Business rules:**
  - **Phương thức thanh toán trong MVP:** Chỉ sử dụng **Mock Payment** (mã API `mock`, ánh xạ xuống cột DB `payments.method = 'manual'` kèm `provider = 'mock_payment'` trong `payment_transactions`, chỉ bật ở môi trường phát triển/demo) và **QR Bank Transfer** (mã API & DB `qr_bank`). **Không mở rộng MVP sang tiền mặt (`cash`) hay ví điện tử (`wallet`)** — mọi yêu cầu tạo hóa đơn với `cash`/`wallet` đều bị `PaymentService` từ chối (`422 Unprocessable Entity`); Operator tuyệt đối không được tự xác nhận thanh toán thành công dưới bất kỳ hình thức nào.
  - Tối đa 1 `Payment` đang `pending`/`processing` mỗi phiên (`uq_payments_one_pending_per_session`); QR hết hạn phải chuyển `expired` và tạo `Payment` mới.
  - Tổng `paid` không vượt `COALESCE(final_fee_vnd, estimated_fee_vnd)` (`trg_payments_cap_ins/upd`); `idempotency_key` & `UNIQUE(provider, provider_tx_id)` chống ghi trùng webhook; không sửa/xóa lịch sử `Payment`.
- **Input / Output:** `PaymentCreateRequest(session_id, method in ['qr_bank','mock'])`, `PaymentWebhookInput(provider, provider_tx_id, idempotency_key, amount_vnd, status)` -> `PaymentDetailResponse` (gồm `transactions` và `refunds`).
- **Transaction & Concurrency:** `begin_immediate` cho khởi tạo QR mới, xử lý webhook và quyết toán với `ParkingSession`.
- **Phân quyền:** User (tạo QR và xem hóa đơn của mình); Operator (kiểm tra đối soát sai số tiền, **không** tự đánh dấu `paid`); Admin (duyệt xử lý ngoại lệ thanh toán có lý do + audit, xem chi tiết toàn bộ hóa đơn & `PaymentTransaction`).
- **Lỗi:** `403 Forbidden` (Operator tự xác nhận thanh toán thành công), `409 Conflict` (vượt phí phiên, trùng `idempotency_key`), `422 Unprocessable Entity` (`cash` chưa bật ở MVP).
- **Test cases:** Mock Payment & QR Bank Transfer thành công; `cash` bị từ chối ở luồng chuẩn MVP; QR hết hạn tạo mới; webhook lặp trả kết quả idempotent; Operator tự xác nhận paid bị chặn; thanh toán vượt phí bị chặn.

### 3.12. Refund Service (`refund_service.py`)
- **Trách nhiệm:** Tạo yêu cầu hoàn tiền (từ người dùng hoặc tự động đề xuất khi trả dư so với `final_fee_vnd`), Admin phê duyệt/từ chối và ghi nhận kết quả hoàn tiền.
- **Model liên quan:** `Refund`, `Payment`, `AuditLog`, `Notification`.
- **Repository:** `BillingRepository`.
- **Business rules:** `Refund` có vòng đời riêng độc lập với `Payment`; chỉ hoàn cho `Payment` ở trạng thái `paid`; tổng các `Refund` (`requested`, `approved`, `processing`, `completed`) không được vượt `payments.amount_vnd` (`trg_refunds_cap_ins/upd`).
- **Input / Output:** `RefundCreateRequest(payment_id, amount_vnd, reason)`, `RefundReviewRequest(approve, note?)` -> `RefundResponse`.
- **Transaction & Concurrency:** `begin_immediate` + trigger `trg_refunds_cap_ins/upd`.
- **Phân quyền:** User (gửi yêu cầu hoàn tiền cho payment của mình); Operator (chỉ xem đối soát); Admin (duyệt/từ chối/cập nhật kết quả hoàn tiền).
- **Lỗi:** `409 Conflict` (vượt số tiền đã trả, payment chưa `paid`), `403 Forbidden`.
- **Test cases:** Tạo refund hợp lệ; refund vượt tiền trả bị chặn ở cả `INSERT` và `UPDATE`; payment chưa `paid` bị từ chối.

### 3.13. Gate Event Service (`gate_event_service.py`)
- **Trách nhiệm:** Tiếp nhận sự kiện từ camera/cảm biến cổng (hoặc mô phỏng), chống lặp MQTT bằng `(device_id, device_event_id)`, điều phối **MQTT Outbox** phát lệnh mở barie tin cậy (`command_id`, ACK, timeout, retry, idempotency), và chỉ kích hoạt check-in/check-out khi có xác nhận cảm biến `sensor_confirmed = 1`.
- **Model liên quan:** `GateEvent`, `Device`, `ParkingSession`, `AuditLog`.
- **Repository:** `DeviceRepository`, `GateEventRepository`.
- **Business rules:**
  - `sensor_confirmed = 1` chỉ hợp lệ với `event_type = 'vehicle_passed_confirmed'`; bản tin lặp `(device_id, device_event_id)` trả ACK idempotent không giải phóng slot hay đóng phiên lần 2; không coi `barrier_open_commanded` là xe đã qua.
  - **MQTT Outbox bền vững & Command Reliability:** Mọi lệnh điều khiển gửi xuống Pi/barie không gửi đồng bộ bên trong lock `BEGIN IMMEDIATE`, mà được ghi cùng transaction vào kho Outbox bền vững trên SQLite:
    - **Đề xuất lưu trữ (chờ phê duyệt schema trước 03C.4, chưa sửa 23 bảng hiện tại):** Bổ sung bảng **`mqtt_outbox`** (`id PK`, `command_id TEXT UNIQUE`, `device_id FK -> devices.id`, `gate_event_id FK -> gate_events.id NULL`, `topic TEXT`, `payload_json TEXT`, `status CHECK ('pending','sent','acked','timeout','failed')`, `retry_count`, `max_retries`, `next_retry_at`, `ack_received_at`, `last_error`, `created_at`, `updated_at`) để ghi nguyên tử cùng `gate_events` (`barrier_open_commanded`).
    - **Phục hồi sau Backend restart:** Khi FastAPI khởi động lại, **`mqtt_outbox_worker.py`** quét các bản ghi `status IN ('pending','sent')` còn lượt thử để tiếp tục phát MQTT hoặc xử lý quá hạn, không làm rơi lệnh điều khiển barie.
    - **ACK, Timeout, Retry & Idempotency:** Worker chờ `ACK(command_id)` từ Edge/Pi trong ngưỡng timeout (VD: 3 giây); quá hạn sẽ retry cùng `command_id` theo backoff tối đa `max_retries` lần. Edge/Pi lưu `command_id` đã thực thi để bỏ qua lệnh trùng.
    - **Phân biệt ACK vs Trạng thái vật lý & Cảm biến:** `ACK(command_id)` chỉ xác nhận Edge/Pi đã nhận được bản tin lệnh, **không** xác nhận trạng thái vật lý thực tế của cần barie và **không** được coi `ACK` hay `barrier_open_commanded` là xác nhận xe đã đi qua cổng. Chỉ sự kiện `vehicle_passed_confirmed` với `sensor_confirmed = 1` mới xác nhận xe đã qua cổng.
  - Thao tác mở barie thủ công (`manual_override`) bắt buộc lưu `operator_account_id` và `AuditLog`.
- **Input / Output:** `GateEventIngestRequest(device_id, device_event_id, lane_direction, event_type, ...)` -> `GateEventResponse`.
- **Transaction & Concurrency:** `begin_immediate` kiểm tra trùng `(device_id, device_event_id)` và gọi `ParkingSessionService` nguyên tử; xuất bản MQTT qua Outbox **sau `COMMIT`**.
- **Phân quyền:** Device/Edge API key (gửi sự kiện cổng & ACK); Operator/Admin (xem log cổng, gửi lệnh `manual_override` có lý do).
- **Lỗi:** `422 Unprocessable Entity` (sai kết hợp `sensor_confirmed`), `409 Conflict` (đã xử lý sự kiện trùng), `504 Gateway Timeout` (hết retry chưa nhận ACK -> cảnh báo Operator).
- **Test cases:** Sự kiện trùng MQTT không xử lý lần 2; `sensor_confirmed=1` với `barrier_open_commanded` bị chặn; Outbox tạo `command_id`, retry khi mất ACK, idempotent khi nhận ACK trùng; `manual_override` tạo `AuditLog`.

### 3.14. Device & Camera Service (`device_camera_service.py`)
- **Trách nhiệm:** Quản lý thiết bị cổng/làn (`camera`, `barrier`, `loop_sensor`, `edge_node`), cấu hình `Camera` (1-1), cập nhật heartbeat và trạng thái `online`/`offline`/`error`.
- **Model liên quan:** `Device`, `Camera`, `ParkingZone`, `AuditLog`.
- **Repository:** `DeviceRepository`.
- **Business rules:** Không tạo `slot_sensor`; `fps > 0`, `0.0 <= confidence_threshold <= 1.0`.
- **Input / Output:** `DeviceCreateRequest`, `CameraConfigRequest`, `HeartbeatRequest` -> `DeviceResponse`.
- **Transaction & Concurrency:** `begin_immediate` khi Admin cấu hình thiết bị/camera; heartbeat cập nhật nhẹ theo `device_id`.
- **Phân quyền:** Operator (xem trạng thái thiết bị); Admin (CRUD thiết bị & camera).
- **Lỗi:** `409 Conflict` (trùng `device_code`), `404 Not Found`.
- **Test cases:** Tạo `Device` + `Camera` 1-1; không chấp nhận `slot_sensor`; cập nhật heartbeat.

### 3.15. Notification Service (`notification_service.py`)
- **Trách nhiệm:** Tạo thông báo **in-app** cho User/Admin (đặt chỗ hết hạn, duyệt đổi biển số, thanh toán/hoàn tiền, cảnh báo hệ thống `FILE_DELETION_FAILED`), đánh dấu đã đọc.
- **Model liên quan:** `Notification`.
- **Repository:** `NotificationRepository`.
- **Business rules:** Chỉ sử dụng `channel = 'in_app'`; User chỉ đọc và đánh dấu đã đọc thông báo của chính mình.
- **Input / Output:** `NotificationListResponse`, `mark_read(notification_id, account_id)`.
- **Transaction & Concurrency:** Chèn trong transaction của service gọi nó (hoặc `begin_immediate` khi đánh dấu đọc).
- **Phân quyền:** User/Operator/Admin đọc thông báo của chính mình.
- **Lỗi:** `404 Not Found` / `403 Forbidden` nếu đọc thông báo của tài khoản khác.
- **Test cases:** Tạo thông báo `in_app`; User A không đọc được thông báo User B; đánh dấu đã đọc cập nhật `is_read=1`, `read_at`.

### 3.16. Audit Log Service (`audit_log_service.py`)
- **Trách nhiệm:** Ghi nhận bất biến (append-only) mọi thao tác nhạy cảm và cung cấp API tra cứu cho Admin.
- **Model liên quan:** `AuditLog`.
- **Repository:** `AuditLogRepository`.
- **Business rules:** Chỉ `INSERT`; trong MVP lưu tối thiểu 24 tháng, **không** cung cấp chức năng sửa/xóa (trigger `AUDIT_LOG_IMMUTABLE`).
- **Input / Output:** `record(db, actor, action, entity_type, entity_id, before?, after?, reason?, ip?)`, `AuditLogFilterQuery` -> `AuditLogPageResponse`.
- **Transaction & Concurrency:** Luôn ghi **trong cùng transaction `begin_immediate`** của nghiệp vụ phát sinh để đảm bảo nguyên tử.
- **Phân quyền:** Admin (xem/lọc audit logs); User/Operator/Guest (không được xem toàn bộ audit logs).
- **Lỗi:** `403 Forbidden` nếu không phải Admin.
- **Test cases:** Mọi thao tác nhạy cảm (duyệt đổi biển số, sửa giá, override `exited_unpaid`, duyệt refund, chuyển xe vãng lai) đều tạo `AuditLog` trong cùng transaction; rollback nghiệp vụ cũng rollback audit log.

### 3.17. File Retention Service (`file_retention_service.py`)
- **Trách nhiệm:** Xếp hàng và thực thi xóa file vật lý ngoài DB (`storage/`) theo 2 nguồn: (1) rút Face Consent ngay lập tức, (2) dọn ảnh sự kiện cổng & ảnh `parking_sessions` (`entry_image_path`, `exit_image_path`) sau **7 ngày**.
- **Model liên quan:** `FileDeletionQueue`, `FaceProfile`, `ParkingSession`, `GateEvent`, `AuditLog`, `Notification`.
- **Repository:** `BiometricRepository`, `SessionRepository`, `GateEventRepository`, `SystemRepository`.
- **Business rules:** Tạo tác vụ riêng cho `entry_image_path` và `exit_image_path` (`entity_type = 'parking_session'`); worker xóa file vật lý **idempotent** (file không còn trên đĩa vẫn đánh dấu `completed`), **không xóa bản ghi `parking_sessions` hay `gate_events`**, không xóa dữ liệu tài chính hay `audit_logs`; retry theo exponential backoff nếu lỗi/mất điện; chạm `max_retries` -> chuyển `failed`, ghi `AuditLog` (`FILE_DELETION_FAILED`) và gửi `Notification` cảnh báo toàn bộ Admin.
- **Input / Output:** `enqueue_expired_gate_images(cutoff_utc)`, `process_pending_deletions(batch_size)` -> `RetentionRunSummary`.
- **Transaction & Concurrency:** Xếp hàng và cập nhật kết quả từng item trong `begin_immediate`; xóa file trên đĩa chỉ thực hiện ngoài lock ghi lâu hoặc theo batch nhỏ tránh giữ lock SQLite lâu.
- **Phân quyền:** Chạy nội bộ qua background worker; Admin có thể xem danh sách `failed` và kích hoạt dọn lại thủ công.
- **Lỗi:** Lỗi I/O/quyền file -> tăng `retry_count`, cập nhật `next_retry_at` và `last_error`.
- **Test cases:** Ảnh > 7 ngày được xếp riêng cho vào/ra; xóa idempotent khi file đã mất; lỗi quá `max_retries` chuyển `failed` + tạo `AuditLog` + báo Admin; không xóa bản ghi `parking_sessions` hay `audit_logs`.

---

## 4. Sơ đồ luồng nghiệp vụ trọng yếu

### 4.1. Luồng xe vào cổng (Booking / User Walk-in / Khách vãng lai)

```mermaid
sequenceDiagram
    participant Gate as Cổng / Edge Pi / Operator
    participant API as FastAPI GateEventService
    participant SessionSvc as WalkIn / Booking / SessionService
    participant DB as SQLite (BEGIN IMMEDIATE)

    Gate->>API: Gửi sự kiện nhận diện biển số (device_event_id)
    API->>DB: Kiểm tra trùng device_event_id & trạng thái xe
    alt Xe có phiên exited_unpaid
        DB-->>API: Từ chối (trừ khi Operator/Admin override + AuditLog)
    else Hết chỗ trống phù hợp
        DB-->>API: Từ chối mở barie
    else Hợp lệ & có slot / booking
        API-->>Gate: Lệnh mở barie (barrier_open_commanded, sensor_confirmed=0)
        Gate->>API: Cảm biến xác nhận xe qua (vehicle_passed_confirmed, sensor_confirmed=1)
        API->>SessionSvc: confirm_entry_session()
        SessionSvc->>DB: Snapshot giá, tạo ParkingSession, Slot -> occupied, Booking -> checked_in
    end
```

### 4.2. Luồng cổng ra (Kiểm tra thanh toán, Operator Exception, Cảm biến xác nhận xe qua)

```mermaid
sequenceDiagram
    participant Gate as Cổng ra / Edge Pi
    participant API as FastAPI GateEventService
    participant PaySvc as Payment & SessionService
    participant Op as Operator / Admin
    participant DB as SQLite (BEGIN IMMEDIATE)

    Gate->>API: Sự kiện xe tới cổng ra (device_event_id, plate_number)
    API->>PaySvc: Kiểm tra phiên active/paid_waiting_exit & tổng đã trả
    alt Đã thanh toán đủ hoặc trong hạn trả trước
        PaySvc->>DB: Ghi barrier_open_commanded (command_id) vào Outbox
        API-->>Gate: MQTT Outbox phát lệnh mở barie (có ACK & retry)
    else Chưa thanh toán hoặc phát sinh quá giờ
        API-->>Gate: Giữ barie đóng, yêu cầu thanh toán QR bổ sung
        opt Operator xử lý ngoại lệ cho ra (chưa đủ tiền)
            Op->>API: Gửi ngoại lệ cổng ra kèm lý do bắt buộc
            API->>DB: Ghi AuditLog + lệnh mở barie (command_id)
            API-->>Gate: MQTT Outbox phát lệnh mở barie
        end
    end
    Gate->>API: Cảm biến cổng ra xác nhận xe đã qua (vehicle_passed_confirmed, sensor_confirmed=1)
    API->>PaySvc: confirm_exit_by_sensor()
    PaySvc->>DB: Chốt final_fee_vnd, giải phóng Slot -> available, Session -> completed / exited_unpaid / tạo Refund
```

---

## 5. Ma trận quyền tổng hợp

| Nhóm chức năng | Guest | User | Operator | Admin |
|---|---|---|---|---|
| Xem tổng hợp chỗ trống theo khu & bảng giá | Có | Có | Có | Có |
| Xem chi tiết từng `ParkingSlot` / biển số đang đỗ | Không | Chỉ ô trống đặt chỗ | Có | Có |
| Đăng ký / Cập nhật hồ sơ / Xe / Consent của mình | Không | Có | Hồ sơ cá nhân | Toàn hệ thống |
| Đặt chỗ (`Booking`) / Thanh toán QR / Yêu cầu hoàn tiền | Không | Của mình | Không | Quản trị & Duyệt |
| Xử lý cổng vào/ra, xác minh Walk-in, override có audit | Không | Không | Có | Có |
| Tự xác nhận thanh toán thành công | Không | Không | **Cấm** | Ngoại lệ có Audit |
| Duyệt đổi biển số, chuyển xe vãng lai, duyệt hoàn tiền | Không | Không | Không | Có (kèm Audit) |
| Chỉnh sửa `PricingConfig`, `ParkingMap`, `Role`, `Device` | Không | Không | **Cấm** | Có (kèm Audit) |
| Xem `AuditLog` & cảnh báo `FileDeletionQueue` | Không | Không | Không | Có |

---

## 6. Chiến lược Transaction & Concurrency (SQLite Single-Writer)

1. **Đọc vs Ghi:** Các thao tác đọc thuần (`GET`) dùng `Session` chuẩn ở chế độ WAL (không chặn nhau); mọi thao tác tạo/sửa/xóa nghiệp vụ đều mở **`begin_immediate(db)`** ngay đầu transaction để lấy khóa ghi sớm, tránh `SQLITE_BUSY` khi nâng cấp khóa từ đọc lên ghi.
2. **Xử lý lỗi từ SQLite Triggers:** Các `IntegrityError` mang mã lỗi từ trigger (`OVERLAPPING_BOOKING`, `OVERLAPPING_PRICING`, `PAYMENT_EXCEEDS_SESSION_FEE`, `REFUND_EXCEEDS_PAID_AMOUNT`, `FEE_BELOW_PAID_SUM`, `ESTIMATED_FEE_ONLY_EDITABLE_WHEN_ACTIVE`, `AUDIT_LOG_IMMUTABLE`, `FACE_CONSENT_IMMUTABLE`) được Service bắt, `rollback()`, và chuyển đổi thành `ConflictError` (`HTTP 409`) hoặc `ValidationError` (`HTTP 422`).
3. **Không giữ transaction khi thao tác I/O ngoài DB:** Xóa file trên đĩa (`FileRetentionService`), gọi cổng thanh toán ngoài, hoặc gửi MQTT thực hiện **sau `COMMIT`** hoặc qua hàng đợi bền vững trong DB (`file_deletion_queue`).

---

## 7. Danh sách API dự kiến (`/api/v1`)

- **Health:** `GET /api/v1/health` *(đã có)*
- **Auth & Users:** `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /users/me`, `PATCH /users/me`, `POST /users/me/password`, `GET /notifications`, `PATCH /notifications/{id}/read`
- **Vehicles & Plate Change:** `POST /vehicles`, `GET /vehicles/me`, `POST /vehicles/plate-change-requests`, `GET /vehicles/plate-change-requests/me`
- **Biometrics & Consent:** `POST /biometrics/consent/grant`, `POST /biometrics/consent/withdraw`, `GET /biometrics/me`
- **Public & Parking:** `GET /public/zones-summary`, `GET /public/pricing`, `GET /parking/slots`, `GET /parking/maps/active`
- **Bookings:** `POST /bookings`, `GET /bookings/me`, `POST /bookings/{id}/cancel`
- **Sessions & Payments:** `GET /sessions/me`, `POST /sessions/{id}/payments`, `POST /payments/{id}/reissue-qr`, `POST /payments/webhook/{provider}`, `POST /refunds`
- **Operator Gate Operations:** `POST /gates/events`, `POST /gates/walk-in/entry`, `POST /gates/manual-override`, `GET /gates/events`, `POST /gates/sessions/{id}/exited-unpaid-override`
- **Admin Governance:**
  - Tài khoản & Operator: `GET /admin/users`, `POST /admin/operators`, `PATCH /admin/users/{id}/status`, `POST /admin/users/{id}/reset-password`
  - Phương tiện & Đổi biển số: `POST /admin/vehicles/claim-walkin`, `GET /admin/plate-change-requests`, `POST /admin/plate-change-requests/{id}/review`
  - Bãi đỗ, Giá & Thiết bị/Camera: `POST /admin/pricing`, `POST /admin/parking/zones`, `POST /admin/parking/slots`, `GET /admin/parking/maps`, `POST /admin/parking/maps`, `PUT /admin/parking/maps/{id}`, `GET /admin/devices`, `POST /admin/devices`, `POST /admin/cameras`, `PATCH /admin/cameras/{id}`
  - Giao dịch, Hoàn tiền & Hệ thống: `GET /admin/payments`, `GET /admin/payments/{id}`, `POST /admin/refunds/{id}/review`, `GET /admin/audit-logs`, `GET /admin/deletion-queue`

---

## 8. Kế hoạch triển khai theo từng giai đoạn (Kiểm thử API ngay sau từng nhóm Service)

1. **GĐ 03C.2 – Core Foundation, Auth, Profile & Vehicles + API Tests:** `exceptions.py`, `security.py` (Argon2id, JWT 24h, thu hồi session bền vững qua `revoked_tokens`/`token_revoked_before` nếu được duyệt), `storage.py`, `deps.py`, `AuditLogService`, `NotificationService`, `AuthService`, `UserProfileService`, `VehicleService`, `PlateChangeService` kèm các router `/auth`, `/users`, `/vehicles`, `/admin/operators`, `/admin/users`, `/admin/vehicles/claim-walkin`, `/admin/plate-change-requests` -> **chạy unittest Service + kiểm thử API (`TestClient` & RBAC) ngay khi xong nhóm này**.
2. **GĐ 03C.3 – Parking, Pricing, Booking & Walk-in + API Tests:** `ParkingSlotService`, `PricingService`, `BookingService`, `WalkInService`, `BookingExpiryWorker` kèm các router `/public`, `/parking`, `/bookings`, `/gates/walk-in/entry`, `/admin/pricing`, `/admin/parking/*` -> **chạy unittest đồng thời + kiểm thử API (`TestClient` & RBAC) ngay sau nhóm này**.
3. **GĐ 03C.4 – Session, Payment, Refund, Gate Events & MQTT Outbox + API Tests:** `ParkingSessionService`, `PaymentService`, `RefundService`, `GateEventService`, `DeviceCameraService`, `MqttOutboxWorker` (kèm migration đề xuất `mqtt_outbox` nếu được phê duyệt) và các router `/sessions`, `/payments`, `/refunds`, `/gates`, `/admin/payments*`, `/admin/devices`, `/admin/cameras` -> **chạy unittest luồng vào/ra/thanh toán/hoàn tiền + kiểm thử API (`TestClient` & RBAC) ngay sau nhóm này**.
4. **GĐ 03C.5 – Biometrics Consent, File Retention & Kiểm thử tổng thể:** `FaceBiometricService`, `FileRetentionService`, `FileDeletionWorker` kèm các router `/biometrics`, `/admin/deletion-queue`, `/admin/audit-logs` -> **chạy unittest + kiểm thử API (`TestClient`) và kiểm thử tích hợp E2E toàn bộ hệ thống**.

---

## 9. Kế hoạch kiểm thử (Test Plan)

- **Môi trường kiểm thử:** Chạy bằng `D:\Projects\smart-parking\backend\.venv\Scripts\python.exe -m unittest`, mỗi test dùng file SQLite tạm đã chạy `alembic upgrade head` và `bootstrap_sqlite_wal()` (không dùng DB production).
- **Nguyên tắc kiểm thử theo từng nhóm (Immediate API Verification):** Ngay sau khi hoàn thành mỗi nhóm Service (03C.2 -> 03C.5), bắt buộc chạy song song:
  1. **Service/Repository Unit Tests:** Kiểm tra business rules, `begin_immediate`, trigger mapping, Argon2id/JWT 24h/thu hồi session, MQTT Outbox (`command_id`, ACK, timeout, retry, idempotency).
  2. **API Integration & RBAC Tests (`FastAPI TestClient`):** Kiểm tra từng endpoint vừa tạo với đủ 4 vai trò (`Guest`, `User`, `Operator`, `Admin`), xác nhận HTTP status codes, schema validation, và các lệnh cấm (Operator không sửa giá/bản đồ/tự xác nhận thanh toán; `cash` bị từ chối ở luồng chuẩn MVP).

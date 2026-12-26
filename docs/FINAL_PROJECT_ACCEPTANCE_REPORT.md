# SMART PARKING SYSTEM – FINAL ACCEPTANCE REPORT

**Date:** 2026-12-13  
**Repository:** `D:\Projects\smart-parking`  
**Target Production Architecture:** Raspberry Pi 5 (4GB RAM, Raspberry Pi OS 64-bit) + Single-Worker FastAPI + SQLite WAL + React/Vite via Nginx + Eclipse Mosquitto  

---

## 1. Tổng quan hệ thống (System Overview)

Smart Parking System là hệ thống quản lý bãi đỗ xe thông minh phục vụ 4 nhóm người dùng (**Guest**, **User**, **Operator**, **Admin**), bảo đảm mọi quyết định nghiệp vụ (đặt chỗ, tính phí, thanh toán, kiểm soát xe vào/ra, phân quyền, bảo vệ sinh trắc học) được xử lý tập trung tại Backend FastAPI trên kiến trúc SQLite Single-Writer.

---

## 2. Kiến trúc thực tế (Implemented Architecture)

- **Frontend:** React 19 + TypeScript 5.7 + Vite 6 (`frontend/`), giao tiếp hoàn toàn qua REST `/api/v1` (`src/api/client.ts`).
- **Backend:** Python 3.12.7 + FastAPI + SQLAlchemy 2.x + Alembic (`backend/`), tiến trình duy nhất ghi SQLite (chuẩn bị vận hành 1 worker Uvicorn `--workers 1`).
- **Database:** SQLite 3 ở chế độ **WAL**, `foreign_keys = ON`, `busy_timeout = 5000`, `synchronous = FULL`, `temp_store = MEMORY`, `cache_size = -16000`.
- **Background Workers:** `BookingExpiryWorker`, `MqttOutboxWorker`, `FileDeletionWorker` (`backend/app/workers/`).
- **Edge Runtime & Simulator:** `edge-pi/runtime/*` và `edge-pi/simulator.py` tách biệt rõ mô phỏng phần mềm (`SimulatedHardwareDriver`, `SimulatedAiPipeline`) với lớp phần cứng thật có khóa an toàn (`RaspberryPiGpioDriver(gpio_enabled=False)`).
- **Deployment Configs (Pi 5):** `infra/nginx/smart-parking.conf`, `infra/systemd/smart-parking-backend.service`, `infra/mosquitto/mosquitto.conf`, `infra/scripts/backup_sqlite.py`.

---

## 3. Các chức năng đã triển khai (Implemented Features)

- **Xác thực & Quản trị tài khoản:** Đăng ký User (SĐT + mật khẩu), đăng nhập Argon2id, JWT 24 giờ (không dùng refresh token), thu hồi phiên bền vững qua SQLite (`revoked_tokens`, `accounts.token_revoked_before`), đổi mật khẩu, Admin tạo Operator, khóa/mở khóa và reset mật khẩu. *(Đã kiểm thử tự động)*
- **Phương tiện & Đổi biển số:** Mỗi User tối đa 1 xe active; yêu cầu đổi biển số cần Admin duyệt; xe khách vãng lai (`vehicles.account_id = NULL`) được tái sử dụng khi quay lại và chỉ chuyển sang User sau xác minh quyền sở hữu + duyệt Admin qua `/admin/vehicles/claim-walkin`. *(Đã kiểm thử tự động)*
- **Khu vực, Ô đỗ, Sơ đồ 2D & Đặt chỗ:** Guest chỉ xem sức chứa tổng hợp theo khu vực; User đặt chỗ với Grace Period 15 phút, chống trùng giờ và chống đặt vào ô đang có phiên hoạt động; tự động hết hạn qua `BookingExpiryWorker`. *(Đã kiểm thử tự động)*
- **Bảng giá MVP & Phiên gửi xe:** Chọn giá theo `zone_id` trước mặc định; tính phí liên tục không minimum fee, không daily cap, không reset lúc 00:00; snapshot giá lúc check-in; `estimated_fee_vnd` khi thanh toán trước (`paid_waiting_exit`) không tự giải phóng slot; chỉ cảm biến `vehicle_passed_confirmed` (`sensor_confirmed = 1`) mới tạo phiên/đóng phiên, chốt `final_fee_vnd` và giải phóng ô đỗ. *(Đã kiểm thử tự động)*
- **Thanh toán MVP & Hoàn tiền:** Chỉ bật `qr_bank` và `mock` (`manual` + `mock_payment`); chặn `cash` (`422`); cấm Operator tự xác nhận thanh toán (`403`); webhook idempotent theo `idempotency_key`; cấp lại QR khi hết hạn; xử lý `exited_unpaid` và quy trình hoàn tiền độc lập có Admin duyệt. *(Đã kiểm thử tự động)*
- **Sinh trắc học & File Retention:** Sổ cái consent `face_consents` append-only; rút consent vô hiệu hóa embedding tức thì và xếp hàng xóa file; dọn ảnh cổng/phiên sau 7 ngày (không xóa lịch sử DB), idempotent, retry exponential backoff và cảnh báo Admin nếu vượt `max_retries`. *(Đã kiểm thử tự động)*
- **Giao diện Frontend 4 khu vực:** Guest (Light), User (Light), Operator (Dark Theme), Admin (Light) tích hợp API thật `/api/v1`. *(Đã kiểm thử compile `tsc` & `vite build`; chưa chạy test browser E2E với server live ở giai đoạn cuối)*

---

## 4. Database và Migration

- **Tài liệu thiết kế v1.6:** Giữ nguyên tuyệt đối 5 tài liệu đã nghiệm thu trong `docs/database/`.
- **Migrations (`backend/alembic/versions/`):**
  - `0001_initial_schema.py`: Giữ nguyên bản đã nghiệm thu — **23 bảng**, **13 SQLite triggers** (chống trùng booking, chống trùng giá, bảo vệ sàn phí phiên, trần thanh toán/hoàn tiền, append-only `audit_logs` & `face_consents`), seed 3 roles (`user`, `operator`, `admin`), không tạo Admin mặc định.
  - `0002_auth_token_revocation.py`: Bổ sung `accounts.token_revoked_before` và bảng `revoked_tokens`.
  - `0003_mqtt_outbox.py`: Bổ sung bảng `mqtt_outbox` lưu lệnh điều khiển barie bền vững qua restart Backend.
- **Tổng số bảng tại `head`:** 25 bảng nghiệp vụ (+ `alembic_version`).

---

## 5. Backend / API (`backend/app/api/v1/`)

Đã triển khai và kiểm thử qua FastAPI `TestClient` tất cả nhóm router trong `router.py`:
- `health.py`: `GET /api/v1/health`
- `auth.py`: `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`
- `users.py`: `GET/PATCH /users/me`, `POST /users/me/password`, `GET /notifications`, `PATCH /notifications/{id}/read`
- `vehicles.py`: `POST /vehicles`, `GET /vehicles/me`, `POST /vehicles/plate-change-requests`, `GET /vehicles/plate-change-requests/me`
- `biometrics.py`: `POST /biometrics/consent/grant`, `POST /biometrics/consent/withdraw`, `POST /biometrics/register`, `GET /biometrics/me`
- `public.py`: `GET /public/zones-summary`, `GET /public/pricing`
- `parking.py`: `GET /parking/slots`, `GET /parking/maps/active`
- `bookings.py`: `POST /bookings`, `GET /bookings/me`, `POST /bookings/{id}/cancel`
- `sessions.py`: `GET /sessions/me`, `GET /sessions/{id}/quote`, `POST /sessions/{id}/payments`
- `payments.py`: `POST /payments/{id}/reissue-qr`, `POST /payments/webhook/{provider}`
- `refunds.py`: `POST /refunds`
- `gates.py`: `POST /gates/walk-in/entry`, `POST/GET /gates/events`, `POST /gates/manual-override`, `POST /gates/mqtt/ack`, `POST /gates/devices/{id}/heartbeat`, `POST /gates/sessions/{id}/exited-unpaid-override`
- `admin.py`: `/admin/users*`, `/admin/operators`, `/admin/vehicles/claim-walkin`, `/admin/plate-change-requests*`, `/admin/pricing`, `/admin/parking/*`, `/admin/payments*`, `/admin/refunds/{id}/review`, `/admin/devices`, `/admin/cameras*`, `/admin/audit-logs`, `/admin/deletion-queue`

---

## 6. Frontend (`frontend/src/`)

- Cập nhật `AuthContext.tsx` và `AuthGate.tsx` cho xác thực thật bằng SĐT + Mật khẩu.
- Nối API thật cho toàn bộ 14 trang nghiệp vụ thuộc `guest/`, `user/`, `operator/`, `admin/` kèm trạng thái loading, error và thao tác trực tiếp.
- Giữ nguyên Dark Theme cho Operator và Light Theme cho Guest/User/Admin.

---

## 7. AI / Computer Vision (`edge-pi/runtime/ai_pipeline.py`)

- **Đã triển khai:** Giao diện `SimulatedAiPipeline` mô phỏng kết quả LPR (`PlateDetectionResult`) và nhận diện khuôn mặt có kiểm tra điều kiện consent (`FaceDetectionResult`).
- **Chưa triển khai/kiểm thử thực tế:** Chưa tích hợp model ONNX/YOLO/InsightFace và luồng camera RTSP/CSI thật trên Raspberry Pi 5.

---

## 8. IoT / MQTT / GPIO (`edge-pi/`, `mqtt_outbox_worker.py`)

- **Đã triển khai & kiểm thử mô phỏng:** Durable `mqtt_outbox`, cơ chế `command_id` idempotent trên Edge, chế độ `safe_mode` khi mất kết nối, tách biệt `ACK` với trạng thái vật lý barie và cảm biến `sensor_confirmed = 1`.
- **An toàn phần cứng:** `RaspberryPiGpioDriver` mặc định khóa `gpio_enabled = False`, từ chối kích hoạt GPIO trái phép.
- **Chưa kiểm thử phần cứng thật:** Chưa kết nối barie, vòng từ/cảm biến quang hoặc broker Mosquitto vật lý qua mạng LAN.

---

## 9. Security

- Mật khẩu băm bằng **Argon2id** (`argon2-cffi`); JWT ký HS256 (hạn 24 giờ, không có secret mặc định trong mã nguồn).
- Thu hồi token bền vững trên SQLite (`revoked_tokens` + `token_revoked_before` đơn điệu).
- Bảo vệ `audit_logs` và `face_consents` append-only ở tầng trigger SQLite.
- Path traversal bị chặn trong `app/core/storage.py` (`normalize_relative_path`, `resolve_storage_path`).
- Chưa cấu hình TLS/HTTPS chứng chỉ thật trên Internet.

---

## 10. Test Report (Kết quả chạy thực tế sau chỉnh sửa cuối cùng)

1. **Backend & Simulator E2E Test Suite (`unittest`):**
   - Lệnh: `D:\Projects\smart-parking\backend\.venv\Scripts\python.exe -m unittest discover -s tests -v`
   - Kết quả: **Exit code 0 — 26 tests PASS / 0 FAIL / 0 SKIP** (`test_database_schema.py`: 6; `03C.2`: 6; `03C.3`: 4; `03C.4`: 4; `03C.5`: 2; `04-06`: 4).
2. **Backend Dependency Check:**
   - Lệnh: `D:\Projects\smart-parking\backend\.venv\Scripts\python.exe -m pip check`
   - Kết quả: **Exit code 0 — `No broken requirements found.`**
3. **Frontend TypeScript & Build:**
   - Lệnh: `npm run typecheck` & `npm run build` trong `D:\Projects\smart-parking\frontend`
   - Kết quả: **Exit code 0** (`vite v6.4.6`, 52 modules transformed, built in 723ms).

---

## 11. Performance & Concurrency

- Đã kiểm thử thực tế với **4 luồng đồng thời (`ThreadPoolExecutor(max_workers=4)`)** đặt cùng 1 slot & khung giờ trên SQLite WAL (`busy_timeout=5000`, `BEGIN IMMEDIATE`): đúng 1 request thành công (`201`) và 3 request bị từ chối sạch (`409`), không xảy ra lỗi `database is locked` hay `500`.
- Chưa thực hiện stress/load test quy mô lớn hoặc soak test liên tục **24 giờ** trên Raspberry Pi 5.

---

## 12. Backup / Restore (`infra/scripts/backup_sqlite.py`)

- Triển khai sao lưu nóng tương thích WAL bằng `sqlite3.Connection.backup()` kèm kiểm tra `PRAGMA integrity_check == 'ok'` khi backup và trước/sau restore.
- Đã kiểm thử tự động trong `test_stage_04_06_simulator_e2e_backup.py` (tất cả bảng kiểm tra giữ nguyên số dòng và `integrity_check = 'ok'`).

---

## 13. Hướng dẫn cài đặt trên Windows (Development)

```powershell
# 1. Backend
cd D:\Projects\smart-parking\backend
copy .env.example .env
# (Cấu hình JWT_SECRET_KEY ngẫu nhiên dài >= 32 ký tự trong .env)
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1

# 2. Frontend (terminal khác)
cd D:\Projects\smart-parking\frontend
npm install
npm run dev
```

*(Lưu ý: Hệ thống không tự tạo tài khoản Admin mặc định; Admin đầu tiên được tạo bằng script quản trị hoặc seed SQL an toàn có chủ đích tại thời điểm triển khai.)*

---

## 14. Hướng dẫn triển khai trên Raspberry Pi 5 (Production Local)

1. Sao chép mã nguồn vào `/opt/smart-parking` trên Raspberry Pi OS 64-bit.
2. Tạo Python 3.12 virtualenv, cài `backend/requirements.txt`, tạo `backend/.env` với `JWT_SECRET_KEY` bảo mật, chạy `alembic upgrade head`.
3. Build tĩnh Frontend (`npm run build` -> `frontend/dist`).
4. Cài đặt Nginx dùng cấu hình `infra/nginx/smart-parking.conf` và dịch vụ systemd `infra/systemd/smart-parking-backend.service` (`--workers 1`).
5. Cấu hình cron backup hằng ngày bằng `infra/scripts/backup_sqlite.py --backup ...`.
6. Chỉ bật phần cứng GPIO/Camera sau khi kiểm tra an toàn điện áp và cách ly relay tại hiện trường.

---

## 15. Hướng dẫn sử dụng tóm tắt

- **Guest:** Xem `/guest` tổng quan sức chứa khu vực và `/guest/pricing` bảng giá.
- **User:** Đăng nhập/đăng ký bằng SĐT -> đăng ký 1 xe -> đặt chỗ (Grace 15p) -> thanh toán QR Bank / Mock -> quản lý Face Consent.
- **Operator:** Trực cổng ở Dark Theme -> tiếp nhận Walk-in -> kiểm tra sự kiện cảm biến vào/ra -> mở barie thủ công khi có lý do + Audit.
- **Admin:** Tạo Operator, tạo Zone/Slot/Pricing, duyệt đổi biển số & chuyển xe vãng lai, đối soát giao dịch/hoàn tiền, xem Audit Logs và hàng đợi xóa file.

---

## 16. Known Limitations (Giới hạn đã biết)

- Frontend mới được kiểm chứng compile/build với TypeScript & Vite ở Stage 3; chưa chạy kiểm thử browser end-to-end với server Vite + FastAPI bật đồng thời sau khi chuyển từ mock sang live API.
- Chưa có cơ chế tự động seed tài khoản Admin khởi tạo trong runtime (tuân thủ nguyên tắc bảo mật không hardcode mật khẩu/Admin mặc định).
- Việc giao tiếp MQTT từ `MqttOutboxWorker` tới Mosquitto sử dụng `publish_fn` tiêm vào worker; vòng lặp daemon tích hợp trực tiếp `paho-mqtt` broker chưa kết nối broker Mosquitto chạy thật trên Windows/Pi.

---

## 17. Các chức năng chưa hoàn thành (Chưa ở mức Production Hardware)

- Model AI nhận diện biển số (LPR) và vector khuôn mặt chạy thực tế trên camera RTSP/USB.
- Tích hợp cổng thanh toán ngân hàng VietQR webhook thật (hiện xử lý qua endpoint webhook có `idempotency_key` dùng được cho cả demo/mock và tích hợp đối tác sau này).
- TLS/HTTPS, tên miền và triển khai systemd/Nginx thực tế trên Raspberry Pi OS.

---

## 18. Các phần chưa kiểm thử phần cứng thật (Untested on Physical Hardware)

- Điều khiển GPIO barie thật trên chân vật lý của Raspberry Pi 5 (`RaspberryPiGpioDriver` đang khóa an toàn `gpio_enabled=False`).
- Cảm biến vòng từ / cảm biến hồng ngoại thật tại cổng vào/ra.
- Camera AI thật và độ trễ suy luận trên Raspberry Pi 5 4GB RAM.
- Broker Eclipse Mosquitto thật qua mạng LAN và kiểm thử ổn định liên tục 24 giờ.

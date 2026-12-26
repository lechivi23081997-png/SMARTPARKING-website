# Smart Parking System

Hệ thống quản lý bãi đỗ xe thông minh với máy chủ trung tâm mục tiêu là **Raspberry Pi 5 (4GB RAM, Raspberry Pi OS 64-bit)**, phát triển và kiểm thử giao diện/API trên **Windows**.

## Kiến trúc công nghệ chuẩn

- **Frontend:** React + TypeScript + Vite
- **Backend:** Python + FastAPI
- **ORM & Migration:** SQLAlchemy + Alembic
- **Database:** SQLite
- **MQTT:** Eclipse Mosquitto + Paho MQTT
- **Reverse Proxy:** Nginx (triển khai trên Raspberry Pi 5)
- **AI & Edge Runtime:** Chạy trên Raspberry Pi 5 (giai đoạn sau)

## Cấu trúc thư mục

- `frontend/` — Website quản lý bãi xe gồm 4 khu vực: Guest, User, Operator (Dark Theme), Admin (Light Theme).
- `backend/` — FastAPI REST API & xử lý toàn bộ nghiệp vụ, SQLite và MQTT.
- `infra/` — Cấu hình hạ tầng (Mosquitto, Nginx ở giai đoạn triển khai).
- `docs/` — Tài liệu kiến trúc ([ARCHITECTURE.md](docs/ARCHITECTURE.md)) và lộ trình ([PROJECT_ROADMAP.md](docs/PROJECT_ROADMAP.md)).
- `edge-pi/` — Thư mục giữ chỗ cho Edge AI & GPIO trên Raspberry Pi 5.

## Khởi chạy phát triển trên Windows

### Frontend (React + TypeScript + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Truy cập `http://127.0.0.1:5173`.

### Backend (FastAPI)

```powershell
cd backend
copy .env.example .env
# Cấu hình JWT_SECRET_KEY (và PAYMENT_WEBHOOK_SECRET nếu dùng webhook thật) trong .env
.\.venv\Scripts\Activate.ps1
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

### Tài khoản quản trị & trực cổng cố định (Mặc định)

Hệ thống tự động ghim cố định 1 tài khoản **Admin** và 1 tài khoản **Operator** khi khởi động Backend (hoặc chạy `python scripts/create_admin.py --seed-fixed`). Không thể tự đăng ký vai trò `admin` hoặc `operator` ở màn hình đăng ký công khai `/register`.

| Vai trò | Số điện thoại mặc định | Mật khẩu mặc định | Ghi chú cấu hình `.env` |
| :--- | :--- | :--- | :--- |
| **Admin** (`admin`) | `0900000001` | `Admin@123456` | `DEFAULT_ADMIN_PHONE`, `DEFAULT_ADMIN_PASSWORD` |
| **Operator** (`operator`) | `0900000002` | `Operator@123456` | `DEFAULT_OPERATOR_PHONE`, `DEFAULT_OPERATOR_PASSWORD` |

Khởi tạo thủ công tài khoản cố định hoặc tạo Admin bổ sung:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\create_admin.py --seed-fixed
# Hoặc tạo Admin riêng:
.\.venv\Scripts\python.exe scripts\create_admin.py --phone 0900000099 --password "<mat_khau_manh>" --full-name "System Admin"
```

Hoặc nạp nhanh bộ **dữ liệu mẫu 16 ô đỗ (idempotent)** để kiểm thử / bảo vệ đồ án (gồm 1 Admin, 1 Operator, 1 User + xe `51A-123.45`, Khu Ô tô `CAR-A` 8 ô `A01–A08`, Khu Xe máy `MOTO-B` 8 ô `B01–B08`, bảng giá mặc định và 6 thiết bị cổng):

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\seed_demo.py --password "<mat_khau_demo>"
```

## Cấu hình thanh toán VietQR thật (MB Bank + SePay + Cloudflare Tunnel)

1. Trong `backend/.env`, khai báo tài khoản nhận tiền MB Bank và khóa xác thực SePay:

```env
BANK_CODE=MB
BANK_ACCOUNT_NUMBER=<so_tai_khoan_mb_bank>
BANK_ACCOUNT_NAME=<TEN CHU TAI KHOAN>
SEPAY_API_KEY=<chuoi_api_key_bi_mat_tu_sepay>
```

2. Trên máy chạy Backend (Windows khi test hoặc Raspberry Pi 5 khi chạy thật), mở **Cloudflare Tunnel** để nhận webhook HTTPS từ SePay mà không cần mở port router:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

3. Trên trang quản trị **SePay**, cấu hình Webhook:
   - **URL:** `https://<ten-mien-cloudflare>/api/v1/payments/webhook/sepay`
   - **Kiểu xác thực:** API Key (`Authorization: Apikey <SEPAY_API_KEY>`)
   - **Sự kiện:** Chỉ tiền vào (`transferType = "in"`), HTTP mong đợi `201` với `{"success": true}`.
   - Ngay khi SePay báo giao dịch thành công, Backend cập nhật hóa đơn `paid`, chuyển phiên sang `paid_waiting_exit`, tự động đẩy lệnh mở barie cổng ra vào `mqtt_outbox`, và giao diện người dùng tự cập nhật sau tối đa 3 giây không cần tải lại trang.

Kiểm tra API tại `http://127.0.0.1:8000/api/v1/health` hoặc `http://127.0.0.1:8000/docs`.

# Kiến trúc hệ thống Smart Parking System

## 1. Kiến trúc mục tiêu (Đã chốt)

Hệ thống quản lý bãi đỗ xe thông minh vận hành theo mô hình **Backend-centric** đặt trên **Raspberry Pi 5**:

- **Máy chủ trung tâm:** Raspberry Pi 5 (4GB RAM, Raspberry Pi OS 64-bit)
- **Reverse Proxy:** Nginx
- **Frontend:** React + TypeScript + Vite
- **Backend:** Python + FastAPI
- **ORM & Migration:** SQLAlchemy + Alembic
- **Database:** SQLite
- **MQTT Broker & Client:** Eclipse Mosquitto + Paho MQTT
- **AI & Edge Runtime:** Chạy trực tiếp trên Raspberry Pi 5 (giai đoạn sau)
- **Môi trường phát triển & kiểm thử:** Máy tính Windows (chưa triển khai tên miền, Internet hay phần cứng thật)

## 2. Nguyên tắc bất biến

1. **Backend là trung tâm xác thực & nghiệp vụ:** Mọi quy tắc đặt chỗ, tính phí, cấp quyền vào/ra, xác nhận thanh toán đều do FastAPI xử lý và xác thực.
2. **Frontend không truy cập trực tiếp Database:** React + TypeScript chỉ giao tiếp với Backend thông qua REST API.
3. **Edge/AI không tự quyết định quyền đóng/mở barie:** Camera AI và cảm biến gửi sự kiện về FastAPI; Backend xác thực hợp lệ rồi mới phát lệnh điều khiển barie qua REST/MQTT.
4. **Phân tách module & vai trò rõ ràng:** Frontend tách biệt 4 khu vực (`Guest`, `User`, `Operator`, `Admin`), dùng dữ liệu tập trung (mock ở GĐ 2, REST API ở GĐ sau).

## 3. Sơ đồ tổng thể (Mục tiêu trên Raspberry Pi 5)

```mermaid
flowchart LR
    Client["Trình duyệt (Guest / User / Operator / Admin)"] -->|"HTTP/HTTPS"| Nginx["Nginx Reverse Proxy"]
    Nginx -->|"Static Build"| Web["Frontend (React + TypeScript + Vite)"]
    Nginx -->|"/api/*"| API["Backend (FastAPI)"]
    API -->|"SQLAlchemy + Alembic"| DB[("SQLite")]
    API <-->|"Paho-MQTT"| MQTT["Eclipse Mosquitto"]
    Edge["Edge AI & GPIO Runtime (Pi 5)"] <-->|"REST API + MQTT"| API
    Edge <-->|"MQTT Topics"| MQTT
```

## 4. Trách nhiệm từng thành phần

| Thành phần | Công nghệ | Trách nhiệm chính |
|---|---|---|
| `frontend/` | React, TypeScript, Vite | Giao diện Website 4 khu vực (Guest, User, Operator, Admin), giao tiếp Backend qua REST API. |
| `backend/` | Python, FastAPI, SQLAlchemy, Alembic, Paho-MQTT | Xử lý toàn bộ nghiệp vụ, xác thực, truy vấn SQLite, migration và giao tiếp MQTT. |
| `infra/` | Nginx, Eclipse Mosquitto | Reverse proxy và MQTT Broker cho giao tiếp nội bộ / Edge Runtime. |
| `edge-pi/` | Python trên Raspberry Pi 5 (giai đoạn sau) | Camera AI nhận diện biển số, đọc cảm biến và điều khiển barie theo lệnh từ Backend. |

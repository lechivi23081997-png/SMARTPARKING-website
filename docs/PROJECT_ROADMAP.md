# Lộ trình triển khai Smart Parking System

Dự án triển khai tuần tự theo từng giai đoạn, ưu tiên hoàn thiện Website trên Windows trước khi thiết kế Database nghiệp vụ và tích hợp lên Raspberry Pi 5.

| Giai đoạn | Tên giai đoạn | Phạm vi chính | Trạng thái |
|---|---|---|---|
| **GĐ 1** | **Khảo sát & Khởi tạo nền tảng** | Khảo sát môi trường Windows, khởi tạo cấu trúc dự án React+TS+Vite, FastAPI, tài liệu kiến trúc. | Hoàn thành |
| **GĐ 2** | **Xây dựng nền tảng Website (Nhiệm vụ 02)** | Thiết kế cấu trúc Frontend mở rộng, 4 khu vực (Guest, User, Operator Dark Theme, Admin Light Theme), mock data tập trung, responsive, kiểm thử luồng điều hướng. | Đang thực hiện |
| **GĐ 3** | **Thiết kế Database nghiệp vụ (SQLite)** | Thiết kế ERD, SQLAlchemy models, Alembic migrations cho SQLite và kết nối CRUD cơ bản. | Chờ xác nhận sau GĐ 2 |
| **GĐ 4** | **Xác thực & API cốt lõi** | Authentication/RBAC cho User, Operator, Admin; nối API thật cho phương tiện, vị trí đỗ, đặt chỗ. | Chưa bắt đầu |
| **GĐ 5** | **Phiên gửi xe, Thanh toán QR & Giám sát** | Luồng Check-in/Check-out thật, tính phí, thanh toán QR và nhật ký giám sát qua Mosquitto/FastAPI. | Chưa bắt đầu |
| **GĐ 6** | **Tích hợp Raspberry Pi 5, Edge AI & Phần cứng** | Triển khai Nginx + FastAPI + SQLite + Mosquitto + Edge AI/GPIO trên Raspberry Pi 5 (4GB RAM, Pi OS 64-bit). | Chưa bắt đầu |

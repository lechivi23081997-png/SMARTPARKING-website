# Edge Pi Module (Placeholder)

Thư mục này dành cho mã nguồn chạy trên **Raspberry Pi 5** ở giai đoạn tích hợp phần cứng sau này (camera AI nhận diện biển số, cảm biến phát hiện xe, điều khiển barie).

## Nguyên tắc thiết kế

- Giao tiếp với Backend PC thông qua **REST API** và **Eclipse Mosquitto (MQTT)**.
- **Không** xử lý nghiệp vụ hoặc tự quyết định quyền cho xe vào/ra tại thiết bị biên.
- Mọi sự kiện vào/ra phải gửi lên Backend để xác thực trước khi nhận lệnh mở barie.

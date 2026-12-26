/goal Thực hiện hoàn chỉnh Phase 1 theo quy tắc trong GEMINI.md và tạo file docs/UPGRADE_CHECKLIST.md theo dõi đủ 4 Phase:

1. Giao diện trang chủ & tách màn hình Auth:
   - Dùng /browser mở https://bfdeals.monamedia.net/ để tham khảo bố cục hiện đại, thẻ dịch vụ, nút hành động và phân cấp chữ; áp dụng phong cách đó để làm mới trang chủ công khai (GuestHomePage) cho Smart Parking gồm giới thiệu, số chỗ trống theo thời gian thực và bảng giá.
   - Tách riêng 2 màn hình độc lập cho Đăng nhập (/login) và Đăng ký (/register), bỏ kiểu gộp chung trong AuthGate cũ.

2. Tài khoản cố định & Phân quyền:
   - Ghim cố định 1 tài khoản Admin và 1 tài khoản Operator qua seed/env, ghi rõ thông tin đăng nhập mặc định trong README.md.
   - Chặn hoàn toàn việc đăng ký role Admin/Operator ở API đăng ký công khai; chỉ cho phép tạo role User.

3. Đăng ký User đầy đủ & Giới hạn 1 xe:
   - Xây dựng luồng đăng ký User bắt buộc hoàn tất đủ 3 bước trước khi kích hoạt tài khoản: (1) Thông tin cá nhân và mật khẩu, (2) Nhập 1 biển số xe duy nhất, (3) Chụp từ webcam hoặc tải ảnh khuôn mặt gửi qua module biometrics hiện có.
   - Chặn tạo xe thứ 2 cho mỗi User ở cả backend (vehicle_service.py) và frontend (UserVehiclesPage.tsx), kèm ghi chú "Hỗ trợ thêm phương tiện sẽ mở ở phiên bản sau".

Tiêu chí hoàn thành bắt buộc:
- `cd backend && pytest` pass 100% (có test mới cho đăng ký 3 bước và chặn tạo xe thứ 2).
- `cd frontend && npm run build` thành công không lỗi.
- Kiểm tra nhanh các trang /, /login, /register bằng /browser đảm bảo không có lỗi console, sau đó tóm tắt kết quả.
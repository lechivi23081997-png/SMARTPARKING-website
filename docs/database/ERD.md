# Sơ đồ quan hệ thực thể (ERD) – Smart Parking System (23 bảng – v1.6)

```mermaid
erDiagram
    roles ||--o{ accounts : "phan_quyen"
    accounts ||--|| user_profiles : "ho_so_ca_nhan"
    accounts ||--o| face_profiles : "khuon_mat"
    accounts ||--o{ face_consents : "chap_thuan_consent"
    face_profiles ||--o{ face_consents : "lich_su_consent"
    face_profiles ||--o{ file_deletion_queue : "xep_hang_xoa_file"

    accounts o|--o{ vehicles : "xe_user_hoac_vang_lai_toi_da_1_active"
    vehicles ||--o{ vehicle_plate_change_requests : "yeu_cau_doi_bien_so"
    accounts ||--o{ vehicle_plate_change_requests : "gui_hoac_duyet"

    parking_zones ||--o{ parking_slots : "chua_cac_o"
    parking_maps ||--o{ parking_map_elements : "chua_phan_tu"
    parking_slots ||--o{ parking_map_elements : "gan_toa_do"
    parking_zones ||--o{ pricing_configs : "gia_rieng_khu_vuc"
    accounts ||--o{ pricing_configs : "tao_cau_hinh_gia"
    accounts ||--o{ parking_maps : "tao_ban_do"

    accounts ||--o{ bookings : "dat_cho"
    vehicles ||--o{ bookings : "xe_thuoc_account"
    parking_slots ||--o{ bookings : "o_duoc_dat"

    bookings ||--o| parking_sessions : "khop_vehicle_slot"
    vehicles ||--o{ parking_sessions : "phien_gui_xe"
    accounts ||--o{ parking_sessions : "chu_phien_neu_co"
    parking_slots ||--o{ parking_sessions : "vi_tri_do"
    pricing_configs ||--o{ parking_sessions : "nguon_snapshot_gia"

    parking_sessions ||--o{ payments : "hoa_don_thanh_toan"
    accounts ||--o{ payments : "nguoi_thanh_toan"
    payments ||--o{ payment_transactions : "lan_thu_giao_dich"
    payments ||--o{ refunds : "hoan_tien"
    accounts ||--o{ refunds : "yeu_cau_hoac_duyet"

    devices ||--o| cameras : "cau_hinh_camera"
    parking_zones ||--o{ devices : "gan_khu_vuc"
    devices ||--o{ gate_events : "phat_su_kien"
    parking_sessions ||--o{ gate_events : "gan_phien"
    accounts ||--o{ gate_events : "operator_can_thiep"

    accounts ||--o{ notifications : "thong_bao_in_app"
    accounts ||--o{ audit_logs : "nhat_ky_thao_tac"
```

## Ghi chú kiểm tra ERD (23 bảng)

- Đủ **23 bảng vật lý** khớp 1-1 với `DATA_DICTIONARY.md` và `DATABASE_DESIGN.md`.
- **Account – Vehicle (0..1 tới N có giới hạn active):** `vehicles.account_id` cho phép `NULL` để hỗ trợ xe khách vãng lai chưa có tài khoản (`account_id IS NULL`). Với xe đã đăng ký (`account_id IS NOT NULL`), một `accounts` có thể có nhiều bản ghi lịch sử nhưng tối đa 1 bản ghi `is_active = 1` qua `uq_vehicles_one_active_per_account (account_id) WHERE is_active = 1 AND account_id IS NOT NULL`.
- **Walk-in & Booking:** `bookings` và `vehicle_plate_change_requests` dùng Composite FK `(vehicle_id, account_id)` nên xe khách vãng lai (`account_id IS NULL`) không thể đặt chỗ hay đổi biển số dạng User. `parking_sessions` có FK độc lập tới `vehicles(id)` và Composite FK `(vehicle_id, account_id)` nên hỗ trợ cả User walk-in và khách vãng lai.
- **Append-only:** Cả `audit_logs` và `face_consents` đều có trigger chặn `UPDATE`/`DELETE`; rút consent phải `INSERT` bản ghi `withdrawn` mới.
- **Chống trùng MQTT:** `gate_events` có `UNIQUE(device_id, device_event_id)` và `CHECK(sensor_confirmed = 0 OR event_type = 'vehicle_passed_confirmed')`.

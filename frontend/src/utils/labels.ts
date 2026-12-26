import type { BadgeTone } from "../components/StatusBadge";

export interface LabelMeta {
  label: string;
  tone: BadgeTone;
}

export function getSlotStatusMeta(status: string): LabelMeta {
  switch (status) {
    case "available":
      return { label: "Trống", tone: "ok" };
    case "occupied":
      return { label: "Có xe", tone: "error" };
    case "reserved":
      return { label: "Đã đặt", tone: "warn" };
    case "blocked":
    case "maintenance":
      return { label: "Bảo trì", tone: "neutral" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function getSessionStatusMeta(status: string): LabelMeta {
  switch (status) {
    case "active":
      return { label: "Đang gửi", tone: "info" };
    case "paid_waiting_exit":
      return { label: "Đã thanh toán — Chờ ra", tone: "ok" };
    case "completed":
      return { label: "Đã rời bãi", tone: "neutral" };
    case "exited_unpaid":
      return { label: "Chưa thanh toán", tone: "error" };
    case "cancelled":
      return { label: "Đã hủy", tone: "neutral" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function getBookingStatusMeta(status: string): LabelMeta {
  switch (status) {
    case "pending":
      return { label: "Chờ xác nhận", tone: "warn" };
    case "confirmed":
      return { label: "Đã đặt chỗ", tone: "ok" };
    case "checked_in":
      return { label: "Đã vào bãi", tone: "info" };
    case "completed":
      return { label: "Hoàn tất", tone: "neutral" };
    case "cancelled":
      return { label: "Đã hủy", tone: "neutral" };
    case "expired":
      return { label: "Hết hạn", tone: "error" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function getRoleLabel(role: string): string {
  switch (role) {
    case "user":
      return "Khách hàng";
    case "operator":
      return "Nhân viên trực cổng";
    case "admin":
      return "Quản trị viên";
    case "system":
      return "Hệ thống";
    default:
      return role;
  }
}

export function getAccountStatusMeta(status: string): LabelMeta {
  switch (status) {
    case "active":
      return { label: "Đang hoạt động", tone: "ok" };
    case "locked":
      return { label: "Đang khóa", tone: "error" };
    case "suspended":
      return { label: "Tạm ngưng", tone: "warn" };
    case "deleted":
      return { label: "Đã xóa", tone: "neutral" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function getVehicleTypeLabel(vehicleType: string): string {
  return vehicleType === "car" ? "Ô tô" : vehicleType === "motorbike" ? "Xe máy" : vehicleType;
}

export function getSlotTypeLabel(slotType: string): string {
  switch (slotType) {
    case "standard":
      return "Tiêu chuẩn";
    case "ev":
      return "Sạc điện";
    case "disabled":
      return "Ưu tiên";
    case "vip":
      return "VIP";
    default:
      return slotType;
  }
}

export function getPaymentStatusMeta(status: string): LabelMeta {
  switch (status) {
    case "paid":
      return { label: "Đã thanh toán", tone: "ok" };
    case "pending":
      return { label: "Chờ thanh toán", tone: "warn" };
    case "processing":
      return { label: "Đang xử lý", tone: "info" };
    case "expired":
      return { label: "Hết hạn", tone: "neutral" };
    case "failed":
      return { label: "Thất bại", tone: "error" };
    case "cancelled":
      return { label: "Đã hủy", tone: "neutral" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function getPaymentMethodLabel(method: string): string {
  switch (method) {
    case "qr_bank":
      return "Chuyển khoản VietQR";
    case "manual":
      return "Thủ công";
    default:
      return method;
  }
}

export function getApprovalStatusMeta(status: string): LabelMeta {
  switch (status) {
    case "pending":
    case "requested":
      return { label: "Chờ duyệt", tone: "warn" };
    case "approved":
    case "completed":
      return { label: "Đã duyệt", tone: "ok" };
    case "rejected":
      return { label: "Từ chối", tone: "error" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function getLaneLabel(lane: string): string {
  switch (lane) {
    case "in":
      return "Làn vào";
    case "out":
      return "Làn ra";
    case "both":
      return "Hai chiều";
    case "none":
      return "Chung";
    default:
      return lane;
  }
}

export function getGateEventLabel(eventType: string): string {
  switch (eventType) {
    case "vehicle_passed_confirmed":
      return "Xe đã qua cổng";
    case "barrier_open_commanded":
      return "Lệnh mở barie";
    case "manual_override":
      return "Mở barie khẩn cấp";
    case "access_denied":
      return "Từ chối qua cổng";
    case "plate_detected":
      return "Nhận diện biển số";
    case "face_detected":
      return "Nhận diện khuôn mặt";
    case "entry_requested":
      return "Yêu cầu vào bãi";
    case "exit_requested":
      return "Yêu cầu ra bãi";
    case "barrier_closed":
      return "Barie đã đóng";
    case "sensor_timeout":
      return "Quá thời gian cảm biến";
    default:
      return eventType;
  }
}

export function getDeviceTypeLabel(deviceType: string): string {
  switch (deviceType) {
    case "barrier":
      return "Barie";
    case "camera":
      return "Camera AI";
    case "loop_sensor":
      return "Cảm biến làn";
    case "edge_node":
      return "Bộ xử lý cổng";
    default:
      return deviceType;
  }
}

export function getDeviceStatusMeta(status: string): LabelMeta {
  switch (status) {
    case "online":
      return { label: "Đang kết nối", tone: "ok" };
    case "offline":
      return { label: "Ngoại tuyến", tone: "neutral" };
    case "maintenance":
      return { label: "Bảo trì", tone: "warn" };
    case "error":
      return { label: "Lỗi thiết bị", tone: "error" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function getNotificationCategoryLabel(category: string): string {
  switch (category) {
    case "booking":
      return "Đặt chỗ";
    case "session":
      return "Gửi xe";
    case "payment":
      return "Thanh toán";
    case "plate_change":
      return "Đổi biển số";
    case "system":
      return "Hệ thống";
    default:
      return category;
  }
}

export function getDeletionStatusMeta(status: string): LabelMeta {
  switch (status) {
    case "completed":
      return { label: "Đã xóa", tone: "ok" };
    case "pending":
    case "retrying":
      return { label: "Đang chờ xóa", tone: "warn" };
    case "failed":
      return { label: "Lỗi xóa tệp", tone: "error" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function formatVnd(amount: number): string {
  return `${amount.toLocaleString("vi-VN")} đ`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("vi-VN");
}

export function formatDuration(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "—";
  if (minutes < 60) return `${minutes} phút`;
  const hours = Math.floor(minutes / 60);
  const rem = minutes % 60;
  return rem > 0 ? `${hours} giờ ${rem} phút` : `${hours} giờ`;
}

export function getTicketTypeLabel(ticketType: string | null | undefined): string {
  return ticketType === "monthly" ? "Vé tháng" : "Vé lượt";
}

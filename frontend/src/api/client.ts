import type {
  AccountPublic,
  AdminBookingItemResponse,
  AdminDetailedUserResponse,
  AdminOverviewResponse,
  AuditLogResponse,
  BookingResponse,
  CameraResponse,
  CompleteRegisterResponse,
  DeviceResponse,
  FaceConsentResponse,
  FaceProfileResponse,
  FaceStatusResponse,
  FileDeletionQueueResponse,
  FindCarResponse,
  GateEntryVerifyResponse,
  GateEventResponse,
  GateExitEvaluateResponse,
  GateExitVerifyResponse,
  GatePlateCorrectResponse,
  GuestChatRequest,
  GuestChatResponse,
  IncidentResponse,
  MessageResponse,
  MonitorSnapshotResponse,
  NotificationResponse,
  PaymentDetailResponse,
  PaymentResponse,
  PlateChangeResponse,
  PricingConfigResponse,
  ProfileResponse,
  PublicGateKioskResponse,
  RefundResponse,
  SessionQuoteResponse,
  SessionResponse,
  SlotResponse,
  SqliteBackupResponse,
  TokenResponse,
  VehicleResponse,
  WalkInDecisionResponse,
  ZoneResponse,
  ZoneSummaryResponse,
} from "../types/api";
import type { SystemHealthResponse } from "../types/health";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export const UNAUTHORIZED_EVENT = "smart-parking:unauthorized";

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;

  constructor(status: number, code: string, detail: string) {
    super(detail);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  token?: string | null;
  signal?: AbortSignal;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    let code = `HTTP_${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: unknown; code?: string };
      if (typeof payload.detail === "string") {
        detail = payload.detail;
      } else if (Array.isArray(payload.detail)) {
        detail = payload.detail
          .map((item) => (typeof item === "object" && item && "msg" in item ? String(item.msg) : String(item)))
          .join("; ");
      }
      if (typeof payload.code === "string") {
        code = payload.code;
      }
    } catch {
      // Fallback to HTTP status
    }
    if (
      response.status === 401 &&
      path !== "/api/v1/auth/login" &&
      path !== "/api/v1/auth/register" &&
      typeof window !== "undefined"
    ) {
      window.dispatchEvent(
        new CustomEvent(UNAUTHORIZED_EVENT, {
          detail: { code, detail },
        }),
      );
    }
    throw new ApiError(response.status, code, detail);
  }

  return (await response.json()) as T;
}

export function fetchSystemHealth(signal?: AbortSignal): Promise<SystemHealthResponse> {
  return apiRequest<SystemHealthResponse>("/api/v1/health", { signal });
}

// Public
export function fetchPublicZonesSummary(signal?: AbortSignal): Promise<ZoneSummaryResponse[]> {
  return apiRequest<ZoneSummaryResponse[]>("/api/v1/public/zones-summary", { signal });
}

export function fetchPublicPricing(signal?: AbortSignal): Promise<PricingConfigResponse[]> {
  return apiRequest<PricingConfigResponse[]>("/api/v1/public/pricing", { signal });
}

export function fetchPublicGateKiosk(signal?: AbortSignal): Promise<PublicGateKioskResponse> {
  return apiRequest<PublicGateKioskResponse>("/api/v1/public/gate-kiosk", { signal });
}

export function postPublicChat(
  payload: GuestChatRequest,
  signal?: AbortSignal,
): Promise<GuestChatResponse> {
  return apiRequest<GuestChatResponse>("/api/v1/public/chat", {
    method: "POST",
    body: payload,
    signal,
  });
}

// Auth
export function loginAccount(phone: string, password: string): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/api/v1/auth/login", {
    method: "POST",
    body: { phone, password },
  });
}

export function registerAccount(payload: {
  phone: string;
  password: string;
  full_name: string;
  email?: string | null;
}): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/api/v1/auth/register", {
    method: "POST",
    body: payload,
  });
}

export function registerAccountComplete(payload: {
  phone: string;
  password: string;
  full_name: string;
  email?: string | null;
  plate_number: string;
  vehicle_type: "car" | "motorbike";
  brand?: string | null;
  model?: string | null;
  color?: string | null;
  face_consent_accepted: boolean;
  face_image_base64: string;
  capture_source: "webcam" | "upload";
}): Promise<CompleteRegisterResponse> {
  return apiRequest<CompleteRegisterResponse>("/api/v1/auth/register-complete", {
    method: "POST",
    body: payload,
  });
}

export function logoutAccount(token: string): Promise<MessageResponse> {
  return apiRequest<MessageResponse>("/api/v1/auth/logout", {
    method: "POST",
    token,
  });
}

// User Profile & Notifications
export function fetchMyProfile(token: string): Promise<ProfileResponse> {
  return apiRequest<ProfileResponse>("/api/v1/users/me", { token });
}

export function updateMyProfile(
  token: string,
  payload: { full_name?: string; address?: string | null },
): Promise<ProfileResponse> {
  return apiRequest<ProfileResponse>("/api/v1/users/me", {
    method: "PATCH",
    body: payload,
    token,
  });
}

export function changeMyPassword(
  token: string,
  payload: { current_password: string; new_password: string },
): Promise<MessageResponse> {
  return apiRequest<MessageResponse>("/api/v1/users/me/password", {
    method: "POST",
    body: payload,
    token,
  });
}

export function fetchNotifications(token: string): Promise<NotificationResponse[]> {
  return apiRequest<NotificationResponse[]>("/api/v1/notifications", { token });
}

export function markNotificationRead(token: string, notificationId: number): Promise<NotificationResponse> {
  return apiRequest<NotificationResponse>(`/api/v1/notifications/${notificationId}/read`, {
    method: "PATCH",
    token,
  });
}

// Vehicles & Plate Changes
export function fetchMyVehicle(token: string): Promise<VehicleResponse> {
  return apiRequest<VehicleResponse>("/api/v1/vehicles/me", { token });
}

export function registerMyVehicle(
  token: string,
  payload: {
    plate_number: string;
    vehicle_type: "car" | "motorbike";
    brand?: string | null;
    model?: string | null;
    color?: string | null;
  },
): Promise<VehicleResponse> {
  return apiRequest<VehicleResponse>("/api/v1/vehicles", {
    method: "POST",
    body: payload,
    token,
  });
}

export function fetchMyPlateChanges(token: string): Promise<PlateChangeResponse[]> {
  return apiRequest<PlateChangeResponse[]>("/api/v1/vehicles/plate-change-requests/me", { token });
}

export function createPlateChangeRequest(
  token: string,
  payload: {
    vehicle_id: number;
    new_plate_number: string;
    new_vehicle_type: "car" | "motorbike";
    reason: string;
  },
): Promise<PlateChangeResponse> {
  return apiRequest<PlateChangeResponse>("/api/v1/vehicles/plate-change-requests", {
    method: "POST",
    body: payload,
    token,
  });
}

// Biometrics
export function fetchMyBiometrics(token: string): Promise<FaceStatusResponse> {
  return apiRequest<FaceStatusResponse>("/api/v1/biometrics/me", { token });
}

export function grantFaceConsent(
  token: string,
  payload: { consent_version: string; purpose: string },
): Promise<FaceConsentResponse> {
  return apiRequest<FaceConsentResponse>("/api/v1/biometrics/consent/grant", {
    method: "POST",
    body: payload,
    token,
  });
}

export function withdrawFaceConsent(
  token: string,
  payload: { consent_version: string; purpose: string },
): Promise<FaceConsentResponse> {
  return apiRequest<FaceConsentResponse>("/api/v1/biometrics/consent/withdraw", {
    method: "POST",
    body: payload,
    token,
  });
}

export function registerFaceMetadata(
  token: string,
  payload: {
    embedding_file_path: string;
    embedding_sha256: string;
    encryption_key_id: string;
    embedding_model_version: string;
    sample_image_path?: string | null;
    sample_image_sha256?: string | null;
  },
): Promise<FaceProfileResponse> {
  return apiRequest<FaceProfileResponse>("/api/v1/biometrics/register", {
    method: "POST",
    body: payload,
    token,
  });
}

export function uploadFaceImage(
  token: string,
  payload: {
    face_image_base64: string;
    capture_source: "webcam" | "upload";
  },
): Promise<FaceProfileResponse> {
  return apiRequest<FaceProfileResponse>("/api/v1/biometrics/upload-face", {
    method: "POST",
    body: payload,
    token,
  });
}

// Parking Slots & Bookings
export function fetchParkingSlots(token: string, zoneId?: number): Promise<SlotResponse[]> {
  const qs = zoneId ? `?zone_id=${zoneId}` : "";
  return apiRequest<SlotResponse[]>(`/api/v1/parking/slots${qs}`, { token });
}

export function findParkedCar(token: string, plate?: string): Promise<FindCarResponse> {
  const qs = plate && plate.trim() ? `?plate=${encodeURIComponent(plate.trim())}` : "";
  return apiRequest<FindCarResponse>(`/api/v1/parking/find-car${qs}`, { token });
}

export function updateMyParkedLocation(token: string, slotId: number): Promise<FindCarResponse> {
  return apiRequest<FindCarResponse>("/api/v1/parking/my-location", {
    method: "PUT",
    body: { slot_id: slotId },
    token,
  });
}

export function fetchMyBookings(token: string): Promise<BookingResponse[]> {
  return apiRequest<BookingResponse[]>("/api/v1/bookings/me", { token });
}

export function createBooking(
  token: string,
  payload: {
    vehicle_id: number;
    slot_id: number;
    reserved_start_at: string;
    reserved_end_at: string;
  },
): Promise<BookingResponse> {
  return apiRequest<BookingResponse>("/api/v1/bookings", {
    method: "POST",
    body: payload,
    token,
  });
}

export function cancelBooking(token: string, bookingId: number, reason?: string): Promise<BookingResponse> {
  return apiRequest<BookingResponse>(`/api/v1/bookings/${bookingId}/cancel`, {
    method: "POST",
    body: { reason: reason || "User cancelled from web portal" },
    token,
  });
}

// Sessions, Payments & Refunds
export function fetchMySessions(token: string): Promise<SessionResponse[]> {
  return apiRequest<SessionResponse[]>("/api/v1/sessions/me", { token });
}

export function fetchSessionQuote(token: string, sessionId: number): Promise<SessionQuoteResponse> {
  return apiRequest<SessionQuoteResponse>(`/api/v1/sessions/${sessionId}/quote`, { token });
}

export function createSessionPayment(
  token: string,
  sessionId: number,
  method: "qr_bank" | "mock",
): Promise<PaymentResponse> {
  return apiRequest<PaymentResponse>(`/api/v1/sessions/${sessionId}/payments`, {
    method: "POST",
    body: { method },
    token,
  });
}

export function reissuePaymentQr(token: string, paymentId: number): Promise<PaymentResponse> {
  return apiRequest<PaymentResponse>(`/api/v1/payments/${paymentId}/reissue-qr`, {
    method: "POST",
    token,
  });
}

export function confirmPaymentDemo(token: string, paymentId: number): Promise<PaymentDetailResponse> {
  return apiRequest<PaymentDetailResponse>(`/api/v1/payments/${paymentId}/confirm-demo`, {
    method: "POST",
    token,
  });
}

export function triggerMockPaymentWebhook(payload: {
  provider: string;
  provider_tx_id: string;
  idempotency_key: string;
  payment_code: string;
  amount_vnd: number;
}): Promise<PaymentDetailResponse> {
  return apiRequest<PaymentDetailResponse>(`/api/v1/payments/webhook/${payload.provider}`, {
    method: "POST",
    body: {
      provider_tx_id: payload.provider_tx_id,
      idempotency_key: payload.idempotency_key,
      payment_code: payload.payment_code,
      amount_vnd: payload.amount_vnd,
      status: "success",
    },
  });
}

export function createRefundRequest(
  token: string,
  payload: { payment_id: number; amount_vnd: number; reason: string },
): Promise<RefundResponse> {
  return apiRequest<RefundResponse>("/api/v1/refunds", {
    method: "POST",
    body: payload,
    token,
  });
}

// Operator Gate Operations
export function evaluateWalkInEntry(
  token: string,
  payload: {
    plate_number: string;
    vehicle_type: "car" | "motorbike";
    operator_verified: boolean;
    override_unpaid?: boolean;
    override_reason?: string;
  },
): Promise<WalkInDecisionResponse> {
  return apiRequest<WalkInDecisionResponse>("/api/v1/gates/walk-in/entry", {
    method: "POST",
    body: payload,
    token,
  });
}

export function fetchGateEvents(token: string): Promise<GateEventResponse[]> {
  return apiRequest<GateEventResponse[]>("/api/v1/gates/events", { token });
}

export function fetchGateDevices(token: string): Promise<DeviceResponse[]> {
  return apiRequest<DeviceResponse[]>("/api/v1/gates/devices", { token });
}

export function fetchGateSessions(
  token: string,
  status: "open" | "active" | "paid_waiting_exit" | "exited_unpaid" | "completed" | "all" = "open",
): Promise<SessionResponse[]> {
  return apiRequest<SessionResponse[]>(`/api/v1/gates/sessions?status=${encodeURIComponent(status)}`, { token });
}

export function ingestGateEvent(
  token: string,
  payload: {
    device_id: number;
    device_event_id: string;
    lane_direction: "in" | "out";
    event_type: "barrier_open_commanded" | "vehicle_passed_confirmed" | "access_denied";
    sensor_confirmed: 0 | 1;
    detected_plate?: string;
    session_id?: number;
    slot_id?: number;
  },
): Promise<GateEventResponse> {
  return apiRequest<GateEventResponse>("/api/v1/gates/events", {
    method: "POST",
    body: payload,
    token,
  });
}

export function triggerManualOverride(
  token: string,
  payload: {
    device_id: number;
    lane_direction: "in" | "out";
    action?: "open" | "close";
    reason: string;
    session_id?: number;
  },
): Promise<GateEventResponse> {
  return apiRequest<GateEventResponse>("/api/v1/gates/manual-override", {
    method: "POST",
    body: payload,
    token,
  });
}

export function verifyGateEntry2Cam(
  token: string,
  payload: {
    plate_number: string;
    vehicle_type: "car" | "motorbike";
    entry_face_image_base64?: string | null;
    entry_plate_image_base64?: string | null;
    source_mode: "webcam" | "upload" | "simulator";
    auto_open_barrier?: boolean;
    override_unpaid?: boolean;
    override_reason?: string;
  },
): Promise<GateEntryVerifyResponse> {
  return apiRequest<GateEntryVerifyResponse>("/api/v1/gates/verify-entry", {
    method: "POST",
    body: payload,
    token,
  });
}

export function verifyGateExit2Cam(
  token: string,
  payload: {
    plate_number?: string | null;
    session_id?: number | null;
    exit_face_image_base64?: string | null;
    exit_plate_image_base64?: string | null;
    source_mode: "webcam" | "upload" | "simulator";
    confirm_exit_now?: boolean;
  },
): Promise<GateExitVerifyResponse> {
  return apiRequest<GateExitVerifyResponse>("/api/v1/gates/verify-exit", {
    method: "POST",
    body: payload,
    token,
  });
}

export function correctGatePlate(
  token: string,
  payload: {
    lane_direction: "in" | "out";
    old_plate_number: string;
    corrected_plate_number: string;
    session_id?: number | null;
    reason: string;
  },
): Promise<GatePlateCorrectResponse> {
  return apiRequest<GatePlateCorrectResponse>("/api/v1/gates/correct-plate", {
    method: "POST",
    body: payload,
    token,
  });
}

export function reportGateIncident(
  token: string,
  payload: {
    title: string;
    description: string;
    lane_direction: "in" | "out" | "general";
    severity: "low" | "medium" | "high";
    plate_number?: string | null;
    session_id?: number | null;
  },
): Promise<IncidentResponse> {
  return apiRequest<IncidentResponse>("/api/v1/gates/incidents", {
    method: "POST",
    body: payload,
    token,
  });
}

export function fetchGateIncidents(
  token: string,
  status?: "open" | "resolved" | "all",
): Promise<IncidentResponse[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<IncidentResponse[]>(`/api/v1/gates/incidents${qs}`, { token });
}

export function overrideExitedUnpaidSession(
  token: string,
  sessionId: number,
  reason: string,
): Promise<SessionResponse> {
  return apiRequest<SessionResponse>(`/api/v1/gates/sessions/${sessionId}/exited-unpaid-override`, {
    method: "POST",
    body: { reason },
    token,
  });
}

export function evaluateGateExit(
  token: string,
  payload: {
    plate_number: string;
    face_verified: boolean;
    face_confidence?: number | null;
    override_face?: boolean;
    override_reason?: string | null;
    exit_face_image_base64?: string | null;
    exit_plate_image_base64?: string | null;
  },
): Promise<GateExitEvaluateResponse> {
  return apiRequest<GateExitEvaluateResponse>("/api/v1/gates/exit/evaluate", {
    method: "POST",
    body: payload,
    token,
  });
}

export function fetchMonitorSnapshot(token: string, signal?: AbortSignal): Promise<MonitorSnapshotResponse> {
  return apiRequest<MonitorSnapshotResponse>("/api/v1/gates/monitor-snapshot", { token, signal });
}

// Admin
export function adminListUsers(token: string): Promise<AccountPublic[]> {
  return apiRequest<AccountPublic[]>("/api/v1/admin/users", { token });
}

export function adminCreateOperator(
  token: string,
  payload: { phone: string; password: string; full_name: string; email?: string | null },
): Promise<AccountPublic> {
  return apiRequest<AccountPublic>("/api/v1/admin/operators", {
    method: "POST",
    body: payload,
    token,
  });
}

export function adminUpdateUserStatus(
  token: string,
  accountId: number,
  status: "active" | "locked" | "suspended",
  reason: string,
): Promise<AccountPublic> {
  return apiRequest<AccountPublic>(`/api/v1/admin/users/${accountId}/status`, {
    method: "PATCH",
    body: { status, reason },
    token,
  });
}

export function adminResetPassword(
  token: string,
  accountId: number,
  payload: { new_password: string; reason: string },
): Promise<MessageResponse> {
  return apiRequest<MessageResponse>(`/api/v1/admin/users/${accountId}/reset-password`, {
    method: "POST",
    body: payload,
    token,
  });
}

export function adminListPlateChanges(token: string, status?: string): Promise<PlateChangeResponse[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<PlateChangeResponse[]>(`/api/v1/admin/plate-change-requests${qs}`, { token });
}

export function adminReviewPlateChange(
  token: string,
  requestId: number,
  decision: "approved" | "rejected",
  review_note?: string,
): Promise<PlateChangeResponse> {
  return apiRequest<PlateChangeResponse>(`/api/v1/admin/plate-change-requests/${requestId}/review`, {
    method: "POST",
    body: { decision, review_note },
    token,
  });
}

export function adminClaimWalkInVehicle(
  token: string,
  payload: { vehicle_id: number; target_account_id: number; ownership_verified: boolean; reason: string },
): Promise<VehicleResponse> {
  return apiRequest<VehicleResponse>("/api/v1/admin/vehicles/claim-walkin", {
    method: "POST",
    body: payload,
    token,
  });
}

export function adminCreateZone(
  token: string,
  payload: { code: string; name: string; vehicle_type: "car" | "motorbike"; floor: string },
): Promise<ZoneResponse> {
  return apiRequest<ZoneResponse>("/api/v1/admin/parking/zones", {
    method: "POST",
    body: payload,
    token,
  });
}

export function adminCreateSlot(
  token: string,
  payload: { zone_id: number; code: string; slot_type: "standard" | "ev" | "disabled" | "vip" },
): Promise<SlotResponse> {
  return apiRequest<SlotResponse>("/api/v1/admin/parking/slots", {
    method: "POST",
    body: payload,
    token,
  });
}

export function adminCreatePricing(
  token: string,
  payload: {
    zone_id: number | null;
    vehicle_type: "car" | "motorbike";
    name: string;
    base_minutes: number;
    base_fee_vnd: number;
    extra_unit_minutes: number;
    extra_unit_fee_vnd: number;
    effective_from: string;
  },
): Promise<PricingConfigResponse> {
  return apiRequest<PricingConfigResponse>("/api/v1/admin/pricing", {
    method: "POST",
    body: payload,
    token,
  });
}

export function adminListPayments(token: string): Promise<PaymentResponse[]> {
  return apiRequest<PaymentResponse[]>("/api/v1/admin/payments", { token });
}

export function adminGetPaymentDetail(token: string, paymentId: number): Promise<PaymentDetailResponse> {
  return apiRequest<PaymentDetailResponse>(`/api/v1/admin/payments/${paymentId}`, { token });
}

export function adminReviewRefund(
  token: string,
  refundId: number,
  approve: boolean,
  note?: string,
): Promise<RefundResponse> {
  return apiRequest<RefundResponse>(`/api/v1/admin/refunds/${refundId}/review`, {
    method: "POST",
    body: { approve, note },
    token,
  });
}

export function adminListDevices(token: string): Promise<DeviceResponse[]> {
  return apiRequest<DeviceResponse[]>("/api/v1/admin/devices", { token });
}

export function adminCreateDevice(
  token: string,
  payload: {
    device_code: string;
    name: string;
    device_type: "camera" | "barrier" | "loop_sensor" | "edge_node";
    lane_direction: "in" | "out" | "both" | "none";
  },
): Promise<DeviceResponse> {
  return apiRequest<DeviceResponse>("/api/v1/admin/devices", {
    method: "POST",
    body: payload,
    token,
  });
}

export function adminListCameras(token: string): Promise<CameraResponse[]> {
  return apiRequest<CameraResponse[]>("/api/v1/admin/cameras", { token });
}

export function adminCreateCamera(
  token: string,
  payload: {
    device_id: number;
    stream_url: string;
    resolution: string;
    fps: number;
    ai_enabled: 0 | 1;
    confidence_threshold: number;
  },
): Promise<CameraResponse> {
  return apiRequest<CameraResponse>("/api/v1/admin/cameras", {
    method: "POST",
    body: payload,
    token,
  });
}

export function adminUpdateCamera(
  token: string,
  cameraId: number,
  payload: {
    stream_url?: string;
    resolution?: string;
    fps?: number;
    ai_enabled?: 0 | 1;
    confidence_threshold?: number;
  },
): Promise<CameraResponse> {
  return apiRequest<CameraResponse>(`/api/v1/admin/cameras/${cameraId}`, {
    method: "PATCH",
    body: payload,
    token,
  });
}

export function adminListAuditLogs(token: string): Promise<AuditLogResponse[]> {
  return apiRequest<AuditLogResponse[]>("/api/v1/admin/audit-logs", { token });
}

export function adminListDeletionQueue(token: string): Promise<FileDeletionQueueResponse[]> {
  return apiRequest<FileDeletionQueueResponse[]>("/api/v1/admin/deletion-queue", { token });
}

// Phase 4 Admin Overview, Detailed Users, Incidents, Backup & CSV/ZIP Report Export
export type AdminExportKind =
  | "users"
  | "sessions"
  | "payments"
  | "bookings"
  | "gate-events"
  | "audit-logs"
  | "incidents"
  | "all.zip";

export function adminGetOverview(token: string): Promise<AdminOverviewResponse> {
  return apiRequest<AdminOverviewResponse>("/api/v1/admin/overview", { token });
}

export function adminListUsersDetailed(token: string): Promise<AdminDetailedUserResponse[]> {
  return apiRequest<AdminDetailedUserResponse[]>("/api/v1/admin/users-detailed", { token });
}

export function adminListBookings(token: string): Promise<AdminBookingItemResponse[]> {
  return apiRequest<AdminBookingItemResponse[]>("/api/v1/admin/bookings", { token });
}

export function adminUpdateSlotStatus(
  token: string,
  slotId: number,
  status: "available" | "blocked" | "maintenance",
  reason: string,
): Promise<SlotResponse> {
  return apiRequest<SlotResponse>(`/api/v1/admin/parking/slots/${slotId}/status`, {
    method: "PATCH",
    body: { status, reason },
    token,
  });
}

export function adminListIncidents(
  token: string,
  status?: "open" | "resolved" | "all",
): Promise<IncidentResponse[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<IncidentResponse[]>(`/api/v1/admin/incidents${qs}`, { token });
}

export function adminResolveIncident(
  token: string,
  incidentCode: string,
  resolution_note: string,
): Promise<IncidentResponse> {
  return apiRequest<IncidentResponse>(`/api/v1/admin/incidents/${encodeURIComponent(incidentCode)}/resolve`, {
    method: "PATCH",
    body: { resolution_note },
    token,
  });
}

export function adminTriggerSqliteBackup(token: string): Promise<SqliteBackupResponse> {
  return apiRequest<SqliteBackupResponse>("/api/v1/admin/backup", {
    method: "POST",
    token,
  });
}

export function adminListSqliteBackups(token: string): Promise<SqliteBackupResponse[]> {
  return apiRequest<SqliteBackupResponse[]>("/api/v1/admin/backups", { token });
}

export async function adminDownloadReport(token: string, kind: AdminExportKind): Promise<string> {
  const path = kind === "all.zip" ? "/api/v1/admin/exports/all.zip" : `/api/v1/admin/exports/${kind}.csv`;
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
  if (!response.ok) {
    let detail = `Không thể tải báo cáo (HTTP ${response.status}).`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) detail = payload.detail;
    } catch {
      // ignore parse error
    }
    throw new ApiError(response.status, `HTTP_${response.status}`, detail);
  }

  const blob = await response.blob();
  const cd = response.headers.get("Content-Disposition") ?? "";
  const match = cd.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] ?? (kind === "all.zip" ? "smart_parking_reports.zip" : `smart_parking_${kind}.csv`);

  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
  return filename;
}

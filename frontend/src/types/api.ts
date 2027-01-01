export type RoleCode = "user" | "operator" | "admin";

export interface AccountPublic {
  id: number;
  phone: string;
  email: string | null;
  role: RoleCode | string;
  status: string;
  last_login_at: string | null;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  account: AccountPublic;
}

export interface CompleteRegisterResponse extends TokenResponse {
  vehicle: VehicleResponse;
  face_profile: FaceProfileResponse;
}

export interface MessageResponse {
  message: string;
}

export interface ProfileResponse {
  id: number;
  account_id: number;
  full_name: string;
  address: string | null;
  avatar_path: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationResponse {
  id: number;
  account_id: number;
  channel: string;
  category: string;
  title: string;
  message: string;
  reference_type: string | null;
  reference_id: string | null;
  is_read: number;
  read_at: string | null;
  created_at: string;
}

export interface AuditLogResponse {
  id: number;
  actor_account_id: number | null;
  actor_role: string;
  action: string;
  entity_type: string;
  entity_id: string;
  before_json: string | null;
  after_json: string | null;
  reason: string | null;
  ip_address: string | null;
  created_at: string;
}

export interface VehicleResponse {
  id: number;
  account_id: number | null;
  plate_number: string;
  vehicle_type: "car" | "motorbike" | string;
  brand: string | null;
  model: string | null;
  color: string | null;
  is_active: number;
  created_at: string;
  updated_at: string;
}

export interface PlateChangeResponse {
  id: number;
  vehicle_id: number;
  requested_by_account_id: number;
  old_plate_number: string;
  old_vehicle_type: string;
  new_plate_number: string;
  new_vehicle_type: string;
  reason: string;
  evidence_image_path: string | null;
  status: string;
  reviewed_by_account_id: number | null;
  review_note: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface ZoneSummaryResponse {
  zone_id: number;
  code: string;
  name: string;
  vehicle_type: string;
  floor: string;
  total_slots: number;
  available_slots: number;
  occupied_slots: number;
  reserved_slots: number;
  blocked_slots: number;
}

export interface ZoneResponse {
  id: number;
  code: string;
  name: string;
  vehicle_type: string;
  floor: string;
  description: string | null;
  is_active: number;
  created_at: string;
}

export interface SlotResponse {
  id: number;
  zone_id: number;
  code: string;
  slot_type: string;
  status: "available" | "occupied" | "reserved" | "blocked" | "maintenance" | string;
  is_active: number;
  created_at: string;
}

export interface PricingConfigResponse {
  id: number;
  zone_id: number | null;
  vehicle_type: string;
  name: string;
  base_minutes: number;
  base_fee_vnd: number;
  extra_unit_minutes: number;
  extra_unit_fee_vnd: number;
  grace_period_minutes: number;
  minimum_fee_vnd: number | null;
  daily_max_fee_vnd: number | null;
  overnight_fee_vnd: number | null;
  effective_from: string;
  effective_to: string | null;
  is_active: number;
  created_at: string;
}

export interface BookingResponse {
  id: number;
  booking_code: string;
  account_id: number;
  vehicle_id: number;
  slot_id: number;
  reserved_start_at: string;
  reserved_end_at: string;
  grace_expires_at: string;
  status: string;
  cancelled_at: string | null;
  cancel_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface WalkInDecisionResponse {
  allowed: boolean;
  vehicle_id: number;
  account_id: number | null;
  is_walkin_guest: boolean;
  allocated_slot_id: number;
  allocated_slot_code: string;
  pricing_config_id: number;
  message: string;
}

export interface SessionResponse {
  id: number;
  session_code: string;
  vehicle_id: number;
  account_id: number | null;
  booking_id: number | null;
  slot_id: number;
  slot_code?: string | null;
  zone_code?: string | null;
  zone_name?: string | null;
  floor?: string | null;
  pricing_config_id: number;
  snapshot_pricing_name: string;
  snapshot_base_minutes: number;
  snapshot_base_fee_vnd: number;
  snapshot_extra_unit_minutes: number;
  snapshot_extra_unit_fee_vnd: number;
  entry_plate_number: string;
  check_in_at: string;
  check_out_at: string | null;
  estimated_fee_vnd: number;
  final_fee_vnd: number | null;
  ticket_type?: "single" | "monthly" | string;
  duration_minutes?: number | null;
  total_fee_vnd?: number | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface SessionQuoteResponse {
  session_id: number;
  session_code: string;
  status: string;
  check_in_at: string;
  quoted_at: string;
  estimated_fee_vnd: number;
  final_fee_vnd: number | null;
  paid_sum_vnd: number;
  remaining_vnd: number;
}

export interface PaymentResponse {
  id: number;
  payment_code: string;
  session_id: number;
  account_id: number | null;
  amount_vnd: number;
  method: string;
  qr_payload: string | null;
  qr_image_url?: string | null;
  transfer_content?: string | null;
  transfer_description?: string | null;
  amount_locked?: boolean;
  session_code?: string | null;
  plate_number?: string | null;
  bank_code?: string | null;
  bank_account_number?: string | null;
  bank_account_name?: string | null;
  status: string;
  paid_at: string | null;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaymentTransactionResponse {
  id: number;
  payment_id: number;
  provider: string;
  provider_tx_id: string | null;
  idempotency_key: string;
  amount_vnd: number;
  tx_type: string;
  status: string;
  created_at: string;
}

export interface RefundResponse {
  id: number;
  refund_code: string;
  payment_id: number;
  requested_by_account_id: number;
  approved_by_account_id: number | null;
  amount_vnd: number;
  reason: string;
  status: string;
  processed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaymentDetailResponse {
  payment: PaymentResponse;
  transactions: PaymentTransactionResponse[];
  refunds: RefundResponse[];
  idempotent_replay: boolean;
  session_status?: string | null;
  barrier_command_enqueued?: boolean;
  barrier_command_id?: string | null;
}

export interface FindCarResponse {
  found: boolean;
  plate_number: string;
  session_id?: number | null;
  session_code?: string | null;
  session_status?: string | null;
  check_in_at?: string | null;
  estimated_fee_vnd?: number | null;
  slot_id?: number | null;
  slot_code?: string | null;
  zone_id?: number | null;
  zone_code?: string | null;
  zone_name?: string | null;
  floor?: string | null;
  vehicle_type?: string | null;
  message: string;
}

export interface DeviceResponse {
  id: number;
  device_code: string;
  name: string;
  device_type: string;
  zone_id: number | null;
  lane_direction: string;
  mqtt_topic: string | null;
  status: string;
  last_heartbeat_at: string | null;
  firmware_version: string | null;
  created_at: string;
  updated_at: string;
}

export interface CameraResponse {
  id: number;
  device_id: number;
  stream_url: string;
  resolution: string;
  fps: number;
  ai_enabled: number;
  confidence_threshold: number;
  created_at: string;
  updated_at: string;
}

export interface GateEventResponse {
  id: number;
  device_id: number;
  device_event_id: string;
  session_id: number | null;
  operator_account_id: number | null;
  lane_direction: string;
  event_type: string;
  detected_plate: string | null;
  ai_confidence: number | null;
  snapshot_image_path: string | null;
  sensor_confirmed: number;
  payload_json?: string | null;
  occurred_at: string;
  created_at: string;
}

export interface GateEntryVerifyResponse {
  allowed: boolean;
  session_id: number;
  session_code: string;
  plate_number: string;
  vehicle_type: string;
  slot_id: number;
  slot_code: string;
  zone_name: string | null;
  floor: string | null;
  check_in_at: string;
  ticket_type: "single" | "monthly" | string;
  is_walkin_guest: boolean;
  face_match_status: string;
  face_confidence: number;
  plate_confidence: number;
  entry_face_url: string | null;
  entry_plate_url: string | null;
  barrier_command_enqueued: boolean;
  barrier_command_id: string | null;
  message: string;
}

export interface GateExitVerifyResponse {
  session_id: number;
  session_code: string;
  session_status: string;
  entry_plate_number: string;
  exit_plate_number: string;
  plate_matched: boolean;
  face_matched: boolean;
  face_similarity: number;
  slot_code: string | null;
  ticket_type: "single" | "monthly" | string;
  check_in_at: string;
  check_out_at: string | null;
  duration_minutes: number;
  total_fee_vnd: number;
  paid_sum_vnd: number;
  remaining_vnd: number;
  payment_required: boolean;
  auto_barrier_opened: boolean;
  barrier_command_id: string | null;
  entry_face_url: string | null;
  entry_plate_url: string | null;
  exit_face_url: string | null;
  exit_plate_url: string | null;
  payment_id: number | null;
  payment_code: string | null;
  transfer_description: string | null;
  qr_image_url: string | null;
  qr_payload: string | null;
  bank_code: string | null;
  bank_account_number: string | null;
  bank_account_name: string | null;
  message: string;
}

export interface GatePlateCorrectResponse {
  lane_direction: string;
  old_plate_number: string;
  corrected_plate_number: string;
  session_id: number | null;
  matched_open_session_id: number | null;
  matched_vehicle_id: number | null;
  message: string;
}

export interface IncidentResponse {
  incident_code: string;
  title: string;
  description: string;
  lane_direction: string;
  severity: "low" | "medium" | "high" | string;
  plate_number: string | null;
  session_id: number | null;
  status: "open" | "resolved" | string;
  reported_by_account_id: number | null;
  reported_by_role: string;
  reported_at: string;
  resolved_by_account_id: number | null;
  resolution_note: string | null;
  resolved_at: string | null;
}

export interface FaceConsentResponse {
  id: number;
  account_id: number;
  face_profile_id: number | null;
  consent_version: string;
  action: string;
  purpose: string;
  consented_at: string;
  expires_at: string | null;
  created_at: string;
}

export interface FaceProfileResponse {
  id: number;
  account_id: number;
  embedding_file_path: string | null;
  embedding_sha256: string | null;
  encryption_key_id: string | null;
  embedding_model_version: string;
  sample_image_path: string | null;
  status: string;
  embedding_deleted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FaceStatusResponse {
  has_active_consent: boolean;
  latest_consent: FaceConsentResponse | null;
  profile: FaceProfileResponse | null;
}

export interface FileDeletionQueueResponse {
  id: number;
  entity_type: string;
  entity_id: number;
  file_path: string;
  reason: string;
  status: string;
  retry_count: number;
  max_retries: number;
  next_retry_at: string;
  last_error: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdminRecentSessionItem {
  id: number;
  session_code: string;
  entry_plate_number: string;
  slot_code: string | null;
  zone_name: string | null;
  ticket_type: "single" | "monthly" | string;
  status: string;
  check_in_at: string;
  check_out_at: string | null;
  duration_minutes: number;
  total_fee_vnd: number;
  entry_face_url: string | null;
  entry_plate_url: string | null;
  exit_face_url: string | null;
  exit_plate_url: string | null;
}

export interface AdminOverviewResponse {
  active_sessions_count: number;
  total_slots: number;
  available_slots: number;
  occupied_slots: number;
  reserved_slots: number;
  blocked_slots: number;
  occupancy_rate_pct: number;
  today_revenue_vnd: number;
  month_revenue_vnd: number;
  total_paid_revenue_vnd: number;
  total_payments_count: number;
  total_users_count: number;
  pending_plate_changes_count: number;
  open_incidents_count: number;
  failed_deletions_count: number;
  recent_sessions: AdminRecentSessionItem[];
}

export interface AdminDetailedUserResponse {
  id: number;
  phone: string;
  email: string | null;
  full_name: string;
  address: string | null;
  role: RoleCode | string;
  status: string;
  vehicle_id: number | null;
  vehicle_plate: string | null;
  vehicle_type: string | null;
  face_verified: boolean;
  face_status: string;
  last_login_at: string | null;
  created_at: string;
}

export interface AdminBookingItemResponse {
  id: number;
  booking_code: string;
  account_id: number;
  vehicle_id: number;
  plate_number: string | null;
  slot_id: number;
  slot_code: string | null;
  reserved_start_at: string;
  reserved_end_at: string;
  grace_expires_at: string;
  status: string;
  cancel_reason: string | null;
  created_at: string;
}

export interface SqliteBackupResponse {
  filename: string;
  size_bytes: number;
  integrity_ok: boolean;
  created_at: string;
}

export interface GateExitEvaluateResponse {
  decision: "ALLOW_EXIT_PREPAID" | "REQUIRE_PAYMENT" | "DENY_FACE_MISMATCH";
  session_id: number;
  session_code: string;
  plate_number: string;
  slot_code?: string | null;
  ticket_type: "single" | "monthly" | string;
  check_in_at: string;
  check_out_preview_at: string;
  duration_minutes: number;
  total_fee_vnd: number;
  paid_sum_vnd: number;
  remaining_vnd: number;
  prepaid_within_15m: boolean;
  face_verified: boolean;
  face_confidence?: number | null;
  barrier_opened: boolean;
  barrier_command_id?: string | null;
  payment?: PaymentResponse | null;
  entry_face_url?: string | null;
  entry_plate_url?: string | null;
  exit_face_url?: string | null;
  exit_plate_url?: string | null;
  kiosk_status: string;
  message: string;
}

export interface PublicGateKioskResponse {
  status: "idle" | "waiting_payment" | "paid_open" | "face_warning";
  plate_number?: string | null;
  check_in_at?: string | null;
  check_out_at?: string | null;
  amount_vnd: number;
  payment_id?: number | null;
  payment_code?: string | null;
  transfer_content?: string | null;
  qr_image_url?: string | null;
  qr_payload?: string | null;
  bank_code?: string | null;
  bank_account_number?: string | null;
  bank_account_name?: string | null;
  total_slots: number;
  available_slots: number;
  message: string;
  updated_at?: string | null;
}

export interface MonitorSnapshotResponse {
  zones: Array<{
    zone_id: number;
    code: string;
    name: string;
    vehicle_type: string;
    floor: string;
    total_slots: number;
    available_slots: number;
    occupied_slots: number;
    reserved_slots: number;
    blocked_slots: number;
  }>;
  slots: SlotResponse[];
  open_sessions: SessionResponse[];
  recent_events: Array<{
    id: number;
    lane_direction: string;
    event_type: string;
    detected_plate: string | null;
    sensor_confirmed: number;
    session_id: number | null;
    occurred_at: string;
  }>;
  kiosk: PublicGateKioskResponse;
  latest_entry?: {
    session_id: number;
    plate_number: string;
    slot_code: string | null;
    check_in_at: string;
    entry_face_url: string | null;
    entry_plate_url: string | null;
  } | null;
  latest_exit?: {
    session_id: number;
    plate_number: string;
    amount_vnd: number;
    kiosk_status: string;
    face_verified: boolean | null;
    face_confidence: number | null;
    entry_face_url: string | null;
    entry_plate_url: string | null;
    exit_face_url: string | null;
    exit_plate_url: string | null;
  } | null;
  face_alert?: {
    session_id: number;
    plate_number: string;
    message: string;
    updated_at: string | null;
  } | null;
  server_time: string;
}

export interface ChatHistoryItem {
  role: "user" | "assistant";
  content: string;
}

export interface ChatAction {
  label: string;
  route: string;
}

export interface GuestChatRequest {
  message: string;
  history: ChatHistoryItem[];
}

export interface GuestChatResponse {
  reply: string;
  mode: "groq" | "gemini" | "offline";
  actions: ChatAction[];
  suggestions: string[];
}

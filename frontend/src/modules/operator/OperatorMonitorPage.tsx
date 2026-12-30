import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Bike,
  CarFront,
  CheckCircle2,
  ClipboardList,
  Edit3,
  ExternalLink,
  LogOut,
  Map,
  RefreshCw,
  ScanFace,
  Settings2,
  ShieldAlert,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  ApiError,
  correctGatePlate,
  evaluateGateExit,
  fetchGateDevices,
  fetchMonitorSnapshot,
  ingestGateEvent,
  triggerManualOverride,
  verifyGateEntry2Cam,
} from "../../api/client";
import {
  buildSimulatorFrameDataUrl,
  CameraCaptureCard,
  type CameraInputMode,
} from "../../components/CameraCaptureCard";
import { DetailModal } from "../../components/DetailModal";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import { useToast } from "../../context/ToastContext";
import { useAutoPolling } from "../../hooks/useAutoPolling";
import type {
  DeviceResponse,
  GateExitEvaluateResponse,
  MonitorSnapshotResponse,
  SlotResponse,
} from "../../types/api";
import { formatDateTime, formatVnd, getRoleLabel, getSlotStatusMeta, getTicketTypeLabel } from "../../utils/labels";
import {
  formatPlateForSpeech,
  formatSlotForSpeech,
  isSpeechEnabled,
  setSpeechEnabled,
  speakVietnamese,
} from "../../utils/speech";

function getKioskStatusLabel(status: string | undefined): { label: string; tone: "ok" | "warn" | "error" | "info" | "neutral" } {
  switch (status) {
    case "waiting_payment":
      return { label: "Đang chờ quét QR", tone: "warn" };
    case "paid_open":
      return { label: "Đã thanh toán — Mở barie", tone: "ok" };
    case "face_warning":
      return { label: "Cảnh báo sai khuôn mặt", tone: "error" };
    default:
      return { label: "Cổng ra sẵn sàng", tone: "neutral" };
  }
}

function getSlotMiniClass(status: string): string {
  if (status === "available") return "mini-slot--available";
  if (status === "reserved") return "mini-slot--reserved";
  if (status === "occupied") return "mini-slot--occupied";
  return "mini-slot--blocked";
}

export function OperatorMonitorPage() {
  const { token, account, logout } = useAuth();
  const { navigate } = useRouter();
  const toast = useToast();

  const [snapshot, setSnapshot] = useState<MonitorSnapshotResponse | null>(null);
  const [devices, setDevices] = useState<DeviceResponse[]>([]);
  const [speechOn, setSpeechOn] = useState<boolean>(() => isSpeechEnabled());
  const [syncing, setSyncing] = useState(false);

  // 4 Live Camera Feeds (Way A: simulator / webcam / upload)
  const [cam1Mode, setCam1Mode] = useState<CameraInputMode>("simulator");
  const [cam2Mode, setCam2Mode] = useState<CameraInputMode>("simulator");
  const [cam3Mode, setCam3Mode] = useState<CameraInputMode>("simulator");
  const [cam4Mode, setCam4Mode] = useState<CameraInputMode>("simulator");

  const [camEntryFace, setCamEntryFace] = useState<string | null>(null);
  const [camEntryPlate, setCamEntryPlate] = useState<string | null>(null);
  const [camExitFace, setCamExitFace] = useState<string | null>(null);
  const [camExitPlate, setCamExitPlate] = useState<string | null>(null);

  // Quick Entry State
  const [entryPlate, setEntryPlate] = useState("51A-123.45");
  const [entryVehicleType, setEntryVehicleType] = useState<"car" | "motorbike">("car");
  const [entryBusy, setEntryBusy] = useState(false);

  // Quick Exit Evaluation State
  const [selectedExitPlate, setSelectedExitPlate] = useState<string>("");
  const [exitBusy, setExitBusy] = useState(false);
  const [exitPassBusy, setExitPassBusy] = useState(false);
  const [lastExitEval, setLastExitEval] = useState<GateExitEvaluateResponse | null>(null);

  // Manual face override modal/inline
  const [overrideReason, setOverrideReason] = useState("Nhân viên xác nhận đúng chủ xe tại cổng ra");

  // Modals for daily simplicity
  const [selectedSlotModal, setSelectedSlotModal] = useState<SlotResponse | null>(null);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [ovrLane, setOvrLane] = useState<"in" | "out">("out");
  const [ovrAction, setOvrAction] = useState<"open" | "close">("open");
  const [ovrReason, setOvrReason] = useState("");
  const [fixLane, setFixLane] = useState<"in" | "out">("out");
  const [fixOldPlate, setFixOldPlate] = useState("");
  const [fixNewPlate, setFixNewPlate] = useState("");
  const [fixReason, setFixReason] = useState("");

  const loadSnapshot = useCallback(
    async (silent = false, signal?: AbortSignal) => {
      if (!token) return;
      if (!silent) setSyncing(true);
      try {
        const res = await fetchMonitorSnapshot(token, signal);
        setSnapshot(res);
      } catch (err) {
        if (!silent && (err as Error).name !== "AbortError") {
          toast.error(err instanceof ApiError ? err.detail : "Không thể tải dữ liệu trạm giám sát.");
        }
      } finally {
        if (!silent) setSyncing(false);
      }
    },
    [token, toast],
  );

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    void loadSnapshot(false, controller.signal);
    void fetchGateDevices(token)
      .then((list) => setDevices(list))
      .catch(() => undefined);
    return () => controller.abort();
  }, [token, loadSnapshot]);

  useAutoPolling(() => loadSnapshot(true), 5000, Boolean(token));

  const openSessions = snapshot?.open_sessions ?? [];
  const slots = snapshot?.slots ?? [];
  const kiosk = snapshot?.kiosk ?? null;

  useEffect(() => {
    if (openSessions.length > 0 && !openSessions.some((s) => s.entry_plate_number === selectedExitPlate)) {
      setSelectedExitPlate(openSessions[0].entry_plate_number);
    } else if (openSessions.length === 0) {
      setSelectedExitPlate("");
    }
  }, [openSessions, selectedExitPlate]);

  useEffect(() => {
    if (!kiosk || !speechOn) return;
    const plate = formatPlateForSpeech(kiosk.plate_number);
    if (kiosk.status === "face_warning") {
      speakVietnamese(
        `Cảnh báo khuôn mặt xe ${plate} không khớp.`,
        `mon-warn-${kiosk.plate_number ?? ""}-${kiosk.updated_at ?? ""}`,
      );
    } else if (kiosk.status === "paid_open") {
      speakVietnamese(
        `Xe ${plate} đã thanh toán, đang mở cổng ra.`,
        `mon-paid-${kiosk.plate_number ?? ""}-${kiosk.updated_at ?? ""}`,
      );
    }
  }, [kiosk, speechOn]);

  const toggleSpeech = () => {
    const next = !speechOn;
    setSpeechOn(next);
    setSpeechEnabled(next);
    toast.info(next ? "Đã bật thông báo giọng nói." : "Đã tắt thông báo giọng nói.");
  };

  const exitSensorDevice = useMemo(
    () =>
      devices.find((d) => d.device_type === "loop_sensor" && (d.lane_direction === "out" || d.lane_direction === "both")) ??
      devices.find((d) => d.lane_direction === "out") ??
      devices[0] ??
      null,
    [devices],
  );

  const entryBarrier = useMemo(
    () =>
      devices.find((d) => d.device_type === "barrier" && (d.lane_direction === "in" || d.lane_direction === "both")) ??
      devices[0] ??
      null,
    [devices],
  );

  const exitBarrier = useMemo(
    () =>
      devices.find((d) => d.device_type === "barrier" && (d.lane_direction === "out" || d.lane_direction === "both")) ??
      devices[0] ??
      null,
    [devices],
  );

  // Quick 1-click Entry: verifies face & plate -> creates session -> opens entry barrier -> occupies slot
  const handleQuickEntry = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    const cleanPlate = entryPlate.trim().toUpperCase();
    if (cleanPlate.length < 4) {
      toast.error("Vui lòng nhập biển số xe hợp lệ (ít nhất 4 ký tự).");
      return;
    }

    setEntryBusy(true);
    try {
      const faceImg =
        camEntryFace ??
        buildSimulatorFrameDataUrl({ camCode: "CAM 1", laneLabel: "MẶT VÀO", kind: "face", plateHint: cleanPlate });
      const plateImg =
        camEntryPlate ??
        buildSimulatorFrameDataUrl({ camCode: "CAM 2", laneLabel: "BIỂN SỐ VÀO", kind: "plate", plateHint: cleanPlate });

      setCamEntryFace(faceImg);
      setCamEntryPlate(plateImg);

      const res = await verifyGateEntry2Cam(token, {
        plate_number: cleanPlate,
        vehicle_type: entryVehicleType,
        entry_face_image_base64: faceImg,
        entry_plate_image_base64: plateImg,
        source_mode: cam1Mode,
        auto_open_barrier: true,
      });

      toast.success(`Xe ${res.plate_number} vào ô ${res.slot_code} — Barie vào đã mở.`);
      if (speechOn) {
        const plate = formatPlateForSpeech(res.plate_number);
        const slot = formatSlotForSpeech(res.slot_code);
        speakVietnamese(`Mời xe ${plate} vào vị trí ${slot}.`);
      }
      await loadSnapshot(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể cho xe vào bãi.");
    } finally {
      setEntryBusy(false);
    }
  };

  // Quick Exit Evaluation: calls /gates/exit/evaluate (triggers Kiosk QR or auto-opens barrier if prepaid <=15m)
  const handleEvaluateExit = async (faceVerified: boolean, overrideFace = false) => {
    if (!token) return;
    const targetPlate = (selectedExitPlate || kiosk?.plate_number || "").trim().toUpperCase();
    if (!targetPlate) {
      toast.warning("Hiện không có xe nào đang gửi để kiểm tra ra.");
      return;
    }

    setExitBusy(true);
    try {
      const faceImg =
        camExitFace ??
        buildSimulatorFrameDataUrl({ camCode: "CAM 3", laneLabel: "MẶT RA", kind: "face", plateHint: targetPlate });
      const plateImg =
        camExitPlate ??
        buildSimulatorFrameDataUrl({ camCode: "CAM 4", laneLabel: "BIỂN SỐ RA", kind: "plate", plateHint: targetPlate });

      setCamExitFace(faceImg);
      setCamExitPlate(plateImg);

      const res = await evaluateGateExit(token, {
        plate_number: targetPlate,
        face_verified: faceVerified,
        face_confidence: faceVerified ? 0.96 : 0.34,
        override_face: overrideFace,
        override_reason: overrideFace ? overrideReason : undefined,
        exit_face_image_base64: faceImg,
        exit_plate_image_base64: plateImg,
      });
      setLastExitEval(res);

      if (res.decision === "ALLOW_EXIT_PREPAID") {
        toast.success(res.message);
        if (speechOn) {
          const plate = formatPlateForSpeech(res.plate_number);
          speakVietnamese(`Xe ${plate} hợp lệ, đang mở cổng ra.`);
        }
      } else if (res.decision === "REQUIRE_PAYMENT") {
        toast.info(res.message);
        if (speechOn) {
          const plate = formatPlateForSpeech(res.plate_number);
          speakVietnamese(`Xe ${plate} cần thanh toán ${res.remaining_vnd} đồng trên màn hình.`);
        }
      } else {
        toast.warning(res.message);
        if (speechOn) {
          const plate = formatPlateForSpeech(res.plate_number);
          speakVietnamese(`Cảnh báo khuôn mặt xe ${plate} không khớp.`);
        }
      }

      await loadSnapshot(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể kiểm tra xe ra.");
    } finally {
      setExitBusy(false);
    }
  };

  // Confirm physical vehicle passage past exit sensor -> frees slot to Green & resets Kiosk to idle
  const handleConfirmVehicleExited = async () => {
    if (!token || !exitSensorDevice) {
      toast.error("Chưa tìm thấy cảm biến làn ra để xác nhận.");
      return;
    }
    const targetSessionId =
      snapshot?.latest_exit?.session_id ??
      lastExitEval?.session_id ??
      openSessions.find((s) => s.entry_plate_number === selectedExitPlate)?.id ??
      openSessions[0]?.id;

    if (!targetSessionId) {
      toast.warning("Không có phiên gửi nào đang chờ xác nhận qua cổng ra.");
      return;
    }

    setExitPassBusy(true);
    try {
      await ingestGateEvent(token, {
        device_id: exitSensorDevice.id,
        device_event_id: `MON-EXIT-${Date.now()}-${Math.random().toString(16).slice(2, 6).toUpperCase()}`,
        lane_direction: "out",
        event_type: "vehicle_passed_confirmed",
        sensor_confirmed: 1,
        session_id: targetSessionId,
      });
      setLastExitEval(null);
      toast.success("Đã xác nhận xe rời bãi — Ô đỗ đã trống và cổng ra trở về trạng thái sẵn sàng.");
      await loadSnapshot(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể xác nhận xe đã qua cổng ra.");
    } finally {
      setExitPassBusy(false);
    }
  };

  const handleEmergencyBarrier = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    const dev = ovrLane === "in" ? entryBarrier : exitBarrier;
    if (!dev) {
      toast.error("Chưa có thiết bị barie phù hợp.");
      return;
    }
    try {
      await triggerManualOverride(token, {
        device_id: dev.id,
        lane_direction: ovrLane,
        action: ovrAction,
        reason: ovrReason.trim() || "Điều khiển barie trực tiếp từ trạm giám sát",
        session_id: snapshot?.latest_exit?.session_id ?? lastExitEval?.session_id ?? undefined,
      });
      toast.success(`Đã gửi lệnh ${ovrAction === "open" ? "mở" : "đóng"} barie ${ovrLane === "in" ? "làn vào" : "làn ra"}.`);
      setOvrReason("");
      setAdvancedOpen(false);
      await loadSnapshot(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể gửi lệnh barie.");
    }
  };

  const handleFixPlate = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    try {
      const targetSession =
        openSessions.find((s) => s.entry_plate_number === selectedExitPlate) ??
        openSessions[0] ??
        null;
      const res = await correctGatePlate(token, {
        lane_direction: fixLane,
        old_plate_number: fixOldPlate || targetSession?.entry_plate_number || "00A-000.00",
        corrected_plate_number: fixNewPlate,
        session_id: targetSession?.id,
        reason: fixReason.trim() || "Nhân viên hiệu chỉnh biển số tại cổng",
      });
      toast.success(res.message);
      setFixOldPlate("");
      setFixNewPlate("");
      setFixReason("");
      setAdvancedOpen(false);
      await loadSnapshot(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể sửa biển số.");
    }
  };

  const handleQuickOpenBarrier = async () => {
    if (!token) return;
    const dev = exitBarrier ?? entryBarrier;
    if (!dev) {
      toast.error("Chưa có thiết bị barie.");
      return;
    }
    try {
      await triggerManualOverride(token, {
        device_id: dev.id,
        lane_direction: exitBarrier ? "out" : "in",
        action: "open",
        reason: "Nhân viên bấm Mở barie trực tiếp",
        session_id: snapshot?.latest_exit?.session_id ?? lastExitEval?.session_id ?? undefined,
      });
      toast.success("Đã gửi lệnh mở barie.");
      await loadSnapshot(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Không thể mở barie.");
    }
  };

  const openKioskTab = () => {
    window.open(`${window.location.origin}/#/gate-qr`, "_blank", "noopener,noreferrer");
  };

  const selectedSlotSession = selectedSlotModal
    ? openSessions.find((s) => s.slot_id === selectedSlotModal.id) ?? null
    : null;

  // Derive top-row 4 snapshot frames + comparison metadata
  const latestEntry = snapshot?.latest_entry ?? null;
  const latestExit = snapshot?.latest_exit ?? null;
  const snapEntryFace = latestExit?.entry_face_url ?? latestEntry?.entry_face_url ?? camEntryFace;
  const snapEntryPlate = latestExit?.entry_plate_url ?? latestEntry?.entry_plate_url ?? camEntryPlate;
  const snapExitFace = lastExitEval?.exit_face_url ?? latestExit?.exit_face_url ?? camExitFace;
  const snapExitPlate = lastExitEval?.exit_plate_url ?? latestExit?.exit_plate_url ?? camExitPlate;

  const displayEntryPlate = latestExit?.plate_number ?? latestEntry?.plate_number ?? "—";
  const displayExitPlate = lastExitEval?.plate_number ?? kiosk?.plate_number ?? selectedExitPlate ?? "—";
  const displayAmount = kiosk?.amount_vnd ?? lastExitEval?.remaining_vnd ?? 0;
  const faceWarningActive = kiosk?.status === "face_warning" || snapshot?.face_alert != null;
  const kioskMeta = getKioskStatusLabel(kiosk?.status);

  return (
    <div className="monitor-shell" data-area="operator">
      {/* LEFT CONTROL PANEL (~24% width) */}
      <aside className="monitor-sidebar">
        <div className="monitor-brand-row">
          <div>
            <strong>TRẠM GIÁM SÁT</strong>
            <span>{account ? getRoleLabel(account.role) : "Nhân viên"} · 5s</span>
          </div>
          <div className="monitor-brand-actions">
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              title="Mở màn hình QR cổng ra"
              onClick={openKioskTab}
            >
              <ExternalLink size={14} />
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              title="Làm mới ngay"
              onClick={() => void loadSnapshot(false)}
            >
              <RefreshCw size={14} className={syncing ? "spinner" : ""} />
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              title={speechOn ? "Tắt loa" : "Bật loa"}
              onClick={toggleSpeech}
            >
              {speechOn ? <Volume2 size={14} /> : <VolumeX size={14} />}
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              title="Đăng xuất"
              onClick={() => {
                void logout();
                navigate("/");
              }}
            >
              <LogOut size={14} />
            </button>
          </div>
        </div>

        {/* Highlight Info Card */}
        <section className={`monitor-card ${faceWarningActive ? "monitor-card--alert" : ""}`}>
          <div className="monitor-card__top">
            <span className="monitor-label">TIỀN THU</span>
            <StatusBadge tone={kioskMeta.tone}>{kioskMeta.label}</StatusBadge>
          </div>
          <div className="monitor-amount mono">{formatVnd(displayAmount)}</div>

          <div className="monitor-plate-pair">
            <div>
              <span>Biển số vào</span>
              <strong className="mono">{displayEntryPlate}</strong>
            </div>
            <div>
              <span>Biển số ra</span>
              <strong className="mono">{displayExitPlate}</strong>
            </div>
          </div>

          <div className="monitor-face-row">
            <ScanFace size={16} />
            {faceWarningActive ? (
              <span style={{ color: "#fca5a5", fontWeight: 700 }}>Cảnh báo: Khuôn mặt không khớp</span>
            ) : kiosk?.status === "idle" ? (
              <span className="muted">Khuôn mặt: Chờ xe qua</span>
            ) : (
              <span style={{ color: "#4ade80", fontWeight: 700 }}>Khuôn mặt: Khớp</span>
            )}
          </div>

          {faceWarningActive && (
            <div className="monitor-override-box">
              <input
                className="input input--sm"
                value={overrideReason}
                onChange={(e) => setOverrideReason(e.target.value)}
                placeholder="Lý do xác nhận thủ công"
              />
              <button
                type="button"
                className="btn btn--sm btn--ok"
                disabled={exitBusy}
                onClick={() => void handleEvaluateExit(false, true)}
              >
                <CheckCircle2 size={14} />
                <span>Xác nhận thủ công</span>
              </button>
            </div>
          )}
        </section>

        {/* 16-Slot Clickable Mini Grid */}
        <section className="monitor-card">
          <div className="monitor-card__top">
            <span className="monitor-label">{slots.length || 16} Ô MINI</span>
            <div className="monitor-mini-legend">
              <i className="dot dot--ok" title="Trống" /> Trống
              <i className="dot dot--warn" title="Đã đặt" /> Đặt
              <i className="dot dot--err" title="Có xe" /> Đỗ
            </div>
          </div>
          <div className="monitor-mini-grid">
            {slots.map((s) => (
              <button
                key={s.id}
                type="button"
                className={`mini-slot mono ${getSlotMiniClass(s.status)}`}
                title={`Xem chi tiết ô ${s.code}`}
                onClick={() => setSelectedSlotModal(s)}
              >
                {s.code}
              </button>
            ))}
          </div>
        </section>

        {/* Quick Entry Form */}
        <form className="monitor-card" onSubmit={handleQuickEntry}>
          <span className="monitor-label">CỔNG VÀO</span>
          <div className="monitor-inline-fields">
            <input
              className="input input--sm mono"
              value={entryPlate}
              onChange={(e) => setEntryPlate(e.target.value)}
              placeholder="51A-123.45"
              required
            />
            <div className="monitor-type-toggle">
              <button
                type="button"
                className={entryVehicleType === "car" ? "is-active" : ""}
                onClick={() => setEntryVehicleType("car")}
                title="Ô tô"
              >
                <CarFront size={14} />
              </button>
              <button
                type="button"
                className={entryVehicleType === "motorbike" ? "is-active" : ""}
                onClick={() => setEntryVehicleType("motorbike")}
                title="Xe máy"
              >
                <Bike size={14} />
              </button>
            </div>
          </div>
          <button type="submit" className="btn btn--cta btn--sm" disabled={entryBusy} style={{ width: "100%" }}>
            {entryBusy ? "Đang xử lý..." : "Cho xe vào"}
          </button>
        </form>

        {/* Quick Exit Controls */}
        <section className="monitor-card">
          <span className="monitor-label">CỔNG RA</span>
          <select
            className="select input--sm"
            value={selectedExitPlate}
            onChange={(e) => setSelectedExitPlate(e.target.value)}
          >
            {openSessions.length === 0 ? (
              <option value="">Không có xe đang gửi</option>
            ) : (
              openSessions.map((s) => (
                <option key={s.id} value={s.entry_plate_number}>
                  {s.entry_plate_number} — Ô {s.slot_code ?? s.slot_id}
                </option>
              ))
            )}
          </select>

          <div className="monitor-btn-pair">
            <button
              type="button"
              className="btn btn--sm btn--ok"
              disabled={exitBusy || openSessions.length === 0}
              onClick={() => void handleEvaluateExit(true)}
            >
              <CheckCircle2 size={14} />
              <span>Cho xe ra</span>
            </button>
            <button
              type="button"
              className="btn btn--sm btn--secondary"
              onClick={() => void handleQuickOpenBarrier()}
            >
              <span>Mở barie</span>
            </button>
          </div>

          <button
            type="button"
            className="btn btn--secondary btn--sm"
            disabled={exitPassBusy || (openSessions.length === 0 && !snapshot?.latest_exit?.session_id)}
            onClick={() => void handleConfirmVehicleExited()}
            style={{ width: "100%" }}
          >
            {exitPassBusy ? "Đang xác nhận..." : "Xác nhận xe đã qua cổng ra"}
          </button>

          <button
            type="button"
            className="btn btn--ghost btn--sm"
            style={{ width: "100%" }}
            onClick={() => setAdvancedOpen(true)}
          >
            <Settings2 size={14} />
            <span>Nâng cao</span>
          </button>
        </section>
      </aside>

      {/* MAIN AREA (~76% width): EXACT 2 ROWS x 4 COLUMNS */}
      <main className="monitor-main">
        {/* TOP ROW: 4 CAPTURED SNAPSHOT FRAMES */}
        <section className="monitor-row-grid">
          <div className="snap-card">
            <div className="snap-card__head">1. ẢNH NGƯỜI VÀO</div>
            <div className="snap-card__body">
              {snapEntryFace ? <img src={snapEntryFace} alt="Ảnh người vào" /> : <span>Chưa có ảnh vào</span>}
            </div>
          </div>

          <div className="snap-card">
            <div className="snap-card__head">2. ẢNH XE VÀO</div>
            <div className="snap-card__body">
              {snapEntryPlate ? <img src={snapEntryPlate} alt="Ảnh xe vào" /> : <span>Chưa có ảnh biển số vào</span>}
            </div>
          </div>

          <div className="snap-card">
            <div className="snap-card__head">3. ẢNH NGƯỜI RA</div>
            <div className="snap-card__body">
              {snapExitFace ? <img src={snapExitFace} alt="Ảnh người ra" /> : <span>Chưa có ảnh ra</span>}
            </div>
          </div>

          <div className="snap-card">
            <div className="snap-card__head">4. ẢNH XE RA</div>
            <div className="snap-card__body">
              {snapExitPlate ? <img src={snapExitPlate} alt="Ảnh xe ra" /> : <span>Chưa có ảnh biển số ra</span>}
            </div>
          </div>
        </section>

        {/* MIDDLE DIVIDER BAR: PROMINENT ENTRY & EXIT PLATES */}
        <div className="monitor-plate-banner">
          <div className="monitor-plate-chip">
            <span>BIỂN SỐ VÀO</span>
            <strong className="mono">{displayEntryPlate}</strong>
          </div>
          <div className="monitor-banner-center">
            <span>{kiosk?.message ?? "Hệ thống sẵn sàng đối soát tự động"}</span>
          </div>
          <div className="monitor-plate-chip">
            <span>BIỂN SỐ RA</span>
            <strong className="mono">{displayExitPlate}</strong>
          </div>
        </div>

        {/* BOTTOM ROW: 4 LIVE CAMERA FEEDS */}
        <section className="monitor-row-grid">
          <CameraCaptureCard
            compact
            camCode="CAM 1"
            title="CAM MẶT VÀO"
            kind="face"
            laneLabel="CỔNG VÀO"
            plateHint={entryPlate}
            imageDataUrl={camEntryFace}
            mode={cam1Mode}
            onModeChange={setCam1Mode}
            onCapture={setCamEntryFace}
          />
          <CameraCaptureCard
            compact
            camCode="CAM 2"
            title="CAM BIỂN SỐ VÀO"
            kind="plate"
            laneLabel="CỔNG VÀO"
            plateHint={entryPlate}
            imageDataUrl={camEntryPlate}
            mode={cam2Mode}
            onModeChange={setCam2Mode}
            onCapture={setCamEntryPlate}
          />
          <CameraCaptureCard
            compact
            camCode="CAM 3"
            title="CAM MẶT RA"
            kind="face"
            laneLabel="CỔNG RA"
            plateHint={selectedExitPlate || "51A-123.45"}
            imageDataUrl={camExitFace}
            mode={cam3Mode}
            onModeChange={setCam3Mode}
            onCapture={setCamExitFace}
          />
          <CameraCaptureCard
            compact
            camCode="CAM 4"
            title="CAM BIỂN SỐ RA"
            kind="plate"
            laneLabel="CỔNG RA"
            plateHint={selectedExitPlate || "51A-123.45"}
            imageDataUrl={camExitPlate}
            mode={cam4Mode}
            onModeChange={setCam4Mode}
            onCapture={setCamExitPlate}
          />
        </section>
      </main>

      {/* POP-UP: CHI TIẾT Ô XE (16 Ô MINI) */}
      <DetailModal
        open={Boolean(selectedSlotModal)}
        title={selectedSlotModal ? `Chi tiết ô ${selectedSlotModal.code}` : "Chi tiết ô xe"}
        subtitle="Thông tin trực tiếp tại bãi xe"
        onClose={() => setSelectedSlotModal(null)}
        size="sm"
        theme="dark"
        footer={
          <>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => setSelectedSlotModal(null)}>
              Đóng
            </button>
            {selectedSlotSession && (
              <button
                type="button"
                className="btn btn--ok btn--sm"
                onClick={() => {
                  setSelectedExitPlate(selectedSlotSession.entry_plate_number);
                  setSelectedSlotModal(null);
                  void handleEvaluateExit(true);
                }}
              >
                Cho xe ra
              </button>
            )}
          </>
        }
      >
        {selectedSlotModal && (
          <div className="modal-kv-grid">
            <div className="modal-kv">
              <span className="modal-kv__label">Trạng thái</span>
              <StatusBadge tone={getSlotStatusMeta(selectedSlotModal.status).tone}>
                {getSlotStatusMeta(selectedSlotModal.status).label}
              </StatusBadge>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Biển số</span>
              <strong className="modal-kv__value mono">
                {selectedSlotSession?.entry_plate_number ?? "—"}
              </strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Giờ vào</span>
              <strong className="modal-kv__value mono" style={{ fontSize: "0.84rem" }}>
                {selectedSlotSession ? formatDateTime(selectedSlotSession.check_in_at) : "—"}
              </strong>
            </div>
            <div className="modal-kv">
              <span className="modal-kv__label">Loại khách</span>
              <strong className="modal-kv__value">
                {selectedSlotSession ? getTicketTypeLabel(selectedSlotSession.ticket_type) : "—"}
              </strong>
            </div>
          </div>
        )}
      </DetailModal>

      {/* POP-UP: NÂNG CAO (SỬA BIỂN SỐ, GHI ĐÈ MẶT, BARIE KHẨN, LỊCH SỬ) */}
      <DetailModal
        open={advancedOpen}
        title="Nâng cao — Điều khiển cổng"
        subtitle="Các thao tác sửa biển số, ghi đè khuôn mặt và xử lý sự cố"
        onClose={() => setAdvancedOpen(false)}
        size="md"
        theme="dark"
      >
        <div className="monitor-card" style={{ gap: "0.55rem" }}>
          <span className="monitor-label">KIỂM THỬ &amp; GHI ĐÈ KHUÔN MẶT</span>
          <div className="filter-row">
            <button
              type="button"
              className="btn btn--sm btn--secondary"
              disabled={exitBusy || openSessions.length === 0}
              onClick={() => {
                setAdvancedOpen(false);
                void handleEvaluateExit(false);
              }}
            >
              <AlertTriangle size={14} />
              <span>Sai mặt</span>
            </button>
            <button
              type="button"
              className="btn btn--sm btn--ok"
              disabled={exitBusy || openSessions.length === 0}
              onClick={() => {
                setAdvancedOpen(false);
                void handleEvaluateExit(false, true);
              }}
            >
              <CheckCircle2 size={14} />
              <span>Xác nhận thủ công</span>
            </button>
          </div>
          <input
            className="input input--sm"
            value={overrideReason}
            onChange={(e) => setOverrideReason(e.target.value)}
            placeholder="Lý do ghi đè khuôn mặt"
          />
        </div>

        <form className="monitor-card" onSubmit={handleFixPlate} style={{ gap: "0.55rem" }}>
          <span className="monitor-label">
            <Edit3 size={12} style={{ verticalAlign: "-1px", marginRight: "0.3rem" }} />
            SỬA BIỂN SỐ THỦ CÔNG
          </span>
          <div className="monitor-btn-pair">
            <select className="select input--sm" value={fixLane} onChange={(e) => setFixLane(e.target.value as "in" | "out")}>
              <option value="out">Làn ra</option>
              <option value="in">Làn vào</option>
            </select>
            <input
              className="input input--sm mono"
              value={fixOldPlate}
              onChange={(e) => setFixOldPlate(e.target.value)}
              placeholder="Biển số đọc nhầm"
            />
          </div>
          <input
            className="input input--sm mono"
            value={fixNewPlate}
            onChange={(e) => setFixNewPlate(e.target.value)}
            placeholder="Biển số đúng"
            required
          />
          <input
            className="input input--sm"
            value={fixReason}
            onChange={(e) => setFixReason(e.target.value)}
            placeholder="Lý do sửa"
            required
            minLength={3}
          />
          <button type="submit" className="btn btn--sm btn--cta">
            Lưu biển số mới
          </button>
        </form>

        <form className="monitor-card" onSubmit={handleEmergencyBarrier} style={{ gap: "0.55rem" }}>
          <span className="monitor-label">
            <ShieldAlert size={12} style={{ verticalAlign: "-1px", marginRight: "0.3rem" }} />
            ĐIỀU KHIỂN BARIE KHẨN CẤP
          </span>
          <div className="monitor-btn-pair">
            <select className="select input--sm" value={ovrLane} onChange={(e) => setOvrLane(e.target.value as "in" | "out")}>
              <option value="out">Cổng ra</option>
              <option value="in">Cổng vào</option>
            </select>
            <select className="select input--sm" value={ovrAction} onChange={(e) => setOvrAction(e.target.value as "open" | "close")}>
              <option value="open">Mở barie</option>
              <option value="close">Đóng barie</option>
            </select>
          </div>
          <input
            className="input input--sm"
            value={ovrReason}
            onChange={(e) => setOvrReason(e.target.value)}
            placeholder="Lý do điều khiển khẩn cấp"
            required
            minLength={3}
          />
          <button type="submit" className="btn btn--sm btn--danger">
            Thực hiện lệnh khẩn cấp
          </button>
        </form>

        <div className="filter-row">
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={() => {
              setAdvancedOpen(false);
              navigate("/operator/spots");
            }}
          >
            <Map size={14} />
            <span>Bản đồ ô đỗ đầy đủ</span>
          </button>
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={() => {
              setAdvancedOpen(false);
              navigate("/operator/logs");
            }}
          >
            <ClipboardList size={14} />
            <span>Lịch sử sự kiện Ra — Vào</span>
          </button>
        </div>
      </DetailModal>
    </div>
  );
}

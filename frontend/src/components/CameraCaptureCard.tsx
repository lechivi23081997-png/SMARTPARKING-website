import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { Camera, CameraOff, Sparkles, Trash2, Upload, Video } from "lucide-react";

export type CameraInputMode = "simulator" | "webcam" | "upload";

interface CameraCaptureCardProps {
  camCode: string;
  title: string;
  kind: "face" | "plate";
  laneLabel: string;
  plateHint: string;
  imageDataUrl: string | null;
  mode: CameraInputMode;
  onModeChange: (mode: CameraInputMode) => void;
  onCapture: (dataUrl: string | null) => void;
  compact?: boolean;
}

/** Generate a realistic synthetic test frame PNG on canvas for Way A simulator testing. */
export function buildSimulatorFrameDataUrl(options: {
  camCode: string;
  laneLabel: string;
  kind: "face" | "plate";
  plateHint: string;
}): string {
  const canvas = document.createElement("canvas");
  canvas.width = 480;
  canvas.height = 280;
  const ctx = canvas.getContext("2d");
  if (!ctx) return "";

  const grad = ctx.createLinearGradient(0, 0, 480, 280);
  grad.addColorStop(0, "#0f172a");
  grad.addColorStop(1, "#1e293b");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 480, 280);

  ctx.strokeStyle = "rgba(148, 163, 184, 0.12)";
  ctx.lineWidth = 1;
  for (let x = 40; x < 480; x += 40) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, 280);
    ctx.stroke();
  }
  for (let y = 40; y < 280; y += 40) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(480, y);
    ctx.stroke();
  }

  ctx.fillStyle = "rgba(2, 6, 23, 0.85)";
  ctx.fillRect(0, 0, 480, 38);
  ctx.fillStyle = "#38bdf8";
  ctx.font = "bold 14px monospace";
  ctx.fillText(`${options.camCode} · ${options.laneLabel}`, 14, 24);
  ctx.fillStyle = "#4ade80";
  ctx.font = "12px monospace";
  ctx.fillText("ẢNH MẪU", 398, 24);

  if (options.kind === "plate") {
    ctx.fillStyle = "#f8fafc";
    ctx.strokeStyle = "#0f172a";
    ctx.lineWidth = 5;
    ctx.fillRect(88, 92, 304, 108);
    ctx.strokeRect(92, 96, 296, 100);

    ctx.strokeStyle = "#22c55e";
    ctx.lineWidth = 2;
    ctx.strokeRect(78, 82, 324, 128);

    ctx.fillStyle = "#0f172a";
    ctx.font = "bold 40px monospace";
    ctx.textAlign = "center";
    ctx.fillText((options.plateHint || "51A-123.45").toUpperCase(), 240, 160);
    ctx.textAlign = "left";
  } else {
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.5;
    ctx.strokeRect(156, 58, 168, 176);

    ctx.fillStyle = "#94a3b8";
    ctx.beginPath();
    ctx.arc(240, 122, 36, 0, Math.PI * 2);
    ctx.fill();

    ctx.beginPath();
    ctx.ellipse(240, 206, 56, 36, 0, Math.PI, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = "#38bdf8";
    ctx.font = "bold 12px monospace";
    ctx.fillText("KHUNG MẶT 96%", 162, 74);
  }

  ctx.fillStyle = "rgba(2, 6, 23, 0.85)";
  ctx.fillRect(0, 246, 480, 34);
  ctx.fillStyle = "#e2e8f0";
  ctx.font = "12px monospace";
  ctx.fillText(new Date().toLocaleString("vi-VN"), 14, 267);
  ctx.fillStyle = "#94a3b8";
  ctx.fillText(`XE: ${(options.plateHint || "DEMO").toUpperCase()}`, 320, 267);

  return canvas.toDataURL("image/png");
}

export function CameraCaptureCard({
  camCode,
  title,
  kind,
  laneLabel,
  plateHint,
  imageDataUrl,
  mode,
  onModeChange,
  onCapture,
  compact = false,
}: CameraCaptureCardProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [camLive, setCamLive] = useState(false);
  const [camError, setCamError] = useState<string | null>(null);

  const stopWebcam = () => {
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
    setCamLive(false);
  };

  useEffect(() => {
    if (mode !== "webcam") {
      stopWebcam();
    }
    return () => {
      stopWebcam();
    };
  }, [mode]);

  const startWebcam = async () => {
    setCamError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCamError("Trình duyệt không hỗ trợ Webcam — hãy dùng chế độ Tải ảnh hoặc Kịch bản mẫu.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 360 } },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setCamLive(true);
    } catch {
      setCamError("Không mở được Webcam máy tính (chưa cấp quyền hoặc không có camera).");
    }
  };

  const snapWebcamFrame = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.88);
    onCapture(dataUrl);
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        onCapture(reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  const generateSim = () => {
    const url = buildSimulatorFrameDataUrl({ camCode, laneLabel, kind, plateHint });
    if (url) onCapture(url);
  };

  return (
    <div className={`cam-card ${compact ? "cam-card--compact" : ""}`}>
      <div className="cam-card__head">
        <span className="cam-card__title">
          <Video size={14} style={{ color: "var(--text-muted)" }} />
          <span>{title}</span>
        </span>
        <div className="cam-mode-tabs">
          <button
            type="button"
            className={`cam-mode-btn ${mode === "simulator" ? "is-active" : ""}`}
            onClick={() => onModeChange("simulator")}
          >
            <Sparkles size={11} />
            <span>{compact ? "Mẫu" : "Kịch bản mẫu"}</span>
          </button>
          <button
            type="button"
            className={`cam-mode-btn ${mode === "webcam" ? "is-active" : ""}`}
            onClick={() => onModeChange("webcam")}
          >
            <Camera size={11} />
            <span>Webcam</span>
          </button>
          <button
            type="button"
            className={`cam-mode-btn ${mode === "upload" ? "is-active" : ""}`}
            onClick={() => onModeChange("upload")}
          >
            <Upload size={11} />
            <span>{compact ? "Ảnh" : "Tải ảnh"}</span>
          </button>
        </div>
      </div>

      <div className={`cam-viewport ${compact ? "cam-viewport--compact" : ""}`}>
        {mode === "webcam" && camLive ? (
          <video ref={videoRef} muted playsInline />
        ) : imageDataUrl ? (
          <img src={imageDataUrl} alt={`${camCode} preview`} />
        ) : (
          <span style={{ padding: "0.45rem", fontSize: compact ? "0.75rem" : undefined }}>
            {mode === "webcam"
              ? "Bấm Bật Webcam để chụp khung hình"
              : mode === "upload"
                ? "Chọn ảnh JPG/PNG từ máy"
                : "Bấm Chụp mẫu để xem thử"}
          </span>
        )}
      </div>

      {camError && <div style={{ color: "#f87171", fontSize: "0.75rem" }}>{camError}</div>}

      <div className="filter-row" style={{ gap: "0.35rem" }}>
        {mode === "webcam" && (
          <>
            {!camLive ? (
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => void startWebcam()}>
                <Camera size={13} />
                <span>Bật Webcam</span>
              </button>
            ) : (
              <>
                <button type="button" className="btn btn--sm" onClick={snapWebcamFrame}>
                  <Camera size={13} />
                  <span>Chụp</span>
                </button>
                <button type="button" className="btn btn--secondary btn--sm" onClick={stopWebcam}>
                  <CameraOff size={13} />
                  <span>Tắt</span>
                </button>
              </>
            )}
          </>
        )}

        {mode === "upload" && (
          <label className="btn btn--secondary btn--sm" style={{ cursor: "pointer" }}>
            <Upload size={13} />
            <span>Chọn ảnh</span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              style={{ display: "none" }}
              onChange={handleFileChange}
            />
          </label>
        )}

        {mode === "simulator" && (
          <button type="button" className="btn btn--secondary btn--sm" onClick={generateSim}>
            <Sparkles size={13} />
            <span>{compact ? "Chụp mẫu" : "Tạo khung hình mẫu"}</span>
          </button>
        )}

        {imageDataUrl && (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => onCapture(null)}>
            <Trash2 size={13} />
            {!compact && <span>Xóa ảnh</span>}
          </button>
        )}
      </div>
    </div>
  );
}

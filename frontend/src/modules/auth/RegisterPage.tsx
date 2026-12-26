import { useCallback, useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Bike,
  Camera,
  CameraOff,
  CarFront,
  Check,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { ApiError } from "../../api/client";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useRouter } from "../../context/RouterContext";
import { useToast } from "../../context/ToastContext";

type WizardStep = 1 | 2 | 3;

const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

export function RegisterPage() {
  const { isAuthenticated, account, registerComplete } = useAuth();
  const { navigate } = useRouter();
  const toast = useToast();

  const [step, setStep] = useState<WizardStep>(1);

  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [plateNumber, setPlateNumber] = useState("");
  const [vehicleType, setVehicleType] = useState<"car" | "motorbike">("car");
  const [brand, setBrand] = useState("");
  const [model, setModel] = useState("");

  const [captureMode, setCaptureMode] = useState<"webcam" | "upload">("webcam");
  const [faceImageDataUrl, setFaceImageDataUrl] = useState<string | null>(null);
  const [faceConsentAccepted, setFaceConsentAccepted] = useState(true);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const stopWebcam = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraActive(false);
  }, []);

  useEffect(() => {
    return () => {
      stopWebcam();
    };
  }, [stopWebcam]);

  const startWebcam = async () => {
    setCameraError(null);
    setError(null);
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setCameraError("Trình duyệt hiện tại không hỗ trợ mở Webcam. Vui lòng chuyển sang chế độ Tải ảnh lên.");
      return;
    }
    try {
      stopWebcam();
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      streamRef.current = stream;
      setCameraActive(true);
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
    } catch {
      setCameraError("Không thể truy cập Webcam (chưa cấp quyền hoặc không tìm thấy camera). Bạn có thể chọn Tải ảnh lên.");
      setCameraActive(false);
    }
  };

  useEffect(() => {
    if (cameraActive && videoRef.current && streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
      void videoRef.current.play().catch(() => undefined);
    }
  }, [cameraActive]);

  const handleCaptureSnapshot = () => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0) {
      setCameraError("Camera chưa sẵn sàng, vui lòng chờ giây lát rồi chụp lại.");
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.9);
    setFaceImageDataUrl(dataUrl);
    stopWebcam();
  };

  const handleFileUpload = (e: ChangeEvent<HTMLInputElement>) => {
    setError(null);
    setCameraError(null);
    const file = e.target.files?.[0];
    if (!file) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      setError("Chỉ hỗ trợ tệp ảnh định dạng JPG, PNG hoặc WEBP.");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setError("Dung lượng ảnh tối đa 5 MB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setFaceImageDataUrl(reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleNextFromStep1 = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const cleanPhone = phone.trim().replace(/[\s-]/g, "");
    if (fullName.trim().length < 2) {
      setError("Vui lòng nhập họ và tên đầy đủ.");
      return;
    }
    if (cleanPhone.length < 8) {
      setError("Số điện thoại phải có ít nhất 8 chữ số.");
      return;
    }
    if (password.length < 8) {
      setError("Mật khẩu phải có ít nhất 8 ký tự.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Mật khẩu xác nhận không khớp.");
      return;
    }
    setStep(2);
  };

  const handleNextFromStep2 = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (plateNumber.trim().length < 4) {
      setError("Vui lòng nhập biển số xe hợp lệ (tối thiểu 4 ký tự).");
      return;
    }
    setStep(3);
  };

  const handleCompleteSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!faceImageDataUrl) {
      setError("Vui lòng chụp ảnh từ Webcam hoặc tải lên 1 ảnh khuôn mặt để hoàn tất đăng ký.");
      return;
    }
    if (!faceConsentAccepted) {
      setError("Bạn cần đồng ý lưu trữ mẫu khuôn mặt để kích hoạt tài khoản.");
      return;
    }

    setSubmitting(true);
    try {
      await registerComplete({
        phone: phone.trim(),
        password,
        full_name: fullName.trim(),
        email: email.trim() || null,
        plate_number: plateNumber.trim().toUpperCase(),
        vehicle_type: vehicleType,
        brand: brand.trim() || null,
        model: model.trim() || null,
        face_consent_accepted: faceConsentAccepted,
        face_image_base64: faceImageDataUrl,
        capture_source: captureMode,
      });
      stopWebcam();
      toast.success("Đăng ký 3 bước hoàn tất! Tài khoản Khách hàng đã được kích hoạt.");
      navigate("/user");
    } catch (err) {
      const msg = err instanceof ApiError ? err.detail : "Không thể hoàn tất đăng ký. Vui lòng kiểm tra lại thông tin.";
      setError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  if (isAuthenticated && account) {
    return (
      <div className="auth-page-wrap">
        <section className="auth-card" style={{ display: "grid", gap: "1rem" }}>
          <h2>Tài khoản của bạn đã sẵn sàng</h2>
          <p className="muted">
            Bạn đang đăng nhập bằng số điện thoại <strong className="mono">{account.phone}</strong>.
          </p>
          <div className="hero-actions">
            <button type="button" className="btn btn--cta" onClick={() => navigate("/user")}>
              <span>Vào bảng điều khiển Khách hàng</span>
              <ArrowRight size={16} />
            </button>
            <button type="button" className="btn btn--secondary" onClick={() => navigate("/")}>
              Về Trang chủ
            </button>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="auth-page-wrap">
      <div>
        <button
          type="button"
          className="nav-link"
          style={{ paddingLeft: 0 }}
          onClick={() => {
            stopWebcam();
            navigate("/");
          }}
        >
          <ArrowLeft size={16} />
          <span>Quay về Trang chủ</span>
        </button>
      </div>

      <section className="auth-card">
        <div className="card__header">
          <div>
            <h2>Đăng ký tài khoản Khách hàng</h2>
            <p className="muted">
              Hoàn tất đủ 3 bước dưới đây để kích hoạt tài khoản gửi xe thông minh (chỉ dành cho Khách hàng).
            </p>
          </div>
          <StatusBadge tone="info">Bước {step}/3</StatusBadge>
        </div>

        {/* 3-Step Progress */}
        <div className="stepper" aria-label="Tiến trình đăng ký 3 bước">
          <div className={`stepper__item ${step === 1 ? "is-active" : "is-done"}`}>
            <span className="stepper__num">{step > 1 ? <Check size={14} /> : "1"}</span>
            <span>Thông tin cá nhân</span>
          </div>
          <div className={`stepper__item ${step === 2 ? "is-active" : step > 2 ? "is-done" : ""}`}>
            <span className="stepper__num">{step > 2 ? <Check size={14} /> : "2"}</span>
            <span>Phương tiện (1 xe)</span>
          </div>
          <div className={`stepper__item ${step === 3 ? "is-active" : ""}`}>
            <span className="stepper__num">3</span>
            <span>Xác thực khuôn mặt</span>
          </div>
        </div>

        {error && (
          <div className="alert alert--error" style={{ marginBottom: "1rem" }}>
            {error}
          </div>
        )}

        {/* BƯỚC 1 */}
        {step === 1 && (
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleNextFromStep1}>
            <div className="field">
              <label htmlFor="reg-fullname">Họ và tên *</label>
              <input
                id="reg-fullname"
                className="input"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Nguyễn Văn A"
              />
            </div>

            <div className="split-grid">
              <div className="field">
                <label htmlFor="reg-phone">Số điện thoại đăng nhập *</label>
                <input
                  id="reg-phone"
                  className="input"
                  type="tel"
                  required
                  minLength={8}
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="0912345678"
                />
              </div>

              <div className="field">
                <label htmlFor="reg-email">Email (không bắt buộc)</label>
                <input
                  id="reg-email"
                  className="input"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="khachhang@example.com"
                />
              </div>
            </div>

            <div className="split-grid">
              <div className="field">
                <label htmlFor="reg-password">Mật khẩu (tối thiểu 8 ký tự) *</label>
                <input
                  id="reg-password"
                  className="input"
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Nhập mật khẩu mạnh"
                />
              </div>

              <div className="field">
                <label htmlFor="reg-confirm-password">Nhập lại mật khẩu *</label>
                <input
                  id="reg-confirm-password"
                  className="input"
                  type="password"
                  required
                  minLength={8}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Xác nhận mật khẩu"
                />
              </div>
            </div>

            <button className="btn btn--lg btn--cta" type="submit">
              <span>Tiếp tục sang Bước 2 (Đăng ký xe)</span>
              <ArrowRight size={17} />
            </button>
          </form>
        )}

        {/* BƯỚC 2 */}
        {step === 2 && (
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleNextFromStep2}>
            <div className="alert alert--info">
              Mỗi tài khoản hiện chỉ hỗ trợ 1 phương tiện duy nhất. Tính năng thêm phương tiện sẽ mở ở phiên bản sau.
            </div>

            <div className="field">
              <label htmlFor="reg-plate">Biển số xe *</label>
              <input
                id="reg-plate"
                className="input mono plate-input"
                type="text"
                required
                minLength={4}
                value={plateNumber}
                onChange={(e) => setPlateNumber(e.target.value)}
                placeholder="VD: 51A-123.45"
              />
            </div>

            <div className="field">
              <label>Loại xe *</label>
              <div className="filter-row">
                <button
                  type="button"
                  className={`btn ${vehicleType === "car" ? "" : "btn--secondary"}`}
                  onClick={() => setVehicleType("car")}
                >
                  <CarFront size={16} />
                  <span>Ô tô</span>
                </button>
                <button
                  type="button"
                  className={`btn ${vehicleType === "motorbike" ? "" : "btn--secondary"}`}
                  onClick={() => setVehicleType("motorbike")}
                >
                  <Bike size={16} />
                  <span>Xe máy</span>
                </button>
              </div>
            </div>

            <div className="split-grid">
              <div className="field">
                <label htmlFor="reg-brand">Hãng xe (tùy chọn)</label>
                <input
                  id="reg-brand"
                  className="input"
                  value={brand}
                  onChange={(e) => setBrand(e.target.value)}
                  placeholder="Toyota / Honda / VinFast..."
                />
              </div>
              <div className="field">
                <label htmlFor="reg-model">Dòng xe (tùy chọn)</label>
                <input
                  id="reg-model"
                  className="input"
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  placeholder="Vios / Vision / VF5..."
                />
              </div>
            </div>

            <div className="hero-actions">
              <button type="button" className="btn btn--secondary" onClick={() => setStep(1)}>
                <ArrowLeft size={16} />
                <span>Quay lại Bước 1</span>
              </button>
              <button className="btn btn--lg btn--cta" type="submit">
                <span>Tiếp tục sang Bước 3 (Xác thực khuôn mặt)</span>
                <ArrowRight size={17} />
              </button>
            </div>
          </form>
        )}

        {/* BƯỚC 3 */}
        {step === 3 && (
          <form className="form-grid" style={{ gridTemplateColumns: "1fr" }} onSubmit={handleCompleteSubmit}>
            <div className="filter-row">
              <button
                type="button"
                className={`btn btn--sm ${captureMode === "webcam" ? "" : "btn--secondary"}`}
                onClick={() => {
                  setCaptureMode("webcam");
                  setError(null);
                }}
              >
                <Camera size={15} />
                <span>Chụp trực tiếp từ Webcam</span>
              </button>
              <button
                type="button"
                className={`btn btn--sm ${captureMode === "upload" ? "" : "btn--secondary"}`}
                onClick={() => {
                  stopWebcam();
                  setCaptureMode("upload");
                  setError(null);
                  setCameraError(null);
                }}
              >
                <Upload size={15} />
                <span>Tải ảnh khuôn mặt lên</span>
              </button>
            </div>

            {cameraError && <div className="alert alert--error">{cameraError}</div>}

            {captureMode === "webcam" ? (
              <div style={{ display: "grid", gap: "0.75rem" }}>
                <div className="webcam-box">
                  {faceImageDataUrl ? (
                    <img src={faceImageDataUrl} alt="Ảnh khuôn mặt đã chụp" />
                  ) : cameraActive ? (
                    <video ref={videoRef} autoPlay playsInline muted />
                  ) : (
                    <div style={{ padding: "1.5rem", textAlign: "center", color: "#cbd5e1" }}>
                      <strong>Bật Webcam để chụp ảnh chân dung rõ nét</strong>
                      <p style={{ margin: "0.35rem 0 0", fontSize: "0.85rem", color: "#94a3b8" }}>
                        Giữ khuôn mặt chính diện, đủ sáng và không đeo khẩu trang.
                      </p>
                    </div>
                  )}
                </div>

                <div className="hero-actions">
                  {!faceImageDataUrl && !cameraActive && (
                    <button type="button" className="btn" onClick={() => void startWebcam()}>
                      <Camera size={16} />
                      <span>Bật Webcam</span>
                    </button>
                  )}
                  {cameraActive && (
                    <>
                      <button type="button" className="btn btn--cta" onClick={handleCaptureSnapshot}>
                        <Camera size={16} />
                        <span>Chụp ảnh khuôn mặt</span>
                      </button>
                      <button type="button" className="btn btn--secondary" onClick={stopWebcam}>
                        <CameraOff size={16} />
                        <span>Tắt Webcam</span>
                      </button>
                    </>
                  )}
                  {faceImageDataUrl && (
                    <button
                      type="button"
                      className="btn btn--secondary"
                      onClick={() => {
                        setFaceImageDataUrl(null);
                        void startWebcam();
                      }}
                    >
                      <RotateCcw size={15} />
                      <span>Chụp lại ảnh khác</span>
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="upload-dropzone">
                {faceImageDataUrl ? (
                  <>
                    <img
                      src={faceImageDataUrl}
                      alt="Ảnh khuôn mặt tải lên"
                      style={{ maxHeight: "220px", borderRadius: "10px", objectFit: "cover" }}
                    />
                    <button
                      type="button"
                      className="btn btn--secondary btn--sm"
                      onClick={() => setFaceImageDataUrl(null)}
                    >
                      <RotateCcw size={14} />
                      <span>Chọn ảnh khác</span>
                    </button>
                  </>
                ) : (
                  <>
                    <Upload size={26} style={{ color: "var(--accent)" }} />
                    <strong>Tải ảnh chân dung khuôn mặt (JPG, PNG, WEBP — tối đa 5 MB)</strong>
                    <input
                      id="reg-face-file"
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      onChange={handleFileUpload}
                    />
                  </>
                )}
              </div>
            )}

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={faceConsentAccepted}
                onChange={(e) => setFaceConsentAccepted(e.target.checked)}
              />
              <span>
                Tôi đồng ý cho Smart Parking lưu trữ mẫu khuôn mặt mã hóa để xác thực khi ra vào bãi đỗ xe (có thể rút đồng ý và xóa dữ liệu bất cứ lúc nào).
              </span>
            </label>

            <div className="hero-actions">
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => {
                  stopWebcam();
                  setStep(2);
                }}
              >
                <ArrowLeft size={16} />
                <span>Quay lại Bước 2</span>
              </button>
              <button
                className="btn btn--lg btn--cta"
                type="submit"
                disabled={submitting || !faceImageDataUrl || !faceConsentAccepted}
              >
                {submitting ? <Loader2 size={17} className="spinner" /> : <ShieldCheck size={17} />}
                <span>{submitting ? "Đang kích hoạt tài khoản..." : "Hoàn tất đăng ký & Kích hoạt"}</span>
              </button>
            </div>
          </form>
        )}

        <div
          style={{
            marginTop: "1.35rem",
            paddingTop: "1rem",
            borderTop: "1px solid var(--border)",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "0.75rem",
            flexWrap: "wrap",
          }}
        >
          <span className="muted">Đã có tài khoản Smart Parking?</span>
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={() => {
              stopWebcam();
              navigate("/login");
            }}
          >
            <span>Đăng nhập ngay</span>
            <ArrowRight size={15} />
          </button>
        </div>
      </section>
    </div>
  );
}

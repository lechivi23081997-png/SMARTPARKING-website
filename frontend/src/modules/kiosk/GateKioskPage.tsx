import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, QrCode, Volume2, VolumeX } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { ApiError, fetchPublicGateKiosk, triggerMockPaymentWebhook } from "../../api/client";
import { useAutoPolling } from "../../hooks/useAutoPolling";
import type { PublicGateKioskResponse } from "../../types/api";
import { formatDateTime, formatVnd } from "../../utils/labels";
import { formatPlateForSpeech, isSpeechEnabled, setSpeechEnabled, speakVietnamese } from "../../utils/speech";

export function GateKioskPage() {
  const [data, setData] = useState<PublicGateKioskResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [speechOn, setSpeechOn] = useState<boolean>(() => isSpeechEnabled());
  const [nowText, setNowText] = useState<string>(() => new Date().toLocaleTimeString("vi-VN"));
  const [simulating, setSimulating] = useState(false);
  const [qrImgFailed, setQrImgFailed] = useState(false);

  const loadKiosk = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await fetchPublicGateKiosk(signal);
      setData(res);
      setError(null);
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError(err instanceof ApiError ? err.detail : "Đang kết nối lại máy chủ cổng ra...");
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadKiosk(controller.signal);
    return () => controller.abort();
  }, [loadKiosk]);

  useAutoPolling(() => loadKiosk(), 3000, true);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNowText(new Date().toLocaleTimeString("vi-VN"));
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!data || !speechOn) return;
    if (data.status === "waiting_payment" && data.plate_number) {
      const plate = formatPlateForSpeech(data.plate_number);
      speakVietnamese(
        `Mời xe ${plate} quét mã thanh toán ${data.amount_vnd} đồng trên màn hình.`,
        `wait-${data.payment_code ?? data.plate_number}-${data.amount_vnd}`,
      );
    } else if (data.status === "paid_open") {
      speakVietnamese(
        "Thanh toán thành công. Cổng đã mở, mời xe di chuyển qua.",
        `paid-${data.plate_number ?? "open"}-${data.updated_at ?? ""}`,
      );
    } else if (data.status === "face_warning") {
      speakVietnamese(
        "Cảnh báo khuôn mặt chưa khớp. Vui lòng chờ nhân viên hỗ trợ.",
        `warn-${data.plate_number ?? "face"}-${data.updated_at ?? ""}`,
      );
    }
  }, [data, speechOn]);

  const toggleSpeech = () => {
    const next = !speechOn;
    setSpeechOn(next);
    setSpeechEnabled(next);
    if (next) {
      speakVietnamese("Đã bật âm thanh hướng dẫn cổng ra.");
    }
  };

  const handleDevSimulatePay = async () => {
    if (!data?.payment_code || !data.amount_vnd) return;
    setSimulating(true);
    try {
      await triggerMockPaymentWebhook({
        provider: "mock_payment",
        provider_tx_id: `KIOSK-DEV-${Date.now()}`,
        idempotency_key: `kiosk-dev-${data.payment_code}-${Date.now()}`,
        payment_code: data.payment_code,
        amount_vnd: data.amount_vnd,
      });
      await loadKiosk();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Không thể giả lập thanh toán.");
    } finally {
      setSimulating(false);
    }
  };

  const status = data?.status ?? "idle";
  const memoText = data?.transfer_content ?? data?.payment_code ?? "—";
  const qrContent = data?.qr_image_url ?? data?.qr_payload ?? "";
  const isImageUrl = qrContent.startsWith("http://") || qrContent.startsWith("https://");

  useEffect(() => {
    setQrImgFailed(false);
  }, [qrContent]);

  return (
    <div className={`kiosk-shell kiosk-shell--${status}`}>
      <header className="kiosk-topbar">
        <div className="kiosk-brand">
          <QrCode size={26} />
          <div>
            <strong>SMART PARKING — MÀN HÌNH CỔNG RA</strong>
            <span>Tự động cập nhật 3 giây • Thanh toán VietQR</span>
          </div>
        </div>
        <div className="kiosk-topbar-right">
          <span className="kiosk-clock mono">{nowText}</span>
          <button
            type="button"
            className="kiosk-speech-btn"
            onClick={toggleSpeech}
            aria-label={speechOn ? "Tắt giọng nói" : "Bật giọng nói"}
          >
            {speechOn ? <Volume2 size={20} /> : <VolumeX size={20} />}
            <span>{speechOn ? "Âm thanh: Bật" : "Âm thanh: Tắt"}</span>
          </button>
        </div>
      </header>

      {error && <div className="kiosk-error-banner">{error}</div>}

      <main className="kiosk-main">
        {status === "idle" && (
          <section className="kiosk-card kiosk-card--center">
            <p className="kiosk-eyebrow">CỔNG RA BÃI ĐỖ XE THÔNG MINH</p>
            <h1 className="kiosk-hero-title">XIN CHÀO QUÝ KHÁCH</h1>
            <p className="kiosk-hero-subtitle">
              Tiến xe vào vạch dừng trước camera để hệ thống kiểm tra tự động.
            </p>
            <div className="kiosk-availability-pill">
              <span>Chỗ trống hiện tại trong bãi:</span>
              <strong className="mono">
                {data?.available_slots ?? 0} / {data?.total_slots ?? 0} ô
              </strong>
            </div>
          </section>
        )}

        {status === "waiting_payment" && (
          <section className="kiosk-payment-grid">
            <div className="kiosk-card kiosk-payment-info">
              <p className="kiosk-eyebrow">THANH TOÁN PHÍ GỬI XE QUA VIETQR</p>
              <div className="kiosk-plate-display mono">{data?.plate_number ?? "—"}</div>

              <div className="kiosk-time-grid">
                <div>
                  <span>Giờ vào bãi</span>
                  <strong className="mono">{formatDateTime(data?.check_in_at)}</strong>
                </div>
                <div>
                  <span>Giờ kiểm tra ra</span>
                  <strong className="mono">{formatDateTime(data?.check_out_at)}</strong>
                </div>
              </div>

              <div className="kiosk-amount-box">
                <span>SỐ TIỀN CẦN THANH TOÁN</span>
                <strong className="kiosk-amount-value mono">{formatVnd(data?.amount_vnd ?? 0)}</strong>
              </div>

              <div className="kiosk-transfer-box">
                <div>
                  <span>Ngân hàng thụ hưởng</span>
                  <strong>
                    {data?.bank_code ?? "MB"} {data?.bank_account_number ? `• ${data.bank_account_number}` : ""}
                  </strong>
                  {data?.bank_account_name && <small>{data.bank_account_name}</small>}
                </div>
                <div>
                  <span>Nội dung chuyển khoản chính xác</span>
                  <strong className="kiosk-memo mono">{memoText}</strong>
                </div>
              </div>

              {import.meta.env.DEV && data?.payment_code && (
                <button
                  type="button"
                  className="btn btn--secondary"
                  disabled={simulating}
                  onClick={() => void handleDevSimulatePay()}
                >
                  {simulating ? "Đang xác nhận..." : "Giả lập ngân hàng đã nhận tiền (Kiểm thử nội bộ)"}
                </button>
              )}
            </div>

            <div className="kiosk-card kiosk-qr-panel">
              <h2>QUÉT MÃ QR ĐỂ MỞ BARIE</h2>
              <div className="kiosk-qr-frame">
                {isImageUrl && !qrImgFailed ? (
                  <img
                    src={qrContent}
                    alt={`Mã VietQR cho xe ${data?.plate_number ?? ""}`}
                    className="kiosk-qr-img"
                    onError={() => setQrImgFailed(true)}
                  />
                ) : (
                  <QRCodeSVG value={qrContent || memoText} size={320} level="M" includeMargin />
                )}
              </div>
              <p className="kiosk-qr-note">
                Barie tự mở ngay sau khi chuyển khoản thành công.
              </p>
            </div>
          </section>
        )}

        {status === "paid_open" && (
          <section className="kiosk-card kiosk-card--center kiosk-card--paid">
            <CheckCircle2 size={88} />
            <div className="kiosk-plate-display mono">{data?.plate_number ?? ""}</div>
            <h1 className="kiosk-hero-title">ĐÃ THANH TOÁN</h1>
            <p className="kiosk-paid-subtitle">MỜI XE DI CHUYỂN QUA BARIE</p>
            <p className="kiosk-hero-subtitle">Cảm ơn quý khách đã sử dụng dịch vụ Smart Parking.</p>
          </section>
        )}

        {status === "face_warning" && (
          <section className="kiosk-card kiosk-card--center kiosk-card--warning">
            <AlertTriangle size={84} />
            <div className="kiosk-plate-display mono">{data?.plate_number ?? "—"}</div>
            <h1 className="kiosk-hero-title">CẢNH BÁO XÁC THỰC KHUÔN MẶT</h1>
            <p className="kiosk-paid-subtitle">VUI LÒNG ĐỢI NHÂN VIÊN TRỰC CỔNG HỖ TRỢ</p>
            <p className="kiosk-hero-subtitle">{data?.message}</p>
          </section>
        )}
      </main>
    </div>
  );
}

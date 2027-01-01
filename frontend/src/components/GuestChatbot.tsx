import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowUp, MessageCircle, RotateCcw, X } from "lucide-react";
import { ApiError, postPublicChat } from "../api/client";
import { useRouter, type RoutePath } from "../context/RouterContext";
import type { ChatAction, ChatHistoryItem } from "../types/api";

interface UiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode?: "groq" | "gemini" | "offline";
  actions?: ChatAction[];
  suggestions?: string[];
}

const INITIAL_SUGGESTIONS = [
  "Còn bao nhiêu chỗ trống?",
  "Bảng giá gửi xe?",
  "Gửi ô tô 3 tiếng hết bao nhiêu?",
  "Thanh toán ra cổng thế nào?",
];

const WELCOME_MESSAGE: UiMessage = {
  id: "welcome",
  role: "assistant",
  content:
    "Chào bạn! Tôi là trợ lý bãi xe Smart Parking. Bạn cần kiểm tra chỗ trống trực tiếp, bảng giá hay ước tính phí gửi xe?",
  suggestions: INITIAL_SUGGESTIONS,
};

const VALID_GUEST_ROUTES = new Set<string>([
  "/",
  "/guest",
  "/guest/availability",
  "/guest/pricing",
  "/login",
  "/register",
]);

const MODE_BADGE_LABELS: Record<NonNullable<UiMessage["mode"]>, string> = {
  groq: "AI Groq",
  gemini: "AI Gemini",
  offline: "Trợ lý nhanh",
};

export function GuestChatbot() {
  const { navigate } = useRouter();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<UiMessage[]>([WELCOME_MESSAGE]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const listEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    listEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading, open]);

  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  const handleReset = () => {
    setMessages([WELCOME_MESSAGE]);
    setInput("");
  };

  const handleNavigateAction = (route: string) => {
    if (VALID_GUEST_ROUTES.has(route)) {
      navigate(route as RoutePath);
      setOpen(false);
    }
  };

  const sendMessage = async (rawText: string) => {
    const text = rawText.trim();
    if (!text || loading) return;

    const history: ChatHistoryItem[] = messages
      .filter((m) => m.id !== "welcome")
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.content }));

    const userMsg: UiMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: text,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const res = await postPublicChat({ message: text, history });
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: res.reply,
          mode: res.mode,
          actions: res.actions,
          suggestions: res.suggestions,
        },
      ]);
    } catch (err) {
      const detail =
        err instanceof ApiError
          ? err.detail
          : "Không thể kết nối trợ lý lúc này. Vui lòng thử lại sau.";
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          content: detail,
          suggestions: INITIAL_SUGGESTIONS.slice(0, 2),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendMessage(input);
  };

  return (
    <div className="chatbot-root" aria-live="polite">
      {open && (
        <section
          className="chatbot-panel"
          role="dialog"
          aria-modal="false"
          aria-label="Trợ lý Smart Parking"
        >
          <header className="chatbot-header">
            <div className="chatbot-header__title">
              <span className="radar-dot" aria-hidden="true" />
              <div>
                <strong>Trợ lý Smart Parking</strong>
                <span>Chỗ trống &amp; giá cập nhật trực tiếp</span>
              </div>
            </div>
            <div className="chatbot-header__actions">
              <button
                type="button"
                className="chatbot-icon-btn"
                onClick={handleReset}
                title="Làm mới cuộc trò chuyện"
                aria-label="Làm mới cuộc trò chuyện"
              >
                <RotateCcw size={15} />
              </button>
              <button
                type="button"
                className="chatbot-icon-btn"
                onClick={() => setOpen(false)}
                title="Đóng hộp chat"
                aria-label="Đóng hộp chat"
              >
                <X size={16} />
              </button>
            </div>
          </header>

          <div className="chatbot-messages">
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`chatbot-msg-wrap chatbot-msg-wrap--${msg.role}`}
              >
                {msg.role === "assistant" && msg.mode && (
                  <span
                    className={`chatbot-mode-badge chatbot-mode-badge--${msg.mode}`}
                    data-mode={msg.mode}
                  >
                    {MODE_BADGE_LABELS[msg.mode]}
                  </span>
                )}
                <div className={`chatbot-msg chatbot-msg--${msg.role}`}>
                  {msg.content}
                </div>

                {msg.role === "assistant" && msg.actions && msg.actions.length > 0 && (
                  <div className="chatbot-actions">
                    {msg.actions.map((act) => (
                      <button
                        key={`${msg.id}-${act.label}`}
                        type="button"
                        className="chatbot-action-btn"
                        onClick={() => handleNavigateAction(act.route)}
                      >
                        {act.label}
                      </button>
                    ))}
                  </div>
                )}

                {msg.role === "assistant" &&
                  msg.id === messages[messages.length - 1]?.id &&
                  msg.suggestions &&
                  msg.suggestions.length > 0 && (
                    <div className="chatbot-suggestions">
                      {msg.suggestions.map((sug) => (
                        <button
                          key={sug}
                          type="button"
                          className="chatbot-pill"
                          disabled={loading}
                          onClick={() => void sendMessage(sug)}
                        >
                          {sug}
                        </button>
                      ))}
                    </div>
                  )}
              </div>
            ))}

            {loading && (
              <div className="chatbot-msg-wrap chatbot-msg-wrap--assistant">
                <div className="chatbot-msg chatbot-msg--assistant chatbot-typing">
                  <span className="chatbot-typing__dot" />
                  <span className="chatbot-typing__dot" />
                  <span className="chatbot-typing__dot" />
                  <span>Đang trả lời...</span>
                </div>
              </div>
            )}

            <div ref={listEndRef} />
          </div>

          <form className="chatbot-input-bar" onSubmit={handleSubmit}>
            <input
              ref={inputRef}
              type="text"
              className="chatbot-input"
              maxLength={400}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Hỏi chỗ trống, bảng giá, tính phí..."
              disabled={loading}
              aria-label="Nhập câu hỏi cho trợ lý bãi xe"
            />
            <button
              type="submit"
              className="chatbot-send-btn"
              disabled={loading || !input.trim()}
              aria-label="Gửi câu hỏi"
            >
              <ArrowUp size={16} />
            </button>
          </form>
        </section>
      )}

      <button
        type="button"
        className={`chatbot-fab ${open ? "is-open" : ""}`}
        onClick={() => setOpen((prev) => !prev)}
        aria-label={open ? "Đóng trợ lý bãi xe" : "Mở trợ lý bãi xe"}
        aria-expanded={open}
      >
        {open ? <X size={21} /> : <MessageCircle size={22} />}
        {!open && <span className="chatbot-fab__dot" aria-hidden="true" />}
      </button>
    </div>
  );
}

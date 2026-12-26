/** Browser Web Speech API helper (vi-VN) with per-tab mute toggle and polling deduplication. */

const SPEECH_KEY = "sp_speech_enabled_v1";
let lastSpokenKey = "";

export function isSpeechSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";
}

export function isSpeechEnabled(): boolean {
  try {
    const raw = window.sessionStorage.getItem(SPEECH_KEY);
    if (raw === "false") return false;
    return true;
  } catch {
    return true;
  }
}

export function setSpeechEnabled(enabled: boolean): void {
  try {
    window.sessionStorage.setItem(SPEECH_KEY, enabled ? "true" : "false");
  } catch {
    // Ignore storage quota errors
  }
  if (!enabled && isSpeechSupported()) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore
    }
  }
}

export function speakVietnamese(text: string, dedupeKey?: string): boolean {
  if (!isSpeechEnabled() || !isSpeechSupported()) return false;
  const clean = text.trim();
  if (!clean) return false;
  if (dedupeKey && dedupeKey === lastSpokenKey) return false;
  if (dedupeKey) {
    lastSpokenKey = dedupeKey;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(clean);
    utterance.lang = "vi-VN";
    utterance.rate = 1.0;
    utterance.pitch = 1.0;
    const voices = window.speechSynthesis.getVoices();
    const viVoice = voices.find((v) => v.lang.toLowerCase().startsWith("vi"));
    if (viVoice) {
      utterance.voice = viVoice;
    }
    window.speechSynthesis.speak(utterance);
    return true;
  } catch {
    return false;
  }
}

export function resetSpeechDedupe(): void {
  lastSpokenKey = "";
}

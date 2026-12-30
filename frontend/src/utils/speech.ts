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

/**
 * Format license plate for natural Vietnamese speech synthesis:
 * strips '-', '.', '_' so TTS does not read punctuation, separates letter/digit groups,
 * and splits 5-digit suffix into 3+2 digits (e.g. "51A-123.45" -> "51 A 123 45").
 */
export function formatPlateForSpeech(plate?: string | null): string {
  if (!plate) return "";
  const cleaned = plate
    .trim()
    .toUpperCase()
    .replace(/[-._]+/g, " ")
    .replace(/([A-Z])(\d)/g, "$1 $2")
    .replace(/(\d)([A-Z])/g, "$1 $2")
    .replace(/\b(\d{3})(\d{2})\b/g, "$1 $2")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned;
}

/**
 * Format parking slot code for natural Vietnamese speech synthesis
 * (e.g. "A01" -> "A 0 1", "B08" -> "B 0 8").
 */
export function formatSlotForSpeech(slot?: string | null): string {
  if (!slot) return "";
  const cleaned = slot
    .trim()
    .toUpperCase()
    .replace(/[-._]+/g, " ")
    .replace(/([A-Z])(\d)/g, "$1 $2")
    .replace(/(\d)(?=\d)/g, "$1 ")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned;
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
    utterance.rate = 0.95;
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

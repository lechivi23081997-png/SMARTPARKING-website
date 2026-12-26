import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  loginAccount,
  logoutAccount,
  registerAccount,
  registerAccountComplete,
  UNAUTHORIZED_EVENT,
} from "../api/client";
import type { AccountPublic, CompleteRegisterResponse, RoleCode } from "../types/api";

const STORAGE_KEY = "smart_parking_auth_v1";

interface StoredAuth {
  token: string;
  account: AccountPublic;
}

function readStoredAuth(): StoredAuth | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredAuth>;
    if (typeof parsed.token === "string" && parsed.token && parsed.account && typeof parsed.account.id === "number") {
      return { token: parsed.token, account: parsed.account };
    }
    return null;
  } catch {
    return null;
  }
}

interface AuthContextValue {
  token: string | null;
  account: AccountPublic | null;
  role: RoleCode | null;
  isAuthenticated: boolean;
  sessionNotice: string | null;
  login: (phone: string, password: string) => Promise<AccountPublic>;
  register: (payload: { phone: string; password: string; full_name: string; email?: string | null }) => Promise<AccountPublic>;
  registerComplete: (payload: {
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
  }) => Promise<CompleteRegisterResponse>;
  logout: () => Promise<void>;
  clearSession: (notice?: string) => void;
  dismissSessionNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [auth, setAuth] = useState<StoredAuth | null>(() => readStoredAuth());
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  const persist = useCallback((next: StoredAuth | null) => {
    setAuth(next);
    try {
      if (next) {
        window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } else {
        window.sessionStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      // Ignore storage quota errors
    }
  }, []);

  const clearSession = useCallback(
    (notice?: string) => {
      persist(null);
      if (notice) {
        setSessionNotice(notice);
      }
    },
    [persist],
  );

  useEffect(() => {
    const handleUnauthorized = () => {
      clearSession("Phiên đăng nhập đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại.");
    };
    window.addEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
  }, [clearSession]);

  const login = useCallback(
    async (phone: string, password: string): Promise<AccountPublic> => {
      const res = await loginAccount(phone, password);
      setSessionNotice(null);
      persist({ token: res.access_token, account: res.account });
      return res.account;
    },
    [persist],
  );

  const register = useCallback(
    async (payload: {
      phone: string;
      password: string;
      full_name: string;
      email?: string | null;
    }): Promise<AccountPublic> => {
      const res = await registerAccount(payload);
      setSessionNotice(null);
      persist({ token: res.access_token, account: res.account });
      return res.account;
    },
    [persist],
  );

  const registerComplete = useCallback(
    async (payload: {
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
    }): Promise<CompleteRegisterResponse> => {
      const res = await registerAccountComplete(payload);
      setSessionNotice(null);
      persist({ token: res.access_token, account: res.account });
      return res;
    },
    [persist],
  );

  const logout = useCallback(async () => {
    const currentToken = auth?.token;
    setSessionNotice(null);
    persist(null);
    if (currentToken) {
      try {
        await logoutAccount(currentToken);
      } catch {
        // Ignore if token was already expired/revoked
      }
    }
  }, [auth?.token, persist]);

  const dismissSessionNotice = useCallback(() => {
    setSessionNotice(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      token: auth?.token ?? null,
      account: auth?.account ?? null,
      role: (auth?.account.role as RoleCode | undefined) ?? null,
      isAuthenticated: Boolean(auth?.token && auth?.account),
      sessionNotice,
      login,
      register,
      registerComplete,
      logout,
      clearSession,
      dismissSessionNotice,
    }),
    [auth, sessionNotice, login, register, registerComplete, logout, clearSession, dismissSessionNotice],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { AreaRole } from "../types/parking";

export type RoutePath =
  | "/"
  | "/login"
  | "/register"
  | "/guest"
  | "/guest/pricing"
  | "/guest/availability"
  | "/user"
  | "/user/vehicles"
  | "/user/booking"
  | "/user/sessions"
  | "/monitor"
  | "/operator"
  | "/operator/spots"
  | "/operator/logs"
  | "/gate-qr"
  | "/admin"
  | "/admin/zones"
  | "/admin/users"
  | "/admin/revenue"
  | "/admin/advanced"
  | "/admin/system";

const VALID_ROUTES = new Set<RoutePath>([
  "/",
  "/login",
  "/register",
  "/guest",
  "/guest/pricing",
  "/guest/availability",
  "/user",
  "/user/vehicles",
  "/user/booking",
  "/user/sessions",
  "/monitor",
  "/operator",
  "/operator/spots",
  "/operator/logs",
  "/gate-qr",
  "/admin",
  "/admin/zones",
  "/admin/users",
  "/admin/revenue",
  "/admin/advanced",
  "/admin/system",
]);

function normalizePath(raw: string): RoutePath {
  const cleaned = raw.trim().replace(/^#/, "").replace(/\/+$/, "") || "/";
  if (cleaned === "/guest") return "/";
  if (cleaned === "/operator") return "/monitor";
  if (cleaned === "/admin/system") return "/admin/advanced";
  if (VALID_ROUTES.has(cleaned as RoutePath)) {
    return cleaned as RoutePath;
  }
  return "/";
}

function parseCurrentRoute(): RoutePath {
  const hashRaw = window.location.hash.replace(/^#/, "");
  if (hashRaw && hashRaw.startsWith("/")) {
    return normalizePath(hashRaw);
  }
  return normalizePath(window.location.pathname);
}

export function getAreaFromPath(path: RoutePath): AreaRole {
  if (path === "/gate-qr") return "kiosk";
  if (path.startsWith("/user")) return "user";
  if (path.startsWith("/monitor") || path.startsWith("/operator")) return "operator";
  if (path.startsWith("/admin")) return "admin";
  return "guest";
}

interface RouterContextValue {
  path: RoutePath;
  area: AreaRole;
  navigate: (nextPath: RoutePath) => void;
  switchArea: (targetArea: AreaRole) => void;
}

const RouterContext = createContext<RouterContextValue | null>(null);

export function RouterProvider({ children }: { children: ReactNode }) {
  const [path, setPath] = useState<RoutePath>(() => parseCurrentRoute());

  useEffect(() => {
    const onPopState = () => {
      setPath(parseCurrentRoute());
    };
    window.addEventListener("popstate", onPopState);
    window.addEventListener("hashchange", onPopState);
    return () => {
      window.removeEventListener("popstate", onPopState);
      window.removeEventListener("hashchange", onPopState);
    };
  }, []);

  const navigate = useCallback((nextPath: RoutePath) => {
    const normalized = normalizePath(nextPath);
    const useHash = window.location.hash.startsWith("#/");
    if (useHash) {
      const targetHash = `#${normalized}`;
      if (window.location.hash !== targetHash) {
        window.location.hash = targetHash;
      }
    } else if (window.location.pathname !== normalized || window.location.hash) {
      window.history.pushState({}, "", normalized);
    }
    setPath(normalized);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  const switchArea = useCallback(
    (targetArea: AreaRole) => {
      if (targetArea === "guest") {
        navigate("/");
      } else if (targetArea === "operator") {
        navigate("/monitor");
      } else if (targetArea === "kiosk") {
        navigate("/gate-qr");
      } else {
        navigate(`/${targetArea}` as RoutePath);
      }
    },
    [navigate],
  );

  const value = useMemo(
    () => ({
      path,
      area: getAreaFromPath(path),
      navigate,
      switchArea,
    }),
    [path, navigate, switchArea],
  );

  return <RouterContext.Provider value={value}>{children}</RouterContext.Provider>;
}

export function useRouter(): RouterContextValue {
  const ctx = useContext(RouterContext);
  if (!ctx) {
    throw new Error("useRouter must be used inside RouterProvider");
  }
  return ctx;
}

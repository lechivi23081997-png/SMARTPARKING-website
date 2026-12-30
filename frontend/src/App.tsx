import {
  Map,
  MapPin,
  QrCode,
  Settings2,
  UserCircle,
  Users,
  Video,
  Wallet,
} from "lucide-react";
import { AuthGate } from "./components/AuthGate";
import { TestGuideButton } from "./components/TestGuideButton";
import { AuthProvider } from "./context/AuthContext";
import { RouterProvider, useRouter } from "./context/RouterContext";
import { ToastProvider } from "./context/ToastContext";
import { GuestLayout } from "./layouts/GuestLayout";
import { WorkspaceLayout, type NavItem } from "./layouts/WorkspaceLayout";
import { AdminDashboardPage } from "./modules/admin/AdminDashboardPage";
import { AdminSystemPage } from "./modules/admin/AdminSystemPage";
import { AdminUsersPage } from "./modules/admin/AdminUsersPage";
import { AdminZonesPage } from "./modules/admin/AdminZonesPage";
import { LoginPage } from "./modules/auth/LoginPage";
import { RegisterPage } from "./modules/auth/RegisterPage";
import { GuestAvailabilityPage } from "./modules/guest/GuestAvailabilityPage";
import { GuestHomePage } from "./modules/guest/GuestHomePage";
import { GuestPricingPage } from "./modules/guest/GuestPricingPage";
import { GateKioskPage } from "./modules/kiosk/GateKioskPage";
import { OperatorLogsPage } from "./modules/operator/OperatorLogsPage";
import { OperatorMonitorPage } from "./modules/operator/OperatorMonitorPage";
import { OperatorSpotsPage } from "./modules/operator/OperatorSpotsPage";
import { UserBookingPage } from "./modules/user/UserBookingPage";
import { UserOverviewPage } from "./modules/user/UserOverviewPage";
import { UserSessionsPage } from "./modules/user/UserSessionsPage";
import { UserVehiclesPage } from "./modules/user/UserVehiclesPage";

const USER_NAV: NavItem[] = [
  { path: "/user", label: "Bãi xe & Đặt chỗ", icon: <MapPin size={17} /> },
  { path: "/user/sessions", label: "Gửi xe & Thanh toán", icon: <QrCode size={17} /> },
  { path: "/user/vehicles", label: "Tài khoản", icon: <UserCircle size={17} /> },
];

const OPERATOR_NAV: NavItem[] = [
  { path: "/monitor", label: "Trạm giám sát 2×4", icon: <Video size={17} /> },
  { path: "/operator/spots", label: "Bản đồ ô đỗ", icon: <Map size={17} /> },
  { path: "/operator/logs", label: "Nhật ký Ra — Vào", icon: <Settings2 size={17} /> },
];

const ADMIN_NAV: NavItem[] = [
  { path: "/admin", label: "Bãi đỗ xe", icon: <Map size={17} /> },
  { path: "/admin/users", label: "Khách hàng", icon: <Users size={17} /> },
  { path: "/admin/revenue", label: "Doanh thu", icon: <Wallet size={17} /> },
  { path: "/admin/advanced", label: "Nâng cao", icon: <Settings2 size={17} /> },
];

function AppRoutes() {
  const { path, area } = useRouter();

  if (path === "/gate-qr") {
    return <GateKioskPage />;
  }

  if (path === "/login") {
    return (
      <GuestLayout>
        <LoginPage />
      </GuestLayout>
    );
  }

  if (path === "/register") {
    return (
      <GuestLayout>
        <RegisterPage />
      </GuestLayout>
    );
  }

  if (area === "guest") {
    return (
      <GuestLayout>
        {path === "/guest/pricing" && <GuestPricingPage />}
        {path === "/guest/availability" && <GuestAvailabilityPage />}
        {(path === "/" || path === "/guest") && <GuestHomePage />}
      </GuestLayout>
    );
  }

  if (area === "user") {
    return (
      <WorkspaceLayout
        area="user"
        areaTitle="Khách hàng"
        areaSubtitle="Đặt chỗ & Thanh toán QR"
        navItems={USER_NAV}
      >
        <AuthGate requiredRoles={["user"]} areaLabel="Khách hàng">
          {path === "/user/vehicles" && <UserVehiclesPage />}
          {path === "/user/booking" && <UserBookingPage />}
          {path === "/user/sessions" && <UserSessionsPage />}
          {path === "/user" && <UserOverviewPage />}
        </AuthGate>
      </WorkspaceLayout>
    );
  }

  if (path === "/monitor") {
    return (
      <AuthGate requiredRoles={["operator", "admin"]} areaLabel="Trạm giám sát cổng">
        <OperatorMonitorPage />
      </AuthGate>
    );
  }

  if (area === "operator") {
    return (
      <WorkspaceLayout
        area="operator"
        areaTitle="Nhân viên trực cổng"
        areaSubtitle="Điều khiển Cổng Vào / Ra"
        navItems={OPERATOR_NAV}
      >
        <AuthGate requiredRoles={["operator", "admin"]} areaLabel="Nhân viên trực cổng">
          {path === "/operator/spots" && <OperatorSpotsPage />}
          {path === "/operator/logs" && <OperatorLogsPage />}
        </AuthGate>
      </WorkspaceLayout>
    );
  }

  return (
    <WorkspaceLayout
      area="admin"
      areaTitle="Quản trị hệ thống"
      areaSubtitle="Quản lý bãi đỗ xe"
      navItems={ADMIN_NAV}
    >
      <AuthGate requiredRoles={["admin"]} areaLabel="Quản trị hệ thống">
        {path === "/admin/users" && <AdminUsersPage />}
        {path === "/admin/revenue" && <AdminDashboardPage />}
        {(path === "/admin/advanced" || path === "/admin/system") && <AdminSystemPage />}
        {(path === "/admin" || path === "/admin/zones") && <AdminZonesPage />}
      </AuthGate>
    </WorkspaceLayout>
  );
}

export function App() {
  return (
    <ToastProvider>
      <RouterProvider>
        <AuthProvider>
          <AppRoutes />
          <TestGuideButton />
        </AuthProvider>
      </RouterProvider>
    </ToastProvider>
  );
}

export default App;

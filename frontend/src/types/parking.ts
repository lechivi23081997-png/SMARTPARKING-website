export type AreaRole = "guest" | "user" | "operator" | "admin" | "kiosk";

export type VehicleType = "car" | "motorbike";

export type SpotStatus = "available" | "occupied" | "reserved" | "maintenance";

export type BookingStatus = "confirmed" | "cancelled" | "completed";

export type SessionStatus = "active" | "completed";

export type PaymentStatus = "unpaid" | "paid";

export type UserAccountStatus = "active" | "locked";

export interface ParkingZone {
  id: string;
  code: string;
  name: string;
  vehicleType: VehicleType;
  hourlyRateVnd: number;
  floor: string;
  description: string;
}

export interface ParkingSpot {
  id: string;
  zoneId: string;
  code: string;
  status: SpotStatus;
  currentPlate?: string;
  sensorOnline: boolean;
}

export interface Vehicle {
  id: string;
  ownerId: string;
  plateNumber: string;
  type: VehicleType;
  brand: string;
  color: string;
}

export interface Booking {
  id: string;
  userId: string;
  spotId: string;
  spotCode: string;
  zoneName: string;
  plateNumber: string;
  scheduledAt: string;
  status: BookingStatus;
}

export interface ParkingSession {
  id: string;
  userId: string;
  spotId: string;
  spotCode: string;
  plateNumber: string;
  vehicleType: VehicleType;
  checkInAt: string;
  checkOutAt?: string;
  durationMinutes: number;
  feeVnd: number;
  status: SessionStatus;
  paymentStatus: PaymentStatus;
}

export interface GateLane {
  id: string;
  name: string;
  direction: "in" | "out";
  barrierState: "closed" | "open";
  cameraStatus: "online" | "offline";
  lastDetectedPlate: string;
  lastConfidence: number;
  lastEventAt: string;
}

export interface GateLog {
  id: string;
  timestamp: string;
  gateName: string;
  plateNumber: string;
  action: "check_in" | "check_out" | "manual_open" | "denied";
  note: string;
}

export interface ManagedUser {
  id: string;
  fullName: string;
  email: string;
  phone: string;
  role: "user" | "operator" | "admin";
  status: UserAccountStatus;
  vehicleCount: number;
}

export interface PricingRule {
  id: string;
  vehicleType: VehicleType;
  label: string;
  firstTwoHoursVnd: number;
  extraHourVnd: number;
  overnightVnd: number;
  monthlyVnd: number;
}

import { AdminFleetMetric, DriverInfo } from './types';

export const MILESTONES = [
  'Xác định điểm',
  'Chọn loại xe',
  'Xác nhận cước',
  'Đón xe'
];

export const INITIAL_DRIVER: DriverInfo = {
  id: 'drv-01',
  name: 'Nguyễn Văn Hùng',
  rating: 4.95,
  tripCount: 2480,
  carModel: 'VinFast VF e34 (Xanh)',
  licensePlate: '29A - 888.68',
  color: 'Xanh Ngọc AloSM',
  phone: '0912 888 668',
  avatarUrl: 'https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=150&auto=format&fit=crop&q=80',
  etaMinutes: 7,
  distanceKm: 1.2,
  statusText: 'Đang di chuyển đến điểm đón',
  status: 'ready',
  currentLocationName: 'Tràng Tiền, Hoàn Kiếm',
  lat: 21.026,
  lng: 105.851,
};

export const MOCK_ADMIN_METRICS: AdminFleetMetric = {
  totalRevenueToday: 32450000,
  totalTripsToday: 384,
  onlineDrivers: 142,
  activeTrips: 28,
  aiAccuracyPercent: 98.8,
  avgDispatchTimeSeconds: 11.4,
};

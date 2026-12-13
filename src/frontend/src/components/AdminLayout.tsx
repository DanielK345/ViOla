import React, { useMemo, useState } from 'react';
import {
  ShieldAlert,
  BarChart3,
  Users,
  Headphones,
  FileAudio,
  Activity,
  PhoneForwarded,
  Server,
  Sliders,
  DollarSign,
  TrendingUp,
  Search,
  Filter,
  Volume2,
  Sparkles,
  PhoneCall,
  Play,
  Pause,
  Clock,
  ArrowRight,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Layers,
  Zap,
  Radio,
  Building,
  Key,
  ToggleLeft,
  ToggleRight,
  ChevronRight,
  PhoneOff,
  Percent,
} from 'lucide-react';
import { MOCK_ADMIN_METRICS } from '../data';
import { SimulatedBlock, SimulatedValue } from '../ui/simulated';
import { formatDateTime, formatDuration, formatMinutes, formatPercent } from '@/lib/format';
import {
  CALL_OUTCOME_LABEL,
  HANDOFF_REASON_LABEL,
  RESOLUTION_REASON_LABEL,
} from '@/lib/labels';
import { operatorTagOf } from '@/live/queue-view-model';
import type { CallFunnel, Roster } from '@/lib/ops-stats';
import {
  handledCountFor,
  liveStatusOf,
  shiftBreakdown,
  sortByAvailability,
  tallyHandled,
  tallyLive,
} from '@/lib/operator-roster';
import type { CallLogRecord, ManagedUser, OperatorPresence, SpanLatency } from '@/lib/types';
import { soundFx } from '../utils/speech';
import {
  TechSystemOverview, TechTransfer, TechProviders, TechThresholds,
} from './AdminTechViews';

export type AdminMenuTab =
  // Vận hành
  | 'op_overview'      // Tổng quan kinh doanh
  | 'op_dispatchers'   // Tổng đài viên NV2
  | 'op_trips_audio'   // Nhật ký cuốc xe & ghi âm
  // Kỹ thuật - Chất lượng
  | 'tech_sys_overview'// Độ trễ theo span
  | 'tech_transfer'    // Kết quả & chuyển giao
  // Kỹ thuật - Hệ thống
  | 'tech_providers'   // Nhà cung cấp
  | 'tech_thresholds'; // Ngưỡng

interface AdminLayoutProps {
  /** Counts and means over `GET /calls`. */
  funnel: CallFunnel;
  /** Role and availability counts over `GET /admin/users`. */
  roster: Roster;
  /** The operator rows of that same list. */
  operators: ManagedUser[];
  /**
   * Live sign-ins, keyed by both `id` and `employeeId`.
   *
   * The roster's own `shiftStatus` column is not this. An admin edits it by
   * hand; nothing writes it when an operator signs in and nothing clears it
   * when they go home, so it drifted until this screen read «0 rảnh · 15 bận»
   * for an office with nobody in it. An operator missing from this map is off
   * shift, whatever their profile says.
   */
  presenceOf: Map<string, OperatorPresence>;
  /**
   * `GET /admin/latency`. A span the gateway has never observed is absent from
   * this map, not zero — the technical view renders «—» for it, which is a
   * different statement from «0 ms».
   */
  latency: Record<string, SpanLatency>;
  /** Call log records, newest first. */
  logs: CallLogRecord[];
  /** `GET /health`, or null while it is still being asked. */
  health: { status: string; env: string } | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}

/**
 * The administration console.
 *
 * Everything on the two operational screens is now a count or a mean over rows
 * the gateway returned — see `lib/ops-stats.ts`, which is deliberate about
 * what it refuses to compute. Whatever the backend cannot supply is still
 * drawn, because the design says so, and marked, because honesty says so.
 */
export const AdminLayout: React.FC<AdminLayoutProps> = ({
  funnel,
  roster,
  operators,
  presenceOf,
  latency,
  logs,
  health,
  loading,
  error,
  onRefresh,
}) => {
  // All of this is a pure function of two lists — see `lib/operator-roster.ts`,
  // which is also where the bug that lived here is written down: the badge
  // matched a person on either identifier while the tally beside it matched on
  // one, so the same operator could read «tạm nghỉ» and count as absent.
  const statusOf = (operator: ManagedUser) => liveStatusOf(operator, presenceOf);
  const liveOperators = useMemo(() => tallyLive(operators, presenceOf), [operators, presenceOf]);
  const sortedOperators = useMemo(
    () => sortByAvailability(operators, presenceOf),
    [operators, presenceOf],
  );
  const handledCounts = useMemo(() => tallyHandled(logs), [logs]);

  const [activeTab, setActiveTab] = useState<AdminMenuTab>('op_overview');
  const [searchQuery, setSearchQuery] = useState('');
  const [playingAudioId, setPlayingAudioId] = useState<string | null>(null);

  const [maxCustomerWaitSeconds, setMaxCustomerWaitSeconds] = useState(15);
  const [isSaved, setIsSaved] = useState(false);

  const handleSaveSettings = () => {
    setIsSaved(true);
    soundFx.playChime('success');
    setTimeout(() => setIsSaved(false), 2500);
  };

  const togglePlayAudio = (id: string) => {
    if (playingAudioId === id) {
      setPlayingAudioId(null);
      soundFx.playChime('click');
    } else {
      setPlayingAudioId(id);
      soundFx.playChime('listen');
    }
  };

  return (
    <div
      id="admin-workspace"
      className="w-full max-w-[1440px] h-[880px] rounded-[28px] bg-[#f2fbfb] shadow-[0_24px_70px_rgba(8,56,58,0.18)] border-2 border-[#b9dcdc] flex flex-col overflow-hidden select-none"
    >
      {/* Top Header Bar */}
      <header className="flex-none h-[62px] bg-white border-b border-[#d3e9e9] px-6 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-[#08383a] text-[#40c0c0] flex items-center justify-center shadow-xs">
            <ShieldAlert size={18} />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-extrabold text-base tracking-tight text-[#08383a]">
                Quản trị ViOla
              </span>
              <span className="text-[12px] font-extrabold bg-[#106b45] text-white px-2 py-0.2 rounded-full">
                Vận hành &amp; Kỹ thuật
              </span>
            </div>
            <p className="text-[12px] text-[#456669]">Giám sát vận hành và cấu hình lõi thoại</p>
          </div>
        </div>

      </header>

      {/* Main Container: Left Sub-Menu Navigation + Right Workspace Screen */}
      <div className="flex-1 min-h-0 flex overflow-hidden">
        {/* Left Sidebar Menu */}
        <aside className="w-[260px] flex-none bg-white border-r border-[#d3e9e9] flex flex-col p-3.5 space-y-4 overflow-y-auto">
          {/* SECTION 1: VẬN HÀNH */}
          <div>
            <div className="text-[12px] font-black uppercase tracking-wider text-[#456669] px-2.5 pb-1.5 flex items-center gap-1.5">
              <BarChart3 size={13} className="text-[#106b45]" /> Vận hành
            </div>
            <div className="space-y-1">
              <button
                type="button"
                onClick={() => {
                  setActiveTab('op_overview');
                  soundFx.playChime('click');
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-bold transition-all text-left cursor-pointer ${
                  activeTab === 'op_overview'
                    ? 'bg-[#08383a] text-white shadow-xs'
                    : 'text-[#08383a] hover:bg-[#f2fbfb]'
                }`}
              >
                <span className="flex items-center gap-2">
                  <TrendingUp size={14} className={activeTab === 'op_overview' ? 'text-[#40c0c0]' : 'text-[#106b45]'} />
                  Tổng quan kinh doanh
                </span>
                {activeTab === 'op_overview' && <ChevronRight size={13} />}
              </button>

              <button
                type="button"
                onClick={() => {
                  setActiveTab('op_dispatchers');
                  soundFx.playChime('click');
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-bold transition-all text-left cursor-pointer ${
                  activeTab === 'op_dispatchers'
                    ? 'bg-[#08383a] text-white shadow-xs'
                    : 'text-[#08383a] hover:bg-[#f2fbfb]'
                }`}
              >
                <span className="flex items-center gap-2">
                  <Headphones size={14} className={activeTab === 'op_dispatchers' ? 'text-[#40c0c0]' : 'text-[#186a6a]'} />
                  Tổng đài viên
                </span>
                <span className={`text-[12px] font-mono px-1.5 py-0.2 rounded-full font-bold ${
                  activeTab === 'op_dispatchers' ? 'bg-[#1f7e7e] text-white' : 'bg-[#e2f4ea] text-[#106b45]'
                }`}>
                  {liveOperators.available} online
                </span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setActiveTab('op_trips_audio');
                  soundFx.playChime('click');
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-bold transition-all text-left cursor-pointer ${
                  activeTab === 'op_trips_audio'
                    ? 'bg-[#08383a] text-white shadow-xs'
                    : 'text-[#08383a] hover:bg-[#f2fbfb]'
                }`}
              >
                <span className="flex items-center gap-2">
                  <FileAudio size={14} className={activeTab === 'op_trips_audio' ? 'text-[#40c0c0]' : 'text-[#08383a]'} />
                  Nhật ký cuốc xe &amp; ghi âm
                </span>
                {activeTab === 'op_trips_audio' && <ChevronRight size={13} />}
              </button>
            </div>
          </div>

          <div className="h-px bg-[#e3f2f2]" />

          {/* SECTION 2: KỸ THUẬT · ĐO LƯỜNG */}
          <div>
            <div className="text-[12px] font-black uppercase tracking-wider text-[#456669] px-2.5 pb-1.5 flex items-center gap-1.5">
              <Activity size={13} className="text-[#186a6a]" /> Kỹ thuật · Đo lường
            </div>
            <div className="space-y-1">
              <button
                type="button"
                onClick={() => {
                  setActiveTab('tech_sys_overview');
                  soundFx.playChime('click');
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-bold transition-all text-left cursor-pointer ${
                  activeTab === 'tech_sys_overview'
                    ? 'bg-[#08383a] text-white shadow-xs'
                    : 'text-[#08383a] hover:bg-[#f2fbfb]'
                }`}
              >
                <span className="flex items-center gap-2">
                  <Server size={14} className={activeTab === 'tech_sys_overview' ? 'text-[#40c0c0]' : 'text-[#106b45]'} />
                  Độ trễ theo span
                </span>
                {activeTab === 'tech_sys_overview' && <ChevronRight size={13} />}
              </button>

              <button
                type="button"
                onClick={() => {
                  setActiveTab('tech_transfer');
                  soundFx.playChime('click');
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-bold transition-all text-left cursor-pointer ${
                  activeTab === 'tech_transfer'
                    ? 'bg-[#08383a] text-white shadow-xs'
                    : 'text-[#08383a] hover:bg-[#f2fbfb]'
                }`}
              >
                <span className="flex items-center gap-2">
                  <PhoneForwarded size={14} className={activeTab === 'tech_transfer' ? 'text-[#40c0c0]' : 'text-[#c2410c]'} />
                  Kết quả & chuyển giao
                </span>
                {activeTab === 'tech_transfer' && <ChevronRight size={13} />}
              </button>
            </div>
          </div>

          <div className="h-px bg-[#e3f2f2]" />

          {/* SECTION 3: KỸ THUẬT · CẤU HÌNH */}
          <div>
            <div className="text-[12px] font-black uppercase tracking-wider text-[#456669] px-2.5 pb-1.5 flex items-center gap-1.5">
              <Sliders size={13} className="text-[#08383a]" /> Kỹ thuật · Cấu hình
            </div>
            <div className="space-y-1">
              <button
                type="button"
                onClick={() => {
                  setActiveTab('tech_providers');
                  soundFx.playChime('click');
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-bold transition-all text-left cursor-pointer ${
                  activeTab === 'tech_providers'
                    ? 'bg-[#08383a] text-white shadow-xs'
                    : 'text-[#08383a] hover:bg-[#f2fbfb]'
                }`}
              >
                <span className="flex items-center gap-2">
                  <Building size={14} className={activeTab === 'tech_providers' ? 'text-[#40c0c0]' : 'text-[#106b45]'} />
                  Nhà cung cấp
                </span>
                {activeTab === 'tech_providers' && <ChevronRight size={13} />}
              </button>

              <button
                type="button"
                onClick={() => {
                  setActiveTab('tech_thresholds');
                  soundFx.playChime('click');
                }}
                className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-bold transition-all text-left cursor-pointer ${
                  activeTab === 'tech_thresholds'
                    ? 'bg-[#08383a] text-white shadow-xs'
                    : 'text-[#08383a] hover:bg-[#f2fbfb]'
                }`}
              >
                <span className="flex items-center gap-2">
                  <Sliders size={14} className={activeTab === 'tech_thresholds' ? 'text-[#40c0c0]' : 'text-[#186a6a]'} />
                  Ngưỡng
                </span>
                {activeTab === 'tech_thresholds' && <ChevronRight size={13} />}
              </button>
            </div>
          </div>
        </aside>

        {/* Right Main Screen Display */}
        <main className="flex-1 min-w-0 bg-[#f8fdfd] p-6 overflow-y-auto">
          {/* ======================================================== */}
          {/* 1. VẬN HÀNH - TỔNG QUAN KINH DOANH */}
          {/* ======================================================== */}
          {activeTab === 'op_overview' && (
            <div className="space-y-6">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-xl font-extrabold text-[#08383a] flex items-center gap-2">
                    <TrendingUp size={22} className="text-[#106b45]" /> Tổng quan Kinh doanh &amp; Vận hành
                  </h2>
                  <p className="text-xs text-[#456669]">Báo cáo doanh số cuốc xe, tỷ lệ hoàn thành và chất lượng dịch vụ hôm nay</p>
                </div>
                <div className="flex items-center gap-2 text-xs font-bold">
                  <span className="bg-[#e2f4ea] text-[#106b45] px-3 py-1.5 rounded-xl border border-[#bbf7d0]">
                    Kỳ báo cáo: Hôm nay ({new Date().toLocaleDateString('vi-VN')})
                  </span>
                </div>
              </div>

              {/* 4 Big KPI Cards */}
              <div className="grid grid-cols-4 gap-4">
                <div className="bg-white p-4 rounded-2xl border border-[#b9dcdc] shadow-xs">
                  <div className="flex items-center justify-between text-[#456669] mb-1">
                    <span className="text-[12px] font-bold uppercase tracking-wider">Tổng doanh thu</span>
                    <DollarSign size={16} className="text-[#106b45]" />
                  </div>
                  <div className="text-2xl font-extrabold font-mono text-[#106b45]">
                    <SimulatedValue need="tổng doanh thu và tổng số cuốc theo ngày — `GET /bookings` yêu cầu tham số `customer` và chỉ trả chuyến của một khách (`rest.py:404`), không endpoint nào cộng toàn hệ thống">
                      {MOCK_ADMIN_METRICS.totalRevenueToday.toLocaleString('vi-VN')} ₫
                    </SimulatedValue>
                  </div>
                  <div className="text-[12px] text-[#106b45] font-semibold flex items-center gap-1 mt-1">
                    <TrendingUp size={12} />{' '}
                    <SimulatedValue need="tổng doanh thu và tổng số cuốc theo ngày — `GET /bookings` yêu cầu tham số `customer` và chỉ trả chuyến của một khách (`rest.py:404`), không endpoint nào cộng toàn hệ thống">+18.4% so với trung bình tuần</SimulatedValue>
                  </div>
                </div>

                <div className="bg-white p-4 rounded-2xl border border-[#b9dcdc] shadow-xs">
                  <div className="flex items-center justify-between text-[#456669] mb-1">
                    <span className="text-[12px] font-bold uppercase tracking-wider">Tổng số cuộc gọi</span>
                    <PhoneCall size={16} className="text-[#186a6a]" />
                  </div>
                  <div className="text-2xl font-extrabold font-mono text-[#08383a]">
                    {funnel.total} cuộc
                  </div>
                  <div className="text-[12px] text-[#456669] flex items-center justify-between mt-1">
                    <span>
                      AI chốt tự động:{' '}
                      <strong>
                        {funnel.byOutcome.AI_COMPLETED} ({formatPercent(funnel.autonomyRate)})
                      </strong>
                    </span>
                  </div>
                </div>

                <div className="bg-white p-4 rounded-2xl border border-[#b9dcdc] shadow-xs">
                  <div className="flex items-center justify-between text-[#456669] mb-1">
                    <span className="text-[12px] font-bold uppercase tracking-wider">Đội xe trực tuyến</span>
                    <Users size={16} className="text-[#08383a]" />
                  </div>
                  <div className="text-2xl font-extrabold font-mono text-[#08383a]">
                    {roster.drivers.available + roster.drivers.onTrip} xe
                  </div>
                  <div className="text-[12px] text-[#106b45] font-semibold flex items-center gap-1 mt-1">
                    <span>Đang chở khách: <strong>{roster.drivers.onTrip} xe</strong></span>
                  </div>
                </div>

                <div className="bg-white p-4 rounded-2xl border border-[#b9dcdc] shadow-xs">
                  <div className="flex items-center justify-between text-[#456669] mb-1">
                    <span className="text-[12px] font-bold uppercase tracking-wider">Thời lượng cuộc gọi trung bình</span>
                    <Clock size={16} className="text-[#106b45]" />
                  </div>
                  <div className="text-2xl font-extrabold font-mono text-[#106b45]">
                    {funnel.meanDurationSeconds === null
                      ? '—'
                      : formatMinutes(funnel.meanDurationSeconds)}
                  </div>
                  <div className="text-[12px] text-[#456669] mt-1">
                    <SimulatedValue need="mốc so sánh với tổng đài truyền thống — không phép đo nào trong hệ thống sinh ra con số này">
                      Nhanh hơn tổng đài truyền thống 3.8 lần
                    </SimulatedValue>
                  </div>
                </div>
              </div>

              {/* Business Overview Insights & Breakdown */}
              <div className="grid grid-cols-3 gap-5">
                {/* Revenue by Car Type */}
                <SimulatedBlock
                  className="col-span-2"
                  title="Phân bổ Doanh thu theo Hạng Xe"
                  need="tổng doanh thu và tổng số cuốc theo ngày — `GET /bookings` yêu cầu tham số `customer` và chỉ trả chuyến của một khách (`rest.py:404`), không endpoint nào cộng toàn hệ thống"
                >

                  <div className="space-y-3">
                    <div>
                      <div className="flex justify-between text-xs font-bold mb-1">
                        <span className="text-[#08383a]">VinFast VF e34 (Taxi 4 chỗ Tiêu chuẩn)</span>
                        <span className="font-mono text-[#106b45]">18.420.000 ₫ (56.7%)</span>
                      </div>
                      <div className="w-full h-3 bg-[#e8f7f7] rounded-full overflow-hidden">
                        <div className="h-full bg-[#106b45] rounded-full" style={{ width: '56.7%' }} />
                      </div>
                    </div>

                    <div>
                      <div className="flex justify-between text-xs font-bold mb-1">
                        <span className="text-[#08383a]">VinFast VF 8 / Innova (Taxi 7 chỗ Gia đình)</span>
                        <span className="font-mono text-[#186a6a]">9.850.000 ₫ (30.4%)</span>
                      </div>
                      <div className="w-full h-3 bg-[#e8f7f7] rounded-full overflow-hidden">
                        <div className="h-full bg-[#1f7e7e] rounded-full" style={{ width: '30.4%' }} />
                      </div>
                    </div>

                    <div>
                      <div className="flex justify-between text-xs font-bold mb-1">
                        <span className="text-[#08383a]">Hyundai Accent / VF 5 (Tiết kiệm)</span>
                        <span className="font-mono text-[#08383a]">4.180.000 ₫ (12.9%)</span>
                      </div>
                      <div className="w-full h-3 bg-[#e8f7f7] rounded-full overflow-hidden">
                        <div className="h-full bg-[#08383a] rounded-full" style={{ width: '12.9%' }} />
                      </div>
                    </div>
                  </div>
                </SimulatedBlock>

                {/* Booking Channel Distribution */}
                <SimulatedBlock title="Kênh Đặt Cuốc" need="tỷ lệ kênh đặt cuốc — `Booking.booked_by` chỉ phân biệt `ai`/`operator`, không có kênh thiết bị">
                  <div className="space-y-3">
                    <div className="flex items-center justify-between p-2.5 bg-[#f2fbfb] rounded-xl border border-[#d3e9e9]">
                      <div className="flex items-center gap-2">
                        <span className="w-2.5 h-2.5 rounded-full bg-[#106b45]" />
                        <span className="text-xs font-bold text-[#08383a]">ViOla AI Voice Call</span>
                      </div>
                      <span className="text-xs font-mono font-black text-[#106b45]">68%</span>
                    </div>

                    <div className="flex items-center justify-between p-2.5 bg-[#f2fbfb] rounded-xl border border-[#d3e9e9]">
                      <div className="flex items-center gap-2">
                        <span className="w-2.5 h-2.5 rounded-full bg-[#1f7e7e]" />
                        <span className="text-xs font-bold text-[#08383a]">App Khách hàng</span>
                      </div>
                      <span className="text-xs font-mono font-black text-[#186a6a]">21%</span>
                    </div>

                    <div className="flex items-center justify-between p-2.5 bg-[#f2fbfb] rounded-xl border border-[#d3e9e9]">
                      <div className="flex items-center gap-2">
                        <span className="w-2.5 h-2.5 rounded-full bg-[#e65100]" />
                        <span className="text-xs font-bold text-[#08383a]">Tổng đài viên NV2</span>
                      </div>
                      <span className="text-xs font-mono font-black text-[#c2410c]">11%</span>
                    </div>
                  </div>
                </SimulatedBlock>
              </div>
            </div>
          )}

          {/* ======================================================== */}
          {/* 2. VẬN HÀNH - TỔNG ĐÀI VIÊN 2 */}
          {/* ======================================================== */}
          {activeTab === 'op_dispatchers' && (
            <div className="space-y-5">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-xl font-extrabold text-[#08383a] flex items-center gap-2">
                    <Headphones size={22} className="text-[#186a6a]" /> Quản lý Tổng đài viên
                  </h2>
                  <p className="text-xs text-[#456669]">Theo dõi ca trực, số cuốc đang xử lý và thời gian phản hồi của từng điều phối viên</p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-bold text-[#106b45] bg-[#e2f4ea] px-3 py-1.5 rounded-xl border border-[#bbf7d0]">
                    {shiftBreakdown(liveOperators)} · {roster.byRole.operator} tổng
                  </span>
                </div>
              </div>

              {/* Agent Grid */}
              <div className="grid grid-cols-3 gap-4">
                {sortedOperators
                  .map((operator) => ({
                    id: operator.employeeId ?? operator.id,
                    seat: (operator.employeeId ?? operator.id).replace(/\D/g, '').slice(-2) || '··',
                    name: operator.displayName,
                    // From who is signed in, not from `shiftStatus`. An
                    // operator with no console open is off shift whatever
                    // their profile column says — that column is what put
                    // «● Đang xử lý cuốc» beside people who had gone home.
                    status: statusOf(operator),
                    // Real, and it moves on its own as the log grows: every
                    // resolve writes `CallLogRecord.handledBy`. It replaced
                    // «tốc độ chốt», which was a dash — nothing anywhere
                    // records how long an operator took to close a ticket.
                    handled: handledCountFor(operator, handledCounts),
                    // SIMULATED — no per-operator workload or rating column
                    // exists on `ManagedUser`.
                    handlingCount: 0,
                    rating: 0,
                    role: operator.isActive ? 'Điều phối viên' : 'Đã khoá',
                  }))
                  .map((agent) => (
                  <div key={agent.id} className="bg-white rounded-2xl border border-[#b9dcdc] p-4 shadow-xs space-y-3">
                    <div className="flex items-start justify-between">
                      <div className="flex items-center gap-2.5 min-w-0">
                        {/* O vuong chi chua SO CA (2 ky tu) — day la thu duy nhat
                            vua trong 40px. Ma day du la mot truong rieng ben canh. */}
                        <div className="w-10 h-10 flex-none rounded-xl bg-[#08383a] text-white grid place-items-center font-mono font-bold text-[15px] leading-none">
                          {agent.seat}
                        </div>
                        <div className="min-w-0">
                          <div className="font-extrabold text-sm text-[#08383a] leading-snug">{agent.name}</div>
                          <div className="flex items-baseline gap-1.5">
                            <span className="font-mono text-[12px] font-bold text-[#186a6a] whitespace-nowrap">{agent.id}</span>
                            <span className="text-[12px] text-[#456669] leading-snug">{agent.role}</span>
                          </div>
                        </div>
                      </div>
                      <span className={`text-[12px] font-bold px-2 py-0.5 rounded-full ${
                        agent.status === 'available'
                          ? 'bg-[#e2f4ea] text-[#106b45] border border-[#a3e4c4]'
                          : agent.status === 'busy'
                          ? 'bg-[#fffdf0] text-[#b45309] border border-[#fde68a]'
                          : 'bg-[#f1f5f9] text-[#64748b] border border-[#cbd5e1]'
                      }`}>
                        {agent.status === 'available' ? '● Sẵn sàng' : agent.status === 'busy' ? '● Đang xử lý cuốc' : '○ Tạm nghỉ'}
                      </span>
                    </div>

                    <div className="grid grid-cols-3 gap-2 pt-2 border-t border-[#f2fbfb] text-center text-xs">
                      <div className="bg-[#f8fdfd] p-1.5 rounded-lg border border-[#e3f2f2]">
                        <span className="text-[12px] text-[#456669] block">Đang nhận</span>
                        <strong className="font-mono text-[#08383a]">
                          <SimulatedValue need="số cuốc đang xử lý và điểm đánh giá của từng tổng đài viên — `ManagedUser` không có hai cột này">{agent.handlingCount} cuốc</SimulatedValue>
                        </strong>
                      </div>
                      <div className="bg-[#f8fdfd] p-1.5 rounded-lg border border-[#e3f2f2]">
                        <span className="text-[12px] text-[#456669] block">Ca đã xử lý</span>
                        <strong className="font-mono text-[#106b45]">{agent.handled} ca</strong>
                      </div>
                      <div className="bg-[#f8fdfd] p-1.5 rounded-lg border border-[#e3f2f2]">
                        <span className="text-[12px] text-[#456669] block">Đánh giá</span>
                        <strong className="font-mono text-[#c2410c]">
                          <SimulatedValue need="số cuốc đang xử lý và điểm đánh giá của từng tổng đài viên — `ManagedUser` không có hai cột này">★ {agent.rating}</SimulatedValue>
                        </strong>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* ======================================================== */}
          {/* 3. VẬN HÀNH - NHẬT KÝ CUỐC XE & GHI ÂM */}
          {/* ======================================================== */}
          {activeTab === 'op_trips_audio' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-xl font-extrabold text-[#08383a] flex items-center gap-2">
                    <FileAudio size={22} className="text-[#106b45]" /> Nhật Ký Cuốc Xe &amp; Bản Ghi Âm Voice AI
                  </h2>
                  <p className="text-xs text-[#456669]">Danh sách toàn bộ cuộc gọi, nghe lại ghi âm và xem trích lục hội thoại</p>
                </div>
                <div className="flex items-center gap-2">
                  <div className="relative">
                    <Search size={14} className="absolute left-3 top-2.5 text-[#456669]" />
                    <input
                      type="text"
                      placeholder="Tìm mã cuốc, khách, số ĐT..."
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      className="pl-8 pr-3 py-1.5 bg-white border border-[#b9dcdc] rounded-xl text-xs text-[#08383a] w-[240px]"
                    />
                  </div>
                </div>
              </div>

              {/* Table of Trips with Audio Player */}
              <div className="bg-white rounded-2xl border border-[#b9dcdc] overflow-hidden shadow-xs">
                {/* `table-fixed`: the search box filters these rows, and auto
                    layout re-measured the widths on every keystroke. */}
                <table className="w-full table-fixed text-left text-xs border-collapse">
                  <colgroup>
                    <col className="w-[16%]" />
                    <col className="w-[14%]" />
                    <col className="w-[10%]" />
                    <col className="w-[22%]" />
                    <col className="w-[12%]" />
                    <col className="w-[14%]" />
                    <col className="w-[12%]" />
                  </colgroup>
                  <thead className="bg-[#f2fbfb] border-b border-[#d3e9e9] text-[#456669] uppercase font-extrabold text-[12px]">
                    <tr>
                      <th className="py-3 px-4">Mã cuộc gọi &amp; khách</th>
                      <th className="py-3 px-4">Bắt đầu · thời lượng</th>
                      <th className="py-3 px-4">Xử lý bởi</th>
                      <th className="py-3 px-4">Lý do chuyển giao</th>
                      <th className="py-3 px-4">Trích lục</th>
                      <th className="py-3 px-4">Ghi âm cuộc gọi</th>
                      <th className="py-3 px-4">Kết quả</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#f2fbfb]">
                    {logs
                      .filter(
                        (log) =>
                          searchQuery.trim() === '' ||
                          log.callId.toLowerCase().includes(searchQuery.trim().toLowerCase()) ||
                          log.customerPhoneMasked.includes(searchQuery.trim()),
                      )
                      .map((log) => (
                        <tr key={log.callId} className="hover:bg-[#f8fdfd] transition-colors">
                          <td className="py-3 px-4">
                            <div className="font-mono text-[12px] font-extrabold text-[#106b45]">
                              {log.callId}
                            </div>
                            <div className="font-mono text-[12px] text-[#456669]">
                              {log.customerPhoneMasked}
                            </div>
                          </td>
                          <td className="py-3 px-4 whitespace-nowrap">
                            <div className="text-[#08383a] font-medium">
                              {formatDateTime(log.startedAt)}
                            </div>
                            <div className="text-[12px] text-[#456669] font-mono">
                              {formatDuration(log.durationSeconds)}
                            </div>
                          </td>
                          {/* Who closed it. Null means the agent finished the
                              call alone — the only place «ViOla» is the honest
                              answer, because this table holds those calls too. */}
                          <td className="py-3 px-4">
                            <span
                              className={`inline-flex items-center rounded-full px-2 py-0.5 text-[12px] font-extrabold ${
                                log.handledBy
                                  ? 'bg-[#f2fbfb] font-mono text-[#08383a]'
                                  : 'bg-[#e4f8f8] text-[#186a6a]'
                              }`}
                              title={log.handledBy ?? 'Trợ lý ViOla xử lý trọn cuộc gọi'}
                            >
                              {operatorTagOf(log.handledBy) ?? 'ViOla'}
                            </span>
                          </td>
                          <td className="py-3 px-4 min-w-[200px]">
                            <span className="text-[#08383a]">
                              {log.handoffReason ? HANDOFF_REASON_LABEL[log.handoffReason] : '—'}
                            </span>
                            {/* Why the *operator* ended it — a different question
                                from the one above, which says why the agent gave up. */}
                            {log.resolutionReason && (
                              <span className="mt-1 block text-[12px] font-semibold text-[#456669]">
                                {RESOLUTION_REASON_LABEL[log.resolutionReason]}
                                {log.resolutionNote && (
                                  <span
                                    className="block truncate text-[11px] font-normal italic"
                                    title={log.resolutionNote}
                                  >
                                    “{log.resolutionNote}”
                                  </span>
                                )}
                              </span>
                            )}
                          </td>
                          <td className="py-3 px-4">
                            <span className="text-[#456669]">
                              {log.transcript.length} lượt{log.redacted ? ' · đã che PII' : ''}
                            </span>
                          </td>
                          <td className="py-3 px-4">
                            {log.recordingAvailable ? (
                              <button
                                type="button"
                                onClick={() => togglePlayAudio(log.callId)}
                                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl font-bold text-xs cursor-pointer transition-all ${
                                  playingAudioId === log.callId
                                    ? 'bg-[#106b45] text-white shadow-xs animate-pulse'
                                    : 'bg-[#e4f8f8] hover:bg-[#b9dcdc] text-[#08383a]'
                                }`}
                              >
                                {playingAudioId === log.callId ? <Pause size={13} /> : <Play size={13} />}
                                <span>
                                  {playingAudioId === log.callId ? 'Đang phát...' : 'Nghe ghi âm'}
                                </span>
                              </button>
                            ) : (
                              <span className="text-[12px] text-[#456669]">
                                Chưa bật đồng ý ghi âm — không có bản ghi
                              </span>
                            )}
                          </td>
                          <td className="py-3 px-4">
                            <span className="px-2.5 py-1 rounded-full text-[12px] font-bold bg-[#e2f4ea] text-[#106b45] border border-[#a3e4c4]">
                              {CALL_OUTCOME_LABEL[log.outcome]}
                            </span>
                          </td>
                        </tr>
                      ))}
                    {logs.length === 0 && (
                      <tr>
                        <td colSpan={6} className="py-6 px-4 text-center text-[#456669]">
                          {loading ? 'Đang tải nhật ký…' : 'Chưa có cuộc gọi nào được ghi nhận.'}
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* ======================================================== */}
          {/* MUC KY THUAT — 5 man, render tu src/techFacts.ts             */}
          {/* Ban truoc ve provider va nguong khong ton tai trong code:    */}
          {/* viola_whisper / fpt_ai / zalo_ai / elevenlabs /              */}
          {/* viola_telecom_v2 / gemini_flash, va nguong noiseThresholdDb. */}
          {/* Nam man nay lay so tu P-173/src va .env.example, co dan nguon.*/}
          {/* ======================================================== */}
          {activeTab === 'tech_sys_overview' && <TechSystemOverview latency={latency} />}
          {activeTab === 'tech_transfer' && <TechTransfer funnel={funnel} />}
          {activeTab === 'tech_providers' && <TechProviders />}
          {activeTab === 'tech_thresholds' && <TechThresholds />}
        </main>
      </div>
    </div>
  );
};

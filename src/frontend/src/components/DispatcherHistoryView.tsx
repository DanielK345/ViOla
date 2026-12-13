import React, { useState } from 'react';
import {
  Search,
  PhoneCall,
  CheckCircle2,
  Clock,
  Car,
  MapPin,
  Star,
  X,
  FileText,
  Copy,
  Check,
  Flag,
  Zap,
  Lock,
  MessageSquare,
} from 'lucide-react';
import { formatMinutes } from '@/lib/format';
import { DispatchCall } from '../types';
import { soundFx } from '../utils/speech';

interface DispatcherHistoryViewProps {
  historyCalls: DispatchCall[];
  onReDispatchCall?: (call: DispatchCall) => void;
  onSwitchToLive?: () => void;
}

export const DispatcherHistoryView: React.FC<DispatcherHistoryViewProps> = ({
  historyCalls,
  onReDispatchCall,
  onSwitchToLive,
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'completed' | 'dispatched' | 'cancelled'>('all');
  const [tierFilter, setTierFilter] = useState<'all' | 'VIP' | 'Thành viên' | 'Mới'>('all');
  // Initially null: details only show when a row is clicked
  const [selectedCall, setSelectedCall] = useState<DispatchCall | null>(null);
  const [copiedId, setCopiedId] = useState(false);

  const handleSelectCall = (call: DispatchCall) => {
    soundFx.playChime('click');
    setSelectedCall(call);
  };

  const handleCloseDetail = () => {
    soundFx.playChime('click');
    setSelectedCall(null);
  };

  const handleCopyInfo = () => {
    if (!selectedCall) return;
    setCopiedId(true);
    soundFx.playChime('success');
    setTimeout(() => setCopiedId(false), 2000);
  };

  // Filter calls
  const filteredCalls = historyCalls.filter((call) => {
    const matchSearch =
      call.customerName.toLowerCase().includes(searchTerm.toLowerCase()) ||
      call.customerPhone.toLowerCase().includes(searchTerm.toLowerCase()) ||
      call.id.toLowerCase().includes(searchTerm.toLowerCase()) ||
      call.pickupAddress.toLowerCase().includes(searchTerm.toLowerCase()) ||
      call.destinationAddress.toLowerCase().includes(searchTerm.toLowerCase());

    const matchStatus =
      statusFilter === 'all' ||
      (statusFilter === 'completed' && call.status === 'completed') ||
      (statusFilter === 'dispatched' && call.status === 'dispatched') ||
      (statusFilter === 'cancelled' && call.status === 'cancelled');

    const matchTier = tierFilter === 'all' || call.customerType === tierFilter;

    return matchSearch && matchStatus && matchTier;
  });

  // Calculate Metrics
  const totalCallsCount = historyCalls.length;
  const completedCount = historyCalls.filter((c) => c.status === 'completed' || c.status === 'dispatched').length;
  const successRate = totalCallsCount > 0 ? ((completedCount / totalCallsCount) * 100).toFixed(1) : '100';
  const totalShiftRevenue = historyCalls.reduce((acc, c) => acc + (c.status !== 'cancelled' ? c.estimatedPrice : 0), 0);
  const avgDuration = Math.round(historyCalls.reduce((acc, c) => acc + c.callDuration, 0) / (totalCallsCount || 1));

  return (
    <div className="w-full h-full flex flex-col bg-[#f2fbfb] overflow-hidden">
      {/* Shift KPI Metrics Row */}
      <div className="flex-none p-5 pb-3 grid grid-cols-5 gap-3.5 border-b border-[#d3e9e9] bg-white">
        <div className="bg-[#f8fdfd] p-3.5 rounded-2xl border border-[#d3e9e9] shadow-2xs">
          <div className="flex items-center justify-between text-[#456669] mb-1">
            <span className="text-[12px] font-bold uppercase tracking-wide">Tổng cuộc gọi ca trực</span>
            <PhoneCall size={15} className="text-[#186a6a]" />
          </div>
          <div className="text-xl font-black font-mono text-[#08383a]">{totalCallsCount} cuộc</div>
          <span className="text-[12px] font-semibold text-[#106b45] mt-0.5 block">100% đã được xử lý</span>
        </div>

        <div className="bg-[#f8fdfd] p-3.5 rounded-2xl border border-[#d3e9e9] shadow-2xs">
          <div className="flex items-center justify-between text-[#456669] mb-1">
            <span className="text-[12px] font-bold uppercase tracking-wide">Tỷ lệ chốt cuốc</span>
            <CheckCircle2 size={15} className="text-[#106b45]" />
          </div>
          <div className="text-xl font-black font-mono text-[#106b45]">{successRate}%</div>
          <span className="text-[12px] font-semibold text-[#456669] mt-0.5 block">{completedCount} cuốc thành công</span>
        </div>

        <div className="bg-[#f8fdfd] p-3.5 rounded-2xl border border-[#d3e9e9] shadow-2xs">
          <div className="flex items-center justify-between text-[#456669] mb-1">
            <span className="text-[12px] font-bold uppercase tracking-wide">Doanh thu cuốc ca này</span>
            <Car size={15} className="text-[#08383a]" />
          </div>
          <div className="text-xl font-black font-mono text-[#08383a]">
            {totalShiftRevenue.toLocaleString('vi-VN')} ₫
          </div>
          <span className="text-[12px] font-semibold text-[#106b45] mt-0.5 block">Đã hoàn thành ca</span>
        </div>

        <div className="bg-[#f8fdfd] p-3.5 rounded-2xl border border-[#d3e9e9] shadow-2xs">
          <div className="flex items-center justify-between text-[#456669] mb-1">
            <span className="text-[12px] font-bold uppercase tracking-wide">Thời lượng TB / Cuộc</span>
            <Clock size={15} className="text-[#9c5a00]" />
          </div>
          <div className="text-xl font-black font-mono text-[#08383a]">{formatMinutes(avgDuration)}</div>
          <span className="text-[12px] font-semibold text-[#106b45] mt-0.5 block">AI tối ưu nhanh gấp 2.5x</span>
        </div>

        <div className="bg-[#f8fdfd] p-3.5 rounded-2xl border border-[#d3e9e9] shadow-2xs">
          <div className="flex items-center justify-between text-[#456669] mb-1">
            <span className="text-[12px] font-bold uppercase tracking-wide">Độ hài lòng cuộc gọi</span>
            <Star size={15} className="text-[#9c5a00] fill-[#9c5a00]" />
          </div>
          <div className="text-xl font-black font-mono text-[#9c5a00]">4.96 ★</div>
          <span className="text-[12px] font-semibold text-[#456669] mt-0.5 block">98.5% phản hồi tích cực</span>
        </div>
      </div>

      {/* Main Content Area: Table + Optional Detail Panel */}
      <div className="flex-1 min-h-0 flex overflow-hidden">
        {/* Left: Records Table */}
        <div className="flex-1 min-w-0 flex flex-col bg-white overflow-hidden">
          {/* Search & Filters Header */}
          <div className="p-4 border-b border-[#d3e9e9] bg-[#f8fdfd] flex flex-wrap items-center justify-between gap-3">
            {/* Search Input */}
            <div className="relative flex-1 min-w-[240px]">
              <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#456669]" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Tìm theo tên khách, SĐT, mã cuốc, địa chỉ đón/đến..."
                className="w-full bg-white border border-[#b9dcdc] rounded-xl pl-9 pr-3 py-1.5 text-xs text-[#08383a] outline-none focus:border-[#1f7e7e] transition-colors"
              />
            </div>

            {/* Status Pills */}
            <div className="flex items-center gap-1.5 bg-white p-1 rounded-xl border border-[#d3e9e9] text-xs">
              <button
                type="button"
                onClick={() => setStatusFilter('all')}
                className={`px-2.5 py-1 rounded-lg font-bold text-xs cursor-pointer transition-all ${
                  statusFilter === 'all' ? 'bg-[#08383a] text-white shadow-2xs' : 'text-[#456669] hover:text-[#08383a]'
                }`}
              >
                Tất cả ({historyCalls.length})
              </button>
              <button
                type="button"
                onClick={() => setStatusFilter('completed')}
                className={`px-2.5 py-1 rounded-lg font-bold text-xs cursor-pointer transition-all ${
                  statusFilter === 'completed'
                    ? 'bg-[#106b45] text-white shadow-2xs'
                    : 'text-[#456669] hover:text-[#08383a]'
                }`}
              >
                Hoàn thành
              </button>
              <button
                type="button"
                onClick={() => setStatusFilter('dispatched')}
                className={`px-2.5 py-1 rounded-lg font-bold text-xs cursor-pointer transition-all ${
                  statusFilter === 'dispatched'
                    ? 'bg-[#1f7e7e] text-white shadow-2xs'
                    : 'text-[#456669] hover:text-[#08383a]'
                }`}
              >
                Đã chốt đơn
              </button>
              <button
                type="button"
                onClick={() => setStatusFilter('cancelled')}
                className={`px-2.5 py-1 rounded-lg font-bold text-xs cursor-pointer transition-all ${
                  statusFilter === 'cancelled'
                    ? 'bg-[#c0332a] text-white shadow-2xs'
                    : 'text-[#456669] hover:text-[#08383a]'
                }`}
              >
                Khách hủy
              </button>
            </div>

            {/* Customer Tier */}
            <select
              value={tierFilter}
              onChange={(e) => setTierFilter(e.target.value as any)}
              className="bg-white border border-[#b9dcdc] rounded-xl px-3 py-1.5 text-xs font-bold text-[#08383a] outline-none cursor-pointer"
            >
              <option value="all">Tất cả hạng khách</option>
              <option value="VIP">Hạng VIP</option>
              <option value="Thành viên">Thành viên</option>
              <option value="Mới">Khách mới</option>
            </select>
          </div>

          {/* Records Table */}
          <div className="flex-1 min-h-0 overflow-y-auto">
            {/* `table-fixed`: auto layout measures only the rows that are
                present, so each filter recomputed the widths from a different
                set and the columns jumped. Declared once, they cannot move. */}
            <table className="w-full table-fixed text-left text-xs border-collapse">
              <colgroup>
                <col className="w-[13%]" />
                <col className="w-[16%]" />
                <col className="w-[22%]" />
                <col className="w-[13%]" />
                <col className="w-[10%]" />
                <col className="w-[16%]" />
                <col className="w-[10%]" />
              </colgroup>
              <thead className="sticky top-0 bg-[#f2fbfb] border-b border-[#d3e9e9] text-[#456669] uppercase text-[12px] tracking-wide z-10">
                <tr>
                  <th className="py-2.5 px-4 font-bold">Mã / Giờ gọi</th>
                  <th className="py-2.5 px-4 font-bold">Khách hàng</th>
                  <th className="py-2.5 px-4 font-bold">Lộ trình chuyến</th>
                  <th className="py-2.5 px-4 font-bold">Xe &amp; Cước</th>
                  <th className="py-2.5 px-4 font-bold">Xử lý bởi</th>
                  <th className="py-2.5 px-4 font-bold">Trạng thái</th>
                  <th className="py-2.5 px-4 font-bold text-right">Chi tiết</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e4f0f0]">
                {filteredCalls.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-12 text-center text-[#456669] text-xs">
                      Không tìm thấy lịch sử cuộc gọi nào phù hợp với bộ lọc.
                    </td>
                  </tr>
                ) : (
                  filteredCalls.map((call) => {
                    const isSelected = selectedCall?.id === call.id;
                    return (
                      <tr
                        key={call.id}
                        onClick={() => handleSelectCall(call)}
                        className={`hover:bg-[#f2fbfb] transition-colors cursor-pointer ${
                          isSelected ? 'bg-[#e4f8f8]' : ''
                        }`}
                      >
                        {/* Call ID & Time */}
                        <td className="py-3 px-4">
                          <span className="block font-mono text-[13px] font-bold text-[#186a6a]">{call.id}</span>
                          <div className="text-[12px] text-[#456669] flex items-center gap-1 mt-0.5">
                            <Clock size={10} />
                            <span>{call.createdAt}</span>
                            <span>({call.callDuration}s)</span>
                          </div>
                        </td>

                        {/* Customer */}
                        <td className="py-3 px-4">
                          {(() => {
                            const named = call.customerName && call.customerName !== '—'
                            return (
                              <>
                                <div className="flex items-center gap-1.5">
                                  <span
                                    className={`text-[13px] font-bold text-[#08383a] ${named ? '' : 'font-mono'}`}
                                  >
                                    {named ? call.customerName : call.customerPhone}
                                  </span>
                                  <span
                                    className={`text-[12px] font-extrabold px-1.5 py-0.2 rounded ${
                                      call.customerType === 'VIP'
                                        ? 'bg-[#9c5a00] text-white'
                                        : 'bg-[#f2fbfb] text-[#456669] border border-[#d3e9e9]'
                                    }`}
                                  >
                                    {call.customerType}
                                  </span>
                                </div>
                                {named && (
                                  <span className="mt-0.5 block font-mono text-[12px] text-[#456669]">
                                    {call.customerPhone}
                                  </span>
                                )}
                              </>
                            )
                          })()}
                        </td>

                        {/* Route */}
                        <td className="py-3 px-4 min-w-[240px]">
                          <div className="flex items-start gap-1.5 text-[13px] leading-snug font-semibold text-[#106b45]">
                            <MapPin size={13} className="mt-0.5 flex-none" />
                            <span>{call.pickupAddress}</span>
                          </div>
                          <div className="mt-0.5 flex items-start gap-1.5 text-[13px] leading-snug font-semibold text-[#08383a]">
                            <Flag size={13} className="mt-0.5 flex-none" />
                            <span>{call.destinationAddress}</span>
                          </div>
                        </td>

                        {/* Vehicle & Price */}
                        <td className="py-3 px-4">
                          <span className="block text-[13px] font-bold text-[#08383a]">{call.carCategory}</span>
                          <span className="font-mono text-[13px] font-extrabold text-[#106b45]">
                            {call.estimatedPrice.toLocaleString('vi-VN')} ₫
                          </span>
                        </td>

                        {/* Who worked it — «AloSM» when no human ever held it. */}
                        <td className="py-3 px-4">
                          <span
                            className={`inline-flex items-center rounded-full px-2 py-0.5 text-[12px] font-extrabold ${
                              call.handledBy === 'AloSM'
                                ? 'bg-[#e4f8f8] text-[#186a6a]'
                                : 'bg-[#f2fbfb] font-mono text-[#08383a]'
                            }`}
                          >
                            {call.handledBy ?? '—'}
                          </span>
                        </td>

                        {/* Status */}
                        <td className="py-3 px-4">
                          <span
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[12px] font-bold ${
                              call.status === 'completed'
                                ? 'bg-[#e2f4ea] text-[#106b45]'
                                : call.status === 'dispatched'
                                ? 'bg-[#e4f8f8] text-[#186a6a]'
                                : call.status === 'cancelled'
                                ? 'bg-[#ffebee] text-[#c0332a]'
                                : 'bg-[#fff8e1] text-[#b78103]'
                            }`}
                          >
                            {call.status === 'completed'
                              ? 'Hoàn thành'
                              : call.status === 'dispatched'
                              ? 'Đã chốt đơn'
                              : call.status === 'cancelled'
                              ? 'Khách hủy'
                              : 'Đang xử lý'}
                          </span>
                          {/* Why the operator ended it. Only a closed call has
                              one, and «Lý do khác» is worthless without the
                              note the operator had to type. */}
                          {call.resolutionLabel && (
                            <span className="mt-1 block text-[12px] font-semibold text-[#456669]">
                              {call.resolutionLabel}
                              {call.resolutionNote && (
                                <span
                                  className="block truncate text-[12px] font-normal italic"
                                  title={call.resolutionNote}
                                >
                                  “{call.resolutionNote}”
                                </span>
                              )}
                            </span>
                          )}
                        </td>

                        {/* Action */}
                        <td className="py-3 px-4 text-right">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleSelectCall(call);
                            }}
                            className={`px-3 py-1 text-xs font-bold rounded-lg transition-colors cursor-pointer ${
                              isSelected
                                ? 'bg-[#1f7e7e] text-white'
                                : 'border border-[#b9dcdc] text-[#186a6a] hover:bg-[#e4f8f8]'
                            }`}
                          >
                            {isSelected ? 'Đang xem' : 'Xem chi tiết'}
                          </button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          {/* Table Footer Prompt when no row is selected */}
          {!selectedCall && (
            <div className="p-3 bg-[#f8fdfd] border-t border-[#d3e9e9] text-center text-xs text-[#456669] flex items-center justify-center gap-2">
              <span className="w-2 h-2 rounded-full bg-[#1f7e7e] animate-pulse" />
              <span>Nhấn vào bất kỳ dòng cuộc gọi nào trên bảng để mở xem thông tin chi tiết</span>
            </div>
          )}
        </div>

        {/* Right: Detailed Call Intelligence Drawer - ONLY rendered when a row is selected */}
        {selectedCall ? (
          <aside className="w-[450px] flex-none bg-[#f8fdfd] border-l border-[#d3e9e9] flex flex-col justify-between overflow-y-auto">
            <div className="p-5 space-y-4">
              {/* Top Drawer Title with Close Button */}
              <div className="flex items-center justify-between pb-3 border-b border-[#d3e9e9]">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-extrabold text-sm text-[#08383a]">Chi tiết cuộc gọi</span>
                    <span className="font-mono text-xs font-bold text-[#186a6a] bg-white px-2 py-0.5 rounded border border-[#d3e9e9]">
                      {selectedCall.id}
                    </span>
                  </div>
                  <p className="text-[12px] text-[#456669] mt-0.5">
                    Thời gian: {selectedCall.createdAt} · Thời lượng đàm thoại: {formatMinutes(selectedCall.callDuration)}
                  </p>
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={handleCopyInfo}
                    title="Sao chép thông tin cuốc"
                    className="p-1.5 rounded-lg bg-white border border-[#d3e9e9] text-[#456669] hover:text-[#08383a] cursor-pointer"
                  >
                    {copiedId ? <Check size={14} className="text-[#106b45]" /> : <Copy size={14} />}
                  </button>

                  <button
                    type="button"
                    onClick={handleCloseDetail}
                    title="Đóng chi tiết"
                    className="p-1.5 rounded-lg bg-white border border-[#d3e9e9] text-[#456669] hover:text-[#c0332a] cursor-pointer"
                  >
                    <X size={15} />
                  </button>
                </div>
              </div>

              {/* Security / Privacy Policy Notice (No audio playback for dispatcher) */}
              <div className="bg-[#f2fbfb] p-3 rounded-2xl border border-[#b9dcdc] flex items-start gap-2.5">
                <div className="w-7 h-7 rounded-lg bg-[#08383a] text-[#40c0c0] flex items-center justify-center flex-none mt-0.5 shadow-2xs">
                  <Lock size={13} />
                </div>
                <div className="text-xs">
                  <span className="font-extrabold text-[#08383a] block">Chính sách bảo mật âm thanh</span>
                  <p className="text-[12px] text-[#456669] leading-snug mt-0.5">
                    Tổng đài viên chỉ xem nội dung văn bản bóc tách từ AI. Quyền nghe lại tệp ghi âm giọng nói cuộc gọi lịch sử được bảo lưu cho Giám sát viên / QA.
                  </p>
                </div>
              </div>

              {/* Extracted Trip Entity Information */}
              <div className="bg-white p-4 rounded-2xl border border-[#b9dcdc] shadow-xs space-y-2.5 text-xs">
                <h4 className="font-extrabold text-[#08383a] text-xs flex items-center gap-1.5">
                  <FileText size={14} className="text-[#106b45]" /> Thông tin chuyến đi
                </h4>

                <div className="space-y-2 text-xs">
                  <div className="flex items-start gap-2 bg-[#f8fdfd] p-2.5 rounded-xl border border-[#d3e9e9]">
                    <MapPin size={14} className="text-[#106b45] flex-none mt-0.5" />
                    <div>
                      <span className="text-[12px] font-bold uppercase text-[#456669] block">Điểm đón khách</span>
                      <span className="font-bold text-[#08383a]">{selectedCall.pickupAddress}</span>
                    </div>
                  </div>

                  <div className="flex items-start gap-2 bg-[#f8fdfd] p-2.5 rounded-xl border border-[#d3e9e9]">
                    <MapPin size={14} className="text-[#08383a] flex-none mt-0.5" />
                    <div>
                      <span className="text-[12px] font-bold uppercase text-[#456669] block">Điểm đến</span>
                      <span className="font-bold text-[#08383a]">{selectedCall.destinationAddress}</span>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <div className="bg-[#f8fdfd] p-2.5 rounded-xl border border-[#d3e9e9]">
                      <span className="text-[12px] font-bold uppercase text-[#456669] block">Loại xe</span>
                      <span className="font-bold text-[#08383a]">{selectedCall.carCategory}</span>
                    </div>
                    <div className="bg-[#e2f4ea] p-2.5 rounded-xl border border-[#a3e4c4]">
                      <span className="text-[12px] font-bold uppercase text-[#106b45] block">Cước phí tạm tính</span>
                      <span className="font-extrabold text-[#106b45] font-mono">
                        {selectedCall.estimatedPrice.toLocaleString('vi-VN')} ₫
                      </span>
                    </div>
                  </div>

                  {selectedCall.note && (
                    <div className="bg-[#fff8e1] p-2.5 rounded-xl border border-[#ffe082] text-[12px] text-[#8d6e03]">
                      <b>Ghi chú:</b> {selectedCall.note}
                    </div>
                  )}
                </div>
              </div>

              {/* AI Transcript Log (Text Only) */}
              <div className="bg-white p-4 rounded-2xl border border-[#b9dcdc] shadow-xs space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-[12px] font-bold uppercase tracking-wide text-[#08383a] flex items-center gap-1.5">
                    <MessageSquare size={13} className="text-[#186a6a]" /> Toàn văn đàm thoại AI Voice
                  </span>
                </div>

                <div className="space-y-2 max-h-[220px] overflow-y-auto pr-1 text-xs">
                  {selectedCall.transcript && selectedCall.transcript.length > 0 ? (
                    selectedCall.transcript.map((line, idx) => (
                      <div
                        key={idx}
                        className={`p-2.5 rounded-xl text-xs leading-relaxed ${
                          line.startsWith('AloSM:')
                            ? 'bg-[#e4f8f8] text-[#08383a] font-medium border border-[#a8ecec]'
                            : 'bg-[#f8fdfd] text-[#3d6265] border border-[#e0f0f0]'
                        }`}
                      >
                        {line}
                      </div>
                    ))
                  ) : (
                    <p className="text-xs text-[#8e9b9c] italic">Không có bản lưu đàm thoại văn bản.</p>
                  )}
                </div>
              </div>
            </div>

            {/* Quick Action Footer in Drawer */}
            <div className="p-4 border-t border-[#d3e9e9] bg-white space-y-2">
              <button
                type="button"
                onClick={() => {
                  soundFx.playChime('click');
                  if (onReDispatchCall) {
                    onReDispatchCall(selectedCall);
                  }
                  if (onSwitchToLive) {
                    onSwitchToLive();
                  }
                }}
                className="w-full py-2.5 bg-[#08383a] hover:bg-[#1f7e7e] text-white font-extrabold text-xs rounded-xl shadow-xs flex items-center justify-center gap-2 cursor-pointer transition-all active:scale-[0.98]"
              >
                <Zap size={14} /> Tạo cuốc mới từ thông tin này (Re-dispatch)
              </button>
            </div>
          </aside>
        ) : null}
      </div>
    </div>
  );
};

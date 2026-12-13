import React, { useState } from 'react';
import {
  Mic,
  MicOff,
  Volume2,
  VolumeX,
  RotateCcw,
  Sparkles,
  Phone,
  Radio,
  ChevronDown,
  ChevronUp,
  Navigation,
  Send,
  Wifi,
  Battery,
  Headphones,
  PhoneOff,
} from 'lucide-react';
import { BookingState, CarOption, VoiceState } from '../types';
import { SimulatedBlock } from '../ui/simulated';
import { VoiceOrb } from './VoiceOrb';
import { AddressCard } from './AddressCard';
import { CarSelector } from './CarSelector';
import { FareBreakdown } from './FareBreakdown';
import { ScheduledRideCard } from './ScheduledRideCard';
import { DriverArrivingCard } from './DriverArrivingCard';
import { LiveChatPanel } from './LiveChatPanel';
import { QueueWaitNotice } from './QueueWaitNotice';
import { VoiceCallPanel } from './VoiceCallPanel';
import type { TranscriptEntry } from '@/lib/types';
import type { VoiceCallController } from '@/voice-call/use-voice-call';

interface AppLayoutProps {
  booking: BookingState;
  voice: VoiceState;
  /** Vehicle classes the gateway offers, priced by `POST /fares/quote`. */
  cars: CarOption[];
  /** The real map — see `live/live-trip-map.tsx`. */
  map: React.ReactNode;
  onConfirmBooking: () => void;
  confirmBlockedReason: string | null;
  confirmPending: boolean;
  onSelectCar: (index: number) => void;
  onQuickSay: (phrase: string) => void;
  onToggleMic: () => void;
  voiceInputAvailable?: boolean;
  onToggleAudio: () => void;
  onOpenManualModal: (type: 'pickup' | 'destination') => void;
  onResetRide: () => void;
  onManualTextSubmit: (text: string) => void;
  onTransferToDispatcher?: () => void;
  /**
   * Present once an operator has accepted (`HUMAN_ACTIVE`). While set, the
   * composer below sends `chat.send` instead of `text.input` — same input
   * field, different meaning (docs/PLAN.md Phase 2, P2.9). Absent for every
   * other state, so the AI-conversation composer is untouched when no
   * handoff is in progress.
   */
  chat?: {
    entries: TranscriptEntry[];
    onSend: (text: string) => void;
    closed: boolean;
    available?: boolean;
    emptyHint?: string;
  };
  /** Voice-call state/actions (docs/PLAN.md Phase 3) — always passed, unlike
   * `chat`, because the panel itself decides what to render per state and
   * needs `voiceCallAvailable` to know whether "Bắt đầu gọi" may show at
   * all right now. */
  voiceCall: VoiceCallController;
  voiceCallAvailable: boolean;
  /**
   * Còn bao nhiêu người chờ trước khách này, do máy chủ đếm.
   *
   * `null` là «không hiện gì» — chưa chuyển tổng đài hoặc đã được tiếp nhận;
   * `0` là «không còn ai trước bạn». Hai thứ khác nhau nên không gộp.
   */
  waitingAhead: number | null;
}

export const AppLayout: React.FC<AppLayoutProps> = ({
  booking,
  voice,
  cars,
  map,
  onConfirmBooking,
  confirmBlockedReason,
  confirmPending,
  onSelectCar,
  onQuickSay,
  onToggleMic,
  voiceInputAvailable = true,
  onToggleAudio,
  onOpenManualModal,
  onResetRide,
  onManualTextSubmit,
  onTransferToDispatcher,
  chat,
  voiceCall,
  voiceCallAvailable,
  waitingAhead,
}) => {
  const [typedInput, setTypedInput] = useState('');
  // Buoc 4 mo ra o trang thai thu gon: luc nay viec cua nguoi dung la doi va
  // doi chieu bien so, khong phai noi tiep. Van bam "Mo rong" de noi lai duoc.
  const [isVoicePanelCollapsed, setIsVoicePanelCollapsed] = useState(booking.stage === 3);
  const lastStageRef = React.useRef(booking.stage);
  if (lastStageRef.current !== booking.stage) {
    lastStageRef.current = booking.stage;
    setIsVoicePanelCollapsed(booking.stage === 3);
  }

  const formatTimer = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  };

  const handleInputSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = typedInput.trim();
    if (!trimmed) return;
    if (chat && !chat.closed && chat.available !== false) {
      chat.onSend(trimmed);
    } else if (chat) {
      return;
    } else {
      onManualTextSubmit(trimmed);
    }
    setTypedInput('');
  };

  return (
    <div
      id="app-device-frame"
      className="relative w-[393px] h-[852px] rounded-[54px] bg-[#08181a] p-3.5 shadow-[0_30px_90px_rgba(8,56,58,0.35)] border-[8px] border-[#183638] flex flex-col select-none overflow-hidden"
    >
      {/* Screen Frame Container */}
      <div className="relative w-full h-full rounded-[44px] bg-[#f2fbfb] overflow-hidden flex flex-col">
        {/* Dynamic Island / Top Notch */}
        <div className="absolute top-2.5 left-1/2 -translate-x-1/2 w-[126px] h-[35px] bg-black rounded-full z-50 flex items-center justify-between px-3.5 shadow-md">
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-[#1f7e7e]" />
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
          </div>
          <span className="text-[12px] font-mono font-bold text-white tracking-wider">
            {formatTimer(booking.callDurationSeconds)}
          </span>
        </div>

        {/* Top Header & Status Area (Matching Clean Minimal Design) */}
        <div className="pt-13 px-4 pb-3 bg-white border-b border-[#e3f2f2] z-20 flex flex-col gap-2.5 shadow-2xs">
          {/* Top Line: ViOla ● Đang gọi · 02:14  |  Chờ xác nhận điểm đến */}
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span className="font-extrabold text-base tracking-tight text-[#08383a]">
                ViOla
              </span>
              <span className="flex items-center gap-1.5 text-xs font-semibold text-[#08383a]/90">
                <span className="w-2.5 h-2.5 rounded-full bg-[#e2564c] animate-pulse inline-block" />
                <span>Đang gọi · {formatTimer(booking.callDurationSeconds)}</span>
              </span>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs font-bold text-[#186a6a]">
                {booking.stage === 0 && 'Chờ xác nhận điểm đến'}
                {booking.stage === 1 && 'Chờ chọn loại xe'}
                {booking.stage === 2 && 'Chờ xác nhận cước'}
              </span>
              <button
                type="button"
                onClick={onToggleAudio}
                className="p-1 text-[#456669] hover:text-[#08383a] cursor-pointer"
                title={booking.isCallMuted ? 'Bật âm thanh' : 'Tắt âm thanh'}
              >
                {booking.isCallMuted ? <VolumeX size={14} /> : <Volume2 size={14} />}
              </button>
            </div>
          </div>

          {/* Thin Divider Line */}
          <div className="h-px bg-[#e3f2f2]" />

          {/* Stepper Line: 1 Xác định điểm ── 2 ── 3 ── 4 */}
          {booking.stage < 3 && (
            <div className="flex items-center justify-between py-0.5">
              {[
                { step: 1, label: 'Xác định điểm' },
                { step: 2, label: 'Chọn xe' },
                { step: 3, label: 'Xác nhận' },
                { step: 4, label: 'Đón xe' },
              ].map((item, idx, arr) => {
                const isCurrent = booking.stage === idx;
                const isDone = booking.stage > idx;

                return (
                  <React.Fragment key={item.step}>
                    <div className="flex items-center gap-1.5 flex-none">
                      <span
                        className={`w-[22px] h-[22px] rounded-full text-[12px] font-bold grid place-items-center transition-all ${
                          isCurrent || isDone
                            ? 'bg-[#1f7e7e] text-white shadow-2xs'
                            : 'border border-[#b9dcdc] text-[#456669] bg-white'
                        }`}
                      >
                        {item.step}
                      </span>
                      {isCurrent && (
                        <span className="text-xs font-extrabold text-[#08383a] whitespace-nowrap">
                          {item.label}
                        </span>
                      )}
                    </div>

                    {idx < arr.length - 1 && (
                      <div
                        className={`flex-1 h-[1.5px] mx-2 rounded-full transition-all ${
                          isDone ? 'bg-[#1f7e7e]' : 'bg-[#d3e9e9]'
                        }`}
                      />
                    )}
                  </React.Fragment>
                );
              })}
            </div>
          )}

          {/* Stage Main Heading */}
          <h2 className="text-[17px] font-extrabold text-[#08383a] tracking-tight leading-snug">
            {booking.stage === 0 && 'Xác định điểm đón và điểm đến'}
            {booking.stage === 1 && 'Chọn loại xe và báo giá cước'}
            {booking.stage === 2 && 'Xác nhận thông tin đặt chuyến'}
            {booking.stage === 3 && 'Tài xế đang đến đón bạn'}
          </h2>
        </div>

        {/* Step Dynamic Content Area (Always on top with full details) */}
        <div className="flex-1 min-h-0 px-3.5 py-2.5 overflow-y-auto space-y-2.5 bg-white z-20">
          {booking.stage === 0 && (
            <div className="space-y-2">
              <AddressCard
                kind="Điểm đón"
                data={booking.pickup}
                isAppView={true}
                onEditClick={() => onOpenManualModal('pickup')}
              />
              <AddressCard
                kind="Điểm đến"
                data={booking.destination}
                isAppView={true}
                onEditClick={() => onOpenManualModal('destination')}
              />
            </div>
          )}

          {booking.stage === 1 && (
            <div className="space-y-2.5">
              {/* Also show pickup and destination summary in stage 1 */}
              <div className="p-2.5 bg-[#f2fbfb] border border-[#d3e9e9] rounded-xl text-xs space-y-1">
                <div className="flex items-start gap-2">
                  <span className="w-2 h-2 rounded-full bg-[#106b45] flex-none mt-1.5" />
                  <span className="font-bold text-[#08383a] leading-snug">{booking.pickup?.address}</span>
                </div>
                <div className="flex items-start gap-2">
                  <span className="w-2 h-2 rounded-full bg-[#e2564c] flex-none mt-1.5" />
                  <span className="font-bold text-[#08383a] leading-snug">{booking.destination?.address}</span>
                </div>
              </div>

              <div>
                <div className="text-[12px] font-bold text-[#456669] uppercase tracking-wider mb-1.5">
                  Chọn loại xe phù hợp
                </div>
                <CarSelector
                  cars={cars}
                  selectedIndex={booking.selectedCarIndex}
                  onSelectCar={onSelectCar}
                  isAppView={true}
                />
              </div>
            </div>
          )}

          {booking.stage === 2 && (
            <div className="space-y-2">
              {/* Pickup & Destination Concise Route Overview */}
              <div className="p-2.5 bg-[#f2fbfb] border border-[#b9dcdc] rounded-xl space-y-1.5 shadow-2xs">
                <div className="flex items-start gap-2 text-xs">
                  <span className="w-2 h-2 rounded-full bg-[#106b45] flex-none mt-1.5" />
                  <div className="min-w-0 flex-1">
                    <span className="text-[12px] uppercase font-bold text-[#456669] block">Điểm đón</span>
                    <span className="font-bold text-[#08383a] leading-snug block">{booking.pickup?.address}</span>
                  </div>
                </div>
                <div className="flex items-start gap-2 text-xs border-t border-[#d3e9e9]/80 pt-1.5">
                  <span className="w-2 h-2 rounded-full bg-[#e2564c] flex-none mt-1.5" />
                  <div className="min-w-0 flex-1">
                    <span className="text-[12px] uppercase font-bold text-[#456669] block">Điểm đến</span>
                    <span className="font-bold text-[#08383a] leading-snug block">{booking.destination?.address}</span>
                  </div>
                </div>
              </div>

              <FareBreakdown
                cars={cars}
                selectedCarIndex={booking.selectedCarIndex}
                distanceKm={booking.routeDistanceKm}
                durationMinutes={booking.estimatedTripMinutes}
                isAppView={true}
              />

              <button
                type="button"
                onClick={onConfirmBooking}
                disabled={confirmBlockedReason !== null || confirmPending}
                className="w-full rounded-xl bg-[#106b45] py-3 text-[0.9rem] font-extrabold text-white transition-colors active:scale-[0.99] disabled:bg-[#c3ddd2]"
              >
                {confirmPending ? 'Đang đặt xe…' : 'Xác nhận đặt xe'}
              </button>
              {confirmBlockedReason && (
                <p className="text-[12px] font-semibold text-[#456669]">{confirmBlockedReason}</p>
              )}
            </div>
          )}

          {booking.stage === 3 && (
            <div className="space-y-2.5">
              {/* A ride booked ahead has no driver yet — dispatch happens near
                  the pickup hour — so the arriving-driver card would put a
                  name, a plate and «7 phút» on screen with nothing behind
                  them. The hour takes that slot instead. */}
              {booking.schedule && booking.schedule.kind === 'LATER' ? (
                <ScheduledRideCard
                  schedule={booking.schedule}
                  pickupAddress={booking.pickup?.address || '—'}
                  carName={cars[booking.selectedCarIndex]?.name || '—'}
                  bookingCode={booking.bookingCode}
                  bookingCodeFull={booking.bookingCodeFull}
                  isAppView={true}
                  onCancelRide={onResetRide}
                />
              ) : (
                <SimulatedBlock
                  need="danh tính tài xế, hạng sao, số chuyến, model xe, ảnh và ETA tới điểm đón — `Booking` chỉ giữ `driver_id`"
                >
                  <DriverArrivingCard
                    driver={booking.driver}
                    pickupAddress={booking.pickup?.address || '—'}
                    carName={cars[booking.selectedCarIndex]?.name || '—'}
                    bookingCode={booking.bookingCode}
                    bookingCodeFull={booking.bookingCodeFull}
                    isAppView={true}
                    onCancelRide={onResetRide}
                  />
                </SimulatedBlock>
              )}
            </div>
          )}
        </div>

        {/* Conditional Map View: Positioned BELOW the ride info card */}
        {booking.stage >= 3 && (
          <div className="relative h-[224px] w-full flex-none overflow-hidden animate-fadeIn border-t border-[#d3e9e9]">
            {map}
          </div>
        )}

        {/* Quick Say Chips Scroll (Positioned above the bottom voice panel) */}
          <div className="px-3.5 pt-2 pb-1.5 flex gap-1.5 overflow-x-auto no-scrollbar flex-none bg-white">
            {voice.quickSays.map((item, index) => (
              <button
                key={index}
                type="button"
                onClick={() => onQuickSay(item.text)}
                className={`flex-none inline-flex items-center gap-1 py-1.5 px-3 rounded-full text-xs font-bold whitespace-nowrap active:scale-95 transition-all cursor-pointer shadow-2xs ${
                  item.isAlt
                    ? 'bg-[#f2fbfb] border border-[#b9dcdc] text-[#3d6265]'
                    : 'bg-[#e4f8f8] border border-[#a8ecec] text-[#08383a]'
                }`}
              >
                <span className="text-[#186a6a] font-extrabold">“</span>
                {item.text}
              </button>
            ))}
          </div>

          {/* Unified Voice & Control Section with Radiant Teal Background */}
          <div className="bg-[radial-gradient(70%_90%_at_12%_0%,#b7f0f0_0%,transparent_60%),radial-gradient(80%_100%_at_96%_20%,#62d6d6_0%,transparent_58%),linear-gradient(158deg,#7fe0e0_0%,#4ec6c6_52%,#35b3b6_100%)] p-3 rounded-t-3xl shadow-[0_-8px_25px_rgba(8,56,58,0.12)] border-t border-[#8ae2e2] flex flex-col gap-2 flex-none">
            {/* Collapse / Expand Toggle Bar */}
            <div className="flex items-start justify-between px-1 gap-2">
              <span className="text-[12px] font-extrabold uppercase tracking-wider leading-snug text-[#08383a]/80 pr-2">
                {isVoicePanelCollapsed ? 'Trợ lý Voice AI' : voice.statusLead}
              </span>
              <button
                type="button"
                onClick={() => setIsVoicePanelCollapsed(!isVoicePanelCollapsed)}
                className="flex items-center gap-1 text-[12px] font-bold text-[#08383a] bg-white/50 hover:bg-white/70 px-2 py-0.5 rounded-full transition-all cursor-pointer flex-none whitespace-nowrap"
                title={isVoicePanelCollapsed ? 'Mở rộng bảng thoại' : 'Thu gọn bảng thoại'}
              >
                <span>{isVoicePanelCollapsed ? 'Mở rộng' : 'Thu gọn'}</span>
                {isVoicePanelCollapsed ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
              </button>
            </div>

            {/* Collapsible Content Area */}
            {!isVoicePanelCollapsed && (
              <div className="space-y-2 animate-fadeIn">
                {/* Assistant Voice Banner */}
                <div className="p-2.5 rounded-2xl bg-white/40 backdrop-blur-xs border border-white/50 text-[#08383a] flex items-center gap-2.5">
                  <VoiceOrb orbState={voice.orbState} isMini={true} />

                  <div className="flex-1 min-w-0">
                    <p className="font-bold text-xs leading-snug text-[#08383a]">
                      “{voice.agentSpokenText}”
                    </p>
                  </div>
                </div>

                {/* User Listening Transcript Section */}
                <div className="px-3 py-2 rounded-2xl bg-white/60 backdrop-blur-xs border border-white/70 text-[#08383a] flex items-center justify-between shadow-2xs">
                  <div className="flex items-start gap-2 min-w-0">
                    <div className="flex items-center gap-1 h-4 text-[12px] font-extrabold uppercase tracking-wide text-[#08383a] flex-none">
                      <span className="w-2 h-2 rounded-full bg-[#106b45] animate-pulse inline-block" />
                      <span>Đang nghe:</span>
                    </div>
                    {/*
                      Same two-line clamp as the Web frame, and the same
                      reserved height — `min-h-8` is two 16px lines. See
                      WebLayout for why the height must not follow the
                      recognizer.
                    */}
                    <span
                      className="min-h-8 min-w-0 flex-1 text-xs font-bold leading-4 text-[#08383a] line-clamp-2"
                      title={voice.userHeardText || undefined}
                    >
                      {voice.userHeardText || '…'}
                    </span>
                  </div>
                  <div className="flex items-center gap-0.5 flex-none pl-2">
                    <span className="w-1 h-3 rounded-full bg-[#106b45] animate-pulse" />
                    <span className="w-1 h-4 rounded-full bg-[#106b45] animate-pulse [animation-delay:150ms]" />
                    <span className="w-1 h-2 rounded-full bg-[#106b45] animate-pulse [animation-delay:300ms]" />
                  </div>
                </div>

                {/* Đang xếp hàng chờ tổng đài viên. Đứng trên panel gọi
                    thoại vì trong lúc chờ thì đây là câu trả lời duy nhất cho
                    «bao giờ tới lượt tôi» — và nó tự biến mất khi được tiếp
                    nhận (máy chủ ngừng gửi, xem `use-call.ts`). */}
                {waitingAhead !== null && <QueueWaitNotice ahead={waitingAhead} />}

                {/* Voice call with the operator — same availability window
                    as chat below, shown first so a ringing/in-call state
                    isn't buried under the transcript. */}
                <VoiceCallPanel
                  voiceCall={voiceCall}
                  canCall={voiceCallAvailable}
                  showCallControls={false}
                />

                {/* Live chat with the operator — only once one has accepted. */}
                {chat && (
                  <LiveChatPanel
                    entries={chat.entries}
                    closed={chat.closed}
                    emptyHint={chat.emptyHint}
                  />
                )}

                {/* Input Text Bar — same field sends `chat.send` once `chat`
                    is set (above), `text.input` otherwise. */}
                <form onSubmit={handleInputSubmit} className="relative">
                  <input
                    type="text"
                    value={typedInput}
                    onChange={(e) => setTypedInput(e.target.value)}
                    disabled={chat?.closed || chat?.available === false}
                    // Stable regardless of what the placeholder says right
                    // now — see the identical note in WebLayout.tsx.
                    aria-label="Ô nhập câu trả lời"
                    placeholder={
                      chat?.closed
                        ? 'Cuộc trò chuyện đã kết thúc'
                        : chat?.available === false
                          ? 'Trao đổi trực tiếp chưa được API P-160 hỗ trợ'
                        : chat
                          ? 'Nhắn cho tổng đài viên...'
                          : 'Nói hoặc nhập câu trả lời...'
                    }
                    className="w-full bg-white/90 focus:bg-white border border-white/80 focus:border-[#08383a] rounded-xl py-2 pl-3 pr-8 text-xs text-[#08383a] placeholder-[#08383a]/60 outline-none font-medium shadow-2xs disabled:opacity-60"
                  />
                  <button
                    type="submit"
                    disabled={chat?.closed || chat?.available === false}
                    className="absolute right-1.5 top-1/2 -translate-y-1/2 p-1 text-[#08383a] hover:opacity-80 cursor-pointer disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <Send size={14} />
                  </button>
                </form>
              </div>
            )}

            {/* 3 Action Buttons for Phone View (Always visible) */}
            <div className="grid grid-cols-3 gap-1.5 pt-0.5">
              <button
                type="button"
                onClick={() => {
                  if (onTransferToDispatcher) {
                    onTransferToDispatcher();
                  } else {
                    onQuickSay('Tôi muốn gặp tổng đài viên hỗ trợ');
                  }
                }}
                className="py-2.5 px-1.5 rounded-xl font-extrabold text-[12px] bg-[#fffdf0] border border-[#ffe082] text-[#b45309] hover:bg-[#fff9c4] transition-all flex flex-col items-center justify-center gap-1 cursor-pointer shadow-xs active:scale-[0.98]"
                title="Gặp tổng đài viên"
              >
                <Headphones size={15} className="text-[#c2410c]" />
                <span className="w-full text-center">Gặp tổng đài</span>
              </button>

              {/* Same rule as the web frame: icon = state, label = action. */}
              <button
                type="button"
                onClick={onToggleMic}
                disabled={!voiceInputAvailable}
                aria-pressed={!voice.isListening}
                className="py-2.5 px-1.5 rounded-xl font-extrabold text-[12px] bg-[#f2fbfb] border border-[#b9dcdc] text-[#08383a] hover:bg-[#e4f8f8] transition-all flex flex-col items-center justify-center gap-1 cursor-pointer shadow-xs active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-70"
                title={
                  !voiceInputAvailable
                    ? 'Nhập nội dung bằng ô văn bản'
                    : voice.isListening
                    ? 'Micro đang mở — bấm để tắt'
                    : 'Micro đang tắt — bấm để mở'
                }
              >
                {!voiceInputAvailable ? (
                  <>
                    <Send size={15} className="text-[#186a6a]" />
                    <span className="w-full text-center">Nhập bằng chữ</span>
                  </>
                ) : voice.isListening ? (
                  <>
                    <Mic size={15} className="text-[#106b45]" />
                    <span className="w-full text-center">Tắt micro</span>
                  </>
                ) : (
                  <>
                    <MicOff size={15} className="text-[#c0332a]" />
                    <span className="w-full text-center">Mở micro</span>
                  </>
                )}
              </button>

              <button
                type="button"
                onClick={onResetRide}
                className="py-2.5 px-1.5 rounded-xl font-extrabold text-[12px] bg-[#fef2f2] border border-[#fecaca] text-[#a82a22] hover:bg-[#fee2e2] transition-all flex flex-col items-center justify-center gap-1 cursor-pointer shadow-xs active:scale-[0.98]"
                title="Kết thúc cuộc gọi"
              >
                <PhoneOff size={15} />
                <span className="w-full text-center">Kết thúc gọi</span>
              </button>
            </div>
          </div>
      </div>
    </div>
  );
};

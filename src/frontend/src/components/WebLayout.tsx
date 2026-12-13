import React, { useState } from 'react';
import {
  Mic,
  MicOff,
  Volume2,
  VolumeX,
  RotateCcw,
  Sparkles,
  Send,
  Check,
  Radio,
  MapPin,
  Clock,
  Shield,
  Headphones,
  PhoneOff,
} from 'lucide-react';
import { BookingState, CarOption, VoiceState } from '../types';
import { MILESTONES } from '../data';
import { SimulatedBlock, SimulatedValue } from '../ui/simulated';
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

interface WebLayoutProps {
  booking: BookingState;
  voice: VoiceState;
  /** Vehicle classes the gateway offers, priced by `POST /fares/quote`. */
  cars: CarOption[];
  /** The map for this milestone — `live/live-trip-map.tsx` supplies the real one. */
  map: React.ReactNode;
  /**
   * Confirming the ride is an explicit command, not a sentence the client
   * interprets: `booking.confirm` on the socket, guarded by the server.
   */
  onConfirmBooking: () => void;
  /** Non-null when the guard refuses; the button says why instead of hiding. */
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
   * field, different meaning (docs/PLAN.md Phase 2, P2.9).
   */
  chat?: {
    entries: TranscriptEntry[];
    onSend: (text: string) => void;
    closed: boolean;
    available?: boolean;
    emptyHint?: string;
  };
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

export const WebLayout: React.FC<WebLayoutProps> = ({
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
  // A ride booked ahead reads differently on the arrival screen: no driver
  // is on the way and no ETA exists, because dispatch happens near the
  // pickup hour rather than at booking time.
  const scheduledRide = booking.schedule?.kind === 'LATER';

  const [typedInput, setTypedInput] = useState('');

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
      id="web-device-frame"
      className="w-full max-w-[1280px] h-[856px] rounded-[28px] bg-[#f2fbfb] shadow-[0_24px_70px_rgba(8,56,58,0.16)] border-2 border-[#b9dcdc] flex flex-col overflow-hidden select-none"
    >
      {/* Top Bar / Header */}
      <header className="flex-none h-[64px] flex items-center justify-between px-7 border-b border-[#e3f2f2] bg-white">
        {/* Left: ViOla ● Đang gọi · 02:14 */}
        <div className="flex items-center gap-3">
          <span className="font-extrabold text-xl tracking-tight text-[#08383a]">
            ViOla
          </span>
          <span className="flex items-center gap-2 text-sm font-semibold text-[#08383a]">
            <span className="w-2.5 h-2.5 rounded-full bg-[#e2564c] animate-pulse inline-block" />
            <span>Đang gọi · {formatTimer(booking.callDurationSeconds)}</span>
          </span>
        </div>

        {/* Right: Stage Status & Audio Controls */}
        <div className="flex items-center gap-4">
          <span className="text-sm font-bold text-[#186a6a]">
            {booking.stage === 0 && 'Chờ xác nhận điểm đến'}
            {booking.stage === 1 && 'Chờ chọn loại xe'}
            {booking.stage === 2 && 'Chờ xác nhận cước'}
            {booking.stage === 3 && 'Tài xế đang đến đón'}
          </span>

          <div className="h-5 w-px bg-[#e3f2f2]" />

          <button
            type="button"
            onClick={onToggleAudio}
            className={`p-2 rounded-xl border transition-colors cursor-pointer ${
              booking.isCallMuted
                ? 'bg-[#ffebee] border-[#ffcdd2] text-[#c0332a]'
                : 'bg-[#f2fbfb] border-[#d3e9e9] text-[#3d6265] hover:text-[#08383a] hover:bg-[#e4f8f8]'
            }`}
            title={booking.isCallMuted ? 'Bật âm thanh' : 'Tắt âm thanh'}
          >
            {booking.isCallMuted ? <VolumeX size={17} /> : <Volume2 size={17} />}
          </button>
        </div>
      </header>

      {/* Main Body Split: Left Voice Stage (400px) + Right Map & Cards Stage */}
      <div className="flex-1 min-h-0 flex overflow-hidden">
        {/* Left Side: Voice Assistant Dashboard.
            `overflow-y-auto`: this column was a fixed height with nothing
            past what the voice orb, one spoken bubble and the composer
            needed. The live chat panel added a variable amount of content
            (docs/PLAN.md Phase 2) that can exceed that — without a scroll
            fallback, the composer at the bottom becomes unreachable rather
            than merely off-screen (found via the E2E test in P2.11(b): a
            real message-send timeout, not a selector problem). */}
        <section className="w-[400px] min-h-0 flex-none overflow-y-auto border-r border-[#d3e9e9] p-6 flex flex-col justify-between bg-white relative">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-[12px] font-extrabold tracking-[0.14em] uppercase text-[#186a6a] flex items-center gap-1.5">
                <Radio size={13} className="text-[#186a6a] animate-pulse" />
                {voice.statusLead}
              </span>
              <span className="font-mono text-xs font-semibold text-[#456669] bg-[#f2fbfb] px-2 py-0.5 rounded border border-[#d3e9e9]">
                {booking.statusLabel}
              </span>
            </div>

            {/* Glowing Turquoise Voice Orb */}
            <VoiceOrb orbState={voice.orbState} />

            {/* ViOla Spoken Text in Chat Bubble Style */}
            <div className="mt-2 text-center bg-[#f2fbfb] border border-[#a8ecec] rounded-2xl p-3.5 shadow-2xs">
              <p
                className="text-[1.12rem] font-bold leading-snug tracking-tight text-[#08383a]"
                dangerouslySetInnerHTML={{
                  __html: `“${voice.agentSpokenText.replace(
                    /(Keangnam Landmark 72 — Tòa A|98\.000 ₫|98 nghìn|145 nghìn|82 nghìn|7 phút|Hồ Hoàn Kiếm|29A-888\.68)/g,
                    '<em class="not-italic text-[#186a6a] font-extrabold">$1</em>'
                  )}”`,
                }}
              />
            </div>

            {/* Live Transcription Box */}
            <div className="mt-3.5">
              {voice.userHeardText ? (
                <div className="flex items-start gap-2 bg-[#e4f8f8] border border-[#1f7e7e]/30 rounded-xl p-2.5 text-sm shadow-2xs">
                  <span className="text-[12px] font-bold leading-5 tracking-[0.14em] uppercase text-[#186a6a] flex-none">
                    Đang nghe
                  </span>
                  {/*
                    Two lines, then an ellipsis. One line cut most Vietnamese
                    addresses mid-street ("Số 5 Nguyễn Chí Th…"), so the
                    customer could not check what was heard — the one thing
                    this box exists for.

                    `min-h-10` reserves both lines whether or not the second is
                    used, and that is the whole point. A recognizer does not
                    append, it *revises*: the hypothesis grows and shrinks
                    every ~300 ms, and a box free to follow it crossed the
                    one-line boundary on 7 of 8 measured revisions, moving the
                    chips and the buttons below it each time. Two lines of
                    reserved space cost 20px once; a box that jumps while
                    someone is speaking cannot be read at all.
                  */}
                  <span
                    className="min-h-10 min-w-0 flex-1 font-bold leading-5 text-[#08383a] line-clamp-2"
                    title={voice.userHeardText}
                  >
                    “{voice.userHeardText}”
                  </span>
                </div>
              ) : (
                <div className="flex items-start gap-2 bg-[#f2fbfb] border border-[#d3e9e9] rounded-xl p-2.5 text-sm text-[#456669]">
                  <span className="text-[12px] font-bold leading-5 tracking-[0.14em] uppercase text-[#456669] flex-none">
                    Đang nghe
                  </span>
                  {/* Same reserved height as the live branch above. */}
                  <span className="min-h-10 flex-1 text-xs leading-5 italic text-[#456669]">
                    Đang chờ bạn nói hoặc chọn câu mẫu...
                  </span>
                </div>
              )}
            </div>

            {/* Quick Say Chips */}
            <div className="mt-3.5">
              <p className="flex items-center gap-1 text-xs font-bold text-[#456669] mb-2">
                <Sparkles size={13} className="text-[#186a6a]" /> Bạn chỉ cần nói hoặc bấm nhanh:
              </p>
              <div className="flex flex-wrap gap-1.5">
                {voice.quickSays.map((item, index) => (
                  <button
                    key={index}
                    type="button"
                    onClick={() => onQuickSay(item.text)}
                    className={`inline-flex items-center gap-1 py-1.5 px-3 rounded-full text-[0.84rem] font-bold transition-all active:scale-95 cursor-pointer shadow-2xs hover:shadow-xs ${
                      item.isAlt
                        ? 'bg-white border border-[#b9dcdc] text-[#3d6265] hover:border-[#1f7e7e] hover:bg-[#f2fbfb]'
                        : 'bg-[#e4f8f8] border border-[#a8ecec] text-[#08383a] hover:bg-[#d5f5f5]'
                    }`}
                  >
                    <span className="text-[#186a6a] font-extrabold leading-none">“</span>
                    {item.text}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Bottom Voice Controls & Fallback Input */}
          <div className="space-y-2.5 pt-3 border-t border-[#d3e9e9]">
            {/* Đang xếp hàng chờ tổng đài viên. Đứng trên panel gọi
                thoại vì trong lúc chờ thì đây là câu trả lời duy nhất cho
                «bao giờ tới lượt tôi» — và nó tự biến mất khi được tiếp
                nhận (máy chủ ngừng gửi, xem `use-call.ts`). */}
            {waitingAhead !== null && <QueueWaitNotice ahead={waitingAhead} />}

            {/* Voice call with the operator — same availability window as
                chat below, shown first so a ringing/in-call state isn't
                buried under the transcript. */}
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

            {/* Fallback Text Input Form — same field sends `chat.send` once
                `chat` is set (above), `text.input` otherwise. */}
            <form onSubmit={handleInputSubmit} className="relative">
              <input
                type="text"
                value={typedInput}
                onChange={(e) => setTypedInput(e.target.value)}
                disabled={chat?.closed || chat?.available === false}
                // Stable regardless of what the placeholder says right now —
                // that text changes with `chat`/`chat.closed` (below), so
                // anything that needs to find this field reliably across a
                // state transition (tests included) should not depend on it.
                aria-label="Ô nhập câu trả lời"
                placeholder={
                  chat?.closed
                    ? 'Cuộc trò chuyện đã kết thúc'
                    : chat?.available === false
                      ? 'Trao đổi trực tiếp chưa được API P-160 hỗ trợ'
                    : chat
                      ? 'Nhắn cho tổng đài viên...'
                      : 'Nhập câu trả lời hoặc địa chỉ...'
                }
                className="w-full bg-[#f2fbfb] border border-[#b9dcdc] focus:border-[#1f7e7e] rounded-xl py-2 pl-3 pr-9 text-xs text-[#08383a] placeholder:text-[#456669] outline-none transition-all font-medium disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={chat?.closed || chat?.available === false}
                className="absolute right-1.5 top-1/2 -translate-y-1/2 p-1 text-[#186a6a] hover:text-[#08383a] transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Send size={15} />
              </button>
            </form>

            {/* 3 Action Buttons: Gặp tổng đài viên, Tắt/Bật micro, Kết thúc cuộc gọi */}
            <div className="grid grid-cols-3 gap-2">
              {/* Button 1: Gặp tổng đài */}
              <button
                type="button"
                onClick={() => {
                  if (onTransferToDispatcher) {
                    onTransferToDispatcher();
                  } else {
                    onQuickSay('Tôi muốn gặp tổng đài viên hỗ trợ');
                  }
                }}
                className="py-2.5 px-2 rounded-xl font-extrabold text-[12px] bg-[#fffdf0] border border-[#ffe082] text-[#b45309] hover:bg-[#fff9c4] transition-all flex flex-col items-center justify-center gap-0.5 cursor-pointer shadow-xs active:scale-[0.98] whitespace-nowrap"
                title="Chuyển cuộc gọi tới tổng đài viên hỗ trợ"
              >
                <Headphones size={14} className="text-[#c2410c] flex-none" />
                <span>Gặp tổng đài</span>
              </button>

              {/*
                Icon says the state, label says the action.

                It used to be icon *and* label both saying the action: mic live
                showed a struck-through mic over «Tắt micro». Two ways of
                saying the same thing, and the question a caller actually has
                mid-sentence — «am I being heard right now?» — went unanswered.
                A glance at the glyph now answers it: plain mic is live, struck
                mic is muted.

                The button keeps one appearance; only the glyph moves. Green
                mic while ViOla is listening, red struck mic while it is not.

                That is why the chip is light and not the dark fill it used to
                be: red on `--stage` measures 2.29, under the 3:1 that WCAG
                1.4.11 asks of a glyph carrying meaning. A red mic nobody can
                make out is not a warning. On `--c-wash` the two glyphs come in
                at 6.22 and 5.33.

                Green against red is hue alone (1.17 by lightness), which is
                fine here because it is never the only channel: the glyph
                changes shape and the label changes words (WCAG 1.4.1).
              */}
              <button
                type="button"
                onClick={onToggleMic}
                disabled={!voiceInputAvailable}
                aria-pressed={!voice.isListening}
                className="py-2.5 px-2 rounded-xl font-extrabold text-[12px] bg-[#f2fbfb] border border-[#b9dcdc] text-[#08383a] hover:bg-[#e4f8f8] transition-all flex flex-col items-center justify-center gap-0.5 cursor-pointer shadow-xs active:scale-[0.98] whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-70"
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
                    <Send size={14} className="flex-none text-[#186a6a]" />
                    <span>Nhập bằng chữ</span>
                  </>
                ) : voice.isListening ? (
                  <>
                    <Mic size={14} className="flex-none text-[#106b45]" />
                    <span>Tắt micro</span>
                  </>
                ) : (
                  <>
                    <MicOff size={14} className="flex-none text-[#c0332a]" />
                    <span>Mở micro</span>
                  </>
                )}
              </button>

              {/* Button 3: Kết thúc gọi */}
              <button
                type="button"
                onClick={onResetRide}
                className="py-2.5 px-2 rounded-xl font-extrabold text-[12px] bg-[#fef2f2] border border-[#fecaca] text-[#a82a22] hover:bg-[#fee2e2] transition-all flex flex-col items-center justify-center gap-0.5 cursor-pointer shadow-xs active:scale-[0.98] whitespace-nowrap"
                title="Kết thúc cuộc gọi & huỷ phiên"
              >
                <PhoneOff size={14} className="flex-none" />
                <span>Kết thúc gọi</span>
              </button>
            </div>
          </div>
        </section>

        {/* Right Side: Map & Interactive Step Content */}
        <section className="flex-1 min-w-0 flex flex-col overflow-hidden bg-[#f2fbfb]">
          {/* Milestone Step Progress Tracker */}
          <div className="flex-none flex items-center px-7 py-3 border-b border-[#e3f2f2] bg-white">
            {MILESTONES.map((title, i) => {
              const isDone = i < booking.stage;
              const isCurrent = i === booking.stage;

              return (
                <React.Fragment key={i}>
                  <div className="flex items-center gap-2">
                    <span
                      className={`w-[24px] h-[24px] rounded-full grid place-items-center font-bold text-xs flex-none transition-all ${
                        isCurrent || isDone
                          ? 'bg-[#1f7e7e] text-white shadow-2xs'
                          : 'border border-[#b9dcdc] text-[#456669] bg-white'
                      }`}
                    >
                      {isDone ? <Check size={13} strokeWidth={3} /> : i + 1}
                    </span>
                    <span
                      className={`text-xs tracking-tight ${
                        isCurrent ? 'text-[#08383a] font-extrabold' : isDone ? 'text-[#3d6265] font-semibold' : 'text-[#456669] font-medium'
                      }`}
                    >
                      {title}
                    </span>
                  </div>

                  {i < MILESTONES.length - 1 && (
                    <span
                      className={`flex-1 h-[1.5px] mx-3 transition-colors ${
                        i < booking.stage ? 'bg-[#1f7e7e]' : 'bg-[#d3e9e9]'
                      }`}
                    />
                  )}
                </React.Fragment>
              );
            })}
          </div>

          {/* Dynamic Content Display depending on current Stage */}
          <div className="flex-1 min-h-0 p-6 flex flex-col gap-4 overflow-y-auto">
            {booking.stage === 0 && (
              <>
                <div>
                  <h2 className="text-xl font-extrabold tracking-tight text-[#08383a]">
                    Xác định điểm đón và điểm đến
                  </h2>
                  <p className="text-xs text-[#456669] mt-0.5">Xác nhận bằng giọng nói hoặc bấm sửa thủ công</p>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <AddressCard
                    kind="Điểm đón"
                    data={booking.pickup}
                    onEditClick={() => onOpenManualModal('pickup')}
                  />
                  <AddressCard
                    kind="Điểm đến"
                    data={booking.destination}
                    onEditClick={() => onOpenManualModal('destination')}
                  />
                </div>

                <div className="flex-1 min-h-[260px] flex flex-col">{map}</div>
              </>
            )}

            {booking.stage === 1 && (
              <>
                <div>
                  <h2 className="text-xl font-extrabold tracking-tight text-[#08383a]">
                    Chọn loại xe &amp; mức cước
                  </h2>
                  <p className="text-xs text-[#456669] mt-0.5">Nói “Chọn xe 4 chỗ” hoặc “Đi xe 7 chỗ” để chuyển tiếp</p>
                </div>

                <CarSelector
                  cars={cars}
                  selectedIndex={booking.selectedCarIndex}
                  onSelectCar={onSelectCar}
                />

                <div className="flex-1 min-h-[220px] flex flex-col">{map}</div>
              </>
            )}

            {booking.stage === 2 && (
              <>
                <div>
                  <h2 className="text-xl font-extrabold tracking-tight text-[#08383a]">
                    Xác nhận cước phí &amp; thanh toán
                  </h2>
                  <p className="text-xs text-[#456669] mt-0.5">Nói “Xác nhận đặt xe” để điều phối tài xế</p>
                </div>

                <FareBreakdown
                  cars={cars}
                  selectedCarIndex={booking.selectedCarIndex}
                  distanceKm={booking.routeDistanceKm}
                  durationMinutes={booking.estimatedTripMinutes}
                />

                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    onClick={onConfirmBooking}
                    disabled={confirmBlockedReason !== null || confirmPending}
                    className="flex-none rounded-xl bg-[#106b45] px-5 py-3 text-[0.95rem] font-extrabold text-white transition-colors hover:bg-[#0d5a3a] disabled:cursor-not-allowed disabled:bg-[#c3ddd2]"
                  >
                    {confirmPending ? 'Đang đặt xe…' : 'Xác nhận đặt xe'}
                  </button>
                  <p className="text-xs font-semibold text-[#456669]">
                    {confirmBlockedReason ??
                      'Hoặc nói “xác nhận đặt xe” — cả hai đều là một lệnh gửi lên máy chủ.'}
                  </p>
                </div>

                <div className="flex-1 min-h-[200px] flex flex-col">{map}</div>
              </>
            )}

            {booking.stage === 3 && (
              <>
                {/* A ride booked ahead is not "on its way": it is dispatched
                    near its pickup hour. Saying otherwise is the heading a
                    customer reads before they stop paying attention. */}
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-xl font-extrabold tracking-tight text-[#08383a]">
                      {scheduledRide
                        ? 'Đã đặt xe theo giờ hẹn'
                        : 'Xe đang di chuyển tới điểm đón'}
                    </h2>
                    <p className="text-xs text-[#106b45] font-semibold mt-0.5">
                      {scheduledRide
                        ? `Xe đón lúc ${booking.schedule?.display}`
                        : 'Bác tài đang di chuyển theo lộ trình ngắn nhất'}
                    </p>
                  </div>
                  <span className="text-xs font-bold text-[#106b45] bg-[#e2f4ea] px-3 py-1 rounded-full border border-[#a3e4c4]">
                    {scheduledRide ? 'Đã ghi nhận giờ hẹn' : 'Đã điều phối thành công'}
                  </span>
                </div>

                {scheduledRide && booking.schedule ? (
                  <ScheduledRideCard
                    schedule={booking.schedule}
                    pickupAddress={booking.pickup?.address || '—'}
                    carName={cars[booking.selectedCarIndex]?.name || '—'}
                    bookingCode={booking.bookingCode}
                    bookingCodeFull={booking.bookingCodeFull}
                    onCancelRide={onResetRide}
                  />
                ) : (
                  <SimulatedBlock
                    title="Tài xế & xe"
                    need="tên, hạng sao, số chuyến, model xe, ảnh, vị trí realtime và ETA tới điểm đón của tài xế — `ManagedUser` chỉ có `display_name`, `phone`, `driver_code`, `license_number`, `vehicle_plate`, `availability`, và `Booking` chỉ giữ `driver_id`"
                  >
                    <DriverArrivingCard
                      driver={booking.driver}
                      pickupAddress={booking.pickup?.address || '—'}
                      carName={cars[booking.selectedCarIndex]?.name || '—'}
                      bookingCode={booking.bookingCode}
                      bookingCodeFull={booking.bookingCodeFull}
                      onCancelRide={onResetRide}
                    />
                  </SimulatedBlock>
                )}

                <div className="flex-1 min-h-[200px] flex flex-col">{map}</div>
              </>
            )}
          </div>
        </section>
      </div>

      {/* Footer bar */}
      <footer className="flex-none h-[44px] px-7 border-t border-[#d3e9e9] bg-white flex items-center justify-between text-xs text-[#456669]">
        <div className="flex items-center gap-4">
          <span className="text-[#08383a] font-bold">ViOla Voice Cab</span>
          <span>Bảo mật dữ liệu hành trình</span>
          <span>Tổng đài 24/7: 1900 6868</span>
        </div>

        <div className="flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-[#106b45]" />
          <span className="text-[#3d6265] font-semibold text-[12px]">
            <SimulatedValue need="kênh vị trí GPS realtime và đo độ trễ phản hồi phía client — không endpoint nào phát hai chỉ số này">
              Tín hiệu GPS vệ tinh ổn định · Phản hồi AI ~0.2s
            </SimulatedValue>
          </span>
        </div>
      </footer>
    </div>
  );
};

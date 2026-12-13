import React, { useEffect, useRef, useState } from 'react';
import {
  Headphones,
  PhoneCall,
  PhoneOff,
  MapPin,
  Car,
  CheckCircle2,
  Clock,
  Sparkles,
  Zap,
  History,
  Activity,
  ChevronRight,
  FileCheck,
  FileText,
  AlertCircle,
  Volume2,
  UserCheck,
  Radio,
  X,
  Search,
  Maximize2,
  ArrowLeft,
  Users,
  ShieldAlert,
  Navigation,
  CalendarClock,
  Undo2,
  Send,
} from 'lucide-react';
import { DispatchCall } from '../types';
import { SimulatedValue } from '../ui/simulated';
import { ClampedText } from './ClampedText';
import { TicketSlotEditor } from './TicketSlotEditor';
import { ConfirmBookingDialog, ConfirmHangUpDialog, type HangUpReason } from './TicketDialog';
import { BLANK_SCRATCH, scratchFor, type TicketScratch } from '../live/ticket-scratch';
import { isStillWaiting, queuePriority } from '../live/queue-view-model';
import type { SlotDraft } from '../live/ticket-draft';
import type { FareQuote, VehicleOption } from '@/lib/types';
import { soundFx } from '../utils/speech';
import { shiftBreakdown } from '@/lib/operator-roster';
import type { ShiftSummary } from '@/lib/types';
import { DispatcherHistoryView } from './DispatcherHistoryView';
import { ShiftToggle } from './ShiftToggle';
import { DispatcherMapView } from './DispatcherMapView';
import { VoiceCallPanel } from './VoiceCallPanel';
import type { VoiceCallController } from '@/voice-call/use-voice-call';
import type { TranscriptEntry } from '@/lib/types';
import { TRANSCRIPT_ROLE_LABEL } from '@/lib/labels';
import { formatTime } from '@/lib/format';

interface DispatcherLayoutProps {
  /** Waiting + accepted handoffs, from the operator SSE stream. */
  calls: DispatchCall[];
  /** Resolved + abandoned handoffs from this gateway. */
  historyCalls: DispatchCall[];
  /** Display name of the signed-in operator; `acceptQueueEntry` records it. */
  operatorName: string;
  /** Employee id, for the console header. */
  operatorCode: string;
  /** True while the operator SSE stream is connected. */
  live: boolean;
  /** «Ca sáng» / «Ca chiều» / «Ca tối», from the console's own clock. */
  shiftLabel: string;
  /**
   * How many operators are actually on the queue, from `GET /hitl/shift`.
   *
   * `null` while it is loading or when the read failed, and the header shows
   * «—» for it. This used to be the literal string «6 · 4 rảnh · 2 bận», which
   * is worse than «—»: a made-up number is indistinguishable from a measured
   * one, and this is the number an operator glances at to decide whether the
   * queue is theirs alone.
   */
  shift: ShiftSummary | null;
  /**
   * «Sẵn sàng» / «Tạm nghỉ». Paused means at the desk and answering nothing,
   * which is what ViOla checks before it promises a caller a human — so the
   * button has to reach the server rather than only recolour itself.
   */
  onSetBreak: (onBreak: boolean) => void;
  /** `POST /queue/{id}/accept` — this console takes the call. */
  onAcceptCall: (id: string) => void;
  /**
   * `POST /queue/{id}/resolve` with `ABANDONED`, plus why.
   *
   * Both answers in the hang-up dialog come through here — they differ in the
   * reason recorded, not in what happens to the ticket. «Lý do khác» used to
   * close nothing at all and left the row assigned to a seat nobody was at.
   */
  onAbandonCall: (id: string, reason: HangUpReason, note?: string) => void;
  /**
   * `POST /queue/{id}/release` — hand the call back to the queue.
   *
   * Not an ending, so it writes no history line and asks for no reason: the
   * call is still going, and the operator who picks it up next will be the one
   * to say how it went.
   */
  onReleaseCall: (id: string) => void;
  /**
   * `POST /queue/{id}/resolve` with `RESOLVED` — the "Xử lý xong" button
   * below. Promise-returning (unlike the other two actions here) so the
   * button can show a loading state and know whether the server actually
   * accepted it; nothing before this control existed called it.
   */
  onResolveCall: (id: string) => Promise<unknown>;
  /**
   * Which row is open, or null when the detail closes.
   *
   * The ticket draft lives in the console keyed by queue-entry id, so it has
   * to hear about every open — not only the ones that also accept the call.
   * Otherwise opening an already-accepted row would show the previous
   * caller's addresses.
   */
  onOpenCall: (id: string | null) => void;
  /** Vehicle classes from `GET /vehicles`, for the ticket. */
  vehicles: VehicleOption[];
  /** The two addresses the operator is filling in for the open call. */
  ticketPickup: SlotDraft;
  ticketDestination: SlotDraft;
  onTicketQuery: (kind: 'pickup' | 'destination', query: string) => void;
  /** Asks the geocoder — the operator picks, the client never auto-selects. */
  onTicketSearch: (kind: 'pickup' | 'destination') => void;
  onTicketSelect: (kind: 'pickup' | 'destination', candidateId: string) => void;
  onTicketReadBack: (kind: 'pickup' | 'destination', checked: boolean) => void;
  /** Vehicle chosen on the ticket, and the class the console quotes with. */
  ticketVehicleId: string;
  onTicketVehicle: (vehicleId: string) => void;
  /** `POST /fares/quote` for the two picked addresses; null until both exist. */
  ticketQuote: FareQuote | null;
  ticketQuoting: boolean;
  /**
   * Why this row cannot be booked yet, in the customer's words. Empty means
   * both addresses are normalized and confirmed — the same rule the gateway
   * applies when it receives the booking.
   */
  bookingBlockersFor: (id: string) => string[];
  /** `POST /bookings` on the customer's behalf, then resolve the queue entry. */
  onSubmitTicket: (id: string, vehicleId: string) => void;
  /**
   * Where the booking request got to. The banner follows the server, not the
   * click: an optimistic «đã chốt chuyến» over a rejected booking is the one
   * lie a dispatch console must never tell.
   */
  ticketState: 'idle' | 'pending' | 'done';
  /**
   * What the customer has typed since the handoff, from `useOperatorChat`.
   *
   * Rendered as the tail of the same transcript, not as a second panel: for
   * the person reading it this is one conversation that changed hands, and
   * two boxes would make them decide which one to watch. A single divider
   * marks where the agent stopped and the operator took over.
   *
   * Read-only here — the operator answers by voice, so there is no composer.
   */
  liveEntries: TranscriptEntry[];
  /**
   * Nhắn cho khách, từ chính khung bản ghi hội thoại.
   *
   * Không phải một bảng chat thứ hai: khách vẫn nhắn vào đúng luồng đó, nên
   * ô nhập nằm dưới cùng của khung là chỗ duy nhất không buộc người trực phải
   * chọn xem nên nhìn khung nào. Gọi thoại vẫn là đường chính; ô này dành cho
   * lúc không nghe được nhau, hoặc cần gửi một địa chỉ để khách đọc lại.
   */
  onSendChat: (text: string) => void;
  /** P-160 currently returns the transcript snapshot without a chat transport. */
  chatAvailable: boolean;
  /** Khách đã rời máy hoặc phiếu đã đóng — còn đọc được, không gửi được nữa. */
  chatClosed: boolean;
  /**
   * Voice-call state/actions for the open call, from `useVoiceCall`
   * (docs/PLAN.md Phase 3). Grouped as one object rather than flattened: it
   * carries a whole state machine, mute, mic permission and remote audio, and
   * spreading ten props across this already-large component would obscure
   * that they all belong to one sub-feature.
   *
   * The text chat that used to sit beside it is gone from this console: the
   * operator talks to the caller by voice, so a second, silent channel here
   * was one more place for the two of them to be out of step.
   */
  voiceCall: VoiceCallController;
  voiceCallAvailable: boolean;
}

/**
 * The operator console.
 *
 * The prototype kept two arrays of invented calls in local state and moved
 * rows between them on click. Here both arrays are props derived from
 * `QueueEntry[]` (`live/queue-view-model.ts`), and the three actions that
 * change anything are gateway calls. Everything still in local state below is
 * *this operator's* view — which row is open, which filter is on — and nothing
 * another console could disagree with.
 */
export const DispatcherLayout: React.FC<DispatcherLayoutProps> = ({
  calls,
  historyCalls,
  operatorName,
  operatorCode,
  live,
  shiftLabel,
  shift,
  onSetBreak,
  onAcceptCall,
  onAbandonCall,
  onReleaseCall,
  onResolveCall,
  onOpenCall,
  vehicles,
  ticketPickup,
  ticketDestination,
  onTicketQuery,
  onTicketSearch,
  onTicketSelect,
  onTicketReadBack,
  ticketVehicleId,
  onTicketVehicle,
  ticketQuote,
  ticketQuoting,
  bookingBlockersFor,
  onSubmitTicket,
  ticketState,
  liveEntries,
  onSendChat,
  chatAvailable,
  chatClosed,
  voiceCall,
  voiceCallAvailable,
}) => {
  const [activeTab, setActiveTab] = useState<'live' | 'history'>('live');
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'waiting' | 'processing' | 'completed'>('all');
  const [tierFilter, setTierFilter] = useState<'all' | 'VIP' | 'Thành viên' | 'Mới'>('all');

  // Initially null so that details & map only appear when a call is clicked
  const [activeCallId, setActiveCallId] = useState<string | null>(null);
  /**
   * The call this seat is on the line with.
   *
   * Separate from `activeCallId`, which is only «which panel is open».
   * «Mở rộng bảng» and «Thu gọn» change the view; they do not hang up. The
   * badge, and the rule that one operator holds one customer, follow this.
   */
  const [connectedCallId, setConnectedCallId] = useState<string | null>(null);
  // Read off the server, not held here. The old local state recoloured the
  // button and nothing else — the operator could be «Tạm nghỉ» on their own
  // screen while the queue kept routing to them.
  const onBreak = shift?.viewerOnBreak ?? false;
  const [operatorStatus, setOperatorStatus] = useState<'available' | 'busy' | 'break'>('available');
  // Cả hai hành động dưới đây đều không rút lại được từ phía khách, nên chúng
  // dừng lại hỏi trước khi làm.
  const [pendingAction, setPendingAction] = useState<null | 'submit' | 'hangup'>(null);
  /**
   * Everything the operator typed or settled *for one ticket*.
   *
   * These three used to be plain state that nothing reset when the open call
   * changed, and only «Thu gọn» cleared the first. Two things followed:
   *
   *   - closing a call and then opening the next one showed «Đã ghi nhận khách
   *     rời máy» on a customer who had just come through, because the panel
   *     was still describing the previous call;
   *   - a note typed for one caller was still in the box for the next, and
   *     `handleHangUp` sends it — so one customer's words could be written
   *     into another customer's history.
   *
   * Adding a reset to `handleSelectCall` would fix today's paths and break
   * again on the next one that moves `activeCallId`. Keyed by the call it was
   * entered for instead: `ticket` below falls back to blank the moment the
   * open ticket is a different call, so stale scratch cannot be read at all.
   */
  const [scratch, setScratch] = useState<TicketScratch>(BLANK_SCRATCH);
  const [pickupMode, setPickupMode] = useState<'now' | '15min' | '30min' | 'custom'>('now');
  const [customScheduleTime, setCustomScheduleTime] = useState('09:00');
  const [customScheduleDate, setCustomScheduleDate] = useState(new Date().toISOString().split('T')[0]);

  const [chatDraft, setChatDraft] = useState('');
  // Đổi khách thì bỏ nháp: một câu viết dở cho người này gửi nhầm sang người
  // kia là hỏng đúng thứ không sửa lại được.
  useEffect(() => {
    setChatDraft('');
  }, [activeCallId]);

  const activeCall = calls.find((c) => c.id === activeCallId) || null;
  const ticket = scratchFor(scratch, activeCallId);
  const patchScratch = (patch: Partial<TicketScratch>) =>
    setScratch({ ...ticket, ...patch, callId: activeCallId });

  /**
   * The transcript window shows the newest turns, not the oldest.
   *
   * With the pane free to grow this did not matter — every turn was on screen.
   * A four-message window makes it the whole question: an operator who has
   * just picked up needs to know what was said a moment ago, and anchoring at
   * the top would hand them the greeting and hide the reason they were called
   * in. Older turns are a scroll up, which is the right way round.
   *
   * `scrollTop` rather than `scrollIntoView` — the latter scrolls every
   * ancestor too and would drag the ticket column along with it.
   */
  const transcriptRef = useRef<HTMLDivElement>(null);
  const transcriptLength = activeCall?.transcript.length ?? 0;
  useEffect(() => {
    const pane = transcriptRef.current;
    if (pane) pane.scrollTop = pane.scrollHeight;
  }, [transcriptLength, activeCallId]);

  // «Đang xử lý» means *on the line with this customer right now* — the row
  // this console has open. The gateway may have this operator down as the
  // accepter of other rows (an earlier shift, a call they backed out of), but
  // nobody is talking to those, so the board offers them back rather than
  // painting them as work in progress.
  //
  // One at a time still holds: while a call is open, every other row refuses a
  // second pickup. Taking one would put a person on hold behind a conversation
  // they cannot hear.
  //
  // One seat holds one caller, and the board must not be able to say otherwise
  // — not «happens to be right», but structurally. So the held call is worked
  // out **once**, and every row asks whether it is *that* call rather than
  // testing itself. Two rows cannot both answer yes to a single identity.
  //
  // The server enforces the same rule on accept and repairs stray holds on
  // boot (`docs/specs/07-hitl.md` §6b), so a second candidate here would mean
  // data that is already wrong. This makes the wrongness impossible to render
  // as if it were normal.
  //
  // `dispatcherStatus` is the server's answer and comes first; `connectedCallId`
  // is this tab's optimistic half, covering the moment between the click and
  // the server echo.
  const heldCall =
    calls.find((c) => c.dispatcherStatus === 'processing_nv1') ??
    calls.find((c) => c.id === connectedCallId) ??
    null;
  const holdsCall = (c: DispatchCall) => heldCall !== null && c.id === heldCall.id;

  /**
   * A cue for the call this seat is actually on.
   *
   * The banner is the notice; this is so the operator does not have to be
   * looking at it. They may be reading the map or the transcript when the line
   * closes, and a caller who has gone changes what they should do next.
   *
   * Latched per call id, not per render: the snapshot republishes constantly
   * and an un-latched chime would fire on every one of them. Only for the held
   * call — chiming for someone else's row would be noise from work that is not
   * theirs.
   */
  const announcedLeftFor = useRef<string | null>(null);
  const heldCallLeft = heldCall?.customerLeft ? heldCall.id : null;
  useEffect(() => {
    if (heldCallLeft === null) return;
    if (announcedLeftFor.current === heldCallLeft) return;
    announcedLeftFor.current = heldCallLeft;
    soundFx.playChime('click');
  }, [heldCallLeft]);
  const holdsAnother = (callId: string) => heldCall !== null && heldCall.id !== callId;

  const handleSelectCall = (callId: string) => {
    const targetCall = calls.find((c) => c.id === callId);
    // If the call is already being handled by another dispatcher or completed, ignore
    if (targetCall?.dispatcherStatus === 'processing_nv2' || targetCall?.dispatcherStatus === 'completed') {
      return;
    }
    // Already on a call — finish or hand that one back first.
    if (holdsAnother(callId)) return;

    setActiveCallId(callId);
    setConnectedCallId(callId);
    onOpenCall(callId);
    soundFx.playChime('click');

    // Opening a row *is* taking the call: the gateway records this operator as
    // the one handling it, and every other console sees the row change hands.
    if (targetCall?.dispatcherStatus === 'waiting') onAcceptCall(callId);
  };

  /**
   * Leave the call without booking. The queue entry stays where the gateway
   * has it — this seat simply stops being the one on the line, so the board
   * offers the row again instead of showing work nobody is doing.
   */
  /** Give the call back so another seat can take it. The line stays up. */
  const handleRelease = () => {
    if (!activeCall) return;
    soundFx.playChime('click');
    setConnectedCallId(null);
    setActiveCallId(null);
    onOpenCall(null);
    onReleaseCall(activeCall.id);
  };

  /**
   * Close the call without booking, whatever the reason.
   *
   * One path for both answers: the reason travels with it rather than deciding
   * whether anything is recorded at all. `ticket.closedAs` drives the
   * confirmation panel, which reads the same either way — the call is over and
   * the row has moved to the shift history.
   */
  const handleHangUp = () => {
    setPendingAction(null);
    if (!activeCall) return;
    soundFx.playChime('click');
    setConnectedCallId(null);
    patchScratch({ closedAs: ticket.hangUpReason });
    onAbandonCall(activeCall.id, ticket.hangUpReason, ticket.hangUpNote.trim() || undefined);
  };

  /** View only — the line stays up. */
  const handleCloseDetail = () => {
    setActiveCallId(null);
    onOpenCall(null);
    soundFx.playChime('click');
  };

  const handleConfirmTicket = () => {
    setPendingAction(null);
    if (!activeCall) return;
    if (!ticketVehicleId) return;
    soundFx.playChime('click');
    setConnectedCallId(null);
    // Creates the ride and closes the handoff. The slots come from the
    // handoff payload — the customer already confirmed them to the agent —
    // and the gateway re-checks that rather than taking this screen's word.
    onSubmitTicket(activeCall.id, ticketVehicleId);
  };

  const formatTimer = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  };

  // Filter, then order by what the operator has to do — see `queuePriority`:
  //   Đang chờ → Đã cúp → cuộc mình đang xử lý → của người khác → đã xong.
  const filteredCalls = [...calls]
    .filter((call) => {
      const matchSearch =
        call.customerName.toLowerCase().includes(searchTerm.toLowerCase()) ||
        call.customerPhone.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (call.code ?? call.id).toLowerCase().includes(searchTerm.toLowerCase()) ||
        call.pickupAddress.toLowerCase().includes(searchTerm.toLowerCase()) ||
        call.destinationAddress.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (call.transferReason && call.transferReason.toLowerCase().includes(searchTerm.toLowerCase())) ||
        (call.summary && call.summary.toLowerCase().includes(searchTerm.toLowerCase()));

      const matchStatus =
        statusFilter === 'all' ||
        (statusFilter === 'waiting' && isStillWaiting(call)) ||
        (statusFilter === 'processing' && (call.dispatcherStatus === 'processing_nv1' || call.dispatcherStatus === 'processing_nv2')) ||
        (statusFilter === 'completed' && (call.dispatcherStatus === 'completed' || call.status === 'completed'));

      const matchTier = tierFilter === 'all' || call.customerType === tierFilter;

      return matchSearch && matchStatus && matchTier;
    })
    .sort((a, b) => {
      const prioA = queuePriority(a);
      const prioB = queuePriority(b);
      if (prioA !== prioB) {
        return prioA - prioB;
      }

      // If both are waiting, sort by urgency (wait time in seconds descending)
      if (prioA === 0) {
        const getSecs = (str?: string) => {
          const parts = (str || '00:00').split(':').map(Number);
          return (parts[0] || 0) * 60 + (parts[1] || 0);
        };
        return getSecs(b.waitTimeFormatted) - getSecs(a.waitTimeFormatted);
      }

      return 0;
    });

  // Calculate Live Queue Metrics
  const waitingCallsCount = calls.filter(isStillWaiting).length;
  const processingCallsCount = calls.filter((c) => c.dispatcherStatus === 'processing_nv1' || c.dispatcherStatus === 'processing_nv2').length;

  return (
    <div
      id="dispatcher-workspace"
      className="relative w-full max-w-[1440px] h-[860px] rounded-[28px] bg-[#f2fbfb] shadow-[0_24px_70px_rgba(8,56,58,0.18)] border-2 border-[#b9dcdc] flex flex-col overflow-hidden select-none"
    >
      {/* Dispatcher Header */}
      <header className="flex-none h-[64px] bg-white border-b border-[#d3e9e9] px-6 flex items-center justify-between">
        {/* Brand & Module */}
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-[#08383a] text-white flex items-center justify-center shadow-xs">
            <Headphones size={20} className="text-[#40c0c0]" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-extrabold text-lg tracking-tight text-[#08383a]">
                Trung tâm điều phối ViOla
              </span>
            </div>
            <p className="text-[12px] text-[#456669]">Hệ thống nhận diện giọng nói &amp; định vị bản đồ thông minh</p>
          </div>
        </div>

        {/*
          View Mode Navigation Tabs.

          Every tab carries a border; the unselected one's is transparent. The
          selected tab used to be the only one with an edge, so switching tabs
          moved both of them two pixels — on a control whose whole job is being
          clicked back and forth. `transition-colors`, not `transition-all`,
          for the same reason: `all` animates the geometry too, which turns a
          jump into a slide.
        */}
        <nav className="flex items-center bg-[#f2fbfb] p-1 rounded-xl border border-[#d3e9e9]">
          <button
            type="button"
            onClick={() => {
              setActiveTab('live');
              soundFx.playChime('click');
            }}
            className={`flex cursor-pointer items-center gap-1.5 rounded-lg border px-3.5 py-1.5 text-xs font-bold transition-colors ${
              activeTab === 'live'
                ? 'border-[#b9dcdc] bg-white text-[#08383a] shadow-xs'
                : 'border-transparent text-[#456669] hover:text-[#08383a]'
            }`}
          >
            <Activity size={14} className="text-[#106b45]" /> Hàng đợi
            <span className="w-2 h-2 rounded-full bg-[#106b45] animate-pulse" />
          </button>
          <button
            type="button"
            onClick={() => {
              setActiveTab('history');
              soundFx.playChime('click');
            }}
            className={`flex cursor-pointer items-center gap-1.5 rounded-lg border px-3.5 py-1.5 text-xs font-bold transition-colors ${
              activeTab === 'history'
                ? 'border-[#b9dcdc] bg-white text-[#08383a] shadow-xs'
                : 'border-transparent text-[#456669] hover:text-[#08383a]'
            }`}
          >
            <History size={14} className="text-[#186a6a]" /> Lịch sử ({historyCalls.length})
          </button>
        </nav>

        {/* Operator Status & Stats */}
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2.5 bg-[#f2fbfb] border border-[#d3e9e9] py-1.5 px-3 rounded-xl text-xs">
            <span
              className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                live ? 'bg-[#106b45] animate-pulse' : 'bg-[#b9dcdc]'
              }`}
              title={live ? 'Đang nối kênh trực tiếp với máy chủ' : 'Chưa nối kênh trực tiếp'}
            />
            <div className="flex flex-col text-left leading-tight">
              <span className="font-extrabold text-[#0c5336] text-[12px] tracking-wide">{operatorCode}</span>
              {operatorName !== operatorCode && (
                <span className="font-semibold text-[#08383a] text-xs">{operatorName}</span>
              )}
            </div>
            <span className="text-[#456669] ml-1 pl-2 border-l border-[#d3e9e9] text-[12px]">
              {shiftLabel}
            </span>
          </div>

          <ShiftToggle onBreak={onBreak} onSetBreak={onSetBreak} />
        </div>
      </header>

      {/* Main Workspace (Conditional based on activeTab) */}
      {activeTab === 'history' ? (
        <div className="flex-1 min-h-0">
          <DispatcherHistoryView
            historyCalls={historyCalls}
                onSwitchToLive={() => setActiveTab('live')}
          />
        </div>
      ) : (
        <div className="flex-1 min-h-0 flex flex-col bg-[#f2fbfb] overflow-hidden">
          {/*
            Two shapes for the same three facts.

            Standing by, the queue is the work and there is room to spare — the
            table with three rows left roughly 450px of empty page — so the
            counts get full cards.

            Inside a ticket they are context, not work: the operator is already
            on a call, and «#002 đang giữ CALL-…» repeats what the ticket header
            says two centimetres below. The cards were taking ~120px off a pane
            that already had to scroll (648px of content in 621px). Collapsing
            them to one line pays for the larger type in the ticket instead of
            just inflating it.
          */}
          {activeCall ? (
            <div className="flex-none flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-[#d3e9e9] bg-white px-4 py-2">
              <span className="flex items-baseline gap-1.5 text-[13px] text-[#456669]">
                <PhoneCall size={13} className="translate-y-0.5 text-[#106b45]" />
                Hàng đợi
                <strong className="font-mono text-[15px] font-black text-[#08383a]">
                  {waitingCallsCount}
                </strong>
                chờ
              </span>
              <span className="flex items-baseline gap-1.5 text-[13px] text-[#456669]">
                <Headphones size={13} className="translate-y-0.5 text-[#186a6a]" />
                Đang xử lý
                <strong className="font-mono text-[15px] font-black text-[#186a6a]">
                  {processingCallsCount}
                </strong>
              </span>
              <span className="flex items-baseline gap-1.5 text-[13px] text-[#456669]">
                <Users size={13} className="translate-y-0.5 text-[#106b45]" />
                Ca trực
                <strong className="font-mono text-[15px] font-black text-[#08383a]">
                  {shift ? shift.onDuty : '—'}
                </strong>
              </span>
            </div>
          ) : (
          <div className="flex-none p-4 pb-2.5 grid grid-cols-4 gap-3 border-b border-[#d3e9e9] bg-white">
            <div className="bg-[#f8fdfd] p-3 rounded-2xl border border-[#d3e9e9] shadow-2xs">
              <div className="flex items-center justify-between text-[#456669] mb-1">
                <span className="text-[12px] font-bold uppercase tracking-wide">Hàng đợi tiếp nhận</span>
                <PhoneCall size={14} className="text-[#106b45]" />
              </div>
              <div className="text-lg font-black font-mono text-[#08383a]">{waitingCallsCount} cuộc chờ</div>
              <span className="text-[12px] font-semibold text-[#106b45] mt-0.5 block">Độ ưu tiên cao nhất</span>
            </div>

            <div className="bg-[#f8fdfd] p-3 rounded-2xl border border-[#d3e9e9] shadow-2xs">
              <div className="flex items-center justify-between text-[#456669] mb-1">
                <span className="text-[12px] font-bold uppercase tracking-wide">Đang đàm thoại / Xử lý</span>
                <Headphones size={14} className="text-[#186a6a]" />
              </div>
              <div className="text-lg font-black font-mono text-[#186a6a]">{processingCallsCount} cuộc trực tiếp</div>
              <span className="text-[13px] font-semibold text-[#456669] mt-0.5 block">
                {heldCall
                  ? `${operatorCode} đang giữ ${heldCall.code ?? heldCall.id}`
                  : `${operatorCode} chưa nhận cuộc nào`}
              </span>
            </div>

            <div className="bg-[#f8fdfd] p-3 rounded-2xl border border-[#d3e9e9] shadow-2xs">
              <div className="flex items-center justify-between text-[#456669] mb-1">
                <span className="text-[12px] font-bold uppercase tracking-wide">Ca trực</span>
                <Users size={14} className="text-[#106b45]" />
              </div>
              <div className="text-lg font-black font-mono text-[#08383a]">
                {shift ? `${shift.onDuty} người` : '—'}
              </div>
              <span className="text-[12px] font-semibold mt-0.5 flex items-center gap-1.5 text-[#456669]">
                {shift ? shiftBreakdown(shift) : 'Chưa đọc được ca trực'}
              </span>
            </div>
          </div>
          )}

          {/* Main Body Area: Full Table When Standby OR Split Table + Ticket + Map When Clicked */}
          <div className="flex-1 min-h-0 flex overflow-hidden">
            {/* Table Area (Full width when activeCall is null; Left sidebar w-[380px] when activeCall is selected) */}
            <div
              className={`flex flex-col bg-white overflow-hidden transition-all duration-300 ${
                activeCall ? 'w-[236px] flex-none border-r border-[#d3e9e9]' : 'flex-1 min-w-0'
              }`}
            >
              {/* Search & Filters Header */}
              <div
                className={`border-b border-[#d3e9e9] bg-[#f8fdfd] flex flex-wrap items-center justify-between ${
                  activeCall ? 'p-2 gap-1.5' : 'p-3 gap-2.5'
                }`}
              >
                {/* Search Input */}
                <div className={`relative flex-1 ${activeCall ? 'min-w-0' : 'min-w-[200px]'}`}>
                  <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#456669]" />
                  <input
                    type="text"
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder={activeCall ? 'Tìm cuộc gọi…' : 'Tìm tên khách, SĐT, lý do chuyển, lộ trình...'}
                    className="w-full bg-white border border-[#b9dcdc] rounded-xl pl-8 pr-3 py-1.5 text-xs text-[#08383a] outline-none focus:border-[#1f7e7e] transition-colors"
                  />
                </div>

                {/* Status Filter Pills (Only full in wide view) */}
                <div
                  className={`items-center gap-1 bg-white p-1 rounded-xl border border-[#d3e9e9] text-xs ${
                    activeCall ? 'hidden' : 'flex'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setStatusFilter('all')}
                    className={`px-2.5 py-1.5 rounded-lg font-bold text-[13px] cursor-pointer transition-all ${
                      statusFilter === 'all'
                        ? 'bg-[#08383a] text-white shadow-2xs'
                        : 'text-[#456669] hover:text-[#08383a]'
                    }`}
                  >
                    Tất cả ({calls.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setStatusFilter('waiting')}
                    className={`px-2.5 py-1.5 rounded-lg font-bold text-[13px] cursor-pointer transition-all ${
                      statusFilter === 'waiting'
                        ? 'bg-[#9c5a00] text-white shadow-2xs'
                        : 'text-[#456669] hover:text-[#08383a]'
                    }`}
                  >
                    Chờ ({waitingCallsCount})
                  </button>
                  <button
                    type="button"
                    onClick={() => setStatusFilter('processing')}
                    className={`px-2.5 py-1.5 rounded-lg font-bold text-[13px] cursor-pointer transition-all ${
                      statusFilter === 'processing'
                        ? 'bg-[#106b45] text-white shadow-2xs'
                        : 'text-[#456669] hover:text-[#08383a]'
                    }`}
                  >
                    Đang xử lý
                  </button>
                </div>

                {/* Tier Filter dropdown */}
                {!activeCall && (
                  <select
                    value={tierFilter}
                    onChange={(e) => setTierFilter(e.target.value as any)}
                    className="bg-white border border-[#b9dcdc] rounded-xl px-2.5 py-1 text-xs font-bold text-[#08383a] outline-none cursor-pointer"
                  >
                    <option value="all">Tất cả hạng khách</option>
                    <option value="VIP">Hạng VIP</option>
                    <option value="Thành viên">Thành viên</option>
                    <option value="Mới">Khách mới</option>
                  </select>
                )}
              </div>

              {/* Table or Compact Cards View */}
              <div className="flex-1 min-h-0 overflow-y-auto">
                {!activeCall ? (
                  /* Full Standby Table View with all columns.

                     `table-fixed` with a colgroup, not auto layout. Auto layout
                     measures the cells that are present, so every filter —
                     «Tất cả», «Chờ», «Đang xử lý» — recomputed the widths from
                     a different set of rows and the columns jumped under the
                     cursor. Widths declared once here cannot move. The per-cell
                     `min-w`/`max-w` hints that used to stand in for this are
                     gone: they lived on the rows, so they changed with the
                     filter too. */
                  <table className="w-full table-fixed text-left text-xs border-collapse">
                    <colgroup>
                      <col className="w-[12%]" />
                      <col className="w-[15%]" />
                      <col className="w-[22%]" />
                      <col className="w-[23%]" />
                      <col className="w-[7%]" />
                      <col className="w-[12%]" />
                      <col className="w-[9%]" />
                    </colgroup>
                    <thead className="sticky top-0 bg-[#f2fbfb] border-b border-[#d3e9e9] text-[#456669] uppercase text-[12px] tracking-wide z-10">
                      <tr>
                        <th className="py-2.5 px-3.5 font-bold">Mã / Giờ gọi</th>
                        <th className="py-2.5 px-3.5 font-bold">Khách hàng</th>
                        <th className="py-2.5 px-3.5 font-bold">Lý do chuyển giao</th>
                        <th className="py-2.5 px-3.5 font-bold">Tóm tắt lộ trình</th>
                        <th className="py-2.5 px-3.5 font-bold text-center">Chờ</th>
                        <th className="py-2.5 px-3.5 font-bold">Trạng thái</th>
                        <th className="py-2.5 px-3.5 font-bold text-right">Thao tác</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#e4f0f0]">
                      {filteredCalls.length === 0 ? (
                        <tr>
                          <td colSpan={7} className="py-12 text-center text-[#456669] text-xs">
                            Không có cuộc gọi nào trong hàng đợi phù hợp với bộ lọc.
                          </td>
                        </tr>
                      ) : (
                        filteredCalls.map((call) => {
                          const isProcessingByMe = holdsCall(call);
                          const isProcessingOther = call.dispatcherStatus === 'processing_nv2';
                          const isCompleted = call.dispatcherStatus === 'completed' || call.status === 'completed';
                          const isDisabled = isProcessingOther || isCompleted;

                          return (
                            <tr
                              key={call.code ?? call.id}
                              onClick={() => {
                                if (!isDisabled) {
                                  handleSelectCall(call.id);
                                }
                              }}
                              className={`transition-colors ${
                                isDisabled
                                  ? 'hover:bg-[#f8fcfc]'
                                  : 'hover:bg-[#f2fbfb] cursor-pointer group'
                              }`}
                            >
                              {/* 1. Mã / Giờ gọi */}
                              <td className="py-3 px-3.5">
                                <span className="block font-mono text-[13px] font-bold text-[#186a6a]">
                                  {call.code ?? call.id}
                                </span>
                                <div className="text-[12px] text-[#456669] flex items-center gap-1 mt-0.5 font-semibold">
                                  <Clock size={10} />
                                  <span>{call.createdAt}</span>
                                </div>
                              </td>

                              {/* 2. Khách hàng
                                  `customerName` is «—» on every row and always
                                  will be: the payload carries no name, and
                                  `queue-view-model` refuses to invent one
                                  because a wrong name against a real caller's
                                  number is worse than none. So the bold line
                                  here was a permanent em-dash while the masked
                                  phone — the only thing that actually
                                  identifies the caller — sat under it in the
                                  smaller size. Whichever field carries the
                                  identity leads; the name takes the top slot
                                  back the day one arrives. */}
                              <td className="py-3 px-3.5">
                                {(() => {
                                  const named = call.customerName && call.customerName !== '—'
                                  return (
                                    <>
                                      <div className="flex items-center gap-1.5">
                                        <span
                                          className={`text-[13px] font-bold text-[#08383a] ${
                                            named ? '' : 'font-mono'
                                          }`}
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
                                        <span className="text-[12px] font-mono text-[#456669] block mt-0.5">
                                          {call.customerPhone}
                                        </span>
                                      )}
                                    </>
                                  )
                                })()}
                              </td>

                              {/* 3. Lý do chuyển giao */}
                              <td className="py-3 px-3.5">
                                <div className="text-[13px] font-medium text-[#8d6e03] bg-[#fff8e1] px-2 py-1 rounded-lg border border-[#ffe082] flex items-start gap-1.5 leading-snug">
                                  <AlertCircle size={12} className="text-[#b78103] flex-none mt-0.5" />
                                  <span>{call.transferReason || 'Khách gọi trực tiếp'}</span>
                                </div>
                              </td>

                              {/* 4. Tóm tắt lộ trình — một dòng, không hơn.
                                  Cả câu tóm tắt của ViOla nằm ở tooltip; hạng xe
                                  và cước chưa có nguồn nên bỏ hẳn thay vì in
                                  «— · 0 ₫» ở mọi hàng. */}
                              <td className="py-3 px-3.5">
                                <div
                                  className="truncate text-[13px] font-medium text-[#08383a]"
                                  title={call.summary || undefined}
                                >
                                  {call.routeShort ?? call.summary ?? '—'}
                                </div>
                              </td>

                              {/* 5. Chờ (time) */}
                              <td className="py-3 px-3.5 text-center">
                                <span className="font-mono font-bold text-xs text-[#08383a]">
                                  {call.waitTimeFormatted || '00:15'}
                                </span>
                              </td>

                              {/* 6. Trạng thái
                                  «Khách đã cúp máy» comes first, ahead of who
                                  is holding the row. An operator scanning the
                                  board is deciding what to pick up, and a dead
                                  line is the one thing that changes that
                                  decision. */}
                              <td className="py-3 px-3.5">
                                {call.customerLeft && !isCompleted ? (
                                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[12px] font-extrabold bg-[#fdf2f1] text-[#a82a22] border border-[#f3c7c3]">
                                    <PhoneOff size={11} /> Đã cúp
                                  </span>
                                ) : isProcessingByMe ? (
                                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[12px] font-extrabold bg-[#e2f4ea] text-[#106b45]">
                                    <span className="w-1.5 h-1.5 rounded-full bg-[#106b45] animate-pulse" />
                                    Xử lý · {call.assignedAgent ?? operatorCode}
                                  </span>
                                ) : isProcessingOther ? (
                                  // Same sentence as the row above, different
                                  // seat. A bare tag here read as a label with
                                  // no verb — one column, two grammars.
                                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[12px] font-extrabold bg-[#e0f2fe] text-[#0369a1] border border-[#bae6fd]">
                                    <span className="w-1.5 h-1.5 rounded-full bg-[#0284c7] animate-pulse" />
                                    {call.assignedAgent ? `Xử lý · ${call.assignedAgent}` : 'NV khác đang xử lý'}
                                  </span>
                                ) : isCompleted ? (
                                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[12px] font-extrabold bg-[#e2f4ea] text-[#106b45]">
                                    <CheckCircle2 size={10} /> Đã chốt
                                  </span>
                                ) : (
                                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[12px] font-extrabold bg-[#fff8e1] text-[#9c5a00] border border-[#ffe082]">
                                    <Clock size={10} /> Đang chờ
                                  </span>
                                )}
                              </td>

                              {/* 8. Thao tác */}
                              <td className="py-3 px-3.5 text-right">
                                {isProcessingOther ? (
                                  // Held by another seat: the board says who has
                                  // it and refuses the click. Two operators on
                                  // one ticket is two promises to one customer.
                                  <button
                                    type="button"
                                    disabled
                                    title={`Cuộc gọi đang do ${call.assignedAgent ?? 'tổng đài viên khác'} xử lý`}
                                    className="whitespace-nowrap px-3 py-1.5 text-xs font-bold rounded-xl bg-[#f0f9ff] text-[#0369a1] border border-[#bae6fd] cursor-not-allowed flex items-center gap-1.5 ml-auto shadow-none select-none opacity-60"
                                  >
                                    <UserCheck size={13} className="text-[#0284c7]" />
                                    <span>Đang xử lý</span>
                                  </button>
                                ) : isProcessingByMe ? (
                                  // Mine: «Tiếp nhận» would be a lie — it is
                                  // already accepted. Clicking reopens the ticket.
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      handleSelectCall(call.id);
                                    }}
                                    title="Mở lại phiếu của cuộc gọi này"
                                    className="whitespace-nowrap px-3 py-1.5 text-xs font-bold rounded-xl bg-[#e2f4ea] text-[#106b45] border border-[#a3e4c4] hover:bg-[#d3edde] transition-all cursor-pointer flex items-center gap-1.5 ml-auto active:scale-[0.98]"
                                  >
                                    <UserCheck size={13} />
                                    <span>Đang xử lý</span>
                                  </button>
                                ) : isCompleted ? (
                                  <button
                                    type="button"
                                    disabled
                                    className="whitespace-nowrap px-3 py-1.5 text-xs font-bold rounded-xl bg-[#e2f4ea] text-[#106b45] border border-[#bce4cc] cursor-not-allowed flex items-center gap-1 ml-auto shadow-none select-none opacity-60"
                                  >
                                    <CheckCircle2 size={12} /> Đã chốt
                                  </button>
                                ) : holdsAnother(call.id) ? (
                                  <button
                                    type="button"
                                    disabled
                                    title={`Đang xử lý ${heldCall?.code ?? 'một cuộc gọi'} — chốt đơn hoặc ghi nhận khách rời máy trước đã`}
                                    className="whitespace-nowrap px-3 py-1.5 text-xs font-bold rounded-xl bg-[#f2fbfb] text-[#456669] border border-[#d3e9e9] cursor-not-allowed flex items-center gap-1.5 ml-auto select-none opacity-70"
                                  >
                                    <Clock size={12} />
                                    <span>Chờ tới lượt</span>
                                  </button>
                                ) : call.customerLeft ? (
                                  // Nhận được, nhưng không phải cùng một việc.
                                  //
                                  // Nút đỏ tô kín nghĩa là «có người đang chờ
                                  // nghe» — ở hàng này thì không còn ai. Việc
                                  // duy nhất còn lại là mở phiếu ra ghi lý do
                                  // kết thúc, nên nó nhận sắc đỏ nhạt của
                                  // trạng thái «đã cúp» thay vì màu khẩn cấp.
                                  // Viền `#c0332a` chứ không phải sắc tint:
                                  // 5.6:1 với nền hàng, vượt ngưỡng 3:1 mà
                                  // WCAG 1.4.11 đòi cho đường bao một control.
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      handleSelectCall(call.id);
                                    }}
                                    title="Khách đã cúp máy — mở phiếu để ghi lý do kết thúc"
                                    className="ml-auto flex items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#c0332a] bg-[#fdf2f1] px-3 py-1.5 text-xs font-bold text-[#a82a22] transition-all cursor-pointer hover:bg-[#ffebee] active:scale-[0.98]"
                                  >
                                    <PhoneOff size={12} />
                                    <span>Tiếp nhận</span>
                                  </button>
                                ) : (
                                  // Một màu cho mọi cuộc đang chờ. Ba mức khẩn
                                  // cấp trước đây suy từ thời gian chờ ở FE —
                                  // một cách xếp hạng ưu tiên mà máy chủ không
                                  // hề nói, và ba màu nút thì đọc như ba loại
                                  // hành động khác nhau.
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      handleSelectCall(call.id);
                                    }}
                                    className="whitespace-nowrap px-3 py-1.5 text-xs font-bold rounded-xl bg-[#dc2626] hover:bg-[#b91c1c] text-white shadow-2xs transition-all cursor-pointer flex items-center gap-1.5 ml-auto active:scale-[0.98]"
                                  >
                                    <Zap size={12} className="fill-white" />
                                    <span>Tiếp nhận</span>
                                  </button>
                                )}
                              </td>
                            </tr>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                ) : (
                  /* Compact Side List when a call IS selected */
                  <div className="p-3 space-y-2.5">
                    <div className="flex items-center justify-between gap-1 pb-2 border-b border-[#d3e9e9] text-xs">
                      <span className="font-extrabold whitespace-nowrap text-[#08383a]">
                        Hàng đợi ({filteredCalls.length})
                      </span>
                      <button
                        type="button"
                        onClick={handleCloseDetail}
                        title="Mở rộng bảng — không ngắt máy"
                        className="flex flex-none cursor-pointer items-center gap-1 rounded-lg border border-[#d3e9e9] bg-white px-2 py-1.5 text-[12px] font-bold text-[#186a6a] hover:bg-[#e4f8f8]"
                      >
                        <Maximize2 size={13} />
                      </button>
                    </div>

                    {filteredCalls.map((call) => {
                      const isSelected = call.id === activeCallId;
                      // Same rule as the table: the badge belongs to the call on
                      // the line, and to no other row.
                      const isProcessingByMe = holdsCall(call);
                      const isProcessingOther = !isSelected && call.dispatcherStatus === 'processing_nv2';
                      const isDisabled = isProcessingOther || call.dispatcherStatus === 'completed';

                      return (
                        <div
                          key={call.code ?? call.id}
                          onClick={() => {
                            if (!isDisabled) {
                              handleSelectCall(call.id);
                            }
                          }}
                          title={`Lý do chuyển giao: ${call.transferReason || 'Khách gọi trực tiếp'}`}
                          className={`p-2.5 rounded-2xl border-2 transition-all relative space-y-1 ${
                            isSelected
                              ? 'border-[#1f7e7e] bg-[#e8f7f7] shadow-sm ring-1 ring-[#1f7e7e]/20 cursor-pointer'
                              : 'border-[#d3e9e9] bg-white hover:border-[#a8ecec] hover:bg-[#f8fdfd] cursor-pointer'
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="flex items-baseline justify-between gap-1.5">
                              <span className="truncate font-mono text-[13px] font-extrabold text-[#106b45]">
                                {call.code ?? call.id}
                              </span>
                              <span className="flex-none font-mono text-[12px] font-semibold text-[#456669]">
                                {call.createdAt}
                              </span>
                            </div>
                            <span className="mt-0.5 block font-mono text-[12px] text-[#456669]">
                              {call.customerPhone}
                            </span>
                          </div>

                          {/* Mini stats row */}
                          <div className="flex items-center justify-between text-[12px] pt-1 border-t border-[#e2f0f0]">
                            <span className="font-mono text-[#456669]">Chờ: {call.waitTimeFormatted || '00:15'}</span>
                            {call.customerLeft && call.dispatcherStatus !== 'completed' ? (
                              <span className="inline-flex items-center gap-1 rounded bg-[#fdf2f1] px-1.5 py-0.2 text-[12px] font-bold text-[#a82a22]">
                                <PhoneOff size={9} /> Đã cúp
                              </span>
                            ) : isProcessingByMe ? (
                              <span className="inline-flex items-center gap-1 text-[12px] font-bold text-[#106b45] bg-[#e2f4ea] px-1.5 py-0.2 rounded">
                                <span className="w-1.5 h-1.5 rounded-full bg-[#106b45] animate-pulse" />
                                {call.assignedAgent ?? operatorCode}
                              </span>
                            ) : isProcessingOther ? (
                              <span className="inline-flex items-center gap-1 text-[12px] font-bold text-[#0369a1] bg-[#e0f2fe] px-1.5 py-0.2 rounded border border-[#bae6fd]">
                                <span className="w-1.5 h-1.5 rounded-full bg-[#0284c7] animate-pulse" />
                                {call.assignedAgent || '#02-MT'}
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 rounded bg-[#dc2626] px-1.5 py-0.2 text-[12px] font-bold text-white">
                                <Zap size={9} className="fill-white" /> Đang chờ
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Table Footer Prompt when in standby */}
              {!activeCall && (
                <div className="p-3 bg-[#f8fdfd] border-t border-[#d3e9e9] text-center text-xs text-[#456669] flex items-center justify-center gap-2">
                  <span className="w-2 h-2 rounded-full bg-[#106b45] animate-pulse" />
                  <span>Nhấn vào bất kỳ cuộc gọi nào trên bảng để mở tiếp nhận chi tiết, phân tích AI ViOla và định vị bản đồ GIS</span>
                </div>
              )}
            </div>

            {/* When a Call IS Selected: 5:5 Ratio (50% Ticket Form + Map, 50% Transcript & AI Analysis) */}
            {activeCall && (
              <>
                {/* Left Column: Ticket Form with Compact Map Below (50% width - 5:5 ratio) */}
                <section className="w-1/2 flex-1 min-w-0 flex flex-col border-r border-[#d3e9e9] bg-white overflow-hidden">
                  {/* Active Call Banner */}
                  <div className="p-3 bg-[#f2fbfb] border-b border-[#d3e9e9] flex items-center justify-between flex-none">
                    <div className="flex items-center gap-3">
                      <div className="w-9 h-9 rounded-xl bg-[#106b45] text-white grid place-items-center shadow-xs">
                        <PhoneCall size={16} className="animate-bounce" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="font-extrabold text-sm text-[#08383a]">
                            {activeCall.customerName}
                          </h3>
                          <span className="font-mono text-xs font-bold text-[#186a6a] bg-white px-2 py-0.5 rounded border border-[#d3e9e9]">
                            {activeCall.customerPhone}
                          </span>
                          <span className={`text-[12px] font-extrabold px-2 py-0.5 rounded-full ${
                            activeCall.customerType === 'VIP'
                              ? 'bg-[#fef3c7] text-[#b45309] border border-[#fde68a]'
                              : 'bg-[#f2fbfb] text-[#456669] border border-[#d3e9e9]'
                          }`}>
                            {activeCall.customerType}
                          </span>
                        </div>
                        {/* The pulse says «the line is open». Once the caller
                            has gone it would be saying something untrue, which
                            is worse than saying nothing. */}
                        <p className="text-xs text-[#456669] flex items-center gap-1.5 mt-0.5">
                          {activeCall.customerLeft ? (
                            <>
                              <span className="w-2 h-2 rounded-full bg-[#a82a22]" />
                              <span className="font-bold text-[#a82a22]">
                                Khách đã cúp máy · {formatTimer(activeCall.callDuration)}
                              </span>
                            </>
                          ) : (
                            <>
                              <span className="w-2 h-2 rounded-full bg-[#106b45] animate-pulse" />
                              <span>Đang tiếp nhận · {formatTimer(activeCall.callDuration)}</span>
                            </>
                          )}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={handleCloseDetail}
                        className="px-2.5 py-1.5 bg-white border border-[#d3e9e9] text-[#456669] hover:text-[#c0332a] font-semibold text-xs rounded-xl transition-colors cursor-pointer flex items-center gap-1"
                        title="Đóng / Thu gọn chi tiết"
                      >
                        <X size={14} /> Thu gọn
                      </button>
                    </div>
                  </div>

                  {/*
                    The notice, pinned outside the scroll area.

                    Inside it, an operator scrolled down to the schedule row
                    would never see it. And deliberately not a modal: a dialog
                    that steals focus while someone is typing an address adds
                    nothing the banner does not say, and costs them the keypress
                    they were in the middle of.
                  */}
                  {activeCall.customerLeft && (
                    <div className="flex-none flex items-start gap-2.5 border-b border-[#f3c7c3] bg-[#fdf2f1] px-3.5 py-2.5">
                      <PhoneOff size={16} className="mt-0.5 flex-none text-[#a82a22]" />
                      <div className="min-w-0">
                        <p className="text-[13px] font-extrabold text-[#a82a22]">
                          Khách đã kết thúc cuộc gọi
                        </p>
                        <p className="mt-0.5 text-[12px] leading-snug text-[#8d3f38]">
                          Đường dây đã đóng — không xác nhận thêm gì với khách được nữa. Bấm
                          «Ngắt máy» để ghi lý do kết thúc; phiếu còn mở thì ghế của bạn còn bị
                          giữ và chưa nhận được cuộc mới.
                        </p>
                      </div>
                    </div>
                  )}

                  {/* Scrollable Container with Ticket Form & Compact Map underneath */}
                  <div className="flex-1 min-h-0 overflow-y-auto p-3.5 space-y-3.5">
                    {/* Ticket Form */}
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between">
                        <h4 className="font-extrabold text-[#08383a] text-xs uppercase tracking-wide flex items-center gap-1.5">
                          <Car size={13} className="text-[#186a6a]" />
                          Phiếu thông tin cuốc xe
                        </h4>
                        <span
                          className="max-w-[180px] truncate font-mono text-[12px] text-[#456669]"
                          title={activeCall.id}
                        >
                          Mã: {activeCall.code ?? activeCall.id}
                        </span>
                      </div>

                      <div className="space-y-2 text-xs">
                        <TicketSlotEditor
                          label="Điểm đón khách"
                          tone="pickup"
                          draft={ticketPickup}
                          onQueryChange={(query) => onTicketQuery('pickup', query)}
                          onSearch={() => onTicketSearch('pickup')}
                          onSelect={(candidateId) => onTicketSelect('pickup', candidateId)}
                          onReadBack={(checked) => onTicketReadBack('pickup', checked)}
                        />

                        <TicketSlotEditor
                          label="Điểm đến"
                          tone="destination"
                          draft={ticketDestination}
                          onQueryChange={(query) => onTicketQuery('destination', query)}
                          onSearch={() => onTicketSearch('destination')}
                          onSelect={(candidateId) => onTicketSelect('destination', candidateId)}
                          onReadBack={(checked) => onTicketReadBack('destination', checked)}
                        />

                        <div className="grid grid-cols-2 gap-2">
                          <div>
                            <label className="block text-[12px] font-bold uppercase tracking-wide text-[#456669] mb-0.5">
                              Loại xe
                            </label>
                            <select
                              value={ticketVehicleId}
                              onChange={(event) => onTicketVehicle(event.target.value)}
                              className="w-full bg-[#f2fbfb] border border-[#b9dcdc] rounded-lg px-2 py-1.5 text-xs font-bold text-[#08383a] outline-none"
                            >
                              {vehicles.length === 0 && <option value="">Đang tải hạng xe…</option>}
                              {vehicles.map((vehicle) => (
                                <option key={vehicle.id} value={vehicle.id}>
                                  {vehicle.label}
                                </option>
                              ))}
                            </select>
                          </div>

                          <div>
                            <label className="block text-[12px] font-bold uppercase tracking-wide text-[#456669] mb-0.5">
                              Cước tạm tính
                            </label>
                            <span
                              className="block w-full rounded-lg border border-[#a3e4c4] bg-[#e2f4ea] px-2 py-1.5 font-mono text-xs font-extrabold text-[#106b45]"
                              title="POST /fares/quote với đúng hai điểm đã chọn và hạng xe — máy chủ báo lại lần nữa khi chốt đơn"
                            >
                              {ticketQuoting
                                ? 'Đang báo giá…'
                                : ticketQuote
                                  ? `${ticketQuote.amount.toLocaleString('vi-VN')} ₫ · ${ticketQuote.distanceKm} km`
                                  : 'Chọn đủ hai điểm'}
                            </span>
                          </div>
                        </div>

                        {/* Hẹn giờ đón khách tuỳ chọn */}
                        <div className="bg-[#f2fbfb] p-2.5 rounded-xl border border-[#d3e9e9] space-y-1.5">
                          <div className="flex items-center justify-between">
                            <label className="flex items-center gap-1.5 text-[12px] font-extrabold uppercase tracking-wide text-[#186a6a] cursor-pointer">
                              <CalendarClock size={13} className="text-[#106b45]" />
                              <SimulatedValue need="giờ hẹn đón do tổng đài viên đặt — `CreateBookingInput` không mang `schedule`, chỉ luồng khách tự nói mới đặt được giờ">
                                Hẹn giờ đón khách (Tuỳ chọn)
                              </SimulatedValue>
                            </label>
                            <span className="text-[12px] font-semibold text-[#106b45]">
                              {pickupMode === 'now' ? 'Đi ngay lập tức' : 'Chuyến đặt trước'}
                            </span>
                          </div>

                          {/* Preset buttons */}
                          <div className="grid grid-cols-4 gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setPickupMode('now');
                                soundFx.playChime('click');
                              }}
                              className={`py-1.5 px-1 rounded-lg text-[13px] font-bold transition-all cursor-pointer text-center ${
                                pickupMode === 'now'
                                  ? 'bg-[#106b45] text-white shadow-2xs'
                                  : 'bg-white text-[#456669] border border-[#d3e9e9] hover:bg-[#e4f8f8]'
                              }`}
                            >
                              Đi ngay
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setPickupMode('15min');
                                soundFx.playChime('click');
                              }}
                              className={`py-1.5 px-1 rounded-lg text-[13px] font-bold transition-all cursor-pointer text-center ${
                                pickupMode === '15min'
                                  ? 'bg-[#106b45] text-white shadow-2xs'
                                  : 'bg-white text-[#456669] border border-[#d3e9e9] hover:bg-[#e4f8f8]'
                              }`}
                            >
                              +15 phút
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setPickupMode('30min');
                                soundFx.playChime('click');
                              }}
                              className={`py-1.5 px-1 rounded-lg text-[13px] font-bold transition-all cursor-pointer text-center ${
                                pickupMode === '30min'
                                  ? 'bg-[#106b45] text-white shadow-2xs'
                                  : 'bg-white text-[#456669] border border-[#d3e9e9] hover:bg-[#e4f8f8]'
                              }`}
                            >
                              +30 phút
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setPickupMode('custom');
                                soundFx.playChime('click');
                              }}
                              className={`py-1.5 px-1 rounded-lg text-[13px] font-bold transition-all cursor-pointer text-center ${
                                pickupMode === 'custom'
                                  ? 'bg-[#106b45] text-white shadow-2xs'
                                  : 'bg-white text-[#456669] border border-[#d3e9e9] hover:bg-[#e4f8f8]'
                              }`}
                            >
                              Tuỳ chọn
                            </button>
                          </div>

                          {/* Custom Time Picker */}
                          {pickupMode === 'custom' && (
                            <div className="grid grid-cols-2 gap-2 pt-1">
                              <div className="flex items-center gap-1.5 bg-white border border-[#b9dcdc] rounded-lg px-2.5 py-1.5">
                                <Clock size={13} className="text-[#106b45] flex-none" />
                                <input
                                  type="time"
                                  value={customScheduleTime}
                                  onChange={(e) => setCustomScheduleTime(e.target.value)}
                                  className="w-full bg-transparent text-xs font-bold text-[#08383a] outline-none"
                                />
                              </div>
                              <div className="flex items-center gap-1 bg-white border border-[#b9dcdc] rounded-lg px-2.5 py-1.5">
                                <input
                                  type="date"
                                  value={customScheduleDate}
                                  onChange={(e) => setCustomScheduleDate(e.target.value)}
                                  className="w-full bg-transparent text-xs font-bold text-[#08383a] outline-none cursor-pointer"
                                />
                              </div>
                            </div>
                          )}
                        </div>

                        <div>
                          <label className="block text-[12px] font-bold uppercase tracking-wide text-[#456669] mb-0.5">
                            <SimulatedValue need="ghi chú cuốc xe do tổng đài viên nhập — `Booking` không có trường ghi chú">Ghi chú cuốc xe</SimulatedValue>
                          </label>
                          <input
                            type="text"
                            value={activeCall.note}
                            readOnly
                            disabled
                            title="Tóm tắt do ViOla ghi trong hồ sơ chuyển giao. `Booking` chưa có trường ghi chú nên chỗ này chưa nhập được — xem nhãn mô phỏng."
                            className="w-full cursor-not-allowed rounded-lg border border-[#b9dcdc] bg-[#f2fbfb] px-2.5 py-1.5 text-xs font-medium text-[#456669] outline-none"
                          />
                        </div>

                        {/* Gọi thoại đứng cuối phiếu, ngay dưới ghi chú: nó là
                            việc tiếp theo sau khi đọc xong hồ sơ, không phải
                            thứ nằm cạnh bản ghi hội thoại của AI ở cột kia.
                            Chỉ hàng của chính bàn này mới có — hàng người khác
                            giữ thì `/ws/voice` từ chối, hiện nút ở đó chỉ là
                            mời bấm vào một lỗi. */}
                        {activeCall.dispatcherStatus === 'processing_nv1' && (
                          <div className="space-y-1.5 border-t border-[#e3f2f2] pt-2.5">
                            <div className="flex items-center gap-1.5 text-[12px] font-extrabold tracking-wide text-[#186a6a] uppercase">
                              <Headphones size={13} className="text-[#186a6a]" /> Gọi thoại
                            </div>
                            <VoiceCallPanel voiceCall={voiceCall} canCall={voiceCallAvailable} />
                          </div>
                        )}
                      </div>
                    </div>

                  </div>

                  {/*
                    Pinned, outside the scroll pane.

                    These three were the last rows of the scrolling form, which
                    happened to end just inside the frame — so they looked pinned
                    and were not. Adding the «khách đã cúp máy» notice above pushed
                    «Ngắt máy» to 974px in an 1000px window, i.e. the banner told the
                    operator to press a button it had just pushed off the screen.

                    Same rule as the customer's own frame: whatever else grows, the
                    way to end the call stays reachable.
                  */}
                  <div className="flex-none border-t border-[#d3e9e9] bg-white p-3 space-y-1.5">
                    {ticketState === 'done' ? (
                      <div className="bg-[#e2f4ea] border border-[#a3e4c4] text-[#106b45] p-2 rounded-lg font-bold text-xs flex items-center justify-between">
                        <span className="flex items-center gap-1">
                          <CheckCircle2 size={13} /> Đã chốt chuyến &amp; lưu vào lịch sử!
                        </span>
                        <span
                          className="max-w-[160px] truncate font-mono text-[12px]"
                          title={activeCall.id}
                        >
                          {activeCall.code ?? activeCall.id}
                        </span>
                      </div>
                    ) : null}

                    {ticket.closedAs !== null ? (
                      <div className="bg-[#fef2f2] border border-[#fecaca] text-[#a82a22] p-2 rounded-lg font-bold text-xs flex items-center justify-between">
                        <span className="flex items-center gap-1">
                          <PhoneOff size={13} />{' '}
                          {ticket.closedAs === 'CUSTOMER_LEFT'
                            ? 'Đã ghi nhận khách rời máy & lưu vào lịch sử!'
                            : ticket.closedAs === 'NO_RIDE_NEEDED'
                              ? 'Đã kết thúc, không đặt xe & lưu vào lịch sử!'
                              : 'Đã kết thúc cuộc gọi & lưu lý do vào lịch sử!'}
                        </span>
                        <span
                          className="max-w-[160px] truncate font-mono text-[12px]"
                          title={activeCall.id}
                        >
                          {activeCall.code ?? activeCall.id}
                        </span>
                      </div>
                    ) : null}

                    {bookingBlockersFor(activeCall.id).length > 0 && (
                      <ul className="rounded-lg border border-[#fde68a] bg-[#fffdf0] p-2 text-[12px] font-semibold text-[#b45309]">
                        {bookingBlockersFor(activeCall.id).map((blocker) => (
                          <li key={blocker}>· {blocker}</li>
                        ))}
                      </ul>
                    )}

                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => setPendingAction('submit')}
                        disabled={
                          bookingBlockersFor(activeCall.id).length > 0 ||
                          ticketState === 'pending'
                        }
                        className="flex-1 py-2.5 bg-[#106b45] hover:bg-[#0c5336] text-white font-extrabold text-xs rounded-xl shadow-xs flex items-center justify-center gap-1.5 cursor-pointer transition-all active:scale-[0.98] disabled:cursor-not-allowed disabled:bg-[#c3ddd2]"
                      >
                        <FileCheck size={14} /> {ticketState === 'pending' ? 'Đang chốt…' : 'Chốt đơn'}
                      </button>
                      <button
                        type="button"
                        onClick={handleRelease}
                        className="px-3.5 py-2.5 border border-[#b9dcdc] bg-white hover:bg-[#f2fbfb] text-[#186a6a] font-bold text-xs rounded-xl shadow-xs flex items-center justify-center gap-1.5 cursor-pointer transition-all active:scale-[0.98]"
                        title="Trả cuộc gọi về hàng đợi để bàn khác tiếp nhận — cuộc gọi chưa kết thúc"
                      >
                        <Undo2 size={14} /> Trả về hàng đợi
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          // «Khách ngắt máy» is the common answer and the
                          // safe default; the note starts blank so nothing
                          // carries over from the last time it was opened.
                          patchScratch({ hangUpReason: 'CUSTOMER_LEFT', hangUpNote: '' });
                          setPendingAction('hangup');
                        }}
                        className="px-3.5 py-2.5 bg-[#dc2626] hover:bg-[#b91c1c] text-white font-bold text-xs rounded-xl shadow-xs flex items-center justify-center gap-1.5 cursor-pointer transition-all active:scale-[0.98]"
                        title="Kết thúc cuộc gọi này — hỏi lý do trước khi ngắt"
                      >
                        <PhoneOff size={14} /> Ngắt máy
                      </button>
                    </div>

                    {/* «Xử lý xong» đã bỏ khỏi màn này: nó và «Ngắt máy →
                        Kết thúc, không đặt xe» là cùng một việc, và cùng đóng
                        hồ sơ bằng `RESOLVED`. Một lối ra, hỏi lý do một lần. */}
                    </div>
                </section>

                {/* Right Column: AI Realtime Voice Transcript & Compact Map (50% width - 5:5 ratio) */}
                <section className="w-1/2 flex-1 min-w-0 flex flex-col bg-white overflow-hidden">
                  {/* AI Situation Summary & Quality Telemetry Header */}
                  <div className="p-2.5 bg-[#fffdf0] border-b border-[#ffe082] flex-none">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-1.5 text-xs">
                        <AlertCircle size={14} className="text-[#b78103] flex-none mt-0.5" />
                        <div>
                          <div className="text-[12px] font-extrabold uppercase tracking-wide text-[#b45309]">
                            Lý do ViOla chuyển tiếp
                          </div>
                          <p className="text-[12px] font-semibold text-[#8d6e03] mt-0.5 leading-snug">
                            {activeCall.transferReason || 'Khách yêu cầu hỗ trợ từ ĐTV'}
                          </p>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/*
                    A four-message window, and the map takes the rest.

                    The transcript used to claim every spare pixel (486px of a
                    646px column) and the map lived in a 160px letterbox. That
                    was backwards for the way this column is used: the operator
                    reads the last few turns *once* to find out what happened,
                    then works from the map for the rest of the call.

                    Height is a cap, not a fixed size — 4 bubbles at 67px plus
                    3 gaps at 8px is 292, plus the pane padding. A two-message
                    call keeps a short box and hands the difference to the map
                    rather than sitting half empty; anything longer scrolls,
                    newest first (see `transcriptRef`).

                    The heading sits *outside* the scroll pane. It used to be
                    `sticky` inside it, which was invisible while every message
                    fitted and became a defect the moment the pane was capped:
                    the sticky background covered the list but not the pane's
                    own top padding, so a sliver of the message underneath
                    showed above the heading and read as a rendering fault.
                  */}
                  <div className="flex-none border-b border-[#d3e9e9] bg-[#f8fdfd] px-3 pt-3 pb-1.5">
                    <div className="flex items-center gap-1.5">
                      <span className="text-[12px] font-extrabold uppercase tracking-wide text-[#186a6a] flex items-center gap-1">
                        <Sparkles size={13} className="text-[#106b45]" /> Bản ghi hội thoại
                      </span>
                      <span className="text-[12px] text-[#456669] bg-white px-1.5 py-0.2 rounded-full border border-[#d3e9e9]">
                        {activeCall.transcript.length} tin
                      </span>
                    </div>
                  </div>

                  <div
                    ref={transcriptRef}
                    className="max-h-[312px] flex-none overflow-y-auto bg-[#f8fdfd] px-3 pt-2 pb-3"
                  >
                    <div className="space-y-2">

                      {/* Chat Bubbles */}
                      <div className="space-y-2 text-xs">
                        {activeCall.transcript.map((line, idx) => {
                          const isAi = line.startsWith('ViOla:');
                          const speaker = isAi ? 'ViOla (AI)' : `Khách: ${activeCall.customerName}`;
                          const text = isAi ? line.replace(/^ViOla:\s*/, '') : line.replace(/^Khách:\s*/, '');

                          return (
                            <div
                              key={idx}
                              className={`p-2.5 rounded-xl transition-all shadow-2xs leading-relaxed ${
                                isAi
                                  ? 'bg-white text-[#08383a] border border-[#a8ecec] ml-0.5 mr-4 shadow-xs'
                                  : 'bg-[#eef8f8] text-[#08383a] border border-[#d3e9e9] ml-4 mr-0.5'
                              }`}
                            >
                              <div className="flex items-center justify-between gap-1 mb-1">
                                <div className="flex items-center gap-1">
                                  <span className={`w-1.5 h-1.5 rounded-full ${isAi ? 'bg-[#106b45]' : 'bg-[#08383a]'}`} />
                                  <span className={`text-[12px] font-bold ${isAi ? 'text-[#106b45]' : 'text-[#08383a]'}`}>
                                    {speaker}
                                  </span>
                                </div>
                                <span className="text-[12px] font-mono text-[#456669]">#{idx + 1}</span>
                              </div>
                              {isAi ? (
                                <p className="text-[13px] leading-relaxed font-normal whitespace-pre-wrap text-[#1e293b]">
                                  {text}
                                </p>
                              ) : (
                                <ClampedText
                                  text={text}
                                  className="text-[13px] leading-relaxed font-normal whitespace-pre-wrap text-[#1e293b]"
                                />
                              )}
                            </div>
                          );
                        })}

                        {liveEntries.length > 0 && (
                          <div
                            className="flex items-center gap-2 py-1"
                            aria-label="Từ đây là tin nhắn sau khi chuyển sang tổng đài viên"
                          >
                            <span className="h-px flex-1 bg-[#b9dcdc]" />
                            <span className="text-[11px] font-bold tracking-wide text-[#186a6a] uppercase">
                              Chuyển sang tổng đài viên
                            </span>
                            <span className="h-px flex-1 bg-[#b9dcdc]" />
                          </div>
                        )}

                        {liveEntries.map((entry, idx) => {
                          const fromCustomer = entry.role === 'customer';
                          return (
                            <div
                              key={entry.id}
                              className={`rounded-xl p-2.5 leading-relaxed shadow-2xs transition-all ${
                                fromCustomer
                                  ? 'mr-0.5 ml-4 border border-[#d3e9e9] bg-[#eef8f8] text-[#08383a]'
                                  : 'mr-4 ml-0.5 border border-[#a8ecec] bg-white text-[#08383a] shadow-xs'
                              }`}
                            >
                              <div className="mb-1 flex items-center justify-between gap-1">
                                <div className="flex items-center gap-1">
                                  <span
                                    className={`h-1.5 w-1.5 rounded-full ${
                                      fromCustomer ? 'bg-[#08383a]' : 'bg-[#186a6a]'
                                    }`}
                                  />
                                  <span
                                    className={`text-[12px] font-bold ${
                                      fromCustomer ? 'text-[#08383a]' : 'text-[#186a6a]'
                                    }`}
                                  >
                                    {fromCustomer
                                      ? 'Khách (nhắn)'
                                      : TRANSCRIPT_ROLE_LABEL[entry.role] ?? entry.role}
                                  </span>
                                </div>
                                <span className="font-mono text-[12px] text-[#456669]">
                                  {formatTime(entry.at)}
                                </span>
                              </div>
                              {fromCustomer ? (
                                <ClampedText
                                  text={entry.text}
                                  className="text-[13px] leading-relaxed font-normal whitespace-pre-wrap text-[#1e293b]"
                                />
                              ) : (
                                <p className="text-[13px] leading-relaxed font-normal whitespace-pre-wrap text-[#1e293b]">
                                  {entry.text}
                                </p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>

                  </div>

                  {/* Ô nhắn cho khách. Nằm ngay dưới khung bản ghi vì đó là
                      nơi câu trả lời sẽ hiện ra — và ngoài vùng cuộn, để nó
                      không trôi mất khi người trực đọc ngược lên trên.

                      Chỉ có ở hàng của chính bàn này: hàng người khác giữ thì
                      socket chat từ chối gửi (`require_operator_assignment`),
                      hiện ô nhập ở đó chỉ là mời gõ vào một lỗi. */}
                  {activeCall.dispatcherStatus === 'processing_nv1' && (
                    <form
                      onSubmit={(event) => {
                        event.preventDefault();
                        const text = chatDraft.trim();
                        if (!text || chatClosed || !chatAvailable) return;
                        onSendChat(text);
                        setChatDraft('');
                      }}
                      className="relative flex-none border-t border-[#d3e9e9] bg-[#f8fdfd] px-3 py-2"
                    >
                      <input
                        type="text"
                        value={chatDraft}
                        onChange={(event) => setChatDraft(event.target.value)}
                        disabled={chatClosed || !chatAvailable}
                        aria-label="Nhắn cho khách hàng"
                        placeholder={
                          chatClosed
                            ? 'Cuộc trò chuyện đã kết thúc'
                            : chatAvailable
                              ? 'Nhắn cho khách hàng…'
                              : 'Chat chưa được hỗ trợ qua API P-160'
                        }
                        className="w-full rounded-xl border border-[#b9dcdc] bg-white py-2 pr-9 pl-3 text-xs font-medium text-[#08383a] outline-none transition-all placeholder:text-[#456669] focus:border-[#1f7e7e] disabled:opacity-60"
                      />
                      <button
                        type="submit"
                        disabled={chatClosed || !chatAvailable || chatDraft.trim().length === 0}
                        aria-label="Gửi tin nhắn"
                        className="absolute top-1/2 right-4.5 -translate-y-1/2 cursor-pointer p-1 text-[#186a6a] transition-colors hover:text-[#08383a] disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        <Send size={15} />
                      </button>
                    </form>
                  )}

                  {/* Everything the transcript did not take. Outside the
                      scroll area: an operator glancing down mid-sentence should
                      find the map where they left it, not wherever the last
                      scroll put it. */}
                  <div className="flex min-h-0 flex-1 flex-col border-t border-[#d3e9e9] bg-white p-3">
                    <div className="flex min-h-0 flex-1 flex-col gap-2">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide text-[#186a6a]">
                          <Navigation size={13} className="text-[#106b45]" />
                          <SimulatedValue need="vị trí realtime, biển số và ETA của xe quanh điểm đón — không có kênh vị trí tài xế nào trên hệ thống">
                            Bản đồ lộ trình &amp; Vị trí xe quanh đây
                          </SimulatedValue>
                        </div>
                      </div>

                      <div className="min-h-0 flex-1 overflow-hidden rounded-xl border border-[#b9dcdc] shadow-2xs">
                        {/* The working ticket, not the handoff payload: an
                            address the operator corrects has to move the pin. */}
                        <DispatcherMapView
                          pickup={ticketPickup.selected}
                          destination={ticketDestination.selected}
                          compact
                        />
                      </div>
                    </div>
                  </div>
                </section>
              </>
            )}
          </div>
        </div>
      )}

      {activeCall && pendingAction === 'submit' && (
        <ConfirmBookingDialog
          code={activeCall.code ?? activeCall.id}
          pickup={ticketPickup.selected?.displayAddress ?? '—'}
          destination={ticketDestination.selected?.displayAddress ?? '—'}
          vehicleLabel={
            vehicles.find((vehicle) => vehicle.id === ticketVehicleId)?.label ?? '—'
          }
          fare={
            ticketQuoting
              ? 'Đang báo giá…'
              : ticketQuote
                ? `${ticketQuote.amount.toLocaleString('vi-VN')} ₫ · ${ticketQuote.distanceKm} km`
                : 'Máy chủ tính khi chốt'
          }
          pending={ticketState === 'pending'}
          onConfirm={handleConfirmTicket}
          onCancel={() => setPendingAction(null)}
        />
      )}

      {activeCall && pendingAction === 'hangup' && (
        <ConfirmHangUpDialog
          code={activeCall.code ?? activeCall.id}
          reason={ticket.hangUpReason}
          note={ticket.hangUpNote}
          onReasonChange={(reason) => patchScratch({ hangUpReason: reason })}
          onNoteChange={(note) => patchScratch({ hangUpNote: note })}
          onConfirm={handleHangUp}
          onCancel={() => setPendingAction(null)}
        />
      )}
    </div>
  );
};

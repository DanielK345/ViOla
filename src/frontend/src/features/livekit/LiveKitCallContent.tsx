import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  RoomAudioRenderer,
  useAgent,
  useDataChannel,
  useLocalParticipant,
  useSessionMessages,
} from "@livekit/components-react";
import { Mic, MicOff, PhoneOff, Send, Volume2, VolumeX } from "lucide-react";
import { notifyBookingCreated } from "@/app/events";
import { useVoiceAssistant } from "@/features/ai-assistant/context/useVoiceAssistant";
import { PostBookingRatingDialog } from "@/features/ai-assistant/components/PostBookingRatingDialog";
import { vehicleLabel } from "@/features/ai-assistant/bookingLabels";
import {
  BOOKING_STATE_TOPIC,
  type BookingState,
  type ClarificationTarget,
} from "./contracts";
import {
  bookingSlotStatus,
  clarificationTargetForMessage,
  LIVEKIT_TEXT_SEND_TIMEOUT_MS,
  stateLabels,
  withTimeout,
} from "./callUtils";
import { BookingSlot } from "./BookingSlot";

export function LiveKitCallContent({
  onClose,
  onRetry,
  autoRetry,
}: {
  onClose: () => void;
  onRetry: () => void;
  autoRetry: boolean;
}) {
  const agent = useAgent();
  const { newSession, resetConversation, endSession, submitRating, isSubmittingRating } = useVoiceAssistant();
  const { messages, send } = useSessionMessages();
  const { localParticipant, isMicrophoneEnabled } = useLocalParticipant();
  const [speakerMuted, setSpeakerMuted] = useState(false);
  const [draft, setDraft] = useState("");
  const [textSendPending, setTextSendPending] = useState(false);
  const [textError, setTextError] = useState<string | null>(null);
  const [bookingState, setBookingState] = useState<BookingState | null>(null);
  const announcedBookingId = useRef<string | null>(null);
  const restartedBookingId = useRef<string | null>(null);
  const [wasConnected, setWasConnected] = useState(false);
  const { message: bookingStateMessage } = useDataChannel(BOOKING_STATE_TOPIC);
  const agentFailure = agent.failureReasons?.join("; ") ?? "";
  const bookingCompleted = Boolean(bookingState?.booking);
  const handoffConnected = bookingState?.handoff?.status === "connected";
  const connectionLost = wasConnected && agent.state === "disconnected" && !handoffConnected;
  const clarificationMessageIds = useMemo(() => {
    const ids: Partial<Record<ClarificationTarget, string>> = {};
    for (const item of [...messages].reverse()) {
      const isUser = item.type === "userTranscript" || item.from?.identity === localParticipant.identity;
      if (isUser) continue;
      const target = clarificationTargetForMessage(item.message);
      if (target && !ids[target] && bookingState?.clarifications?.[target]?.options.length) {
        ids[target] = item.id;
      }
    }
    return ids;
  }, [bookingState?.clarifications, localParticipant.identity, messages]);

  useEffect(() => {
    if (["initializing", "idle", "listening", "thinking", "speaking"].includes(agent.state)) {
      setWasConnected(true);
    }
  }, [agent.state]);

  useEffect(() => {
    if (!bookingStateMessage) return;
    try {
      const decoded = new TextDecoder().decode(bookingStateMessage.payload);
      setBookingState(JSON.parse(decoded) as BookingState);
    } catch {
      // Ignore malformed/older packets; conversation audio must keep running.
    }
  }, [bookingStateMessage]);

  useEffect(() => {
    const bookingId = bookingState?.booking?.booking_id ?? null;
    if (bookingId && announcedBookingId.current !== bookingId) {
      announcedBookingId.current = bookingId;
      notifyBookingCreated(bookingId);
    }
  }, [bookingState?.booking?.booking_id]);

  useEffect(() => {
    const support = bookingState?.post_booking_support;
    if (support?.stage !== "restart_requested") return;
    if (restartedBookingId.current === support.booking_id) return;
    if (agent.state === "thinking" || agent.state === "speaking") return;
    restartedBookingId.current = support.booking_id;
    const timeoutId = window.setTimeout(() => {
      void resetConversation().then(() => newSession()).then((created) => {
        if (!created) {
          restartedBookingId.current = null;
          setTextError("Đã hủy chuyến nhưng chưa thể tạo phiên đặt xe mới. Bạn vui lòng thử lại.");
        }
      });
    }, 1_200);
    return () => window.clearTimeout(timeoutId);
  }, [agent.state, bookingState?.post_booking_support, newSession, resetConversation]);

  useEffect(() => {
    // Let livekit-client attempt its native Room reconnect first. If the managed
    // Session remains disconnected, create exactly one new Room attempt using the
    // same durable AloSM session. A completed booking must never be retried.
    const providerFailed = agent.state === "failed" && Boolean(agentFailure);
    if (!autoRetry || bookingCompleted || (!providerFailed && !connectionLost)) return;
    const timeoutId = window.setTimeout(onRetry, connectionLost ? 4_000 : 1_500);
    return () => window.clearTimeout(timeoutId);
  }, [agent.state, agentFailure, autoRetry, bookingCompleted, connectionLost, onRetry]);

  const statusLabel = bookingCompleted
    ? "Đã đặt chuyến thành công"
    : handoffConnected
      ? "Đã kết nối tổng đài viên"
    : connectionLost && autoRetry
      ? "Mất kết nối, đang khôi phục phiên…"
      : stateLabels[agent.state];
  const showRecovery = !bookingCompleted && !handoffConnected && (Boolean(agent.failureReasons?.length) || connectionLost);

  const toggleMicrophone = useCallback(async () => {
    await localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled);
  }, [isMicrophoneEnabled, localParticipant]);

  const submitText = useCallback(async () => {
    const text = draft.trim();
    if (!text || textSendPending) return;
    setTextSendPending(true);
    setTextError(null);
    try {
      await withTimeout(send(text), LIVEKIT_TEXT_SEND_TIMEOUT_MS);
      setDraft((current) => (current === text ? "" : current));
    } catch (error) {
      setTextError(error instanceof Error ? error.message : "Không thể gửi tin nhắn. Bạn vui lòng thử lại.");
      setDraft((current) => current || text);
    } finally {
      setTextSendPending(false);
    }
  }, [draft, textSendPending, send]);

  const submitCancellationDecision = useCallback(
    async (decision: "confirm" | "decline") => {
      if (textSendPending) return;
      setTextSendPending(true);
      setTextError(null);
      try {
        await withTimeout(
          send(decision === "confirm" ? "Xác nhận hủy chuyến" : "Không hủy chuyến"),
          LIVEKIT_TEXT_SEND_TIMEOUT_MS,
        );
      } catch (error) {
        setTextError(error instanceof Error ? error.message : "Không thể gửi lựa chọn hủy chuyến.");
      } finally {
        setTextSendPending(false);
      }
    },
    [textSendPending, send],
  );

  const exitAfterRating = useCallback(async () => {
    await endSession();
    onClose();
  }, [endSession, onClose]);

  const continueAfterRating = useCallback(async () => {
    const created = await newSession();
    if (!created) setTextError("Không thể tạo phiên đặt xe mới. Bạn vui lòng thử lại.");
  }, [newSession]);

  return (
    <div className="relative flex h-full min-h-[560px] w-full flex-col rounded-3xl bg-white p-5 shadow-2xl dark:bg-slate-950">
      <RoomAudioRenderer muted={speakerMuted} />

      <div className="text-center">
        <p className="text-xs font-bold uppercase tracking-[0.22em] text-[#008F88]">LiveKit Voice Agent</p>
        <h2 className="mt-2 text-xl font-bold text-slate-900 dark:text-white">Tổng đài AloSM</h2>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{statusLabel}</p>
        {showRecovery ? (
          <div className="mt-2">
            <p className="text-sm text-rose-600">
              {connectionLost
                ? "Kết nối cuộc gọi bị gián đoạn. Thông tin đặt xe đã nhập vẫn được giữ lại."
                : "Dịch vụ thoại đang tạm thời gián đoạn. Bạn có thể tạo lại cuộc gọi hoặc tiếp tục bằng tin nhắn."}
            </p>
            <button
              type="button"
              onClick={onRetry}
              disabled={autoRetry}
              className="mt-3 rounded-xl bg-[#00A99D] px-4 py-2 text-sm font-semibold text-white"
            >
              {autoRetry ? "Đang khôi phục cuộc gọi…" : "Khôi phục cuộc gọi"}
            </button>
          </div>
        ) : null}
      </div>

      <div className="mt-4 rounded-2xl border border-slate-200 bg-slate-50/80 p-3 text-xs text-slate-700 dark:border-slate-800 dark:bg-white/5 dark:text-slate-200">
        <p className="mb-2 font-bold text-slate-700 dark:text-slate-200">Thông tin chuyến xe</p>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <BookingSlot
            title="Điểm đón"
            status={bookingSlotStatus(bookingState, "pickup")}
            resolvedValue={bookingState?.pickup?.display_name}
            clarificationValue={bookingState?.slot_labels?.pickup}
          />
          <BookingSlot
            title="Điểm đến"
            status={bookingSlotStatus(bookingState, "destination")}
            resolvedValue={bookingState?.destination?.display_name}
            clarificationValue={bookingState?.slot_labels?.destination}
          />
          <BookingSlot
            title="Loại xe"
            status={bookingSlotStatus(bookingState, "vehicle_type")}
            resolvedValue={bookingState?.vehicle_type ? vehicleLabel(bookingState.vehicle_type) : undefined}
            clarificationValue={bookingState?.slot_labels?.vehicle_type}
          />
        </div>
        {bookingState ? (
          <div className="mt-3 grid grid-cols-2 gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
          {bookingState.recovered ? (
            <p className="col-span-2 font-semibold text-emerald-700 dark:text-emerald-300">
              Đã khôi phục yêu cầu đặt xe trước đó.
            </p>
          ) : null}
          <p>
            <span className="font-semibold">Giá dự kiến:</span>{" "}
            {bookingState.quote
              ? `${bookingState.quote.fare_amount.toLocaleString("vi-VN")} ${bookingState.quote.currency}`
              : "Chưa có"}
          </p>
          <p><span className="font-semibold">Xác nhận:</span> {bookingState.confirmation_status}</p>
          <p><span className="font-semibold">Mã chuyến:</span> {bookingState.booking?.booking_id ?? "Chưa tạo"}</p>
          {bookingState.cancellation_confirmation_pending && bookingState.booking ? (
            <div className="col-span-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-950 dark:border-amber-800/60 dark:bg-amber-950/30 dark:text-amber-100">
              <p className="font-semibold">Bạn có chắc muốn hủy chuyến này không?</p>
              <div className="mt-2 flex gap-2">
                <button
                  type="button"
                  disabled={textSendPending}
                  onClick={() => void submitCancellationDecision("confirm")}
                  className="rounded-lg bg-rose-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
                >
                  Xác nhận hủy chuyến
                </button>
                <button
                  type="button"
                  disabled={textSendPending}
                  onClick={() => void submitCancellationDecision("decline")}
                  className="rounded-lg bg-white px-3 py-2 text-xs font-semibold text-slate-700 ring-1 ring-slate-300 disabled:opacity-50 dark:bg-white/10 dark:text-white dark:ring-white/20"
                >
                  Giữ chuyến
                </button>
              </div>
            </div>
          ) : null}
          {bookingState.failure ? (
            <p className="col-span-2 rounded-lg bg-amber-100 p-2 text-amber-900 dark:bg-amber-950/50 dark:text-amber-100">
              {bookingState.failure.message}
              {bookingState.failure.fallback_action === "repeat_or_text"
                ? " Bạn có thể nói lại hoặc nhập nội dung bên dưới."
                : ""}
            </p>
          ) : null}
          {bookingState.handoff ? (
            <p className="col-span-2 font-semibold text-[#008F88]">
              {handoffConnected ? "Đã kết nối tổng đài viên" : "Đang chuyển tổng đài viên"}: {bookingState.handoff.handoff_id}
            </p>
          ) : null}
          {bookingState.post_booking_support?.stage === "tracking" ? (
            <p className="col-span-2 rounded-lg bg-sky-50 p-2 font-medium text-sky-800 dark:bg-sky-500/10 dark:text-sky-200">
              Tài xế còn {bookingState.post_booking_support.distance_to_pickup_km.toLocaleString("vi-VN")} km,
              dự kiến {bookingState.post_booking_support.eta_minutes} phút tới điểm đón.
            </p>
          ) : null}
          {bookingState.post_booking_support?.stage === "driver_request_sent" ? (
            <p className="col-span-2 rounded-lg bg-emerald-50 p-2 font-medium text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-200">
              Đã gửi cho tài xế: {bookingState.post_booking_support.last_driver_request}
            </p>
          ) : null}
          </div>
        ) : null}
      </div>

      <div className="mt-5 min-h-0 flex-1 space-y-3 overflow-y-auto rounded-2xl bg-slate-50 p-4 dark:bg-white/5">
        {messages.length === 0 ? (
          <p className="text-center text-sm text-slate-400">Transcript realtime sẽ xuất hiện tại đây.</p>
        ) : (
          messages.map((item) => {
            const isUser = item.type === "userTranscript" || item.from?.identity === localParticipant.identity;
            const clarificationTarget = clarificationTargetForMessage(item.message);
            const clarification = clarificationTarget
              ? bookingState?.clarifications?.[clarificationTarget]
              : null;
            const showsClarification =
              !isUser &&
              Boolean(clarification?.options.length) &&
              clarificationTarget !== null &&
              item.id === clarificationMessageIds[clarificationTarget];
            return (
              <div key={item.id} className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm ${
                    isUser
                      ? "bg-[#00A99D] text-white"
                      : "bg-white text-slate-700 shadow-sm dark:bg-white/10 dark:text-slate-100"
                  }`}
                >
                  <p>{item.message}</p>
                  {showsClarification && clarification ? (
                    <ol className="mt-3 space-y-2 border-t border-slate-200 pt-3 dark:border-white/10">
                      {clarification.options.map((option) => (
                        <li key={`${clarification.clarification_id}:${option.index}`} className="flex gap-2">
                          <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-[#00A99D] text-[11px] font-bold text-white">
                            {option.index}
                          </span>
                          <span className="min-w-0">
                            <span className="block font-semibold text-slate-800 dark:text-slate-100">
                              {option.display_name}
                            </span>
                            <span className="block text-xs leading-5 text-slate-500 dark:text-slate-400">
                              {option.subtitle}
                            </span>
                          </span>
                        </li>
                      ))}
                    </ol>
                  ) : null}
                </div>
              </div>
            );
          })
        )}
      </div>

      {textError ? (
        <p role="status" className="mt-3 rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-500/10 dark:text-amber-200">
          {textError} Bạn có thể giữ nguyên nội dung và gửi lại.
        </p>
      ) : null}

      <div className="mt-4 flex gap-2">
        <input
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") void submitText();
          }}
          placeholder="Fallback nhập tay khi STT lỗi"
          className="min-w-0 flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-[#00A99D] dark:border-white/10 dark:bg-white/5 dark:text-white"
        />
        <button
          type="button"
          onClick={() => void submitText()}
          disabled={!draft.trim() || textSendPending}
          className="grid h-10 w-10 place-items-center rounded-xl bg-[#00A99D] text-white disabled:opacity-40"
          aria-label="Gửi tin nhắn"
        >
          <Send className="h-4 w-4" />
        </button>
      </div>

      <div className="mt-5 flex items-center justify-center gap-5">
        <button
          type="button"
          onClick={() => setSpeakerMuted((value) => !value)}
          className="grid h-12 w-12 place-items-center rounded-full bg-slate-100 text-slate-700 dark:bg-white/10 dark:text-white"
          aria-label={speakerMuted ? "Bật loa" : "Tắt loa"}
        >
          {speakerMuted ? <VolumeX className="h-5 w-5" /> : <Volume2 className="h-5 w-5" />}
        </button>
        <button
          type="button"
          onClick={() => void toggleMicrophone()}
          className={`grid h-14 w-14 place-items-center rounded-full text-white ${
            isMicrophoneEnabled ? "bg-[#00A99D]" : "bg-slate-500"
          }`}
          aria-label={isMicrophoneEnabled ? "Tắt micro" : "Bật micro"}
        >
          {isMicrophoneEnabled ? <Mic className="h-6 w-6" /> : <MicOff className="h-6 w-6" />}
        </button>
        <button
          type="button"
          onClick={onClose}
          className="grid h-12 w-12 place-items-center rounded-full bg-rose-600 text-white"
          aria-label="Kết thúc cuộc gọi"
        >
          <PhoneOff className="h-5 w-5" />
        </button>
      </div>
      {bookingState?.post_booking_support?.stage === "rating_requested" ? (
        <PostBookingRatingDialog
          bookingId={bookingState.post_booking_support.booking_id}
          isSubmitting={isSubmittingRating}
          onSubmit={submitRating}
          onExit={exitAfterRating}
          onContinue={continueAfterRating}
        />
      ) : null}
    </div>
  );
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Layers, Monitor, Pause, Play, Smartphone } from 'lucide-react'

import { AddressSearchDialog } from '../components/address-search-dialog'
import { AppLayout } from '../components/AppLayout'
import { EndCallDialog } from '../components/end-call-dialog'
import { WebLayout } from '../components/WebLayout'
import { evaluateBookingReadiness } from '@/lib/booking-guard'
import { DECLINE_END_CALL } from '@/lib/call-copy'
import { isOfflineMode } from '@/lib/config'
import { useDemoRunner } from '@/lib/demo-runner'
import { useVehicleQuotes } from '@/lib/use-vehicle-quotes'
import type { SlotKind } from '@/lib/types'
import { HandoffPrompt } from '@/components/HandoffPrompt'
import { Alert } from '@/ui/primitives'
import { useCall } from '@/voice/use-call'
import { useMicLevel } from '@/voice/use-mic-level'
import { IDLE_VOICE_CALL } from '@/voice-call/types'

import { bookingStateFrom, carOptionsFrom, lastAgentLineOf, voiceStateFrom } from './call-view-model'
import { LiveTripMap } from './live-trip-map'

type DeviceView = 'web' | 'app' | 'split'

/**
 * The live call, in the prototype's clothes.
 *
 * This component owns the two things a conversation needs and a presentation
 * component must not: the session API (`useCall`) and the microphone
 * (`useMicLevel`). `WebLayout` and `AppLayout` below stay pure — they receive
 * a view model computed by `call-view-model.ts` and draw it, which is why the
 * split view can render both against one call without the two disagreeing.
 *
 * Everything the customer can do here is a command the server evaluates:
 * a typed sentence and a tapped chip are both `text.input`; the green button
 * is `booking.confirm`; «Gặp tổng đài» is `handoff.request`. The browser
 * decides nothing about the conversation.
 */
export function CustomerConsole({
  initialUtterance = '',
  onEnded,
}: {
  /**
   * Said into the conversation once the call is up — «Đi lại» on the home
   * screen passes the old route here.
   *
   * It is an utterance, not a booking and not a slot: the gateway geocodes it
   * again and asks for the same confirmation as any spoken sentence. Sending
   * the previous candidates instead would have this screen assert an address
   * the customer has not agreed to on *this* call.
   */
  initialUtterance?: string
  onEnded: () => void
}) {
  const [view, setView] = useState<DeviceView>('web')
  const [elapsed, setElapsed] = useState(0)
  const [dialogFor, setDialogFor] = useState<SlotKind | null>(null)
  const [confirmPending, setConfirmPending] = useState(false)
  const [endPending, setEndPending] = useState(false)

  const call = useCall()
  // US-04 barge-in: sustained customer speech cancels playback. Decided on the
  // audio callback (~43 ms chunks) rather than from the level meter, which
  // publishes at 15 Hz behind a React render.
  //
  // No `call.speaking` guard. That flag follows `tts.end`, and with
  // `TTS_STREAM_AUDIO` the frames arrive far faster than they play — so it
  // goes false seconds before the sentence is over and this handler did
  // nothing for most of every reply. `bargeIn` decides for itself now, off
  // what the speaker is actually doing, and returns without a flicker when
  // there is nothing to cut.
  const mic = useMicLevel(call.sendAudio, () => call.bargeIn())

  // Same handoff a voice call rides on top of — a queue entry only exists
  // once the AI side has escalated, and only once accepted (`chatConnected`,
  // `HUMAN_ACTIVE`) is there an operator on the other end to actually call.
  // `handoff` is populated slightly ahead of `chatConnected` (P2.7); using
  // the same flag `layoutProps.chat` already gates on keeps "can chat" and
  // "can call" answering the identical question, not two that can disagree.
  // The customer already owns the LiveKit room used by the voice agent. An
  // accepted operator joins that same room; opening a second customer call
  // would create a duplicate participant and agent dispatch.
  const voiceCall = IDLE_VOICE_CALL

  // The STT capture above (`mic`) and a voice call's own microphone track
  // are two independent `getUserMedia()` calls for the same physical
  // device — opening the second while the first is still active is exactly
  // the conflict docs/PLAN.md Phase 3 P3.11 flagged and is not hypothetical:
  // stopping it right at the voice-call click (below) still reproduced as
  // `requestMic()` hanging indefinitely — `MediaStreamTrack.stop()` does not
  // wait for the device to actually be released, so a `getUserMedia()` in
  // the same tick raced it. Releasing here, the moment a human picks up
  // (`chatConnected`), gives the browser the whole rest of the handoff to
  // actually free the device before a voice call ever asks for it — by then
  // the AI turn pipeline this feeds is already done listening anyway
  // (`chatConnected` implies `HUMAN_ACTIVE`), so nothing is lost releasing
  // it this early.
  useEffect(() => {
    if ((!isOfflineMode && call.connected) || call.chatConnected) mic.stop()
  }, [call.chatConnected, call.connected, mic.stop])

  const voiceCallForUi = useMemo(
    () => ({
      ...voiceCall,
      startCall: async () => {
        mic.stop()
        await voiceCall.startCall()
      },
      acceptCall: async () => {
        mic.stop()
        await voiceCall.acceptCall()
      },
    }),
    [mic, voiceCall],
  )

  const { start, snapshot } = call

  // Once per call screen: `start` is idempotent and the mic hook cleans itself
  // up on unmount, so re-running on every render would be wrong here.
  useEffect(() => {
    void start()
  }, [start])

  useEffect(() => {
    const timer = window.setInterval(() => setElapsed((value) => value + 1), 1000)
    return () => window.clearInterval(timer)
  }, [])

  // Say the opening line exactly once, and only after the gateway has taken
  // the call — text sent before the REST session has started is
  // dropped, and the customer would be left staring at a greeting they already
  // answered.
  const openingSaid = useRef(false)
  useEffect(() => {
    if (openingSaid.current || !initialUtterance) return
    if (snapshot.status === 'CONNECTING' || snapshot.status === 'IDLE') return
    if (call.busy) return
    openingSaid.current = true
    void call.submitUtterance(initialUtterance)
  }, [call, initialUtterance, snapshot.status])

  // Quoting lives here rather than inside a layout: the split view renders two
  // of them, and two copies would price every vehicle class twice.
  const quotes = useVehicleQuotes(
    call.vehicles,
    snapshot.pickup.selected,
    snapshot.destination.selected,
  )

  const demo = useDemoRunner({
    snapshot,
    vehicleIds: call.vehicles.map((vehicle) => vehicle.id),
    busy: call.busy,
    speaking: call.speaking,
    submitUtterance: (text) => void call.submitUtterance(text),
    chooseVehicle: (vehicleId) => void call.chooseVehicle(vehicleId),
  })

  const cars = useMemo(
    () => carOptionsFrom(call.vehicles, quotes.quotes),
    [call.vehicles, quotes.quotes],
  )

  // Trong lúc có cuộc gọi thoại với tổng đài viên, cái micro đang thật sự
  // phát ra tiếng là track WebRTC — luồng STT đã bị dừng từ lúc chuyển giao
  // (`mic.stop()` ở trên). Nút «Tắt micro» vì thế phải đổi đối tượng theo,
  // nếu không nó sẽ tắt một luồng không còn chạy và khách vẫn bị nghe thấy:
  // một cái nút nói dối đúng vào lúc người ta cần nó nhất.
  //
  // `idle`/`ended`/`failed` là ba trạng thái không có track nào — mọi trạng
  // thái còn lại đều đã mở micro cho cuộc gọi.
  const voiceLegOpen = !isOfflineMode
    ? call.connected
    : voiceCall.state !== 'idle' && voiceCall.state !== 'ended' && voiceCall.state !== 'failed'
  const listening = voiceLegOpen
    ? !call.microphoneMuted
    : mic.permission === 'granted' && !mic.muted

  const booking = bookingStateFrom({
    snapshot,
    vehicles: call.vehicles,
    quotes: quotes.quotes,
    booking: call.booking,
    elapsedSeconds: elapsed,
    audioMuted: call.audioMuted,
  })

  const voice = voiceStateFrom({
    snapshot,
    speaking: call.speaking,
    listening,
    liveTranscript: call.liveTranscript,
    lastAgentLine: lastAgentLineOf(call.transcript),
    micLevel: call.microphoneLevel ?? mic.level,
  })

  // The same guard the gateway applies, asked here only so the button can say
  // why it is disabled. The server re-checks; this never authorizes anything.
  const readiness = evaluateBookingReadiness(snapshot)
  const confirmBlockedReason = readiness.allowed ? null : readiness.blockers.join(' ')

  // The dialog has two sources now. The button sets `endPending`; the server
  // sets `endRequest: 'PENDING'` when it hears «kết thúc cuộc gọi» or «hủy
  // chuyến». One question either way — a caller who says it and then reaches
  // for the button must not be asked twice.
  const askedByVoice = snapshot.endRequest === 'PENDING'
  const askingToEnd = endPending || askedByVoice

  const endCall = useCallback(async () => {
    demo.stop()
    // Cúp cuộc gọi thoại trước khi đóng phiên. Teardown của `useVoiceCall`
    // chỉ đóng kết nối chứ không gửi `voice.hangup`, nên bàn tổng đài sẽ còn
    // hiện «Đang trong cuộc gọi» cho tới khi ICE tự nhận ra — vài chục giây
    // nói vào chỗ không còn ai. Màn khách không còn nút cúp riêng nữa, nên
    // đây là đường duy nhất và nó phải sạch. `hangup` tự bỏ qua khi không có
    // cuộc gọi nào.
    voiceCall.hangup()
    const outcome = call.booking?.bookedBy === 'operator'
      ? 'HITL_COMPLETED'
      : snapshot.status === 'COMPLETED' ? 'AI_COMPLETED' : 'FAILED'
    await call.endCall(outcome)
    mic.stop()
    onEnded()
  }, [call, demo, mic, onEnded, snapshot.status, voiceCall])

  // The operator closed the ticket. When they booked, the gateway has already
  // published the ride, so this screen shows the confirmation and the trip the
  // same way an agent booking does and the caller hangs up when they are done
  // reading it. When they closed it *without* a ride there is nothing to show,
  // and leaving the caller on «vui lòng giữ máy» until they close the tab is
  // the worse of the two — so that case returns home on its own.
  //
  // The outcome mirrors the resolution because the gateway writes its own log
  // line when the ticket closes: sending a different one from here would have
  // the same call recorded two ways depending on which write landed last.
  const handoffStatus = call.handoff?.status ?? null
  const closedWithNoRide =
    (handoffStatus === 'RESOLVED' || handoffStatus === 'ABANDONED') && call.booking === null
  const closedByOperator = useRef(false)
  useEffect(() => {
    if (!closedWithNoRide || closedByOperator.current) return
    closedByOperator.current = true
    void (async () => {
      demo.stop()
      await call.endCall(handoffStatus === 'RESOLVED' ? 'HITL_COMPLETED' : 'FAILED')
      mic.stop()
      onEnded()
    })()
  }, [call, closedWithNoRide, demo, handoffStatus, mic, onEnded])

  // The customer answered the hang-up question out loud. The server cannot
  // hang up for them — closing the session and writing the call log happen
  // here — so `CONFIRMED` is an instruction this effect carries out. Same
  // shape as the operator-closed path above, and latched the same way so a
  // re-published snapshot cannot run it twice.
  const endConfirmedBySpeech = snapshot.endRequest === 'CONFIRMED'
  const endedBySpeech = useRef(false)
  useEffect(() => {
    if (!endConfirmedBySpeech || endedBySpeech.current) return
    endedBySpeech.current = true
    void endCall()
  }, [endCall, endConfirmedBySpeech])

  const layoutProps = {
    booking,
    voice,
    cars,
    onConfirmBooking: () => {
      setConfirmPending(true)
      void call.confirmBooking().finally(() => setConfirmPending(false))
    },
    confirmBlockedReason,
    confirmPending,
    onSelectCar: (index: number) => {
      const vehicle = call.vehicles[index]
      if (vehicle) void call.chooseVehicle(vehicle.id)
    },
    onQuickSay: (phrase: string) => void call.submitUtterance(phrase),
    onToggleMic: () => {
      if (!isOfflineMode && call.connected) call.setMicrophoneMuted?.(!call.microphoneMuted)
      else if (voiceLegOpen) voiceCall.toggleMute()
    },
    onToggleAudio: () => call.setAudioMuted(!call.audioMuted),
    onOpenManualModal: (kind: 'pickup' | 'destination') => setDialogFor(kind),
    // Asks before hanging up — see `EndCallDialog`.
    onResetRide: () => setEndPending(true),
    onManualTextSubmit: (text: string) => void call.submitUtterance(text),
    onTransferToDispatcher: () => void call.escalate('CUSTOMER_REQUESTED'),
    // Customer messages can queue while the handoff waits, then continue in
    // the same chat after an operator accepts it.
    chat:
      call.handoff
        ? {
            entries: call.transcript.filter(
              (entry) => entry.role === 'customer' || entry.role === 'operator',
            ),
            onSend: (text: string) => void call.sendChatMessage(text),
            closed: call.chatClosed,
            available: call.chatAvailable ?? call.chatConnected,
            emptyHint: call.chatConnected
              ? 'Tin nhắn của anh/chị sẽ hiện tại đây.'
              : 'Tin nhắn sẽ được gửi đến tổng đài viên khi họ nhận cuộc gọi.',
          }
        : undefined,
    // P-160 exposes handoff status but no customer queue position.
    waitingAhead: call.waitingAhead,
    voiceCall: voiceCallForUi,
    // Khách không bấm gọi nữa: chỉ tổng đài viên khởi tạo. Panel vẫn hiện khi
    // có cuộc gọi tới (chuông, nhận/từ chối, đồng hồ) — `canCall=false` chỉ ẩn
    // đúng nút «Bắt đầu gọi» ở trạng thái nghỉ.
    voiceCallAvailable: false,
    voiceInputAvailable: !isOfflineMode && call.connected,
  }

  const mapPickup = call.booking?.bookedBy === 'operator'
    ? (call.booking.pickup.lat === 0 && call.booking.pickup.lng === 0 ? null : call.booking.pickup)
    : (snapshot.pickup.selected?.lat === 0 && snapshot.pickup.selected.lng === 0 ? null : snapshot.pickup.selected)
  const mapDestination = call.booking?.bookedBy === 'operator'
    ? (call.booking.destination.lat === 0 && call.booking.destination.lng === 0 ? null : call.booking.destination)
    : (snapshot.destination.selected?.lat === 0 && snapshot.destination.selected.lng === 0 ? null : snapshot.destination.selected)
  const map = <LiveTripMap pickup={mapPickup} destination={mapDestination} />
  // The phone frame's map strip is a fixed-height box, not a flex column.
  const phoneMap = (
    <LiveTripMap
      pickup={mapPickup}
      destination={mapDestination}
      fill
    />
  )

  return (
    <>
      <main className="relative z-10 flex w-full max-w-[1520px] flex-1 min-h-0 flex-col items-center gap-3 overflow-x-auto px-4 pt-4 pb-[74px]">
        {isOfflineMode && (
          <Alert tone="warn" title="Cuộc gọi cần máy chủ AloSM">
            Toàn bộ hội thoại do máy chủ quyết định; trình duyệt chỉ hiển thị. Chế độ ngoại tuyến
            (<code>VITE_API_MODE=fake</code>) không chạy được màn này — khởi động gateway rồi đặt{' '}
            <code>VITE_API_MODE=http</code>.
          </Alert>
        )}
        {call.connectionError && (
          <Alert tone="danger" title="Mất kết nối tới máy chủ">
            {call.connectionError}
          </Alert>
        )}
        {call.audioPlaybackBlocked && (
          <Alert
            tone="warn"
            title="Trình duyệt đang chặn âm thanh cuộc gọi"
            action={
              <button
                type="button"
                onClick={() => void call.resumeAudioPlayback?.().catch(() => {})}
                className="cursor-pointer rounded-lg px-2 py-1 text-[0.78rem] font-bold underline"
              >
                Bật âm thanh
              </button>
            }
          >
            Bật âm thanh để nghe AloSM và tổng đài viên.
          </Alert>
        )}
        {call.serviceError && (
          <Alert
            tone="warn"
            title="Một dịch vụ của AloSM đang trục trặc"
            action={
              <button
                type="button"
                onClick={call.dismissServiceError}
                className="cursor-pointer rounded-lg px-2 py-1 text-[0.78rem] font-bold underline"
              >
                Bỏ qua
              </button>
            }
          >
            {call.serviceError} Anh/chị vẫn gọi tiếp được — AloSM sẽ chuyển tổng đài viên nếu
            cần.
          </Alert>
        )}
        {mic.permission === 'denied' && (
          <Alert tone="danger" title="Trình duyệt đang chặn micro">
            Anh/chị vẫn có thể gõ câu trả lời ở ô nhập bên dưới bàn điều khiển giọng nói.
          </Alert>
        )}
        {!mic.streamable && mic.permission === 'granted' && (
          <Alert tone="warn" title="Thiết bị thu dưới 16 kHz">
            Âm thanh không gửi lên máy chủ nhận dạng được. Anh/chị dùng ô nhập tay giúp tôi.
          </Alert>
        )}
        {call.refusedCommand && (
          <Alert tone="warn" title="Máy chủ từ chối lệnh vừa rồi">
            {call.refusedCommand}
          </Alert>
        )}
        <HandoffPrompt
          offer={snapshot.handoffOffer != null && snapshot.status !== 'HANDOFF_PENDING' && snapshot.status !== 'HUMAN_ACTIVE'}
          waiting={snapshot.status === 'HANDOFF_PENDING' && call.handoff?.status === 'WAITING'}
          busy={call.busy}
          onAccept={() => void call.acceptHandoffOffer()}
          onDecline={() => void call.declineHandoffOffer()}
          onReturn={() => void call.returnToAssistant()}
        />

        {view === 'split' ? (
          <div className="flex w-full flex-col items-center justify-center gap-8 lg:flex-row lg:items-start">
            <div className="w-full flex-1 overflow-hidden">
              <WebLayout {...layoutProps} map={map} />
            </div>
            <div className="flex-none">
              <AppLayout {...layoutProps} map={phoneMap} />
            </div>
          </div>
        ) : view === 'app' ? (
          <AppLayout {...layoutProps} map={phoneMap} />
        ) : (
          <WebLayout {...layoutProps} map={map} />
        )}
      </main>

      {/* Demo rail — presentation controls, kept off the 44px chrome band.
          Two differences from the prototype, both forced by a real server:
          the milestone jump buttons are gone (the milestone is derived from
          the snapshot, so there is nothing for a button to set), and «Chạy
          demo» types what a customer would say instead of pretending. */}
      <div className="fixed bottom-4 left-1/2 z-40 flex -translate-x-1/2 items-center gap-1.5 rounded-2xl border border-[#c6e4e4] bg-white/95 p-2 shadow-[0_14px_40px_-14px_rgba(8,56,58,0.42)] backdrop-blur-md">
        <span className="pr-1 pl-1.5 text-[12px] font-bold tracking-[0.12em] text-[#186a6a] uppercase">
          Demo
        </span>

        <div className="flex gap-0.5 rounded-[10px] bg-[#e4f8f8] p-0.5">
          {(
            [
              ['web', Monitor, 'Web'],
              ['app', Smartphone, 'App'],
              ['split', Layers, 'Song song'],
            ] as const
          ).map(([mode, Icon, label]) => (
            <button
              key={mode}
              type="button"
              onClick={() => setView(mode)}
              aria-current={view === mode ? 'page' : undefined}
              className={`flex h-[28px] cursor-pointer items-center gap-1.5 rounded-lg px-2.5 text-[12px] font-bold whitespace-nowrap transition-colors ${
                view === mode ? 'bg-[#1f7e7e] text-white' : 'text-[#186a6a] hover:text-[#08383a]'
              }`}
            >
              <Icon size={12} /> {label}
            </button>
          ))}
        </div>

        <span className="h-5 w-px bg-[#c6e4e4]" />

        {demo.status === 'running' ? (
          <button
            type="button"
            onClick={demo.stop}
            className="flex h-[32px] animate-pulse cursor-pointer items-center gap-1.5 rounded-[10px] bg-[#c0332a] px-3 text-[12px] font-extrabold whitespace-nowrap text-white"
          >
            <Pause size={12} /> Dừng demo
          </button>
        ) : (
          <button
            type="button"
            onClick={demo.start}
            className="flex h-[32px] cursor-pointer items-center gap-1.5 rounded-[10px] bg-[#1f7e7e] px-3 text-[12px] font-extrabold whitespace-nowrap text-white transition-colors hover:bg-[#186a6a]"
          >
            <Play size={12} fill="currentColor" /> Chạy demo
          </button>
        )}
      </div>

      {/* Address correction goes through the geocoder, never through a text
          box the client trusts: the customer picks one of the candidates the
          server returned, and the server records the choice. */}
      <AddressSearchDialog
        kind={dialogFor ?? 'pickup'}
        open={dialogFor !== null}
        initialQuery={
          (dialogFor === 'destination' ? snapshot.destination.raw : snapshot.pickup.raw) ?? ''
        }
        onClose={() => setDialogFor(null)}
        onSubmit={(text) => {
          void call.submitUtterance(text)
          setDialogFor(null)
        }}
      />

      {askingToEnd && (
        <EndCallDialog
          hasBooking={call.booking !== null}
          // The short reference, not the raw composite key — see `bookingRefOf`.
          bookingCode={booking.bookingCode}
          bookingCodeFull={booking.bookingCodeFull}
          askedByVoice={askedByVoice}
          onCancel={() => {
            setEndPending(false)
            // Tell the server too, or its question stays open and the next
            // thing said gets read as an answer to it. Sent as a spoken
            // «Không» because that is what the machine is listening for —
            // the same route the quick-say chips take.
            if (askedByVoice) void call.submitUtterance(DECLINE_END_CALL)
          }}
          onConfirm={() => {
            setEndPending(false)
            void endCall()
          }}
        />
      )}
    </>
  )
}

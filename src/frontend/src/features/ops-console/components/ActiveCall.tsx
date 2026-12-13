import { RoomAudioRenderer, useLocalParticipant, useRoomContext } from "@livekit/components-react";
import { ParticipantKind, RoomEvent } from "livekit-client";
import { useEffect } from "react";
import type { HandoffRecord, ResolutionReason } from "../api";
import { CallContext } from "./CallContext";
import { LiveChat } from "./LiveChat";
import { TakeoverControls } from "./TakeoverControls";

type Props = {
  handoff: HandoffRecord;
  busy: boolean;
  onRelease: () => void;
  onResolve: (resolution: { reason: ResolutionReason; note: string }) => void;
  /** The customer's device left the room. The assistant and other operators are not "the customer". */
  onCustomerLeft: () => void;
};

/** Everything an operator needs while a call is theirs. Must render inside a connected LiveKitRoom. */
export function ActiveCall({ handoff, busy, onRelease, onResolve, onCustomerLeft }: Props) {
  const room = useRoomContext();
  const { localParticipant, isMicrophoneEnabled } = useLocalParticipant();

  useEffect(() => {
    const onLeft = (participant: { kind: ParticipantKind }) => {
      if (participant.kind === ParticipantKind.STANDARD) onCustomerLeft();
    };
    room.on(RoomEvent.ParticipantDisconnected, onLeft);
    return () => {
      room.off(RoomEvent.ParticipantDisconnected, onLeft);
    };
  }, [room, onCustomerLeft]);

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_22rem]">
      <RoomAudioRenderer />
      <div className="space-y-4">
        <CallContext handoff={handoff} />
      </div>
      <div className="space-y-4">
        <TakeoverControls
          handoff={handoff}
          micOn={isMicrophoneEnabled}
          busy={busy}
          onToggleMic={() => void localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled)}
          onRelease={onRelease}
          onResolve={onResolve}
        />
        <LiveChat />
      </div>
    </div>
  );
}

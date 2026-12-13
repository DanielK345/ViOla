import { useEffect } from "react";
import {
  Room,
  RoomEvent,
  Track,
  type RemoteParticipant,
  type RemoteTrack,
  type RemoteTrackPublication,
} from "livekit-client";

export function LiveKitAudioTrackDiagnostics({ room }: { room: Room }) {
  useEffect(() => {
    const report = (
      action: "present" | "published" | "subscribed" | "unsubscribed" | "unpublished",
      publication: RemoteTrackPublication,
      participant: RemoteParticipant,
    ) => {
      if (publication.kind !== Track.Kind.Audio) return;
      console.info("[voice-audio]", {
        action,
        ownerIdentity: participant.identity,
        ownerSid: participant.sid,
        trackSid: publication.trackSid,
        trackName: publication.trackName,
        muted: publication.isMuted,
      });
    };
    const onTrackPublished = (publication: RemoteTrackPublication, participant: RemoteParticipant) => {
      report("published", publication, participant);
    };
    const onTrackSubscribed = (
      _: RemoteTrack,
      publication: RemoteTrackPublication,
      participant: RemoteParticipant,
    ) => {
      report("subscribed", publication, participant);
    };
    const onTrackUnsubscribed = (
      _: RemoteTrack,
      publication: RemoteTrackPublication,
      participant: RemoteParticipant,
    ) => {
      report("unsubscribed", publication, participant);
    };
    const onTrackUnpublished = (publication: RemoteTrackPublication, participant: RemoteParticipant) => {
      report("unpublished", publication, participant);
    };

    room.on(RoomEvent.TrackPublished, onTrackPublished);
    room.on(RoomEvent.TrackSubscribed, onTrackSubscribed);
    room.on(RoomEvent.TrackUnsubscribed, onTrackUnsubscribed);
    room.on(RoomEvent.TrackUnpublished, onTrackUnpublished);
    for (const participant of room.remoteParticipants.values()) {
      for (const publication of participant.trackPublications.values()) {
        report("present", publication, participant);
      }
    }
    return () => {
      room.off(RoomEvent.TrackPublished, onTrackPublished);
      room.off(RoomEvent.TrackSubscribed, onTrackSubscribed);
      room.off(RoomEvent.TrackUnsubscribed, onTrackUnsubscribed);
      room.off(RoomEvent.TrackUnpublished, onTrackUnpublished);
    };
  }, [room]);

  return null;
}

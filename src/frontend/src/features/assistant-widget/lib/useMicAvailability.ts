import { useEffect, useState } from "react";

export type MicAvailability = "granted" | "prompt" | "denied" | "unavailable" | "unknown";

/** A blocked or missing microphone is a normal case for a phone call, so the widget offers text instead of dead air. */
export function useMicAvailability(): MicAvailability {
  const [state, setState] = useState<MicAvailability>(() =>
    typeof navigator !== "undefined" && !navigator.mediaDevices ? "unavailable" : "unknown",
  );

  useEffect(() => {
    if (typeof navigator === "undefined" || !navigator.mediaDevices) {
      setState("unavailable");
      return;
    }
    if (!navigator.permissions?.query) return;
    let status: PermissionStatus | null = null;
    let active = true;
    const sync = () => status && active && setState(status.state as MicAvailability);
    navigator.permissions
      .query({ name: "microphone" as PermissionName })
      .then((result) => {
        status = result;
        sync();
        result.addEventListener("change", sync);
      })
      .catch(() => undefined);
    return () => {
      active = false;
      status?.removeEventListener("change", sync);
    };
  }, []);

  return state;
}

export function micBlocked(state: MicAvailability): boolean {
  return state === "denied" || state === "unavailable";
}

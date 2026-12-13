import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { micBlocked, useMicAvailability } from "../lib/useMicAvailability";

const original = { mediaDevices: navigator.mediaDevices, permissions: navigator.permissions };

function stub(mediaDevices: unknown, permissions: unknown) {
  Object.defineProperty(navigator, "mediaDevices", { value: mediaDevices, configurable: true });
  Object.defineProperty(navigator, "permissions", { value: permissions, configurable: true });
}

afterEach(() => stub(original.mediaDevices, original.permissions));

function permission(state: string) {
  const listeners = new Set<() => void>();
  const status = {
    state,
    addEventListener: (_: string, fn: () => void) => listeners.add(fn),
    removeEventListener: (_: string, fn: () => void) => listeners.delete(fn),
  };
  return { status, change: (next: string) => { status.state = next; listeners.forEach((fn) => fn()); } };
}

describe("useMicAvailability", () => {
  it("reports a missing media API as unavailable", () => {
    stub(undefined, undefined);
    const { result } = renderHook(() => useMicAvailability());
    expect(result.current).toBe("unavailable");
    expect(micBlocked(result.current)).toBe(true);
  });

  it("follows the microphone permission, including a later revocation", async () => {
    const perm = permission("granted");
    stub({}, { query: vi.fn().mockResolvedValue(perm.status) });
    const { result } = renderHook(() => useMicAvailability());
    await waitFor(() => expect(result.current).toBe("granted"));
    expect(micBlocked(result.current)).toBe(false);

    act(() => perm.change("denied"));
    expect(result.current).toBe("denied");
    expect(micBlocked(result.current)).toBe(true);
  });

  it("stays unknown, not blocked, when the Permissions API cannot answer", async () => {
    stub({}, { query: vi.fn().mockRejectedValue(new Error("unsupported")) });
    const { result } = renderHook(() => useMicAvailability());
    await act(async () => undefined);
    expect(result.current).toBe("unknown");
    expect(micBlocked(result.current)).toBe(false);
  });
});

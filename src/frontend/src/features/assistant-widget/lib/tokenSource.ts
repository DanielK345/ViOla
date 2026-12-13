import { TokenSource } from "livekit-client";

export const SIGNED_OUT_MESSAGE = "Vui lòng đăng nhập để bắt đầu cuộc gọi.";

/**
 * Token source for the call. The host's bearer token goes only to the host's token endpoint. A signed-out
 * host still gets a source, because the session hook needs one; starting it fails with a clear message.
 */
export function buildTokenSource(tokenEndpoint: string, getAccessToken: () => string | null) {
  const token = getAccessToken();
  if (!token) return TokenSource.custom(async () => Promise.reject(new Error(SIGNED_OUT_MESSAGE)));
  return TokenSource.endpoint(tokenEndpoint, { headers: { Authorization: `Bearer ${token}` } });
}

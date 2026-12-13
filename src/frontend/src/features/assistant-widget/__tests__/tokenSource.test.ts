import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ endpoint: vi.fn(), custom: vi.fn() }));
vi.mock("livekit-client", () => ({ TokenSource: { endpoint: mocks.endpoint, custom: mocks.custom } }));

import { SIGNED_OUT_MESSAGE, buildTokenSource } from "../lib/tokenSource";

describe("buildTokenSource", () => {
  beforeEach(() => {
    mocks.endpoint.mockReset();
    mocks.custom.mockReset();
  });

  it("sends the host's bearer token only to the token endpoint it was given", () => {
    const source = { tokenSource: true };
    mocks.endpoint.mockReturnValueOnce(source);

    expect(buildTokenSource("https://api.test/token", () => "access-token")).toBe(source);
    expect(mocks.endpoint).toHaveBeenCalledWith("https://api.test/token", {
      headers: { Authorization: "Bearer access-token" },
    });
    expect(mocks.custom).not.toHaveBeenCalled();
  });

  it("gives a signed-out host a source that fails with a clear message and contacts no server", async () => {
    mocks.custom.mockImplementation((fetcher: () => Promise<unknown>) => fetcher);
    const fetcher = buildTokenSource("https://api.test/token", () => null) as unknown as () => Promise<unknown>;

    await expect(fetcher()).rejects.toThrow(SIGNED_OUT_MESSAGE);
    expect(mocks.endpoint).not.toHaveBeenCalled();
  });
});

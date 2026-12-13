import { describe, expect, it } from "vitest";

// The widget is meant to be embedded in another ride app. If it imports AloSM's providers, auth, routing or
// ride API it stops being embeddable, so the boundary is enforced here rather than by review.
const sources = import.meta.glob(["../**/*.{ts,tsx}", "../../booking-map/**/*.{ts,tsx}"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

const FORBIDDEN = [
  "@/app/",
  "@/features/ai-assistant",
  "@/features/auth",
  "@/features/livekit",
  "@/features/ride",
  "@/features/policies",
  "@/pages/",
  "react-router",
];

const production = Object.entries(sources).filter(([path]) => !path.includes("__tests__"));

describe("assistant-widget and booking-map stay embeddable", () => {
  it("found the sources to check", () => {
    expect(production.length).toBeGreaterThan(20);
  });

  it.each(FORBIDDEN)("nothing imports %s", (forbidden) => {
    const offenders = production
      .filter(([, text]) => new RegExp(`from\\s+["']${forbidden.replace(/[/@]/g, "\\$&")}`).test(text))
      .map(([path]) => path);
    expect(offenders).toEqual([]);
  });

  it("booking-map never imports the widget's React hooks, only its contracts", () => {
    const offenders = production
      .filter(([path]) => path.includes("booking-map"))
      .filter(([, text]) => /from\s+["']@\/features\/assistant-widget\/(?!contracts\/)/.test(text))
      .map(([path]) => path);
    expect(offenders).toEqual([]);
  });
});

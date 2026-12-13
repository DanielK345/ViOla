/**
 * Sample host page for the assistant widget. Development only: Vite serves it at /widget-demo.html and the
 * production build does not include it.
 *
 * It shows what a host ride app has to provide, and nothing else: no router, no AloSM providers, no auth
 * context. A host passes a token endpoint, a way to read its bearer token, the booking session id, and
 * optionally callbacks. Everything here comes from the query string or localStorage so it can be pointed at
 * any backend:
 *
 *   /widget-demo.html?api=http://localhost:8000&token=<bearer>&session=<session id>&agent=alosm-voice
 */
import { StrictMode, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "../index.css";
import { AssistantWidget, type AssistantHostHandlers, type AssistantWidgetConfig } from "@/features/assistant-widget";
import { tilesFromEnv } from "@/features/booking-map/lib/tiles";

const params = new URLSearchParams(window.location.search);
const read = (key: string, fallback = "") => params.get(key) ?? fallback;

function Demo() {
  const [attempt, setAttempt] = useState(0);
  const [open, setOpen] = useState(true);
  const [log, setLog] = useState<string[]>([]);
  const api = read("api", import.meta.env.VITE_API_URL ?? "");

  const config = useMemo<AssistantWidgetConfig>(
    () => ({
      tokenEndpoint: `${api}/api/v1/livekit/token`,
      apiBaseUrl: api,
      getAccessToken: () => read("token") || localStorage.getItem("alosm_access_token"),
      agentName: read("agent", "alosm-voice"),
      tiles: tilesFromEnv(import.meta.env as Record<string, string | undefined>),
    }),
    [api],
  );
  const handlers = useMemo<AssistantHostHandlers>(
    () => ({ onBookingCreated: (id) => setLog((lines) => [...lines, `Host nhận được booking ${id}`]) }),
    [],
  );

  return (
    <main className="mx-auto grid max-w-5xl gap-6 p-6 md:grid-cols-[1fr_420px]">
      <section className="space-y-3">
        <h1 className="text-2xl font-bold">App đặt xe của đối tác (mẫu)</h1>
        <p className="text-sm text-slate-600">
          Trang này không có router, không có provider của AloSM. Widget chỉ nhận cấu hình qua props.
        </p>
        <button type="button" onClick={() => setOpen((value) => !value)} className="rounded-lg bg-teal-600 px-4 py-2 text-white">
          {open ? "Đóng trợ lý" : "Gọi trợ lý"}
        </button>
        <ul className="text-sm text-slate-700">
          {log.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </section>
      {open ? (
        <div className="h-[860px]">
          <AssistantWidget
            key={attempt}
            config={config}
            handlers={handlers}
            sessionId={read("session") || localStorage.getItem("alosm_session_id")}
            autoRetry={attempt === 0}
            onClose={() => setOpen(false)}
            onRetry={() => setAttempt((value) => value + 1)}
          />
        </div>
      ) : null}
    </main>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Demo />
  </StrictMode>,
);

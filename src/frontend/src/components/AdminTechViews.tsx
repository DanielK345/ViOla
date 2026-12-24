import React from 'react';
import { Server, PhoneForwarded, Building, Sliders } from 'lucide-react';
import {
  LATENCY_SPANS, LATENCY_TARGET, METRIC_INVARIANTS, CALL_OUTCOMES, OUTCOME_SOURCE,
  HANDOFF_REASONS, HANDOFF_PAYLOAD, PROVIDER_SLOTS, PROVIDER_INVARIANT,
  THRESHOLDS, THRESHOLD_INVARIANT, REACH_LABEL,
  type Reach, type ThresholdFact,
} from '../techFacts';
import type { CallFunnel } from '@/lib/ops-stats';
import type { HandoffReason, SpanLatency } from '@/lib/types';

/**
 * Năm màn mục Kỹ thuật.
 *
 * Mô-típ: **dấu khả đạt**. Một màn kỹ thuật không tồn tại để nói «hệ thống có
 * những gì» — cái đó đọc README là biết. Nó tồn tại để nói «dưới cấu hình đang
 * chạy, cái nào thật sự chạy». Nên mọi hàng ở đây đều đeo một dấu: đang chạy /
 * không tác dụng / chưa hiện thực, và dấu nào khác «đang chạy» đều phải nói
 * được vì sao, dẫn về file:dòng.
 *
 * Toàn bộ số liệu đến từ `src/techFacts.ts`, trích từ code thật trong
 * `src` và `.env.example`. Không có số minh hoạ nào trong file này.
 */

/* ---------- nguyên tố dùng chung ---------- */

const ReachTag: React.FC<{ reach: Reach }> = ({ reach }) => {
  const style: Record<Reach, string> = {
    live: 'bg-[#e2f4ea] text-[#0d5c3b] border-[#a3e4c4]',
    inert: 'bg-[#fdf1df] text-[#8a4f00] border-[#f0d9ae]',
    absent: 'bg-[#f2f4f4] text-[#4a5a5c] border-[#d5dede]',
  };
  const dot: Record<Reach, string> = {
    live: 'bg-[#0d9a5f]', inert: 'bg-[#c98b1a]', absent: 'bg-[#9fb0b2]',
  };
  return (
    <span className={`inline-flex items-center gap-1.5 text-[12px] font-bold px-2 py-0.5 rounded-md border whitespace-nowrap ${style[reach]}`}>
      <span className={`w-1.5 h-1.5 rounded-full flex-none ${dot[reach]}`} />
      {REACH_LABEL[reach]}
    </span>
  );
};

const Src: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <span className="font-mono text-[12px] text-[#456669]">{children}</span>
);

const Head: React.FC<{ icon: React.ReactNode; title: string; sub: string; right?: React.ReactNode }> = ({
  icon, title, sub, right,
}) => (
  <div className="flex items-start justify-between gap-4 pb-3 border-b border-[#d3e9e9]">
    <div className="flex items-start gap-2.5">
      <span className="mt-0.5 flex-none text-[#186a6a]">{icon}</span>
      <div>
        <h2 className="text-[19px] font-extrabold text-[#08383a] tracking-tight leading-snug">{title}</h2>
        <p className="text-[13px] text-[#456669] font-medium mt-0.5 leading-snug">{sub}</p>
      </div>
    </div>
    {right && <div className="flex-none pt-0.5">{right}</div>}
  </div>
);

/** Ghi chú bất biến — chữ, không phải thẻ số. Đây là thứ đọc một lần rồi nhớ. */
const Invariants: React.FC<{ title: string; items: string[] }> = ({ title, items }) => (
  <div className="rounded-2xl border border-[#d3e9e9] bg-[#f8fdfd] p-4">
    <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#456669]">{title}</span>
    <ul className="mt-2 space-y-1.5">
      {items.map((t, i) => (
        <li key={i} className="flex gap-2 text-[13px] text-[#08383a] leading-snug">
          <span className="font-mono text-[#186a6a] flex-none">{i + 1}.</span>
          <span>{t}</span>
        </li>
      ))}
    </ul>
  </div>
);

/* ---------- 1 · Tổng quan hệ thống ---------- */

/**
 * A measured number, or «—» when nothing was measured.
 *
 * The dash is load-bearing here. `alosm_api.metrics` refuses to report a span
 * that never happened as zero — with client-side TTS there are no audio frames,
 * so `turn.speech_to_audio` has nothing to measure, and `0 ms` would read as
 * «instant» instead of «not applicable». This screen must not undo that on the
 * way to the eye.
 */
const Measured: React.FC<{ value: number | undefined; suffix?: string }> = ({ value, suffix }) =>
  value === undefined ? (
    <span className="font-mono text-[#456669]">—</span>
  ) : (
    <span className="font-mono text-[#08383a]">
      {value}
      {suffix}
    </span>
  );

export const TechSystemOverview: React.FC<{ latency: Record<string, SpanLatency> }> = ({
  latency,
}) => {
  // The PRD's own KPI. The span that measures it exactly is inert under
  // client-side TTS, so the closest measurable answer is the two proxy spans
  // added together — a sum, not a measurement, and labelled as one. Reported
  // only when *both* halves have samples: adding a measured number to a
  // missing one gives a total that looks like the whole journey and is not.
  const proxy = LATENCY_TARGET.proxySpans.map((span) => latency[span]);
  const proxyP95 = proxy.every(Boolean)
    ? Math.round(proxy.reduce((total, span) => total + span.p95Ms, 0) * 10) / 10
    : undefined;
  const proxyCount = proxy.every(Boolean) ? Math.min(...proxy.map((span) => span.count)) : undefined;

  return (
  <div className="space-y-4">
    <Head
      icon={<Server size={20} />}
      title="Độ trễ theo span"
      sub="Bốn span mà LatencyRecorder thật sự ghi. Không có span nào khác được đo."
      right={<Src>src/voice_agent/observability/observer.py</Src>}
    />

    {/* Mục tiêu PRD đứng trên bốn ô span: nó là thứ quyết định bốn số kia
        nghĩa là gì. Trước đây khái niệm này nằm trên header dưới dạng badge
        «Độ trễ máy chủ 142ms» — một con số không có nguồn và sai loại. */}
    <div className="rounded-2xl border-2 border-[#2e9e9e] bg-[#e4f8f8] p-4">
      <div className="flex items-baseline justify-between gap-4 flex-wrap">
        <div>
          <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#186a6a]">
            Mục tiêu PRD
          </span>
          <div className="flex items-baseline gap-2.5 mt-0.5">
            <span className="font-mono text-[26px] font-bold text-[#08383a] leading-none">
              {LATENCY_TARGET.value}
            </span>
            <span className="text-[13px] font-semibold text-[#08383a]">{LATENCY_TARGET.what}</span>
          </div>
        </div>
        <div className="text-right">
          <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#456669] block">
            Đo được hiện tại · p95
          </span>
          <span className="font-mono text-[26px] font-bold text-[#08383a] leading-none">
            {proxyP95 === undefined ? '—' : `${proxyP95} ms`}
          </span>
          <span className="block text-[12px] text-[#456669] font-semibold mt-0.5">
            {proxyCount === undefined
              ? 'chưa đủ hai span để cộng'
              : `cộng hai span · n = ${proxyCount}`}
          </span>
        </div>
      </div>

      <div className="mt-3 pt-3 border-t border-[#a8ecec] space-y-1.5">
        <p className="text-[13px] text-[#08383a] font-semibold leading-snug">
          Span đo <em className="not-italic underline decoration-[#2e9e9e] decoration-2">đúng</em>{' '}
          KPI này là <span className="font-mono">{LATENCY_TARGET.exactSpan}</span> — và nó đang
          không ghi được. Nghĩa là KPI độ trễ chủ lực của PRD hiện là span duy nhất không đo
          được.
        </p>
        <p className="text-[13px] text-[#3d6265] font-medium leading-snug">
          Xấp xỉ gần nhất đo được hôm nay:{' '}
          {LATENCY_TARGET.proxySpans.map((sp, i) => (
            <React.Fragment key={sp}>
              {i > 0 && ' + '}
              <span className="font-mono text-[#08383a]">{sp}</span>
            </React.Fragment>
          ))}
          . Cộng hai span, không phải một phép đo.
        </p>
        <div className="flex items-baseline justify-between gap-3 pt-0.5">
          <Src>{LATENCY_TARGET.src}</Src>
        </div>
      </div>
    </div>

    <div className="rounded-2xl border border-[#a3e4c4] bg-[#f3fbf6] p-3.5">
      <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#0c5336]">
        Đã chốt một ngưỡng
      </span>
      <p className="text-[13px] text-[#08383a] font-semibold mt-1 leading-snug">
        Toàn tuyến lấy <b>2,5 giây ở p95</b> (<span className="font-mono">01-prd.md:84</span>),
        đo bằng span <span className="font-mono">turn.speech_to_audio</span>. Con số 800&nbsp;ms
        từng được <span className="font-mono">config.py</span> trích là «end to end» thực ra là
        ngân sách riêng chặng LLM trong <span className="font-mono">06-voice-pipeline.md §7</span>;
        bảng chặng ở đó cộng lại đúng 2,5 giây.
      </p>
    </div>

    <div className="grid grid-cols-2 gap-3">
      {LATENCY_SPANS.map((s) => (
        <div
          key={s.name}
          className={`rounded-2xl border p-4 ${
            s.reach === 'live' ? 'border-[#d3e9e9] bg-white' : 'border-[#f0d9ae] bg-[#fffdf7]'
          }`}
        >
          <div className="flex items-start justify-between gap-2">
            <span className="font-mono text-[14px] font-bold text-[#08383a]">{s.name}</span>
            <ReachTag reach={s.reach} />
          </div>
          <p className="text-[13px] text-[#3d6265] font-medium mt-1.5 leading-snug">{s.what}</p>

          {s.reach === 'live' ? (
            <>
              <div className="mt-3 pt-2.5 border-t border-[#e4f0f0] grid grid-cols-4 gap-2">
                {(
                  [
                    ['count', latency[s.name]?.count],
                    ['p50_ms', latency[s.name]?.p50Ms],
                    ['p95_ms', latency[s.name]?.p95Ms],
                    ['max_ms', latency[s.name]?.maxMs],
                  ] as const
                ).map(([field, value]) => (
                  <div key={field}>
                    <span className="block font-mono text-[12px] text-[#456669]">{field}</span>
                    <span className="block text-[13px] font-bold mt-0.5">
                      <Measured value={value} />
                    </span>
                  </div>
                ))}
              </div>
              {latency[s.name]?.dropped ? (
                <p className="mt-2 text-[12px] text-[#8a4f00] font-semibold leading-snug">
                  {latency[s.name].dropped} mẫu vượt trần — percentile mô tả{' '}
                  {latency[s.name].count} lượt đầu, không phải toàn bộ.
                </p>
              ) : null}
            </>
          ) : (
            <p className="mt-3 pt-2.5 border-t border-[#f0d9ae] text-[13px] text-[#8a4f00] font-semibold leading-snug">
              {s.why}
            </p>
          )}
          {s.src && <div className="mt-2"><Src>{s.src}</Src></div>}
        </div>
      ))}
    </div>

    <div className="rounded-2xl border border-dashed border-[#b9dcdc] bg-[#f2fbfb] p-3.5">
      <p className="text-[13px] text-[#3d6265] font-medium leading-snug">
        Số đo từ <span className="font-mono">GET /admin/latency</span>: mỗi cuộc gọi kết thúc
        thì `LatencyRecorder` của phiên đó gộp vào bộ đếm chung của gateway. Nằm trong bộ nhớ,
        nên khởi động lại gateway là về không — đó là phạm vi thật của con số này.
        Ô nào còn dấu <span className="font-mono font-bold text-[#08383a]">—</span> nghĩa là
        span đó chưa từng được đo, không phải đo ra 0.
      </p>
    </div>

    <Invariants title="Bốn quy tắc của module đo" items={METRIC_INVARIANTS} />
    </div>
  );
};

/* ---------- 3 · Chuyển tổng đài ---------- */

export const TechTransfer: React.FC<{ funnel: CallFunnel }> = ({ funnel }) => {
  const live = HANDOFF_REASONS.filter((r) => r.reach === 'live');
  const dead = HANDOFF_REASONS.filter((r) => r.reach !== 'live');
  // Both tables count the same `GET /calls` rows, from two of its columns —
  // `outcome` above, `handoff_reason` below. `callFunnel` has already tallied
  // them for the overview tab, so nothing here re-reads the API.
  //
  // A reason with no calls reads 0, not «—»: unlike a latency span, «nobody
  // has been handed off for this reason» is something the data does say.
  const byReason = new Map(funnel.handoffReasons.map((row) => [row.reason, row.count]));
  const countOf = (name: string) => byReason.get(name as HandoffReason) ?? 0;

  return (
    <div className="space-y-4">
      <Head
        icon={<PhoneForwarded size={20} />}
        title="Kết quả cuộc gọi và lý do chuyển giao"
        sub="Ba bậc kết quả theo CallOutcome, rồi phân tích bảy lý do chuyển giao. Cả hai đếm từ cùng một bảng."
        right={<Src>{OUTCOME_SOURCE}</Src>}
      />

      {/* Ba bậc kết quả. Cố ý KHÔNG phải phễu theo 13 trạng thái — không bảng nào
          lưu lịch sử chuyển trạng thái. Xem conversation-states.md. */}
      <div className="grid grid-cols-3 gap-3">
        {CALL_OUTCOMES.map((o) => {
          const tone = {
            ok: 'border-[#a3e4c4] bg-[#e2f4ea]',
            handoff: 'border-[#f0d9ae] bg-[#fdf1df]',
            fail: 'border-[#fecaca] bg-[#fef2f2]',
          }[o.tone];
          const num = {
            ok: 'text-[#0d5c3b]', handoff: 'text-[#8a4f00]', fail: 'text-[#a82a22]',
          }[o.tone];
          return (
            <div key={o.name} className={`rounded-2xl border p-4 ${tone}`}>
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-[13px] font-extrabold text-[#08383a]">{o.vi}</span>
                <span className={`font-mono text-[26px] font-bold leading-none ${num}`}>
                  {funnel.byOutcome[o.name as keyof typeof funnel.byOutcome] ?? 0}
                </span>
              </div>
              <p className="text-[12px] text-[#3d6265] font-medium mt-1.5 leading-snug">{o.what}</p>
              <div className="mt-2 pt-2 border-t border-black/8">
                <Src>{o.name}</Src>
              </div>
            </div>
          );
        })}
      </div>

      <div className="rounded-2xl border border-dashed border-[#b9dcdc] bg-[#f2fbfb] p-3.5">
        <p className="text-[13px] text-[#3d6265] font-medium leading-snug">
          Ba số trên và cột <span className="font-mono">Số cuộc</span> dưới đây đếm từ{' '}
          <span className="font-mono">GET /calls</span>: cột{' '}
          <span className="font-mono">calls.outcome</span> cho ba ô trên, cột{' '}
          <span className="font-mono">calls.handoff_reason</span> cho bảng dưới — cùng một bảng,
          hai cột, nên ba ô trên cộng lại đúng bằng tổng số cuộc gọi{' '}
          <span className="font-mono">({funnel.total})</span>, còn bảng dưới chỉ đếm những cuộc
          có chuyển giao.
        </p>
      </div>

      <div className="pt-1">
        <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#456669]">
          {HANDOFF_REASONS.length} lý do chuyển giao · {live.length} phát ra được, {dead.length} không
        </span>
      </div>

      <div className="grid grid-cols-3 gap-3">
        {live.map((r) => (
          <div key={r.name} className="rounded-2xl border border-[#d3e9e9] bg-white p-3.5">
            <div className="flex items-start justify-between gap-2">
              <span className="font-mono text-[13px] font-bold text-[#08383a] leading-tight">{r.name}</span>
              <ReachTag reach={r.reach} />
            </div>
            <p className="text-[13px] text-[#08383a] font-semibold mt-1.5 leading-snug">{r.vi}</p>
            {r.why && <p className="text-[12px] text-[#456669] font-medium mt-1 leading-snug">{r.why}</p>}
            <div className="mt-2 pt-2 border-t border-[#e4f0f0] flex items-baseline justify-between gap-2">
              <Src>{r.src}</Src>
              <span className="flex items-baseline gap-1.5 flex-none">
                <span className="text-[12px] text-[#456669] font-semibold">Số cuộc</span>
                <span className="font-mono text-[15px] font-bold text-[#08383a]">
                  {countOf(r.name)}
                </span>
              </span>
            </div>
          </div>
        ))}
      </div>

      <div>
        <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#8a4f00]">
          Hai lý do không phát ra được — số cuộc của chúng là 0 về mặt cấu trúc
        </span>
        <div className="mt-2 grid grid-cols-2 gap-3">
          {dead.map((r) => (
            <div
              key={r.name}
              className={`rounded-2xl border p-3.5 ${
                r.reach === 'inert' ? 'border-[#f0d9ae] bg-[#fffdf7]' : 'border-[#d5dede] bg-[#fafbfb]'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="font-mono text-[13px] font-bold text-[#08383a] leading-tight">{r.name}</span>
                <ReachTag reach={r.reach} />
              </div>
              <p className="text-[13px] text-[#08383a] font-semibold mt-1.5 leading-snug">{r.vi}</p>
              <p className="text-[12px] text-[#3d6265] font-medium mt-1.5 leading-snug">{r.why}</p>
              {/*
                A reason this table calls unreachable, with calls against it.
                That is the fact table being wrong, not a statistic — and
                surfacing it is the whole point of a screen built on
                reachability marks. Silence here would let `techFacts.ts` drift
                away from the gateway with nothing ever saying so.
              */}
              {countOf(r.name) > 0 && (
                <p className="mt-2 text-[12px] font-bold text-[#a82a22] leading-snug">
                  Nhưng có {countOf(r.name)} cuộc mang lý do này — dấu «{REACH_LABEL[r.reach]}» ở
                  trên đã cũ so với gateway.
                </p>
              )}
              <div className="mt-2 pt-2 border-t border-[#e4f0f0] flex items-baseline justify-between gap-2">
                <Src>{r.src}</Src>
                <span className="flex items-baseline gap-1.5 flex-none">
                  <span className="text-[12px] text-[#456669] font-semibold">Số cuộc</span>
                  <span className="font-mono text-[15px] font-bold text-[#08383a]">0</span>
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-2xl border border-[#a3e4c4] bg-[#e2f4ea] p-4">
        <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#0d5c3b]">
          Gói chuyển giao — bất biến sản phẩm
        </span>
        <p className="text-[13px] text-[#08383a] font-semibold mt-1.5 leading-snug">{HANDOFF_PAYLOAD}</p>
      </div>
    </div>
  );
};

/* ---------- 4 · Nhà cung cấp ---------- */

export const TechProviders: React.FC = () => (
  <div className="space-y-4">
    <Head
      icon={<Building size={20} />}
      title="Sáu hạng mục cần nhà cung cấp"
      sub="Chỉ liệt kê nhà cung cấp thật — bản mô phỏng dùng cho kiểm thử không phải lựa chọn vận hành. «Chưa bật» nghĩa là adapter đã viết xong nhưng .env chưa trỏ vào."
      right={<Src>src/voice_agent/speech/providers.py</Src>}
    />

    <div className="rounded-2xl border border-[#d3e9e9] bg-white overflow-hidden">
      <div className="grid grid-cols-[104px_190px_1fr_150px] gap-3 px-4 py-2.5 bg-[#f2fbfb] border-b border-[#d3e9e9]">
        {['Hạng mục', 'Biến môi trường', 'Nhà cung cấp thật · ghi chú', 'Trạng thái'].map((h) => (
          <span key={h} className="text-[12px] font-bold uppercase tracking-[0.06em] text-[#456669]">{h}</span>
        ))}
      </div>
      {PROVIDER_SLOTS.map((p) => (
        <div
          key={p.slot}
          className={`grid grid-cols-[104px_190px_1fr_150px] gap-3 px-4 py-3 border-b border-[#e4f0f0] last:border-b-0 ${
            p.reach === 'absent' ? 'bg-[#fafbfb]' : ''
          }`}
        >
          <span className="text-[13px] font-extrabold text-[#08383a]">{p.slot}</span>
          <span className="font-mono text-[12px] text-[#08383a] leading-snug">
            {p.envVar ?? <span className="text-[#8a4f00] font-semibold">không có biến</span>}
          </span>
          <div className="min-w-0">
            {p.options.length ? (
              <div className="flex flex-wrap items-center gap-1">
                {p.options.map((o) => (
                  <span
                    key={o}
                    className="font-mono text-[12px] px-1.5 py-0.5 rounded border bg-[#f8fdfd] text-[#08383a] border-[#b9dcdc]"
                  >
                    {o}
                  </span>
                ))}
                {!p.configured && (
                  <span className="text-[12px] font-bold text-[#8a4f00] ml-1">chưa trỏ vào cái nào</span>
                )}
              </div>
            ) : (
              <span className="text-[12px] font-bold text-[#4a5a5c]">chưa có adapter nào</span>
            )}
            <p className="text-[12px] text-[#3d6265] font-medium mt-1 leading-snug">{p.note}</p>
            <div className="mt-1"><Src>{p.src}</Src></div>
          </div>
          <div className="flex flex-col items-start gap-1">
            {p.reach === 'absent' ? (
              <ReachTag reach="absent" />
            ) : p.configured ? (
              <ReachTag reach="live" />
            ) : (
              <span className="inline-flex items-center gap-1.5 text-[12px] font-bold px-2 py-0.5 rounded-md border whitespace-nowrap bg-[#fdf1df] text-[#8a4f00] border-[#f0d9ae]">
                <span className="w-1.5 h-1.5 rounded-full flex-none bg-[#c98b1a]" />
                Chưa bật
              </span>
            )}
            <span className="text-[12px] text-[#456669] font-medium">
              {p.reach === 'absent' ? 'chưa có code' : 'adapter đã có'}
            </span>
          </div>
        </div>
      ))}
    </div>

    <div className="rounded-2xl border border-[#a3e4c4] bg-[#e2f4ea] p-4">
      <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#0d5c3b]">
        Không im lặng thay bằng bản mô phỏng
      </span>
      <p className="text-[13px] text-[#08383a] font-semibold mt-1.5 leading-snug">{PROVIDER_INVARIANT}</p>
    </div>
  </div>
);

/* ---------- 5 · Ngưỡng ---------- */

const GROUP_ORDER: ThresholdFact['group'][] = [
  'Chốt lượt nói', 'Cắt lời', 'Kết nối lại', 'Socket', 'Địa chỉ', 'Chuyển tổng đài',
];

export const TechThresholds: React.FC = () => (
  <div className="space-y-4">
    <Head
      icon={<Sliders size={20} />}
      title={`Ngưỡng · ${THRESHOLDS.length} biến môi trường`}
      sub="Giá trị mặc định lấy từ lớp Settings. Cột ràng buộc là điều kiện Pydantic thật, sai là sập lúc khởi động."
      right={<Src>src/backend/config.py · .env.example</Src>}
    />

    <div className="grid grid-cols-2 gap-3">
      {GROUP_ORDER.map((g) => {
        const rows = THRESHOLDS.filter((t) => t.group === g);
        if (!rows.length) return null;
        return (
          <div key={g} className="rounded-2xl border border-[#d3e9e9] bg-white overflow-hidden">
            <div className="px-4 py-2 bg-[#f2fbfb] border-b border-[#d3e9e9] flex items-baseline justify-between">
              <span className="text-[12px] font-bold uppercase tracking-[0.08em] text-[#456669]">{g}</span>
              <span className="font-mono text-[12px] text-[#456669]">{rows.length} biến</span>
            </div>
            {rows.map((t) => (
              <div
                key={t.env}
                className={`px-4 py-2.5 border-b border-[#e4f0f0] last:border-b-0 ${
                  t.reach === 'inert' ? 'bg-[#fffdf7]' : ''
                }`}
              >
                <div className="flex items-baseline gap-2">
                  <span className="font-mono text-[12px] font-bold text-[#08383a] leading-snug">{t.env}</span>
                  <span className="ml-auto flex-none font-mono text-[14px] font-extrabold text-[#08383a]">{t.value}</span>
                </div>
                <div className="flex items-baseline gap-2 mt-0.5">
                  <span className="font-mono text-[12px] text-[#456669]">{t.bound}</span>
                  {t.reach === 'inert' && <span className="flex-none ml-auto"><ReachTag reach={t.reach} /></span>}
                </div>
                <p className="text-[12px] text-[#3d6265] font-medium mt-1 leading-snug">{t.note}</p>
                <div className="mt-0.5"><Src>{t.src}</Src></div>
              </div>
            ))}
          </div>
        );
      })}
    </div>

    <div className="rounded-2xl border border-[#d3e9e9] bg-[#f8fdfd] p-4">
      <span className="text-[12px] font-bold uppercase tracking-[0.1em] text-[#456669]">
        Vì sao đi qua biến môi trường
      </span>
      <p className="text-[13px] text-[#08383a] font-semibold mt-1.5 leading-snug">{THRESHOLD_INVARIANT}</p>
    </div>
  </div>
);

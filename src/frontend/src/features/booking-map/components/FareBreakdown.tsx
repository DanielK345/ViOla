import type { QuoteView } from "@/features/assistant-widget/contracts/snapshot";
import { formatDistance, formatEta, formatMoney } from "../lib/format";

/** The price the worker quoted. The widget only formats it; it never computes or edits a fare. */
export function FareBreakdown({ quote }: { quote: QuoteView }) {
  return (
    <section aria-label="Chi tiết giá" className="rounded-xl border border-slate-200 bg-white p-3">
      <div className="flex items-baseline justify-between">
        <span className="text-sm text-slate-600">{quote.estimated ? "Giá ước tính" : "Giá"}</span>
        <span className="text-xl font-semibold text-slate-900">{formatMoney(quote.amount, quote.currency)}</span>
      </div>
      <dl className="mt-2 grid grid-cols-2 gap-1 text-xs text-slate-500">
        <dt>Quãng đường</dt>
        <dd className="text-right text-slate-700">{formatDistance(quote.distance_km)}</dd>
        <dt>Tài xế đến sau</dt>
        <dd className="text-right text-slate-700">{formatEta(quote.eta_minutes)}</dd>
      </dl>
      {quote.estimated ? (
        <p className="mt-2 text-xs text-slate-500">Giá cuối có thể thay đổi theo thực tế chuyến đi.</p>
      ) : null}
    </section>
  );
}

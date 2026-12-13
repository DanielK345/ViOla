import type { ReactNode } from 'react'

/**
 * The «mô phỏng» marker.
 *
 * v2 renders real gateway data wherever the gateway has any. It does not have
 * any for 34 of the values this prototype draws — driver rating, pickup ETA,
 * customer names on the operator queue, and so on
 * (`design/directions/gg-studio/fe-data-audit.md`). The decision was to keep
 * those on screen so the design still reads as designed, and to mark them, so
 * nobody reads a constant as a measurement.
 *
 * `need` is required on purpose. A marker that only says "not real" invites
 * the reader to assume someone will notice later; a marker that says
 * "cần: cột `drivers.rating`" is a work item.
 *
 * Same two-teal rule as the rest of the app: `#186a6a` is the token for text
 * on light grounds (5.29:1); `#2e9e9e` is a fill/edge tone and never text.
 */

const MARK_TEXT = 'text-[#186a6a]'
const MARK_EDGE = 'border-[#2e9e9e]'
const MARK_LABEL = 'Mô phỏng · backend chưa có nguồn'

interface Common {
  /** What the backend must add. Rendered verbatim after «Cần: ». */
  need: string
}

/**
 * Inline marker for one value sitting inside otherwise-real content.
 *
 * Deliberately not a tooltip alone: a tooltip is invisible in a screenshot,
 * and these screens get screenshotted into decks.
 */
export function SimulatedValue({ children, need }: Common & { children: ReactNode }) {
  return (
    <span
      className={`border-b-[1.5px] border-dashed ${MARK_EDGE} ${MARK_TEXT}`}
      title={`${MARK_LABEL} — cần: ${need}`}
    >
      {children}
    </span>
  )
}

/** Same marker for a column header or a field label. */
export function SimulatedLabel({ children, need }: Common & { children: ReactNode }) {
  return (
    <span
      className={`border-b-[1.5px] border-dashed ${MARK_EDGE} pb-[2px] ${MARK_TEXT}`}
      title={`${MARK_LABEL} — cần: ${need}`}
    >
      {children}
    </span>
  )
}

/** Small standalone chip, for a card header that has nowhere to hang a value. */
export function SimulatedChip({ need }: Common) {
  return (
    <span
      className={`inline-flex items-center rounded-full border-[1.5px] border-dashed ${MARK_EDGE} px-2 py-0.5 text-[0.68rem] font-bold tracking-[0.08em] uppercase ${MARK_TEXT}`}
      title={`${MARK_LABEL} — cần: ${need}`}
    >
      Mô phỏng
    </span>
  )
}

/**
 * Frames a whole region whose every number is a constant, and prints the
 * `need` line beneath it. Use this instead of marking each value when the
 * honest statement is "all of this is missing" — a grid of individually dashed
 * tiles reads as noise, a dashed frame reads as a boundary.
 */
export function SimulatedBlock({
  children,
  need,
  title,
  className = '',
}: Common & { children: ReactNode; title?: string; className?: string }) {
  return (
    <section
      className={`rounded-2xl border-[1.5px] border-dashed border-[#2e9e9e] bg-[#f2fbfb] p-3 ${className}`}
    >
      <header className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        {title ? (
          <h3 className={`text-[0.9rem] font-extrabold ${MARK_TEXT}`}>{title}</h3>
        ) : (
          <span />
        )}
        <span
          className={`rounded-full border-[1.5px] border-dashed ${MARK_EDGE} px-2.5 py-0.5 text-[0.68rem] font-bold tracking-[0.08em] uppercase ${MARK_TEXT}`}
        >
          {MARK_LABEL}
        </span>
      </header>
      {children}
      <p className="mt-2.5 border-t border-dashed border-[#b9dcdc] pt-2 text-[0.74rem] leading-relaxed font-medium text-[#456669]">
        <span className={`font-extrabold ${MARK_TEXT}`}>Cần: </span>
        {need}
      </p>
    </section>
  )
}

const VND = new Intl.NumberFormat('vi-VN', {
  style: 'currency',
  currency: 'VND',
  maximumFractionDigits: 0,
})

const DATE_TIME = new Intl.DateTimeFormat('vi-VN', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

const TIME = new Intl.DateTimeFormat('vi-VN', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})

export function formatVnd(amount: number): string {
  return VND.format(amount)
}

export function formatDateTime(epochMs: number): string {
  return DATE_TIME.format(new Date(epochMs))
}

export function formatTime(epochMs: number): string {
  return TIME.format(new Date(epochMs))
}

/** Seconds -> `mm:ss`, for call timers. */
export function formatDuration(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds))
  const m = Math.floor(safe / 60)
  const s = safe % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

/**
 * Seconds -> «3 phút 20 giây», for a duration someone reads rather than watches.
 *
 * `formatDuration` is right on a live timer, where `mm:ss` ticks and the reader
 * is watching it move. It is wrong on a KPI card: «185s» and «03:05» both make
 * a manager do arithmetic before they know whether a call was long, and that is
 * the only question the card is there to answer.
 *
 * Seconds are kept below a minute, because «0 phút» tells the reader less than
 * «45 giây» does, and dropped once they stop mattering — an average of exactly
 * two minutes reads «2 phút», not «2 phút 0 giây».
 */
export function formatMinutes(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds))
  const minutes = Math.floor(safe / 60)
  const rest = safe % 60
  if (minutes === 0) return `${rest} giây`
  if (rest === 0) return `${minutes} phút`
  return `${minutes} phút ${rest} giây`
}

export function formatPercent(value: number | null): string {
  if (value === null || Number.isNaN(value)) return '—'
  return `${Math.round(value * 100)}%`
}

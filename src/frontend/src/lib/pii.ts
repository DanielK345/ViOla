/**
 * PII helpers.
 *
 * Phone numbers, names, precise locations, transcripts and trip details are PII
 * (AGENTS.md). Nothing in this app may put a raw value into a log, analytics
 * call, URL, or persisted store — everything goes through here first.
 */

const DIGIT_RUN = /(?:\+?84|0)(?:[\s.-]?\d){8,10}/g

/** `0901234567` -> `0901***567`. Returns `''` for empty input. */
export function maskPhone(phone: string): string {
  const digits = phone.replace(/\D/g, '')
  if (digits.length < 6) return digits ? '***' : ''
  const head = digits.slice(0, 4)
  const tail = digits.slice(-3)
  return `${head}***${tail}`
}

/** Replaces phone-shaped digit runs anywhere inside free text. */
export function redactText(text: string): string {
  return text.replace(DIGIT_RUN, (match) => maskPhone(match))
}

/** Coordinates are precise-location PII; keep display precision coarse. */
export function coarseCoordinate(value: number): string {
  return value.toFixed(3)
}

/**
 * Safe payload for structured logging. Keeps the correlation id, drops
 * everything that could identify the customer.
 */
export function safeLogFields(fields: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(fields)) {
    if (/phone|address|name|transcript|audio|token|secret/i.test(key)) {
      out[key] = '[redacted]'
      continue
    }
    out[key] = typeof value === 'string' ? redactText(value) : value
  }
  return out
}

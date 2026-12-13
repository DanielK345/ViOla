/**
 * Which shift the console is sitting in, from the operator's own clock.
 *
 * Not a backend fact and not pretending to be one: `ManagedUser.shift_status`
 * says available/busy/offline, never which shift is running, and no endpoint
 * publishes a roster. What the header needs is only «đang là ca nào», and the
 * device clock answers that exactly — so it is computed, not invented.
 *
 * Boundaries follow the way a Vietnamese call centre splits a day: sáng from
 * 06:00, chiều from 12:00, tối from 18:00 through the small hours.
 */
export type ShiftName = 'Ca sáng' | 'Ca chiều' | 'Ca tối'

export function shiftNameAt(at: Date | number): ShiftName {
  const hour = (at instanceof Date ? at : new Date(at)).getHours()
  if (hour >= 6 && hour < 12) return 'Ca sáng'
  if (hour >= 12 && hour < 18) return 'Ca chiều'
  return 'Ca tối'
}

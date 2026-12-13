/**
 * Turning normalized addresses into something a row can hold.
 *
 * Shared by the customer home and the operator board: both draw a route on
 * one line, and both get the geocoder's full postal string.
 */

/**
 * The head of a postal address — what a person calls the place.
 *
 * The geocoder returns the whole thing: «Cầu Thê Húc, Hồ Hoàn Kiếm, Đinh Tiên
 * Hoàng, Hoàn Kiếm, Hà Nội». Two of those on one row leaves no room for the
 * fare, and the ellipsis lands mid-ward — the row reads as broken rather than
 * abbreviated. So the row shows the landmark and the tooltip keeps the rest;
 * nothing is dropped, only folded.
 */
export function shortPlace(displayAddress: string): string {
  const parts = displayAddress
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean)
  if (parts.length === 0) return displayAddress
  const [head, second] = parts
  // A bare «CGV» or «Royal City» is not enough to tell two places apart, so a
  // short head borrows the next segment.
  if (second && head.length < 18) return `${head}, ${second}`
  return head
}

/** «Cầu Thê Húc, Hồ Hoàn Kiếm ➔ CGV, Times City» — a route on one line. */
export function shortRoute(pickup: string, destination: string): string {
  return `${shortPlace(pickup)} ➔ ${shortPlace(destination)}`
}

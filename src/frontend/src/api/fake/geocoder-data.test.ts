import { readFileSync } from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { lookupAddress, normalizeQuery } from './geocoder-data'

/**
 * The shared contract with `src/viola_domain/text.py::normalize_query`.
 *
 * Both suites read this same file, so the two implementations cannot drift
 * without one of them going red. Regenerate it from the Python side — that is
 * the one the persistence layer normalises stored names with, so it is the
 * side that gets to be right.
 */
const FIXTURE = path.resolve(
  import.meta.dirname,
  '../../../../../tests/fixtures/normalize_parity.json',
)

type ParityCase = { why: string; input: string; expected: string }

const cases: ParityCase[] = JSON.parse(readFileSync(FIXTURE, 'utf-8'))

describe('normalizeQuery parity with Python normalize_query', () => {
  it('has a fixture with cases in it', () => {
    // A fixture that silently became an empty array would make every
    // `it.each` below vanish and the suite would still report green.
    expect(cases.length).toBeGreaterThanOrEqual(20)
  })

  it.each(cases)('$why: $input', ({ input, expected }) => {
    expect(normalizeQuery(input)).toBe(expected)
  })

  it('keeps non-ASCII letters that JavaScript \\w would have dropped', () => {
    // `/[^\w\s]/g` would return 'pho' and 'stra e 5' here, because JavaScript's
    // \w is ASCII-only while Python's is Unicode-aware.
    expect(normalizeQuery('Phở 北京')).toBe('pho 北京')
    expect(normalizeQuery('Straße 5')).toBe('straße 5')
  })
})

describe('offline geocoder normalization', () => {
  it('uses punctuation as a word boundary, matching the backend', () => {
    expect(normalizeQuery('Đ.Bà Triệu')).toBe('d ba trieu')
    expect(normalizeQuery('Quán Ăn Ngon - Phan Bội Châu')).toBe(
      'quan an ngon phan boi chau',
    )
  })

  it('matches a landmark when speech omits fixture punctuation', () => {
    expect(lookupAddress('đón ở sân bay Nội Bài ga T1')).toHaveLength(1)
  })
})

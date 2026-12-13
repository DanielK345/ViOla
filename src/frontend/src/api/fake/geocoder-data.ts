import type { AddressCandidate } from '@/lib/types'

/**
 * Offline geocoder fixture.
 *
 * Only public landmarks and synthetic street numbers — no real customer
 * addresses (AGENTS.md: no real PII in fixtures). Some queries deliberately
 * return several candidates so the disambiguation path stays exercised.
 */
interface GeocodeFixture {
  /** Lowercase, accent-insensitive keywords matched against the query. */
  keywords: string[]
  candidates: AddressCandidate[]
}

export const GEOCODE_FIXTURES: GeocodeFixture[] = [
  {
    keywords: ['keangnam', 'landmark 72', 'pham hung'],
    candidates: [
      {
        id: 'geo-keangnam-a',
        displayAddress: 'Keangnam Landmark 72 — Tòa A, Phạm Hùng',
        ward: 'Phường Mễ Trì',
        district: 'Quận Nam Từ Liêm',
        city: 'Hà Nội',
        lat: 21.0175,
        lng: 105.7842,
        confidence: 0.62,
      },
      {
        id: 'geo-keangnam-b',
        displayAddress: 'Keangnam Landmark 72 — Tòa B, Phạm Hùng',
        ward: 'Phường Mễ Trì',
        district: 'Quận Nam Từ Liêm',
        city: 'Hà Nội',
        lat: 21.0171,
        lng: 105.7849,
        confidence: 0.58,
      },
    ],
  },
  {
    keywords: ['le loi', 'lê lợi'],
    candidates: [
      {
        id: 'geo-leloi-hcm',
        displayAddress: '123 Lê Lợi, Bến Nghé',
        ward: 'Phường Bến Nghé',
        district: 'Quận 1',
        city: 'TP. Hồ Chí Minh',
        lat: 10.7731,
        lng: 106.7005,
        confidence: 0.71,
      },
      {
        id: 'geo-leloi-hue',
        displayAddress: '15 Lê Lợi, Vĩnh Ninh',
        ward: 'Phường Vĩnh Ninh',
        district: 'TP. Huế',
        city: 'Thừa Thiên Huế',
        lat: 16.4637,
        lng: 107.5909,
        confidence: 0.55,
      },
    ],
  },
  {
    keywords: ['noi bai', 'san bay noi bai', 'nội bài'],
    candidates: [
      {
        id: 'geo-noibai',
        displayAddress: 'Sân bay quốc tế Nội Bài — Ga T1',
        district: 'Huyện Sóc Sơn',
        city: 'Hà Nội',
        lat: 21.2212,
        lng: 105.8072,
        confidence: 0.96,
      },
    ],
  },
  {
    keywords: ['tan son nhat', 'tân sơn nhất', 'san bay tan son nhat'],
    candidates: [
      {
        id: 'geo-tsn',
        displayAddress: 'Sân bay quốc tế Tân Sơn Nhất — Ga quốc nội',
        district: 'Quận Tân Bình',
        city: 'TP. Hồ Chí Minh',
        lat: 10.8188,
        lng: 106.6519,
        confidence: 0.95,
      },
    ],
  },
  {
    keywords: ['ho guom', 'hoan kiem', 'hồ gươm', 'hoàn kiếm'],
    candidates: [
      {
        id: 'geo-hoankiem',
        displayAddress: 'Hồ Hoàn Kiếm, Đinh Tiên Hoàng',
        ward: 'Phường Hàng Trống',
        district: 'Quận Hoàn Kiếm',
        city: 'Hà Nội',
        lat: 21.0287,
        lng: 105.8524,
        confidence: 0.93,
      },
    ],
  },
  {
    keywords: ['times city', 'minh khai'],
    candidates: [
      {
        id: 'geo-timescity',
        displayAddress: 'Times City, 458 Minh Khai',
        ward: 'Phường Vĩnh Tuy',
        district: 'Quận Hai Bà Trưng',
        city: 'Hà Nội',
        lat: 20.9955,
        lng: 105.8676,
        confidence: 0.92,
      },
    ],
  },
  {
    keywords: ['benh vien bach mai', 'bach mai', 'bạch mai'],
    candidates: [
      {
        id: 'geo-bachmai',
        displayAddress: 'Bệnh viện Bạch Mai, 78 Giải Phóng',
        ward: 'Phường Phương Đình',
        district: 'Quận Đống Đa',
        city: 'Hà Nội',
        lat: 20.9976,
        lng: 105.8408,
        confidence: 0.94,
      },
    ],
  },
  {
    keywords: ['ga ha noi', 'ga hà nội', 'le duan'],
    candidates: [
      {
        id: 'geo-gahanoi',
        displayAddress: 'Ga Hà Nội, 120 Lê Duẩn',
        ward: 'Phường Cửa Nam',
        district: 'Quận Hoàn Kiếm',
        city: 'Hà Nội',
        lat: 21.0245,
        lng: 105.8412,
        confidence: 0.94,
      },
    ],
  },
]

/** Keeps the offline geocoder aligned with the backend normalizer. */
export function normalizeQuery(value: string): string {
  return value
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/đ/g, 'd')
    .replace(/[^\p{L}\p{N}_\s]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

export function lookupAddress(query: string): AddressCandidate[] {
  const normalized = normalizeQuery(query)
  if (normalized.length < 2) return []

  for (const fixture of GEOCODE_FIXTURES) {
    if (fixture.keywords.some((keyword) => normalized.includes(normalizeQuery(keyword)))) {
      return fixture.candidates.map((candidate) => ({ ...candidate }))
    }
  }
  return []
}

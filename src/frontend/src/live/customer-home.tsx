import { useCallback, useEffect, useMemo, useState } from 'react'

import { api } from '@/api'
import { useAuth } from '@/auth/auth-context'
import { maskPhone } from '@/lib/pii'
import type { Booking } from '@/lib/types'
import { Alert } from '@/ui/primitives'

import { CustomerHome } from '../components/CustomerHome'
import { recentTripsOf } from './home-view-model'

/**
 * The home screen's data.
 *
 * `GET /bookings` takes a masked phone and returns that customer's rides — the
 * only endpoint on the whole API that answers «what have *I* booked». So this
 * screen is exactly as full as that answer is, and empty when it is empty.
 *
 * `api().subscribe` rather than a timer: the offline fake notifies on every
 * mutation, and in `http` mode a fresh mount re-fetches. Either way the list
 * catches up after a ride is booked without the customer refreshing.
 */
export function CustomerHomeScreen({
  onStartCall,
}: {
  /** Opens the call. A route passed here is said into the conversation. */
  onStartCall: (utterance?: string) => void
}) {
  const { user } = useAuth()
  const [bookings, setBookings] = useState<Booking[]>([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)

  // `maskPhone` is idempotent: the gateway already masks a customer's phone at
  // the auth boundary, and re-masking a masked value returns it unchanged.
  const masked = maskPhone(user?.phone ?? '')

  const load = useCallback(() => {
    if (!masked) {
      setLoading(false)
      return
    }
    void api()
      .listBookings(masked)
      .then((list) => {
        setBookings(list)
        setFailed(false)
      })
      .catch(() => setFailed(true))
      .finally(() => setLoading(false))
  }, [masked])

  useEffect(() => {
    load()
    return api().subscribe(load)
  }, [load])

  const trips = useMemo(() => recentTripsOf(bookings), [bookings])

  return (
    <main className="relative z-10 flex w-full max-w-[1520px] flex-1 min-h-0 flex-col items-center gap-3 overflow-x-auto px-4 pt-4 pb-6">
      {failed && (
        <Alert tone="warn" title="Chưa tải được chuyến đi">
          Máy chủ không trả về lịch sử chuyến. Anh/chị vẫn gọi đặt xe bình thường được.
        </Alert>
      )}

      <CustomerHome
        trips={trips}
        loading={loading}
        onStartCall={() => onStartCall()}
        onRepeat={(utterance) => onStartCall(utterance)}
      />
    </main>
  )
}

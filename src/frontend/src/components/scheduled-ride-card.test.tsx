// @vitest-environment jsdom

/**
 * The arrival screen for a ride booked ahead.
 *
 * What is worth pinning is what this card does *not* say. `DriverArrivingCard`
 * leads with a name, a plate, a phone number and «7 phút» — none of which
 * exists for a scheduled ride, because dispatch happens near the pickup hour
 * rather than at booking time. On a car booked for tomorrow that card is not a
 * placeholder, it is a claim.
 */

import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RideSchedule } from '../lib/types'
import { ScheduledRideCard } from './ScheduledRideCard'

const TOMORROW: RideSchedule = {
  kind: 'LATER',
  atEpochMs: 1_770_000_000_000,
  display: '8 giờ sáng mai',
}

function open(schedule: RideSchedule = TOMORROW) {
  const onCancelRide = vi.fn()
  render(
    <ScheduledRideCard
      schedule={schedule}
      pickupAddress="Hồ Hoàn Kiếm, Đinh Tiên Hoàng"
      carName="Xe 4 chỗ"
      bookingCode="CA-20260824-ABCD"
      bookingCodeFull="CA-20260824-ABCD:geo-1:geo-2:sedan4"
      onCancelRide={onCancelRide}
    />,
  )
  return { onCancelRide }
}

describe('ScheduledRideCard', () => {
  // No `globals: true` in this project's vitest config, so auto-cleanup is off.
  afterEach(cleanup)

  it('leads with the hour, which is the thing the customer must check', () => {
    open()
    expect(screen.getByText('8 giờ sáng mai')).toBeTruthy()
    expect(screen.getByText(/Xe đón lúc/)).toBeTruthy()
  })

  it('says a driver comes later rather than leaving the slot blank', () => {
    // A screen with nothing where the driver was reads as something that failed.
    open()
    expect(screen.getByText(/điều gần giờ đón/)).toBeTruthy()
  })

  it('claims no driver, no plate and no ETA', () => {
    open()
    expect(screen.queryByText(/Nguyễn Văn Hùng/)).toBeNull()
    expect(screen.queryByText(/29A/)).toBeNull()
    expect(screen.queryByText(/phút/)).toBeNull()
  })

  it('shows the route facts that are actually known', () => {
    open()
    expect(screen.getByText('Hồ Hoàn Kiếm, Đinh Tiên Hoàng')).toBeTruthy()
    expect(screen.getByText('Xe 4 chỗ')).toBeTruthy()
  })

  it('never renders the raw composite key', () => {
    const full = 'CA-20260824-ABCD:geo-1:geo-2:sedan4'
    open()
    expect(screen.queryByText(full)).toBeNull()
    expect(screen.getByTitle(full).textContent).toContain('CA-20260824-ABCD')
  })
})

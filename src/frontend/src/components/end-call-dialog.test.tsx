// @vitest-environment jsdom

/**
 * The stop before a call ends.
 *
 * What is worth pinning is not that the buttons fire — it is that the dialog
 * tells the truth about the booking. Saying an existing ride is at risk would
 * stop someone from ending a call they are finished with; saying nothing is at
 * risk when the call never booked would lose a conversation quietly.
 */

import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { EndCallDialog } from './end-call-dialog'

describe('EndCallDialog', () => {
  // No `globals: true` in this project's vitest config, so auto-cleanup is off
  // and renders would otherwise stack across cases.
  afterEach(cleanup)

  it('says the recorded trip is unaffected, and names it', () => {
    render(
      <EndCallDialog
        hasBooking
        bookingCode="CA-20260823-ABCD"
        bookingCodeFull="CA-20260823-ABCD:geo-1:geo-2:sedan4"
        onConfirm={() => {}}
        onCancel={() => {}}
      />,
    )

    expect(screen.getByText(/đã được ghi nhận và không bị ảnh hưởng/)).toBeTruthy()
    expect(screen.getByText('CA-20260823-ABCD')).toBeTruthy()
  })

  it('never renders the raw composite key, which overflows the dialog', () => {
    // A booking id is `callId:pickupId:destinationId:vehicleId`. Rendering it
    // whole ran off the edge of the box; the short reference is what belongs
    // on screen and the raw id stays in the tooltip.
    const full = 'CA-20260823-ABCD:geo-hoankiem-long-id:geo-lelloi-long-id:sedan4'
    render(
      <EndCallDialog
        hasBooking
        bookingCode="CA-20260823-ABCD"
        bookingCodeFull={full}
        onConfirm={() => {}}
        onCancel={() => {}}
      />,
    )

    expect(screen.queryByText(full)).toBeNull()
    expect(screen.getByTitle(full).textContent).toBe('CA-20260823-ABCD')
  })

  it('says «của anh chị» when there is no reference to show', () => {
    // `bookingRefOf` answers '—' for a missing id; printing that mid-sentence
    // reads as a glitch.
    render(
      <EndCallDialog hasBooking bookingCode="—" onConfirm={() => {}} onCancel={() => {}} />,
    )

    expect(screen.getByText(/Chuyến của anh chị/)).toBeTruthy()
  })

  it('warns that an unbooked conversation does not continue', () => {
    render(<EndCallDialog hasBooking={false} onConfirm={() => {}} onCancel={() => {}} />)

    expect(screen.getByText(/chưa đặt được xe/)).toBeTruthy()
    expect(screen.getByText(/bắt đầu lại từ đầu/)).toBeTruthy()
  })

  it('does not hang up until the caller confirms', () => {
    const onConfirm = vi.fn()
    const onCancel = vi.fn()
    render(<EndCallDialog hasBooking={false} onConfirm={onConfirm} onCancel={onCancel} />)

    screen.getByRole('button', { name: 'Tiếp tục gọi' }).click()
    expect(onConfirm).not.toHaveBeenCalled()
    expect(onCancel).toHaveBeenCalledTimes(1)

    screen.getByRole('button', { name: 'Kết thúc gọi' }).click()
    expect(onConfirm).toHaveBeenCalledTimes(1)
  })

  it('says nothing about voice when the button opened it', () => {
    render(<EndCallDialog hasBooking={false} onConfirm={() => {}} onCancel={() => {}} />)

    expect(screen.queryByText(/ViOla vừa hỏi lại/)).toBeNull()
  })

  it('names where the question came from when it came from speech', () => {
    // The customer said «kết thúc cuộc gọi»; ViOla asked back and the gateway
    // published `endRequest: 'PENDING'`, which is what opened this. A modal
    // appearing mid-sentence with no explanation reads as a glitch, and the
    // line also says the answer can be spoken — the dialog is not a demand to
    // reach for the mouse.
    render(
      <EndCallDialog
        hasBooking={false}
        askedByVoice
        onConfirm={() => {}}
        onCancel={() => {}}
      />,
    )

    expect(screen.getByText(/ViOla vừa hỏi lại/)).toBeTruthy()
    expect(screen.getByText(/trả lời bằng lời cũng được/)).toBeTruthy()
  })
})

// @vitest-environment jsdom

/**
 * «Ngắt máy» — the two answers and what each of them records.
 *
 * «Lý do khác» used to close nothing at all: the console let go of the call
 * locally, so the ticket stayed `ACCEPTED` and assigned to a seat nobody was
 * sitting at, no other operator could take it, and the caller was never told.
 * The note went nowhere either.
 *
 * Both answers now travel to the gateway, which is why the note is required for
 * «Lý do khác»: a reason of "other" with nothing after it records less than no
 * reason at all.
 */

import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ConfirmHangUpDialog, type HangUpReason } from './TicketDialog'

function open(reason: HangUpReason, note = '') {
  const onConfirm = vi.fn()
  const onReasonChange = vi.fn()
  render(
    <ConfirmHangUpDialog
      code="CALL-4F21A0"
      reason={reason}
      note={note}
      onReasonChange={onReasonChange}
      onNoteChange={() => {}}
      onConfirm={onConfirm}
      onCancel={() => {}}
    />,
  )
  return { onConfirm, onReasonChange, button: screen.getByRole('button', { name: /Ngắt máy/ }) }
}

describe('ConfirmHangUpDialog', () => {
  // No `globals: true` in this project's vitest config, so auto-cleanup is off.
  afterEach(cleanup)

  it('offers exactly the three endings the gateway can record', () => {
    open('CUSTOMER_LEFT')
    expect(screen.getByText('Khách ngắt máy')).toBeTruthy()
    expect(screen.getByText('Kết thúc, không đặt xe')).toBeTruthy()
    expect(screen.getByText('Lý do khác')).toBeTruthy()
  })

  it('does not offer handing the call back — that ends nothing', () => {
    // «Trả về hàng đợi» is a button of its own, not a fourth answer to "why did
    // this call end". Putting it here would file an unfinished call as closed.
    open('CUSTOMER_LEFT')
    expect(screen.queryByText(/Trả về hàng đợi/)).toBeNull()
  })

  it('needs no note to finish a call that simply booked nothing', () => {
    const { onConfirm, button } = open('NO_RIDE_NEEDED')
    expect(button.hasAttribute('disabled')).toBe(false)
    fireEvent.click(button)
    expect(onConfirm).toHaveBeenCalledTimes(1)
  })

  it('closes on «Khách ngắt máy» with no note needed', () => {
    const { onConfirm, button } = open('CUSTOMER_LEFT')
    expect(button.hasAttribute('disabled')).toBe(false)
    fireEvent.click(button)
    expect(onConfirm).toHaveBeenCalledTimes(1)
  })

  it('will not close on «Lý do khác» until a reason is typed', () => {
    const { onConfirm, button } = open('OTHER')
    expect(button.hasAttribute('disabled')).toBe(true)
    fireEvent.click(button)
    expect(onConfirm).not.toHaveBeenCalled()
  })

  it('treats whitespace as no reason at all', () => {
    const { button } = open('OTHER', '   ')
    expect(button.hasAttribute('disabled')).toBe(true)
  })

  it('closes once a real reason is there', () => {
    const { onConfirm, button } = open('OTHER', 'Khách gọi nhầm')
    expect(button.hasAttribute('disabled')).toBe(false)
    fireEvent.click(button)
    expect(onConfirm).toHaveBeenCalledTimes(1)
  })

  it('no longer claims the note stays on this machine', () => {
    // The old copy said the queue had nowhere to put it. It does now.
    open('OTHER', 'x')
    expect(screen.queryByText(/chỉ nằm trên máy/)).toBeNull()
    expect(screen.getByText(/lưu vào lịch sử cuộc gọi/)).toBeTruthy()
  })
})

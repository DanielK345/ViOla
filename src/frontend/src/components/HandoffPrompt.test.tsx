// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { HandoffPrompt } from './HandoffPrompt'

afterEach(cleanup)

function setup(props: Partial<React.ComponentProps<typeof HandoffPrompt>> = {}) {
  const handlers = { onAccept: vi.fn(), onDecline: vi.fn(), onReturn: vi.fn() }
  render(<HandoffPrompt offer={false} waiting={false} {...handlers} {...props} />)
  return handlers
}

describe('HandoffPrompt', () => {
  it('shows nothing when no operator has been suggested and nobody is queued', () => {
    setup()
    expect(screen.queryByRole('group')).toBeNull()
  })

  it('offers Chuyển and Thử lại for a suggestion, and each does its own thing', () => {
    const { onAccept, onDecline, onReturn } = setup({ offer: true })

    fireEvent.click(screen.getByRole('button', { name: /Thử lại/ }))
    expect(onDecline).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: /Chuyển tổng đài/ }))
    expect(onAccept).toHaveBeenCalledTimes(1)
    expect(onReturn).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: /Quay lại trợ lý/ })).toBeNull()
  })

  it('offers only the way back while waiting in the queue', () => {
    const { onAccept, onDecline, onReturn } = setup({ waiting: true })

    fireEvent.click(screen.getByRole('button', { name: /Quay lại trợ lý/ }))
    expect(onReturn).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('button', { name: /Chuyển tổng đài/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Thử lại/ })).toBeNull()
    expect(onAccept).not.toHaveBeenCalled()
    expect(onDecline).not.toHaveBeenCalled()
  })

  it('cannot be double-tapped while a command is in flight', () => {
    const { onAccept, onDecline } = setup({ offer: true, busy: true })

    fireEvent.click(screen.getByRole('button', { name: /Thử lại/ }))
    fireEvent.click(screen.getByRole('button', { name: /Chuyển tổng đài/ }))

    expect(onAccept).not.toHaveBeenCalled()
    expect(onDecline).not.toHaveBeenCalled()
  })
})

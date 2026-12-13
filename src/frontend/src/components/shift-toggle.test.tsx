// @vitest-environment jsdom

/**
 * «Sẵn sàng» / «Tạm nghỉ» on the dispatcher header.
 *
 * Two failures, both invisible from the screen itself.
 *
 * The pair held its own `useState`: pressing «Tạm nghỉ» recoloured the button
 * and nothing else, so an operator was paused on their own screen while the
 * queue kept routing to them and ViOla kept telling callers a human was coming.
 *
 * And only the selected half carried a border, so a 1px edge appeared and
 * disappeared on every press — two pixels each way, nudging the row sideways
 * under the cursor that was aiming at it.
 */

import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ShiftToggle } from './ShiftToggle'

function open(onBreak: boolean) {
  const onSetBreak = vi.fn()
  render(<ShiftToggle onBreak={onBreak} onSetBreak={onSetBreak} />)
  return {
    onSetBreak,
    ready: screen.getByRole('button', { name: 'Sẵn sàng' }),
    paused: screen.getByRole('button', { name: 'Tạm nghỉ' }),
  }
}

describe('ShiftToggle', () => {
  // No `globals: true` in this project's vitest config, so auto-cleanup is off.
  afterEach(cleanup)

  it('reports a pause to the caller rather than only recolouring itself', () => {
    const { paused, onSetBreak } = open(false)

    fireEvent.click(paused)

    expect(onSetBreak).toHaveBeenCalledWith(true)
  })

  it('reports coming back', () => {
    const { ready, onSetBreak } = open(true)

    fireEvent.click(ready)

    expect(onSetBreak).toHaveBeenCalledWith(false)
  })

  it('renders the state it is given, not one it remembers', () => {
    // The server owns this. A local copy is what let the header disagree with
    // the queue in the first place.
    const { ready, paused } = open(true)

    expect(paused.getAttribute('aria-pressed')).toBe('true')
    expect(ready.getAttribute('aria-pressed')).toBe('false')
  })

  it('lets the operator re-assert the state already shown', () => {
    // Not disabled: after a reconnect the console may be showing something the
    // server no longer agrees with, and a control that goes dead under the
    // cursor explains nothing.
    const { ready, onSetBreak } = open(false)

    fireEvent.click(ready)

    expect(ready.hasAttribute('disabled')).toBe(false)
    expect(onSetBreak).toHaveBeenCalledWith(false)
  })

  it.each([true, false])('keeps both buttons bordered when onBreak=%s', (onBreak) => {
    // The no-jump invariant, stated the only way jsdom can hold it: jsdom
    // computes no layout, so what is pinned is that neither button ever loses
    // its `border` box — the selected one goes transparent instead.
    const { ready, paused } = open(onBreak)

    for (const button of [ready, paused]) {
      const classes = button.className.split(/\s+/)
      expect(classes).toContain('border')
      expect(classes.some((name) => name.startsWith('border-'))).toBe(true)
    }
  })

  it('animates colour only, so the geometry cannot slide', () => {
    // `transition-all` would animate padding and border-width too, turning a
    // two-pixel jump into a two-pixel slide rather than removing it.
    const { ready, paused } = open(false)

    for (const button of [ready, paused]) {
      expect(button.className).toContain('transition-colors')
      expect(button.className).not.toContain('transition-all')
    }
  })
})

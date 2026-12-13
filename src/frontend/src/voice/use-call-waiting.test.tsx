// @vitest-environment jsdom

/**
 * «Còn bao nhiêu người chờ trước bạn» đến từ máy chủ và biến mất khi được
 * tiếp nhận.
 *
 * Hai chỗ dễ sai và cùng im lặng: gộp `null` với `0` (một bên là «đừng hiện
 * gì», bên kia là «không còn ai trước bạn»), và để con số nằm lại trên màn
 * sau khi tổng đài viên đã bắt máy — máy chủ cố tình ngừng gửi lúc đó, nên
 * nếu client không tự xoá thì «còn 0 người chờ» sẽ đứng cạnh «đã tiếp nhận».
 */

import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, renderHook } from '@testing-library/react'

import { setSessionToken } from '@/api/session-token'
import type { ServerEvent } from './call-socket'
import { useSocketCall as useCall } from './use-call-socket'

class FakeWebSocket {
  static OPEN = 1
  static CONNECTING = 0
  static CLOSED = 3
  static instances: FakeWebSocket[] = []

  readyState = FakeWebSocket.CONNECTING
  binaryType = ''
  sent: unknown[] = []
  private listeners = new Map<string, ((event: unknown) => void)[]>()

  constructor(readonly url: string) {
    FakeWebSocket.instances.push(this)
  }

  addEventListener(type: string, handler: (event: unknown) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), handler])
  }

  send(payload: unknown) {
    this.sent.push(payload)
  }

  close() {
    this.readyState = FakeWebSocket.CLOSED
  }

  private emit(type: string, event: unknown) {
    for (const handler of this.listeners.get(type) ?? []) handler(event)
  }

  open() {
    this.readyState = FakeWebSocket.OPEN
    this.emit('open', {})
  }

  deliver(event: ServerEvent) {
    this.emit('message', { data: JSON.stringify(event) })
  }
}

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  FakeWebSocket.instances = []
  vi.stubGlobal('WebSocket', FakeWebSocket)
  setSessionToken('test-token')
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  setSessionToken(null)
})

async function startedCall() {
  const { result } = renderHook(() => useCall())
  await act(async () => {
    void result.current.start()
    await Promise.resolve()
  })
  const ws = FakeWebSocket.instances[0]
  act(() => ws.open())
  return { result, ws }
}

describe('useCall — vị trí trong hàng chờ', () => {
  it('chưa chuyển tổng đài thì không có con số nào', async () => {
    const { result } = await startedCall()
    expect(result.current.waitingAhead).toBeNull()
  })

  it('giữ đúng con số máy chủ gửi, kể cả 0', async () => {
    const { result, ws } = await startedCall()

    act(() => ws.deliver({ type: 'handoff.position', queueEntryId: 'HO-1', ahead: 2 }))
    expect(result.current.waitingAhead).toBe(2)

    act(() => ws.deliver({ type: 'handoff.position', queueEntryId: 'HO-1', ahead: 0 }))
    expect(result.current.waitingAhead).toBe(0)
  })

  it('xoá con số ngay khi tổng đài viên tiếp nhận', async () => {
    const { result, ws } = await startedCall()

    act(() => ws.deliver({ type: 'handoff.position', queueEntryId: 'HO-1', ahead: 1 }))
    act(() =>
      ws.deliver({
        type: 'handoff.updated',
        queueEntryId: 'HO-1',
        status: 'ACCEPTED',
        acceptedBy: 'Mai',
        acceptedAt: 1,
      }),
    )

    expect(result.current.waitingAhead).toBeNull()
  })

  it('vẫn hiện khi hàng bị trả về trạng thái chờ', async () => {
    const { result, ws } = await startedCall()

    act(() => ws.deliver({ type: 'handoff.position', queueEntryId: 'HO-1', ahead: 3 }))
    act(() =>
      ws.deliver({
        type: 'handoff.updated',
        queueEntryId: 'HO-1',
        status: 'WAITING',
        acceptedBy: null,
        acceptedAt: null,
      }),
    )

    expect(result.current.waitingAhead).toBe(3)
  })
})

// @vitest-environment jsdom

/**
 * Bảng gọi thoại vẽ nút cho ai.
 *
 * Bàn tổng đài không có hàng nút nào khác, nên tắt tiếng và kết thúc phải nằm
 * ngay trong bảng. Màn khách thì đã có sẵn «Tắt micro» và «Kết thúc gọi» ở
 * hàng nút dưới cùng — vẽ thêm một cặp nữa là bắt người ta đoán cặp nào ăn
 * vào cuộc gọi nào, đúng lúc đang nói chuyện với người thật.
 *
 * Dòng trạng thái và đồng hồ thì hai bên đều giữ: đó là thông tin, không phải
 * điều khiển.
 */

import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { VoiceCallController } from '@/voice-call/use-voice-call'

import { VoiceCallPanel } from './VoiceCallPanel'

afterEach(cleanup)

function controller(over: Partial<VoiceCallController> = {}): VoiceCallController {
  return {
    state: 'connected',
    role: 'callee',
    micPermission: 'granted',
    localMuted: false,
    remoteMuted: false,
    remoteStream: null,
    startedAt: Date.now() - 65_000,
    errorMessage: null,
    supported: true,
    signalingReady: true,
    startCall: vi.fn(async () => {}),
    acceptCall: vi.fn(async () => {}),
    rejectCall: vi.fn(),
    toggleMute: vi.fn(),
    hangup: vi.fn(),
    ...over,
  } as VoiceCallController
}

describe('VoiceCallPanel — trong cuộc gọi', () => {
  it('bàn tổng đài giữ cả tắt tiếng lẫn kết thúc', () => {
    render(<VoiceCallPanel voiceCall={controller()} canCall />)

    expect(screen.getByRole('button', { name: 'Tắt tiếng' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Kết thúc cuộc gọi thoại' })).toBeTruthy()
  })

  it('màn khách không vẽ hai nút đó nữa', () => {
    render(<VoiceCallPanel voiceCall={controller()} canCall={false} showCallControls={false} />)

    expect(screen.queryByRole('button', { name: 'Tắt tiếng' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Kết thúc cuộc gọi thoại' })).toBeNull()
  })

  it('nhưng vẫn nói đang gọi bao lâu rồi', () => {
    const { container } = render(
      <VoiceCallPanel voiceCall={controller()} canCall={false} showCallControls={false} />,
    )

    expect(container.textContent).toContain('Đang trong cuộc gọi')
    expect(screen.getByLabelText('Thời lượng cuộc gọi').textContent).toBe('01:05')
  })

  it('và vẫn báo khi đầu bên kia tắt tiếng — đó là thông tin, không phải nút', () => {
    const { container } = render(
      <VoiceCallPanel
        voiceCall={controller({ remoteMuted: true })}
        canCall={false}
        showCallControls={false}
      />,
    )

    expect(container.textContent).toContain('Đầu bên kia đang tắt tiếng.')
  })
})

// @vitest-environment jsdom

/**
 * Câu chữ ở đây là một lời hứa với người đang ngồi đợi, nên nó bị khoá lại.
 *
 * «Còn N người chờ trước bạn» kiểm chứng được: N là số hàng vào trước mà vẫn
 * đang chờ. «Bạn là người thứ N+1» thì không — tổng đài viên được chọn bất kỳ
 * hàng nào trên bảng, nên thứ tự vào hàng không phải thứ tự phục vụ.
 */

import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { QueueWaitNotice } from './QueueWaitNotice'

afterEach(cleanup)

describe('QueueWaitNotice', () => {
  it('nói rõ còn bao nhiêu người vào trước', () => {
    const { container } = render(<QueueWaitNotice ahead={2} />)
    expect(container.textContent).toContain('Còn 2 người chờ trước bạn.')
  })

  it('ở mức 0 thì nói không còn ai, không hứa là người tiếp theo', () => {
    const { container } = render(<QueueWaitNotice ahead={0} />)
    expect(container.textContent).toContain('Không còn ai chờ trước bạn.')
    expect(container.textContent).not.toMatch(/người tiếp theo|thứ 1|vị trí/i)
  })

  it('luôn nói rõ đang chờ ai, không chỉ một con số trần', () => {
    const { container } = render(<QueueWaitNotice ahead={5} />)
    expect(container.textContent).toContain('Đang chờ tổng đài viên')
  })
})

import { beforeEach, describe, expect, it } from 'vitest'

import liveRoomFixture from './fixtures/live-room.html?raw'
import { findDouyinReplyTarget } from './reply-target'

describe('Douyin reply target resolver', () => {
  beforeEach(() => {
    const parsed = new DOMParser().parseFromString(liveRoomFixture, 'text/html')

    document.body.innerHTML = parsed.body.innerHTML
  })

  it('resolves an unchanged platform comment fingerprint', () => {
    const result = findDouyinReplyTarget(document, {
      authorId: 'user-baseline',
      sourceId: 'baseline-comment',
      text: '开播了吗',
      userName: '老观众'
    })

    expect(result.ok).toBe(true)

    if (result.ok) {
      expect(result.candidate.sourceId).toBe('baseline-comment')
    }
  })

  it.each([
    ['author', '另一个人', '开播了吗'],
    ['text', '老观众', '已经下播了吗']
  ])('rejects a source ID whose %s changed', (_label, userName, text) => {
    const result = findDouyinReplyTarget(document, {
      authorId: 'user-baseline',
      sourceId: 'baseline-comment',
      text,
      userName
    })

    expect(result).toEqual({ error: 'changed', ok: false })
  })

  it('rejects ambiguous fallback matches instead of choosing an arbitrary comment', () => {
    document.querySelector('[data-e2e="live-chat-list"]')?.insertAdjacentHTML(
      'beforeend',
      `<div data-e2e="live-chat-message" data-user-id="user-baseline">
        <span data-e2e="live-chat-user-name">老观众</span>
        <span data-e2e="live-chat-message-text">开播了吗</span>
      </div>`
    )

    const result = findDouyinReplyTarget(document, {
      authorId: 'user-baseline',
      text: '开播了吗',
      userName: '老观众'
    })

    expect(result).toEqual({ error: 'ambiguous', ok: false })
  })
})

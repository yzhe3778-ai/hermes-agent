import { createHash } from 'node:crypto'

import { beforeEach, describe, expect, it, vi } from 'vitest'

import liveRoomFixture from './fixtures/live-room.html?raw'
import {
  type DouyinReplyOperationRequest,
  douyinReplyScript,
  executeDouyinReplyOperation,
  findDouyinReplyTarget,
  parseDouyinReplyOperationRequest
} from './reply-target'
import { DOUYIN_ADAPTER_VERSION } from './types'

function digest(value: string): string {
  return createHash('sha256').update(value.normalize('NFKC').replace(/\s+/g, ' ').trim()).digest('hex')
}

function targetFingerprint(
  request: Pick<DouyinReplyOperationRequest, 'expectedUrl' | 'targetAuthorId' | 'targetCommentId' | 'targetTextSha256'>
): string {
  return createHash('sha256')
    .update(
      JSON.stringify({
        author_id: request.targetAuthorId || '',
        comment_id: request.targetCommentId,
        comment_text_sha256: request.targetTextSha256,
        target_url: request.expectedUrl
      })
    )
    .digest('hex')
}

function request(mode: DouyinReplyOperationRequest['mode']): DouyinReplyOperationRequest {
  const base = {
    actionId: 'action-1',
    expectedUrl: 'https://live.douyin.com/123456',
    mode,
    replySha256: digest('可以先说说您更关注材质还是预算。'),
    targetAuthorId: 'user-baseline',
    targetCommentId: 'baseline-comment',
    targetTextSha256: digest('开播了吗')
  }

  return {
    ...base,
    ...(mode === 'inspect' ? {} : { replyText: '可以先说说您更关注材质还是预算。' }),
    targetFingerprint: targetFingerprint(base)
  }
}

describe('Douyin reply target resolver', () => {
  beforeEach(() => {
    const parsed = new DOMParser().parseFromString(liveRoomFixture, 'text/html')

    document.body.innerHTML = parsed.body.innerHTML
    delete (globalThis as typeof globalThis & { __hermesDouyinReplyActions?: unknown }).__hermesDouyinReplyActions
  })

  it('rejects unknown fields and incomplete dispatch requests at the renderer boundary', () => {
    expect(parseDouyinReplyOperationRequest({ ...request('inspect'), unknown: true })).toBeNull()
    expect(parseDouyinReplyOperationRequest({ ...request('dispatch'), replyText: undefined })).toBeNull()
    expect(parseDouyinReplyOperationRequest(request('inspect'))).toEqual(request('inspect'))
  })

  it('generates a self-contained guest script with the same target verification result', async () => {
    const result = (await window.eval(
      douyinReplyScript(request('inspect'), 'https://live.douyin.com/123456')
    )) as Awaited<ReturnType<typeof executeDouyinReplyOperation>>

    expect(result).toMatchObject({
      adapterVersion: DOUYIN_ADAPTER_VERSION,
      dispatched: false,
      targetFingerprint: request('inspect').targetFingerprint,
      targetVerified: true
    })
  })

  it('runs target verification, input read-back, one send, and verification in exact order', async () => {
    const inspected = await executeDouyinReplyOperation(request('inspect'), {
      currentUrl: 'https://live.douyin.com/123456',
      root: document,
      wait: async () => undefined
    })
    const send = document.querySelector('.webcast-chatroom___send-btn')
    const sendCount = vi.fn()

    send?.addEventListener('click', () => {
      sendCount()
      document.querySelector('[data-e2e="live-chat-list"]')?.insertAdjacentHTML(
        'beforeend',
        `<div data-e2e="live-chat-message" data-message-id="our-reply">
          <span data-e2e="live-chat-user-name">主播</span>
          <span data-e2e="live-chat-message-text">可以先说说您更关注材质还是预算。</span>
        </div>`
      )
    })

    const dispatched = await executeDouyinReplyOperation(
      { ...request('dispatch'), snapshotVersion: inspected.snapshotVersion },
      {
        currentUrl: 'https://live.douyin.com/123456',
        root: document,
        wait: async () => undefined
      }
    )
    const repeated = await executeDouyinReplyOperation(
      { ...request('dispatch'), snapshotVersion: inspected.snapshotVersion },
      {
        currentUrl: 'https://live.douyin.com/123456',
        root: document,
        wait: async () => undefined
      }
    )

    expect(inspected.steps).toEqual(['fresh_snapshot', 'target_resolved', 'target_verified'])
    expect(dispatched.steps).toEqual([
      'fresh_snapshot',
      'target_resolved',
      'target_verified',
      'input_set',
      'input_read_back',
      'dispatch_marked',
      'send_dispatched',
      'verification_snapshot'
    ])
    expect(dispatched).toMatchObject({
      dispatched: true,
      inputVerified: true,
      targetVerified: true,
      verification: { outcome: 'verified' }
    })
    expect(repeated).toMatchObject({ dispatched: true, errorCode: 'ACTION_ALREADY_DISPATCHED' })
    expect(sendCount).toHaveBeenCalledOnce()
  })

  it('sends nothing when the target changes before dispatch', async () => {
    const inspected = await executeDouyinReplyOperation(request('inspect'), {
      currentUrl: 'https://live.douyin.com/123456',
      root: document,
      wait: async () => undefined
    })
    const send = document.querySelector('.webcast-chatroom___send-btn')
    const sendCount = vi.fn()
    send?.addEventListener('click', sendCount)
    const text = document.querySelector('[data-e2e="live-chat-message-text"]')
    if (text) {
      text.textContent = '目标已经变化'
    }

    const result = await executeDouyinReplyOperation(
      { ...request('dispatch'), snapshotVersion: inspected.snapshotVersion },
      {
        currentUrl: 'https://live.douyin.com/123456',
        root: document,
        wait: async () => undefined
      }
    )

    expect(result).toMatchObject({ dispatched: false, errorCode: 'TARGET_CHANGED' })
    expect(result.steps).not.toContain('dispatch_marked')
    expect(sendCount).not.toHaveBeenCalled()
  })

  it('returns unknown without a second send when failure occurs after the dispatch marker', async () => {
    const inspected = await executeDouyinReplyOperation(request('inspect'), {
      currentUrl: 'https://live.douyin.com/123456',
      root: document,
      wait: async () => undefined
    })
    const send = document.querySelector('.webcast-chatroom___send-btn')
    const originalDispatch = send?.dispatchEvent.bind(send)
    const sendCount = vi.fn()

    if (send && originalDispatch) {
      send.dispatchEvent = event => {
        if (event.type === 'click') {
          sendCount()
          throw new Error('post-marker renderer failure')
        }
        return originalDispatch(event)
      }
    }

    const result = await executeDouyinReplyOperation(
      { ...request('dispatch'), snapshotVersion: inspected.snapshotVersion },
      {
        currentUrl: 'https://live.douyin.com/123456',
        root: document,
        wait: async () => undefined
      }
    )

    expect(result).toMatchObject({
      dispatched: true,
      errorCode: 'POST_DISPATCH_UNKNOWN',
      verification: { outcome: 'unknown' }
    })
    expect(sendCount).toHaveBeenCalledOnce()
  })

  it.each([
    ['CAPTCHA_DETECTED', '<div class="captcha_verify_container">请完成验证码</div>'],
    ['LOGIN_REQUIRED', '<div class="login-modal">请扫码登录后继续</div>'],
    ['ACCOUNT_RESTRICTED', '<div>账号功能受限，请联系客服</div>'],
    ['RATE_LIMITED', '<div>操作太频繁，请稍后再试</div>']
  ])('stops on %s before any input mutation', async (riskCode, markup) => {
    document.body.insertAdjacentHTML('afterbegin', markup)
    const input = document.querySelector('[contenteditable]')

    const result = await executeDouyinReplyOperation(request('inspect'), {
      currentUrl: 'https://live.douyin.com/123456',
      root: document,
      wait: async () => undefined
    })

    expect(result).toMatchObject({ dispatched: false, inputVerified: false, riskCode })
    expect(input?.textContent).toBe('')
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

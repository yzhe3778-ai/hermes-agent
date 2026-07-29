import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import liveRoomFixture from './fixtures/live-room.html?raw'
import { browserLiveWatchScript } from './live-events'
import { DOUYIN_ADAPTER_VERSION, type DouyinLiveEvent } from './types'

interface WatchResult {
  adapterVersion: string
  events: DouyinLiveEvent[]
  ok: boolean
  status: string
  error?: string
}

function runWatch(live: 'poll' | 'start' | 'stop', maxEvents?: number): WatchResult {
  return window.eval(browserLiveWatchScript({ live, maxEvents })) as WatchResult
}

function addEvent(markup: string) {
  document.querySelector('[data-e2e="live-chat-list"]')?.insertAdjacentHTML('beforeend', markup)
}

async function flushMutations() {
  await Promise.resolve()
  await Promise.resolve()
}

describe('Douyin live event adapter', () => {
  beforeEach(() => {
    const parsed = new DOMParser().parseFromString(liveRoomFixture, 'text/html')

    document.head.innerHTML = parsed.head.innerHTML
    document.body.innerHTML = parsed.body.innerHTML
    window.history.replaceState({}, '', '/123456')
    delete (globalThis as typeof globalThis & { __hermesLiveWatch?: unknown }).__hermesLiveWatch
    vi.spyOn(Date, 'now').mockReturnValue(1_789_000_000_000)
  })

  afterEach(() => {
    runWatch('stop')
    vi.restoreAllMocks()
  })

  it('marks generated scripts with the adapter version and ignores the startup baseline', () => {
    const script = browserLiveWatchScript({ live: 'start' })

    expect(script).toContain(DOUYIN_ADAPTER_VERSION)
    expect(runWatch('start')).toMatchObject({
      adapterVersion: DOUYIN_ADAPTER_VERSION,
      events: [],
      ok: true,
      status: 'watching'
    })
  })

  it('classifies comment, enter, follow, gift/payment, and system events', async () => {
    runWatch('start')
    addEvent(`
      <div data-e2e="live-chat-message" data-message-id="comment-1" data-user-id="user-1">
        <span data-e2e="live-chat-user-name">Alice</span>
        <span data-e2e="live-chat-message-text">想了解价格</span>
      </div>
      <div data-e2e="live-enter-item" data-message-id="enter-1"><span data-e2e="live-user-name">Bob</span>进入直播间</div>
      <div data-e2e="live-follow-item" data-message-id="follow-1"><span data-e2e="live-user-name">Carol</span>关注了主播</div>
      <div data-e2e="live-gift-item" data-message-id="gift-1"><span data-e2e="live-user-name">Dan</span>支付钻石送出礼物</div>
      <div data-e2e="live-system-item" data-message-id="system-1"><span data-e2e="message-text">直播间公告</span></div>
    `)
    await flushMutations()

    const result = runWatch('poll', 10)

    expect(result.events.map(event => event.kind)).toEqual(['comment', 'enter', 'follow', 'gift', 'system'])
    expect(result.events[0]).toMatchObject({
      adapterVersion: DOUYIN_ADAPTER_VERSION,
      authorId: 'user-1',
      kind: 'comment',
      replyable: true,
      sourceId: 'comment-1',
      text: '想了解价格',
      userName: 'Alice'
    })
    expect(result.events.slice(1).every(event => event.replyable === false)).toBe(true)
  })

  it('keeps the public profile link attached to a live comment', async () => {
    runWatch('start')
    addEvent(`
      <div data-e2e="live-chat-message" data-message-id="comment-profile-1">
        <a href="https://www.douyin.com/user/MS4wLjABAAAA_public_profile?from=chat">
          <span data-e2e="live-chat-user-name">公开主页用户</span>
        </a>
        <span data-e2e="live-chat-message-text">想了解报价</span>
      </div>
    `)
    await flushMutations()

    expect(runWatch('poll').events[0]).toMatchObject({
      authorProfileUrl: 'https://www.douyin.com/user/MS4wLjABAAAA_public_profile',
      text: '想了解报价',
      userName: '公开主页用户'
    })
  })

  it('reads current Douyin webcast chatroom markup and derives the user name', async () => {
    document.body.insertAdjacentHTML(
      'afterbegin',
      '<div class="webcast-chatroom"><div class="webcast-chatroom___list"></div></div>'
    )
    runWatch('start')

    document.querySelector('.webcast-chatroom___list')?.insertAdjacentHTML(
      'beforeend',
      `<div class="webcast-chatroom___item webcast-chatroom___item_new">
        <div class="webcast-chatroom___item-wrapper">
          <span class="current-live-user">真实用户：</span>
          <span class="webcast-chatroom___content-with-emoji-text">想了解价格和预算</span>
        </div>
      </div>
      <div class="webcast-chatroom___item webcast-chatroom___item_new">
        <span>新用户 来了</span>
      </div>`
    )
    await flushMutations()

    expect(runWatch('poll').events).toEqual([
      expect.objectContaining({
        kind: 'comment',
        replyable: true,
        text: '想了解价格和预算',
        userName: '真实用户'
      }),
      expect.objectContaining({
        kind: 'enter',
        replyable: false,
        text: '来了',
        userName: '新用户'
      })
    ])
  })

  it('deduplicates repeated DOM mutations by platform ID', async () => {
    runWatch('start')

    const event = `
      <div data-e2e="live-chat-message" data-message-id="same-comment" data-user-id="user-2">
        <span data-e2e="live-chat-user-name">重复用户</span>
        <span data-e2e="live-chat-message-text">同一条评论</span>
      </div>
    `

    addEvent(event)
    addEvent(event)
    await flushMutations()

    expect(runWatch('poll').events).toHaveLength(1)
  })

  it('uses room, kind, author, normalized text, and a bounded time bucket when IDs are missing', async () => {
    runWatch('start')

    const event = `
      <div data-e2e="live-chat-message">
        <span data-e2e="live-chat-user-name" data-user-id="fallback-user">  小 王  </span>
        <span data-e2e="live-chat-message-text">需要   详细资料</span>
      </div>
    `

    addEvent(event)
    await flushMutations()
    const first = runWatch('poll').events[0]
    addEvent(event)
    await flushMutations()
    const duplicate = runWatch('poll').events

    expect(first).toMatchObject({ authorId: 'fallback-user', replyable: true })
    expect(first).not.toHaveProperty('sourceId')
    expect(first.eventId).toMatch(/^douyin-/)
    expect(duplicate).toEqual([])
  })

  it('stops and clears the watcher when the page URL changes', () => {
    runWatch('start')
    window.history.pushState({}, '', '/654321')

    expect(runWatch('poll')).toMatchObject({
      error: expect.stringContaining('Page URL changed'),
      ok: false,
      status: 'url-changed'
    })
    expect(runWatch('poll')).toMatchObject({ ok: false, status: 'stopped' })
  })
})

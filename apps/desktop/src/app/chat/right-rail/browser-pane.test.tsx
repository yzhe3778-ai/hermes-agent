import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  $browserCurrentState,
  driveBrowser,
  resetBrowserRegistryForTests,
  setBrowserSessionState
} from '@/store/browser'
import { $activeGatewayProfile } from '@/store/profile'
import { $activeSessionId, $selectedStoredSessionId } from '@/store/session'

import { BROWSER_SNAPSHOT_SCRIPT, browserActionScript, browserLiveWatchScript, BrowserPane } from './browser-pane'
import { douyinReplyScript } from './site-adapters/douyin/reply-target'
import { DOUYIN_ADAPTER_VERSION } from './site-adapters/douyin/types'

interface LiveWatchResult {
  dropped: number
  events: Array<{ eventId: string; kind: string; sequence: number; text: string; userName: string }>
  ok: boolean
  status: string
}

function runLiveWatch(live: 'poll' | 'start' | 'stop', maxEvents?: number): LiveWatchResult {
  return window.eval(browserLiveWatchScript({ live, maxEvents })) as LiveWatchResult
}

async function flushMutations() {
  await new Promise(resolve => setTimeout(resolve, 0))
}

describe('BrowserPane', () => {
  beforeEach(() => {
    window.localStorage.clear()
    resetBrowserRegistryForTests()
    $activeGatewayProfile.set('browser-controller')
    $activeSessionId.set('session-1')
    $selectedStoredSessionId.set(null)
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('uses the same versioned Douyin adapter marker in every guest script', () => {
    expect(BROWSER_SNAPSHOT_SCRIPT).toContain(DOUYIN_ADAPTER_VERSION)
    expect(browserLiveWatchScript({ live: 'start' })).toContain(DOUYIN_ADAPTER_VERSION)
    expect(browserActionScript({ kind: 'click' })).toContain(DOUYIN_ADAPTER_VERSION)
    expect(
      douyinReplyScript({
        actionId: 'action-1',
        expectedUrl: 'https://live.douyin.com/123456',
        mode: 'inspect',
        replySha256: 'b'.repeat(64),
        targetCommentId: 'comment-1',
        targetFingerprint: 'c'.repeat(64),
        targetTextSha256: 'a'.repeat(64)
      })
    ).toContain(DOUYIN_ADAPTER_VERSION)
  })

  it('reuses one persistent browser partition across sessions in the same profile', () => {
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const firstWebview = document.querySelector('webview')

    expect(firstWebview).toBeInstanceOf(HTMLElement)
    expect(firstWebview?.getAttribute('partition')).toBe('persist:hermes-browser')
    expect(firstWebview?.getAttribute('webpreferences')).toContain('nodeIntegration=no')
    expect(firstWebview?.getAttribute('src')).toBe('about:blank')

    act(() => $activeSessionId.set('session / 二'))

    const secondWebview = document.querySelector('webview')

    expect(secondWebview).not.toBe(firstWebview)
    expect(secondWebview?.getAttribute('partition')).toBe('persist:hermes-browser')

    act(() => $activeGatewayProfile.set('review-agent'))

    const otherProfileWebview = document.querySelector('webview')

    expect(otherProfileWebview).not.toBe(secondWebview)
    expect(otherProfileWebview?.getAttribute('partition')).toBe('persist:hermes-browser-session%20%2F%20%E4%BA%8C')
  })

  it('uses one dedicated persistent operator partition for the Douyin lead profile', () => {
    $activeGatewayProfile.set('douyin-lead-agent')
    setBrowserSessionState('session-1', { url: 'https://www.douyin.com/' })
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const firstWebview = document.querySelector('webview')

    expect(firstWebview?.getAttribute('partition')).toBe('persist:hermes-browser-douyin-operator')

    act(() => $activeSessionId.set('session-2'))

    expect(document.querySelector('webview')).not.toBe(firstWebview)
    expect(document.querySelector('webview')?.getAttribute('partition')).toBe(
      'persist:hermes-browser-douyin-operator'
    )
  })

  it('reuses the AI 店脑 login partition in its dedicated Agent profile', () => {
    $activeGatewayProfile.set('ai-store-brain')
    setBrowserSessionState('session-1', { url: 'https://life.douyin.com/p/goods-list' })
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const firstWebview = document.querySelector('webview')

    expect(firstWebview?.getAttribute('partition')).toBe('persist:hermes-browser-ai-store-brain')

    act(() => $activeSessionId.set('session-2'))

    expect(document.querySelector('webview')).not.toBe(firstWebview)
    expect(document.querySelector('webview')?.getAttribute('partition')).toBe(
      'persist:hermes-browser-ai-store-brain'
    )
  })

  it('routes Gmail into one shared partition without sharing ordinary sites', () => {
    setBrowserSessionState('session-1', { url: 'https://example.com/' })
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const profileWebview = document.querySelector('webview')

    expect(profileWebview?.getAttribute('partition')).toBe('persist:hermes-browser')

    act(() => {
      driveBrowser({ action: 'navigate', sessionId: 'session-1', url: 'https://mail.google.com/' })
    })

    const gmailWebview = document.querySelector('webview')

    expect(gmailWebview).not.toBe(profileWebview)
    expect(gmailWebview?.getAttribute('partition')).toBe('persist:hermes-browser-gmail')
    expect(gmailWebview?.getAttribute('src')).toBe('https://mail.google.com/')
    expect(screen.getByLabelText('Shared Gmail browser').textContent).toContain('Gmail 共享')

    act(() => {
      driveBrowser({ action: 'navigate', sessionId: 'session-1', url: 'https://accounts.google.com/' })
    })

    expect(document.querySelector('webview')).toBe(gmailWebview)
    expect(document.querySelector('webview')?.getAttribute('partition')).toBe('persist:hermes-browser-gmail')

    act(() => $activeGatewayProfile.set('lead-acquisition'))

    expect(document.querySelector('webview')?.getAttribute('partition')).toBe('persist:hermes-browser-gmail')

    act(() => {
      driveBrowser({ action: 'navigate', sessionId: 'session-1', url: 'https://example.org/' })
    })

    expect(document.querySelector('webview')?.getAttribute('partition')).toBe('persist:hermes-browser-session-1')
    expect(screen.queryByLabelText('Shared Gmail browser')).toBeNull()
  })

  it('opens the shared Gmail partition from the browser toolbar', () => {
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    fireEvent.click(screen.getByLabelText('Open shared Gmail browser'))

    expect(document.querySelector('webview')?.getAttribute('partition')).toBe('persist:hermes-browser-gmail')
    expect(document.querySelector('webview')?.getAttribute('src')).toBe('https://mail.google.com/')
    expect(screen.getByLabelText('Shared Gmail browser').textContent).toContain('Gmail 共享')
  })

  it('keeps unrelated Google OAuth navigation in the current profile partition', () => {
    setBrowserSessionState('session-1', { url: 'https://example.com/' })
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const profileWebview = document.querySelector('webview')!

    act(() => {
      profileWebview.dispatchEvent(
        Object.assign(new Event('did-navigate'), { url: 'https://accounts.google.com/o/oauth2/v2/auth' })
      )
    })

    expect(document.querySelector('webview')).toBe(profileWebview)
    expect(profileWebview.getAttribute('partition')).toBe('persist:hermes-browser')
    expect($browserCurrentState.get().url).toBe('https://accounts.google.com/o/oauth2/v2/auth')
  })

  it('restores a saved Google OAuth page without borrowing the shared Gmail session', () => {
    setBrowserSessionState('session-1', { url: 'https://accounts.google.com/o/oauth2/v2/auth' })
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    expect(document.querySelector('webview')?.getAttribute('partition')).toBe('persist:hermes-browser')
    expect(screen.queryByLabelText('Shared Gmail browser')).toBeNull()
  })

  it('attaches the Electron webview before assigning its initial URL', () => {
    const originalSetAttribute = HTMLElement.prototype.setAttribute
    const srcAssignmentConnectionStates: boolean[] = []

    const setAttributeSpy = vi
      .spyOn(HTMLElement.prototype, 'setAttribute')
      .mockImplementation(function (this: HTMLElement, name: string, value: string) {
        if (this.tagName === 'WEBVIEW' && name === 'src') {
          srcAssignmentConnectionStates.push(this.isConnected)
        }

        return originalSetAttribute.call(this, name, value)
      })

    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    setAttributeSpy.mockRestore()
    expect(srcAssignmentConnectionStates).toEqual([true])
  })

  it('promotes a provisional draft partition to the first real profile session', () => {
    window.localStorage.setItem(
      'hermes.desktop.browserPartitionProfileSeeds.v2',
      JSON.stringify({ 'legacy-owner': '__legacy_global__' })
    )
    $activeGatewayProfile.set('review-agent')
    $activeSessionId.set(null)
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    expect(document.querySelector('webview')?.getAttribute('partition')).toBe('persist:hermes-browser-draft')

    act(() => $activeSessionId.set('real-session'))

    expect(document.querySelector('webview')?.getAttribute('partition')).toBe('persist:hermes-browser-real-session')

    act(() => $activeSessionId.set('next-session'))

    expect(document.querySelector('webview')?.getAttribute('partition')).toBe('persist:hermes-browser-real-session')
  })

  it('normalizes address submissions and persists the session URL', () => {
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const input = screen.getByLabelText('Browser address')

    fireEvent.change(input, { target: { value: 'example.com' } })
    fireEvent.submit(input.closest('form')!)

    expect($browserCurrentState.get().url).toBe('https://example.com/')
    expect(document.querySelector('webview')?.getAttribute('src')).toBe('https://example.com/')
  })

  it('does not call Electron WebView methods before dom-ready', () => {
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      getURL?: ReturnType<typeof vi.fn>
      loadURL?: ReturnType<typeof vi.fn>
    }

    const notReadyError = new Error(
      'The WebView must be attached to the DOM and the dom-ready event emitted before this method can be called.'
    )

    let ready = false

    webview.getURL = vi.fn(() => {
      if (!ready) {
        throw notReadyError
      }

      return webview.getAttribute('src') || ''
    })
    webview.loadURL = vi.fn((url: string) => {
      if (!ready) {
        throw notReadyError
      }

      webview.setAttribute('src', url)
    })

    const input = screen.getByLabelText('Browser address')

    fireEvent.change(input, { target: { value: 'douyin.com' } })
    expect(() => fireEvent.submit(input.closest('form')!)).not.toThrow()
    expect(webview.loadURL).not.toHaveBeenCalled()
    expect(webview.getURL).not.toHaveBeenCalled()
    expect(webview.getAttribute('src')).toBe('https://douyin.com/')

    ready = true
    act(() => webview.dispatchEvent(new Event('dom-ready')))
    fireEvent.change(input, { target: { value: 'live.douyin.com' } })
    fireEvent.submit(input.closest('form')!)

    expect(webview.loadURL).toHaveBeenCalledWith('https://live.douyin.com/')
  })

  it('updates the address and store when the webview navigates', () => {
    setBrowserSessionState('session-1', { url: 'https://example.com' })
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview')!

    act(() => {
      webview.dispatchEvent(Object.assign(new Event('did-navigate'), { url: 'https://nousresearch.com/' }))
    })

    expect((screen.getByLabelText('Browser address') as HTMLInputElement).value).toBe('https://nousresearch.com/')
    expect($browserCurrentState.get().url).toBe('https://nousresearch.com/')
  })

  it('ignores in-page navigation from subframes', () => {
    const gmailUrl = 'https://mail.google.com/mail/u/0/#inbox'
    setBrowserSessionState('session-1', { url: gmailUrl })
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview')!

    act(() => {
      webview.dispatchEvent(
        Object.assign(new Event('did-navigate-in-page'), {
          isMainFrame: false,
          url: 'https://contacts.google.com/widget/hovercard/v/2'
        })
      )
    })

    expect((screen.getByLabelText('Browser address') as HTMLInputElement).value).toBe(gmailUrl)
    expect($browserCurrentState.get().url).toBe(gmailUrl)
  })

  it('applies drive commands to the live webview', () => {
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & { reload?: () => void }
    webview.reload = vi.fn()

    act(() => webview.dispatchEvent(new Event('dom-ready')))
    act(() => driveBrowser({ action: 'reload' }))

    expect(webview.reload).toHaveBeenCalled()
  })

  it('ignores drive commands for a different session', () => {
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & { reload?: () => void }
    webview.reload = vi.fn()

    act(() => driveBrowser({ action: 'reload', sessionId: 'session-2' }))

    expect(webview.reload).not.toHaveBeenCalled()
  })

  it('captures a semantic browser snapshot from the live webview', async () => {
    const completeSnapshot = vi.fn().mockResolvedValue({ ok: true })

    window.hermesDesktop = {
      ...window.hermesDesktop,
      browser: {
        ...window.hermesDesktop?.browser,
        completeSnapshot,
        navigate: vi.fn().mockResolvedValue(undefined),
        open: vi.fn().mockResolvedValue(undefined),
        updateState: vi.fn()
      }
    }

    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      executeJavaScript?: ReturnType<typeof vi.fn>
    }

    webview.executeJavaScript = vi.fn().mockResolvedValue({
      capturedAt: 123,
      elements: [{ index: 0, tag: 'button', text: '发布', visible: true }],
      headings: [{ level: 1, text: '抖音商家后台' }],
      ok: true,
      tables: [],
      text: '订单 数据 客户消息',
      title: '商家后台',
      url: 'https://fxg.jinritemai.com/'
    })

    act(() => driveBrowser({ action: 'snapshot', requestId: 'req-1' }))

    await waitFor(() => expect(completeSnapshot).toHaveBeenCalled())
    expect(webview.executeJavaScript).toHaveBeenCalledWith(expect.stringContaining('document.querySelectorAll'), false)
    const snapshotScript = webview.executeJavaScript.mock.calls[0]?.[0] as string
    expect(snapshotScript).not.toContain('return element.value')
    expect(snapshotScript).not.toContain('value: clip(elementValue')
    expect(completeSnapshot).toHaveBeenCalledWith({
      requestId: 'req-1',
      sessionId: 'session-1',
      snapshot: expect.objectContaining({
        elements: [expect.objectContaining({ text: '发布' })],
        ok: true,
        sessionId: 'session-1',
        text: '订单 数据 客户消息',
        title: '商家后台',
        url: 'https://fxg.jinritemai.com/'
      })
    })
  })

  it('establishes a live baseline and drains each newly visible Douyin comment once', async () => {
    window.history.replaceState({}, '', '/123456')
    document.body.innerHTML = `
      <section data-e2e="live-chat-list">
        <div data-e2e="live-chat-message" data-message-id="old-1">
          <span data-e2e="live-chat-user-name">旧观众</span>
          <span data-e2e="live-chat-message-text">开播了吗</span>
        </div>
      </section>
    `

    const started = runLiveWatch('start')
    expect(started).toMatchObject({ events: [], ok: true, status: 'watching' })

    document.querySelector('[data-e2e="live-chat-list"]')?.insertAdjacentHTML(
      'beforeend',
      `<div data-e2e="live-chat-message" data-message-id="new-1">
        <span data-e2e="live-chat-user-name">新观众</span>
        <span data-e2e="live-chat-message-text">主播你好</span>
      </div>`
    )
    await flushMutations()

    const firstPoll = runLiveWatch('poll')
    expect(firstPoll.events).toEqual([
      expect.objectContaining({
        eventId: expect.any(String),
        kind: 'comment',
        sequence: 1,
        text: '主播你好',
        userName: '新观众'
      })
    ])
    expect(runLiveWatch('poll').events).toEqual([])
  })

  it('observes virtual-list text reuse and deduplicates repeated DOM mutations', async () => {
    document.body.innerHTML = `
      <section data-e2e="live-chat-list">
        <div data-e2e="live-chat-message" data-message-id="virtual-row">
          <span data-e2e="live-chat-user-name">观众</span>
          <span data-e2e="live-chat-message-text">第一条</span>
        </div>
      </section>
    `
    runLiveWatch('start')

    const textNode = document.querySelector('[data-e2e="live-chat-message-text"]')?.firstChild

    if (!textNode) {
      throw new Error('missing fixture text node')
    }

    textNode.textContent = '第二条'
    await flushMutations()
    textNode.textContent = '第二条 '
    await flushMutations()

    expect(runLiveWatch('poll').events).toEqual([
      expect.objectContaining({ kind: 'comment', sequence: 1, text: '第二条', userName: '观众' })
    ])
  })

  it('bounds live event text, user names, queue capacity, and poll batches', async () => {
    document.body.innerHTML = '<section data-e2e="live-chat-list"></section>'
    runLiveWatch('start')
    const container = document.querySelector('[data-e2e="live-chat-list"]')
    const longUserName = '用'.repeat(250)
    const longText = '评'.repeat(2_100)

    for (let index = 0; index < 505; index += 1) {
      container?.insertAdjacentHTML(
        'beforeend',
        `<div data-e2e="live-chat-message" data-message-id="message-${index}">
          <span data-e2e="live-chat-user-name">${longUserName}</span>
          <span data-e2e="live-chat-message-text">${longText}${index}</span>
        </div>`
      )
    }

    await flushMutations()

    const firstPoll = runLiveWatch('poll', 2)
    expect(firstPoll.dropped).toBe(5)
    expect(firstPoll.events).toHaveLength(2)
    expect(firstPoll.events[0]).toMatchObject({ sequence: 6 })
    expect(firstPoll.events[0].userName).toHaveLength(200)
    expect(firstPoll.events[0].text).toHaveLength(2_000)
    expect(runLiveWatch('poll', 500).events).toHaveLength(100)
  })

  it('classifies visible Douyin gift, follow, enter, system, and unknown events', async () => {
    document.body.innerHTML = '<section data-e2e="live-chat-list"></section>'
    runLiveWatch('start')
    const container = document.querySelector('[data-e2e="live-chat-list"]')
    container?.insertAdjacentHTML(
      'beforeend',
      [
        '<div data-e2e="live-gift-item" data-message-id="gift-1">小明 送出 小心心</div>',
        '<div data-e2e="live-follow-item" data-message-id="follow-1">小红 关注了主播</div>',
        '<div data-e2e="live-enter-item" data-message-id="enter-1">小刚 进入直播间</div>',
        '<div data-e2e="live-system-message" data-message-id="system-1">请文明互动</div>',
        '<div data-e2e="live-chat-item" data-message-id="unknown-1">神秘互动</div>'
      ].join('')
    )
    await flushMutations()

    expect(runLiveWatch('poll').events.map(event => event.kind)).toEqual([
      'gift',
      'follow',
      'enter',
      'system',
      'unknown'
    ])
  })

  it('rejects polling after the watched URL changes', () => {
    window.history.replaceState({}, '', '/room-a')
    document.body.innerHTML = '<section data-e2e="live-chat-list"></section>'
    runLiveWatch('start')

    window.history.pushState({}, '', '/room-b')

    expect(runLiveWatch('poll')).toMatchObject({
      events: [],
      ok: false,
      status: 'url-changed'
    })
  })

  it('stops the observer and clears buffered events', async () => {
    document.body.innerHTML = '<section data-e2e="live-chat-list"></section>'
    runLiveWatch('start')
    const container = document.querySelector('[data-e2e="live-chat-list"]')
    container?.insertAdjacentHTML(
      'beforeend',
      '<div data-e2e="live-chat-message" data-message-id="before-stop">停止前</div>'
    )
    await flushMutations()

    expect(runLiveWatch('stop')).toMatchObject({ events: [], ok: true, status: 'stopped' })
    container?.insertAdjacentHTML(
      'beforeend',
      '<div data-e2e="live-chat-message" data-message-id="after-stop">停止后</div>'
    )
    await flushMutations()

    expect(runLiveWatch('poll')).toMatchObject({ events: [], ok: false, status: 'stopped' })
  })

  it('executes watch drive commands in the live webview and completes the request', async () => {
    const completeWatch = vi.fn().mockResolvedValue({ ok: true })
    window.hermesDesktop = {
      ...window.hermesDesktop,
      browser: {
        ...window.hermesDesktop?.browser,
        completeWatch,
        navigate: vi.fn().mockResolvedValue(undefined),
        open: vi.fn().mockResolvedValue(undefined),
        updateState: vi.fn()
      }
    }

    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      executeJavaScript?: ReturnType<typeof vi.fn>
    }

    webview.executeJavaScript = vi.fn().mockResolvedValue({
      dropped: 0,
      events: [],
      ok: true,
      roomId: '123456',
      status: 'watching',
      url: 'https://live.douyin.com/123456'
    })

    act(() => driveBrowser({ action: 'watch', requestId: 'watch-1', watch: { live: 'start', maxEvents: 25 } }))

    await waitFor(() => expect(completeWatch).toHaveBeenCalled())
    expect(webview.executeJavaScript).toHaveBeenCalledWith(expect.stringContaining('__hermesLiveWatch'), false)
    expect(completeWatch).toHaveBeenCalledWith({
      requestId: 'watch-1',
      result: expect.objectContaining({
        events: [],
        ok: true,
        roomId: '123456',
        sessionId: 'session-1',
        status: 'watching'
      }),
      sessionId: 'session-1'
    })
  })

  it('executes DOM actions in the live webview and returns action results', async () => {
    const completeAction = vi.fn().mockResolvedValue({ ok: true })

    window.hermesDesktop = {
      ...window.hermesDesktop,
      browser: {
        ...window.hermesDesktop?.browser,
        completeAction,
        navigate: vi.fn().mockResolvedValue(undefined),
        open: vi.fn().mockResolvedValue(undefined),
        updateState: vi.fn()
      }
    }

    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      executeJavaScript?: ReturnType<typeof vi.fn>
    }

    webview.executeJavaScript = vi.fn().mockResolvedValue({
      action: 'type',
      capturedAt: 456,
      ok: true,
      target: { index: 0, tag: 'textarea', text: 'hello' },
      title: '商家后台',
      url: 'https://fxg.jinritemai.com/im'
    })

    act(() =>
      driveBrowser({
        action: 'act',
        domAction: {
          actionId: 'browser-action-type-1',
          expectedUrl: 'https://fxg.jinritemai.com/im',
          kind: 'type',
          snapshotVersion: 'snapshot-1',
          target: { hermesRef: 'snapshot-1:0', tag: 'textarea' },
          text: 'hello'
        },
        requestId: 'act-1'
      })
    )

    await waitFor(() => expect(completeAction).toHaveBeenCalled())
    expect(webview.executeJavaScript).toHaveBeenCalledWith(
      expect.stringContaining('"actionId":"browser-action-type-1"'),
      true
    )
    expect(completeAction).toHaveBeenCalledWith({
      requestId: 'act-1',
      result: expect.objectContaining({
        action: 'type',
        ok: true,
        sessionId: 'session-1',
        target: expect.objectContaining({ text: 'hello' }),
        url: 'https://fxg.jinritemai.com/im'
      }),
      sessionId: 'session-1'
    })
  })

  it('executes a complete Douyin reply as one guest operation and preserves dispatch evidence', async () => {
    const completeAction = vi.fn().mockResolvedValue({ ok: true })

    window.hermesDesktop = {
      ...window.hermesDesktop,
      browser: {
        ...window.hermesDesktop?.browser,
        completeAction,
        navigate: vi.fn().mockResolvedValue(undefined),
        open: vi.fn().mockResolvedValue(undefined),
        updateState: vi.fn()
      }
    }
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      executeJavaScript?: ReturnType<typeof vi.fn>
    }

    webview.executeJavaScript = vi.fn().mockResolvedValue({
      action: 'douyinReply',
      actionId: 'action-reply-1',
      adapterVersion: DOUYIN_ADAPTER_VERSION,
      capturedAt: 789,
      dispatched: true,
      finalUrl: 'https://live.douyin.com/123456',
      inputVerified: true,
      ok: true,
      riskCode: null,
      snapshotVersion: 'snapshot-after-send',
      steps: [
        'fresh_snapshot',
        'target_resolved',
        'target_verified',
        'input_set',
        'input_read_back',
        'dispatch_marked',
        'send_dispatched',
        'verification_snapshot'
      ],
      targetFingerprint: 'c'.repeat(64),
      targetVerified: true,
      verification: { outcome: 'unknown', targetFingerprint: 'c'.repeat(64) }
    })

    act(() =>
      driveBrowser({
        action: 'act',
        domAction: {
          actionId: 'action-reply-1',
          kind: 'douyinReply',
          reply: {
            actionId: 'action-reply-1',
            expectedUrl: 'https://live.douyin.com/123456',
            mode: 'dispatch',
            replySha256: 'b'.repeat(64),
            replyText: '批准后的唯一回复',
            snapshotVersion: 'snapshot-before-send',
            targetAuthorId: 'user-1',
            targetCommentId: 'comment-1',
            targetFingerprint: 'c'.repeat(64),
            targetTextSha256: 'a'.repeat(64)
          }
        },
        requestId: 'reply-1'
      })
    )

    await waitFor(() => expect(completeAction).toHaveBeenCalled())
    expect(webview.executeJavaScript).toHaveBeenCalledTimes(1)
    expect(webview.executeJavaScript).toHaveBeenCalledWith(expect.stringContaining('"mode":"dispatch"'), true)
    expect(completeAction).toHaveBeenCalledWith({
      requestId: 'reply-1',
      result: expect.objectContaining({
        action: 'douyinReply',
        actionId: 'action-reply-1',
        dispatched: true,
        finalUrl: 'https://live.douyin.com/123456',
        inputVerified: true,
        sessionId: 'session-1',
        snapshotVersion: 'snapshot-after-send',
        targetVerified: true,
        verification: { outcome: 'unknown', targetFingerprint: 'c'.repeat(64) }
      }),
      sessionId: 'session-1'
    })
  })

  it('focuses the approved target before sending a native Enter key to the webview', async () => {
    const completeAction = vi.fn().mockResolvedValue({ ok: true })

    window.hermesDesktop = {
      ...window.hermesDesktop,
      browser: {
        ...window.hermesDesktop?.browser,
        completeAction,
        navigate: vi.fn().mockResolvedValue(undefined),
        open: vi.fn().mockResolvedValue(undefined),
        updateState: vi.fn()
      }
    }

    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      executeJavaScript?: ReturnType<typeof vi.fn>
      sendInputEvent?: ReturnType<typeof vi.fn>
    }

    webview.executeJavaScript = vi.fn().mockResolvedValue({
      action: 'press',
      capturedAt: 456,
      ok: true,
      target: { hermesRef: 'snapshot-1:20', role: 'textbox', tag: 'div' },
      title: '开开的抖音直播间',
      url: 'https://live.douyin.com/462180317154'
    })
    webview.sendInputEvent = vi.fn()

    act(() =>
      driveBrowser({
        action: 'act',
        domAction: {
          actionId: 'browser-action-enter-1',
          expectedUrl: 'https://live.douyin.com/462180317154',
          key: 'Enter',
          kind: 'press',
          snapshotVersion: 'snapshot-1',
          target: { hermesRef: 'snapshot-1:20', role: 'textbox', tag: 'div' }
        },
        requestId: 'press-1'
      })
    )

    await waitFor(() => expect(completeAction).toHaveBeenCalled())
    expect(webview.executeJavaScript).toHaveBeenCalledWith(expect.stringContaining('"nativeKey":true'), true)
    expect(webview.sendInputEvent.mock.calls).toEqual([
      [{ keyCode: 'Enter', type: 'keyDown' }],
      [{ keyCode: 'Enter', type: 'keyUp' }]
    ])
    expect(completeAction).toHaveBeenCalledWith({
      requestId: 'press-1',
      result: expect.objectContaining({
        action: 'press',
        actionId: 'browser-action-enter-1',
        dispatched: true,
        ok: true,
        sessionId: 'session-1',
        snapshotVersion: 'snapshot-1'
      }),
      sessionId: 'session-1'
    })
  })

  it('rejects Enter when it is not bound to a target from the current snapshot', async () => {
    const completeAction = vi.fn().mockResolvedValue({ ok: true })

    window.hermesDesktop = {
      ...window.hermesDesktop,
      browser: {
        ...window.hermesDesktop?.browser,
        completeAction,
        navigate: vi.fn().mockResolvedValue(undefined),
        open: vi.fn().mockResolvedValue(undefined),
        updateState: vi.fn()
      }
    }
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      executeJavaScript?: ReturnType<typeof vi.fn>
      sendInputEvent?: ReturnType<typeof vi.fn>
    }

    webview.executeJavaScript = vi.fn()
    webview.sendInputEvent = vi.fn()

    act(() =>
      driveBrowser({
        action: 'act',
        domAction: {
          actionId: 'browser-action-enter-unbound',
          expectedUrl: 'https://live.douyin.com/123',
          key: 'Enter',
          kind: 'press',
          snapshotVersion: 'snapshot-1'
        },
        requestId: 'press-unbound'
      })
    )

    await waitFor(() => expect(completeAction).toHaveBeenCalled())
    expect(webview.executeJavaScript).not.toHaveBeenCalled()
    expect(webview.sendInputEvent).not.toHaveBeenCalled()
    expect(completeAction).toHaveBeenCalledWith({
      requestId: 'press-unbound',
      result: expect.objectContaining({
        dispatched: false,
        ok: false,
        error: expect.stringContaining('current snapshot')
      }),
      sessionId: 'session-1'
    })
  })

  it('reads local files only for a separately approved upload action and hides the full path from guest JavaScript', async () => {
    const completeAction = vi.fn().mockResolvedValue({ ok: true })
    const readFileDataUrl = vi.fn().mockResolvedValue('data:text/plain;base64,aGVsbG8=')

    window.hermesDesktop = {
      ...window.hermesDesktop,
      readFileDataUrl,
      browser: {
        ...window.hermesDesktop?.browser,
        completeAction,
        navigate: vi.fn().mockResolvedValue(undefined),
        open: vi.fn().mockResolvedValue(undefined),
        updateState: vi.fn()
      }
    }
    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      executeJavaScript?: ReturnType<typeof vi.fn>
    }

    webview.executeJavaScript = vi.fn().mockResolvedValue({
      action: 'upload',
      actionId: 'browser-action-upload-1',
      capturedAt: 456,
      dispatched: true,
      ok: true,
      snapshotVersion: 'snapshot-1',
      target: { hermesRef: 'snapshot-1:7', tag: 'button', text: '上传' },
      url: 'https://example.com/upload'
    })

    act(() =>
      driveBrowser({
        action: 'act',
        domAction: {
          actionId: 'browser-action-upload-1',
          expectedUrl: 'https://example.com/upload',
          kind: 'upload',
          snapshotVersion: 'snapshot-1',
          target: { hermesRef: 'snapshot-1:7', tag: 'button', text: '上传' },
          text: '/Users/ruoyu/Documents/private/customer-list.txt',
          upload: { mime: 'text/plain', name: 'customer-list.txt', size: 5 }
        },
        requestId: 'upload-1'
      })
    )

    await waitFor(() => expect(completeAction).toHaveBeenCalled())
    expect(readFileDataUrl).toHaveBeenCalledWith('/Users/ruoyu/Documents/private/customer-list.txt')
    const script = String(webview.executeJavaScript.mock.calls[0][0])
    expect(script).toContain('customer-list.txt')
    expect(script).not.toContain('/Users/ruoyu/Documents/private/customer-list.txt')
  })

  it('uses native WebView text insertion for contenteditable composers', async () => {
    const completeAction = vi.fn().mockResolvedValue({ ok: true })

    window.hermesDesktop = {
      ...window.hermesDesktop,
      browser: {
        ...window.hermesDesktop?.browser,
        completeAction,
        navigate: vi.fn().mockResolvedValue(undefined),
        open: vi.fn().mockResolvedValue(undefined),
        updateState: vi.fn()
      }
    }

    render(<BrowserPane setTitlebarToolGroup={vi.fn()} />)

    const webview = document.querySelector('webview') as HTMLElement & {
      executeJavaScript?: ReturnType<typeof vi.fn>
      insertText?: ReturnType<typeof vi.fn>
    }

    webview.executeJavaScript = vi.fn().mockResolvedValue({
      action: 'type',
      capturedAt: 456,
      ok: true,
      target: { hermesRef: 'snapshot-1:20', role: 'textbox', tag: 'div' },
      title: '许小贝！的抖音直播间',
      url: 'https://live.douyin.com/938640470165'
    })
    webview.insertText = vi.fn().mockResolvedValue(undefined)

    act(() =>
      driveBrowser({
        action: 'act',
        domAction: {
          actionId: 'browser-action-type-native-1',
          expectedUrl: 'https://live.douyin.com/938640470165',
          kind: 'type',
          snapshotVersion: 'snapshot-1',
          target: { hermesRef: 'snapshot-1:20', role: 'textbox', tag: 'div' },
          text: '晕车太难受了，先闭眼歇会儿～'
        },
        requestId: 'type-native-1'
      })
    )

    await waitFor(() => expect(completeAction).toHaveBeenCalled())
    expect(webview.executeJavaScript).toHaveBeenCalledWith(expect.stringContaining('"nativeText":true'), true)
    expect(webview.insertText).toHaveBeenCalledWith('晕车太难受了，先闭眼歇会儿～')
    expect(completeAction).toHaveBeenCalledWith({
      requestId: 'type-native-1',
      result: expect.objectContaining({ action: 'type', ok: true, sessionId: 'session-1' }),
      sessionId: 'session-1'
    })
  })

  it('rejects a fingerprint action when the page URL changed after the snapshot', async () => {
    document.body.innerHTML = '<button>发布</button>'

    const result = (await window.eval(
      browserActionScript({
        expectedUrl: `${window.location.href}#stale`,
        kind: 'click',
        target: { tag: 'button', text: '发布' }
      })
    )) as { error?: string; ok: boolean }

    expect(result.ok).toBe(false)
    expect(result.error).toContain('Page URL changed')
  })

  it('rejects an ambiguous fingerprint instead of clicking an arbitrary matching button', async () => {
    document.body.innerHTML = '<button>发布</button><button>发布</button>'

    const result = (await window.eval(
      browserActionScript({
        expectedUrl: window.location.href,
        kind: 'click',
        target: { tag: 'button', text: '发布' }
      })
    )) as { error?: string; ok: boolean }

    expect(result.ok).toBe(false)
    expect(result.error).toContain('ambiguous')
  })

  it('uses the snapshot hermesRef to disambiguate identical elements', async () => {
    document.body.innerHTML = [
      '<button data-hermes-browser-ref="snapshot-1:0">发布</button>',
      '<button data-hermes-browser-ref="snapshot-1:1">发布</button>'
    ].join('')
    const buttons = Array.from(document.querySelectorAll('button'))
    const firstClick = vi.fn()
    const secondClick = vi.fn()
    buttons[0].addEventListener('click', firstClick)
    buttons[1].addEventListener('click', secondClick)

    const result = (await window.eval(
      browserActionScript({
        expectedUrl: window.location.href,
        kind: 'click',
        target: { hermesRef: 'snapshot-1:0', tag: 'button', text: '发布' }
      })
    )) as { error?: string; ok: boolean }

    expect(result.ok).toBe(true)
    expect(firstClick).toHaveBeenCalledOnce()
    expect(secondClick).not.toHaveBeenCalled()
  })

  it('snapshots pointer-driven cards that lack native interactive semantics', () => {
    document.body.innerHTML = '<div style="cursor:pointer">印度第一大城市孟买</div>'

    const snapshot = window.eval(BROWSER_SNAPSHOT_SCRIPT) as {
      elements: Array<{ hermesRef?: string; tag: string; text?: string }>
    }

    expect(snapshot.elements).toContainEqual(
      expect.objectContaining({
        hermesRef: expect.any(String),
        tag: 'div',
        text: '印度第一大城市孟买'
      })
    )
  })

  it('snapshots an unlabeled SVG inside a pointer-driven send control', () => {
    document.body.innerHTML = '<div style="cursor:pointer"><svg><path></path></svg></div>'

    const snapshot = window.eval(BROWSER_SNAPSHOT_SCRIPT) as {
      elements: Array<{ ariaLabel?: string; hermesRef?: string; tag: string }>
    }

    expect(snapshot.elements).toContainEqual(
      expect.objectContaining({
        ariaLabel: expect.stringContaining('dom:'),
        hermesRef: expect.any(String),
        tag: 'svg'
      })
    )
  })

  it('labels a dynamic SVG send button as a semantic control', async () => {
    document.body.innerHTML =
      '<div class="webcast-chatroom___input-container"><svg class="webcast-chatroom___send-btn btn-icon"><path></path></svg></div>'

    const snapshot = window.eval(BROWSER_SNAPSHOT_SCRIPT) as {
      elements: Array<{ ariaLabel?: string; hermesRef?: string; role?: string; tag: string }>
      url: string
    }

    const sendButton = snapshot.elements.find(element => element.ariaLabel === '发送')

    expect(sendButton).toMatchObject({
      ariaLabel: '发送',
      hermesRef: expect.any(String),
      role: 'button',
      tag: 'svg'
    })

    const result = (await window.eval(
      browserActionScript({
        expectedUrl: snapshot.url,
        kind: 'click',
        target: sendButton
      })
    )) as { ok: boolean; target?: { ariaLabel?: string; role?: string } }

    expect(result).toMatchObject({
      ok: true,
      target: { ariaLabel: '发送', role: 'button' }
    })
  })

  it('dispatches a complete mouse sequence for pointer-driven controls', async () => {
    document.body.innerHTML = '<div data-hermes-browser-ref="send-control"><svg></svg></div>'
    const control = document.querySelector('div') as HTMLDivElement
    const events: string[] = []

    for (const eventName of ['mousedown', 'mouseup', 'click']) {
      control.addEventListener(eventName, () => events.push(eventName))
    }

    const result = (await window.eval(
      browserActionScript({ kind: 'click', target: { hermesRef: 'send-control' } })
    )) as { ok: boolean }

    expect(result.ok).toBe(true)
    expect(events).toEqual(['mousedown', 'mouseup', 'click'])
  })

  it('bounds computed-style scanning on DOM-heavy pages', () => {
    document.body.innerHTML = Array.from({ length: 5000 }, (_, index) => `<div>item ${index}</div>`).join('')
    const getComputedStyle = vi.spyOn(window, 'getComputedStyle')

    window.eval(BROWSER_SNAPSHOT_SCRIPT)

    expect(getComputedStyle.mock.calls.length).toBeLessThanOrEqual(3000)
  })

  it('snapshots and edits plaintext-only contenteditable composers as textboxes', async () => {
    document.body.innerHTML = '<div contenteditable="plaintext-only" data-placeholder="与大家互动一下..."></div>'

    const snapshot = window.eval(BROWSER_SNAPSHOT_SCRIPT) as {
      elements: Array<{ hermesRef?: string; placeholder?: string; role?: string; tag: string }>
      url: string
    }

    const composer = snapshot.elements.find(element => element.role === 'textbox')

    expect(composer).toEqual(
      expect.objectContaining({
        hermesRef: expect.any(String),
        placeholder: '与大家互动一下...',
        role: 'textbox',
        tag: 'div'
      })
    )

    const result = (await window.eval(
      browserActionScript({
        expectedUrl: snapshot.url,
        kind: 'type',
        target: {
          hermesRef: composer?.hermesRef,
          placeholder: composer?.placeholder,
          role: composer?.role,
          tag: composer?.tag
        },
        text: '测试回复'
      })
    )) as { ok: boolean; target?: { role?: string; text?: string } }

    expect(result.ok).toBe(true)
    expect(result.target).toEqual(expect.objectContaining({ role: 'textbox', text: '测试回复' }))
    expect(document.querySelector('[contenteditable]')?.textContent).toBe('测试回复')
  })
})

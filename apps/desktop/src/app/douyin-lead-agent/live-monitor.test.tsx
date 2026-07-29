import { DouyinLeadApiError, type LiveEventPage, type LiveSession, type ReadinessCheck } from '@hermes/shared'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { LiveMonitor } from './live-monitor'

const createLiveSession = vi.fn()
const listLiveEvents = vi.fn()
const stopLiveSession = vi.fn()

const watchingSession: LiveSession = {
  createdAt: '2026-07-18T08:00:00Z',
  duplicateEventsDropped: 0,
  endedAt: null,
  eventsAccepted: 0,
  id: 'live-1',
  keywords: ['报价', '预算'],
  lastEventAt: null,
  matchedKeywords: [],
  roomUrl: 'https://live.douyin.com/123456',
  startedAt: '2026-07-18T08:00:01Z',
  status: 'watching',
  stopReason: null,
  workspaceId: 'local-default'
}

const eventPage: LiveEventPage = {
  items: [
    {
      authorId: 'viewer-1',
      authorLabel: '准备装修的小林',
      authorProfileUrl: 'https://www.douyin.com/user/example',
      eventKey: 'room:123456:comment:event-1',
      eventType: 'comment',
      id: 'event-1',
      liveSessionId: 'live-1',
      matchedKeywords: ['报价'],
      observedAt: '2026-07-18T08:00:02Z',
      replyable: true,
      text: '木门怎么报价？'
    }
  ],
  nextCursor: '1',
  session: {
    ...watchingSession,
    duplicateEventsDropped: 2,
    eventsAccepted: 1,
    lastEventAt: '2026-07-18T08:00:02Z',
    matchedKeywords: ['报价']
  }
}

function renderMonitor({
  onMonitorError,
  onOpenOperatorBrowser,
  operatorBrowserCheck
}: {
  onMonitorError?: () => void
  onOpenOperatorBrowser?: () => void
  operatorBrowserCheck?: ReadinessCheck
} = {}) {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } }
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <LiveMonitor
        client={{ createLiveSession, listLiveEvents, stopLiveSession }}
        onMonitorError={onMonitorError}
        onOpenOperatorBrowser={onOpenOperatorBrowser}
        operatorBrowserCheck={operatorBrowserCheck}
      />
    </QueryClientProvider>
  )
}

beforeEach(() => {
  createLiveSession.mockResolvedValue(watchingSession)
  listLiveEvents.mockResolvedValue(eventPage)
  stopLiveSession.mockResolvedValue({
    ...eventPage.session,
    endedAt: '2026-07-18T08:05:00Z',
    status: 'stopped',
    stopReason: 'operator_stop'
  })
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('LiveMonitor', () => {
  it('shows the exact recovery action when the operator browser is detached', async () => {
    const onOpenOperatorBrowser = vi.fn()

    renderMonitor({
      onOpenOperatorBrowser,
      operatorBrowserCheck: {
        code: 'OPERATOR_BROWSER_UNAVAILABLE',
        message: '操作浏览器未连接。请保持抖音页面打开。',
        state: 'degraded'
      }
    })

    expect(await screen.findByText('下一步：连接 Hermes 操作浏览器')).toBeTruthy()
    expect(screen.getByText(/登录一次后会继续复用同一份抖音登录态/)).toBeTruthy()
    expect((screen.getByRole('button', { name: '开始只读监听' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: '立即打开并登录' }))
    expect(onOpenOperatorBrowser).toHaveBeenCalledOnce()
  })

  it('requires a canonical HTTPS Douyin live-room URL before attaching', async () => {
    renderMonitor()

    fireEvent.change(screen.getByLabelText('直播间地址'), {
      target: { value: 'http://live.douyin.com/123456' }
    })
    fireEvent.click(screen.getByRole('button', { name: '开始只读监听' }))

    expect(await screen.findByText('请输入 HTTPS 抖音直播间地址，例如 https://live.douyin.com/123456。')).toBeTruthy()
    expect(createLiveSession).not.toHaveBeenCalled()
  })

  it('explains when the browser is connected but the live comment area is not ready', async () => {
    const onMonitorError = vi.fn()
    createLiveSession.mockRejectedValue(
      new DouyinLeadApiError(
        {
          code: 'LIVE_ROOM_NOT_READY',
          message: '已打开直播间，但还没有找到可监听的评论区。',
          retryable: true
        },
        409
      )
    )

    renderMonitor({
      onMonitorError,
      onOpenOperatorBrowser: vi.fn(),
      operatorBrowserCheck: {
        code: 'OPERATOR_BROWSER_READY',
        message: 'Hermes 内置浏览器已连接抖音。',
        state: 'ready'
      }
    })

    fireEvent.change(screen.getByLabelText('直播间地址'), {
      target: { value: 'https://live.douyin.com/123456' }
    })
    fireEvent.click(screen.getByRole('button', { name: '开始只读监听' }))

    expect(await screen.findByText('直播评论区尚未就绪')).toBeTruthy()
    expect(screen.getByText(/确认直播正在进行/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: '重新打开操作浏览器' })).toBeNull()
    expect(screen.getByRole('button', { name: '重新检测评论区' })).toBeTruthy()
    expect(onMonitorError).toHaveBeenCalledOnce()
  })

  it('shows connection, persisted dedupe, keyword matches, last event, and stop control', async () => {
    renderMonitor()

    fireEvent.change(screen.getByLabelText('直播间地址'), {
      target: { value: 'https://live.douyin.com/123456' }
    })
    fireEvent.change(screen.getByLabelText('监听关键词'), {
      target: { value: '报价，预算' }
    })
    fireEvent.click(screen.getByRole('button', { name: '开始只读监听' }))

    await waitFor(() =>
      expect(createLiveSession).toHaveBeenCalledWith({
        keywords: ['报价', '预算'],
        roomUrl: 'https://live.douyin.com/123456'
      })
    )
    await waitFor(() => expect(listLiveEvents).toHaveBeenCalledWith('live-1', { limit: 100 }))

    expect(await screen.findByText('已连接')).toBeTruthy()
    expect(screen.getByText('木门怎么报价？')).toBeTruthy()
    expect(screen.getByText('准备装修的小林')).toBeTruthy()
    expect(screen.getByText('2 条')).toBeTruthy()
    expect(screen.getByText('报价')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: '停止监听' }))

    await waitFor(() => expect(stopLiveSession).toHaveBeenCalledWith('live-1'))
    expect(await screen.findByText('已停止')).toBeTruthy()
  })
})

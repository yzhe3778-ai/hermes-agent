import type { LiveEventPage, LiveSession } from '@hermes/shared'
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

function renderMonitor() {
  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } }
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <LiveMonitor client={{ createLiveSession, listLiveEvents, stopLiveSession }} />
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
  it('requires a canonical HTTPS Douyin live-room URL before attaching', async () => {
    renderMonitor()

    fireEvent.change(screen.getByLabelText('直播间地址'), {
      target: { value: 'http://live.douyin.com/123456' }
    })
    fireEvent.click(screen.getByRole('button', { name: '开始只读监听' }))

    expect(await screen.findByText('请输入 HTTPS 抖音直播间地址，例如 https://live.douyin.com/123456。')).toBeTruthy()
    expect(createLiveSession).not.toHaveBeenCalled()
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

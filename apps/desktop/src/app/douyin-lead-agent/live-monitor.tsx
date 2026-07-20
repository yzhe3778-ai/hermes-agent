import type { DouyinLeadClient, LiveEvent, LiveSession, ReadinessCheck } from '@hermes/shared'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

import { type DouyinLeadErrorState, douyinLeadErrorState } from './client'

export type LiveMonitorClient = Pick<DouyinLeadClient, 'createLiveSession' | 'listLiveEvents' | 'stopLiveSession'>

interface LiveMonitorProps {
  className?: string
  client: LiveMonitorClient
  onMonitorError?: () => void
  onOpenOperatorBrowser?: () => void
  operatorBrowserCheck?: ReadinessCheck | null
}

const DOUYIN_LIVE_ROOM = /^https:\/\/live\.douyin\.com\/[0-9]{1,32}\/?$/

function normalizedKeywords(value: string): string[] {
  const unique = new Map<string, string>()

  for (const item of value.split(/[\n,，]/)) {
    const keyword = item.trim().replace(/\s+/g, ' ')

    if (keyword) {
      unique.set(keyword.toLocaleLowerCase('zh-CN'), keyword)
    }
  }

  return [...unique.values()]
}

function connectionLabel(session: LiveSession | null): string {
  if (!session) {
    return '未连接'
  }

  if (session.status === 'watching') {
    return '已连接'
  }

  if (session.status === 'stopped') {
    return '已停止'
  }

  if (session.status === 'failed') {
    return '连接失败'
  }

  return '正在连接'
}

function connectionVariant(session: LiveSession | null): 'default' | 'destructive' | 'muted' | 'warn' {
  if (session?.status === 'watching') {
    return 'default'
  }

  if (session?.status === 'failed') {
    return 'destructive'
  }

  return session?.status === 'created' ? 'warn' : 'muted'
}

function mergeEvents(current: LiveEvent[], incoming: LiveEvent[]): LiveEvent[] {
  const byId = new Map(current.map(event => [event.id, event]))

  for (const event of incoming) {
    byId.set(event.id, event)
  }

  return [...byId.values()].sort((left, right) => left.observedAt.localeCompare(right.observedAt)).slice(-100)
}

export function LiveMonitor({
  className,
  client,
  onMonitorError,
  onOpenOperatorBrowser,
  operatorBrowserCheck
}: LiveMonitorProps) {
  const [roomUrl, setRoomUrl] = useState('')
  const [keywordsText, setKeywordsText] = useState('')
  const [session, setSession] = useState<LiveSession | null>(null)
  const [events, setEvents] = useState<LiveEvent[]>([])
  const [cursor, setCursor] = useState<string | undefined>()
  const [validationError, setValidationError] = useState<DouyinLeadErrorState | null>(null)

  const eventsQuery = useQuery({
    enabled: session?.status === 'watching',
    queryFn: () =>
      client.listLiveEvents(session!.id, {
        ...(cursor ? { cursor } : {}),
        limit: 100
      }),
    queryKey: ['douyin-lead', 'live-events', session?.id ?? null, cursor ?? null],
    refetchInterval: 2_000,
    retry: false
  })

  useEffect(() => {
    if (!eventsQuery.data) {
      return
    }

    setSession(eventsQuery.data.session)
    setEvents(current => mergeEvents(current, eventsQuery.data.items))

    if (eventsQuery.data.nextCursor && eventsQuery.data.nextCursor !== cursor) {
      setCursor(eventsQuery.data.nextCursor)
    }
  }, [cursor, eventsQuery.data])

  useEffect(() => {
    if (eventsQuery.error) {
      onMonitorError?.()
    }
  }, [eventsQuery.error, onMonitorError])

  const startMutation = useMutation({
    mutationFn: async () => {
      const normalizedUrl = roomUrl.trim().replace(/\/$/, '')
      const keywords = normalizedKeywords(keywordsText)

      if (!DOUYIN_LIVE_ROOM.test(normalizedUrl)) {
        throw new Error('请输入 HTTPS 抖音直播间地址，例如 https://live.douyin.com/123456。')
      }

      if (keywords.length > 20) {
        throw new Error('监听关键词最多 20 个。')
      }

      return client.createLiveSession({ keywords, roomUrl: normalizedUrl })
    },
    onError: error => {
      setValidationError(douyinLeadErrorState(error, '直播监听暂时不可用。'))
      onMonitorError?.()
    },
    onMutate: () => setValidationError(null),
    onSuccess: nextSession => {
      setCursor(undefined)
      setEvents([])
      setSession(nextSession)
    }
  })

  const stopMutation = useMutation({
    mutationFn: (sessionId: string) => client.stopLiveSession(sessionId),
    onError: error => {
      setValidationError(douyinLeadErrorState(error, '直播监听暂时不可用。'))
      onMonitorError?.()
    },
    onMutate: () => setValidationError(null),
    onSuccess: setSession
  })

  const latestEvent = events.at(-1) ?? null
  const matchedKeywords = useMemo(() => session?.matchedKeywords ?? [], [session?.matchedKeywords])

  const queryError = eventsQuery.error
    ? douyinLeadErrorState(eventsQuery.error, '直播监听暂时不可用。')
    : null

  const visibleError = validationError || queryError
  const operatorBrowserReady = !operatorBrowserCheck || operatorBrowserCheck.state === 'ready'
  const operatorBrowserUnavailable = visibleError?.code === 'OPERATOR_BROWSER_UNAVAILABLE'
  const liveRoomNotReady = visibleError?.code === 'LIVE_ROOM_NOT_READY'

  return (
    <section
      className={cn(
        'flex min-h-72 flex-col overflow-hidden rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)',
        className
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="radio-tower" />
            直播监听
          </h2>
          <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">
            只读取当前内置浏览器里的公开直播事件，不点击、不输入、不发送。
          </p>
        </div>
        <Badge variant={connectionVariant(session)}>{connectionLabel(session)}</Badge>
      </div>

      <div className="grid gap-3 p-4">
        <div className="grid gap-1.5">
          <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-live-room-url">
            直播间地址
          </label>
          <Input
            disabled={session?.status === 'watching'}
            id="douyin-live-room-url"
            onChange={event => setRoomUrl(event.target.value)}
            placeholder="https://live.douyin.com/123456"
            value={roomUrl}
          />
        </div>
        <div className="grid gap-1.5">
          <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-live-keywords">
            监听关键词
          </label>
          <Input
            disabled={session?.status === 'watching'}
            id="douyin-live-keywords"
            onChange={event => setKeywordsText(event.target.value)}
            placeholder="例如：报价，预算，怎么选"
            value={keywordsText}
          />
          <p className="text-[0.68rem] text-(--ui-text-tertiary)">用于标记命中，不会据此自动回复。</p>
        </div>

        {!operatorBrowserReady && (
          <Alert variant="warning">
            <Codicon name="browser" />
            <AlertTitle>下一步：连接 Hermes 操作浏览器</AlertTitle>
            <AlertDescription>
              <p>{operatorBrowserCheck?.message || '操作浏览器尚未连接。'}</p>
              <p>登录一次后会继续复用同一份抖音登录态；保持抖音页面打开，再回到这里开始监听。</p>
              {onOpenOperatorBrowser && (
                <Button onClick={onOpenOperatorBrowser} size="inline" variant="textStrong">
                  立即打开并登录
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}

        {visibleError && (
          <Alert variant="destructive">
            <Codicon name="error" />
            <AlertTitle>
              {operatorBrowserUnavailable
                ? '操作浏览器连接已断开'
                : liveRoomNotReady
                  ? '直播评论区尚未就绪'
                  : '直播监听未继续'}
            </AlertTitle>
            <AlertDescription>
              <p>{visibleError.message}</p>
              {liveRoomNotReady && (
                <p>下一步：确认直播正在进行，并在右侧操作浏览器里看到公屏评论；页面稳定后点击“重新检测评论区”。</p>
              )}
              {operatorBrowserUnavailable && onOpenOperatorBrowser && (
                <Button onClick={onOpenOperatorBrowser} size="inline" variant="textStrong">
                  重新打开操作浏览器
                </Button>
              )}
              {liveRoomNotReady && (
                <Button onClick={() => startMutation.mutate()} size="inline" variant="textStrong">
                  重新检测评论区
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}

        <div className="flex flex-wrap gap-2">
          {session?.status === 'watching' ? (
            <Button
              disabled={stopMutation.isPending}
              onClick={() => stopMutation.mutate(session.id)}
              size="sm"
              variant="secondary"
            >
              <Codicon name={stopMutation.isPending ? 'loading' : 'debug-stop'} spinning={stopMutation.isPending} />
              停止监听
            </Button>
          ) : (
            <Button
              disabled={startMutation.isPending || !operatorBrowserReady}
              onClick={() => startMutation.mutate()}
              size="sm"
            >
              <Codicon name={startMutation.isPending ? 'loading' : 'play'} spinning={startMutation.isPending} />
              {startMutation.isPending ? '正在检测直播评论区' : '开始只读监听'}
            </Button>
          )}
        </div>

        <div className="grid grid-cols-2 gap-2 text-xs">
          <article className="rounded-lg bg-(--ui-subtle-background) px-3 py-2">
            <p className="text-(--ui-text-tertiary)">已保存事件</p>
            <p className="mt-1 font-semibold text-(--ui-text-primary)">{session?.eventsAccepted ?? 0} 条</p>
          </article>
          <article className="rounded-lg bg-(--ui-subtle-background) px-3 py-2">
            <p className="text-(--ui-text-tertiary)">重复已丢弃</p>
            <p className="mt-1 font-semibold text-(--ui-text-primary)">{session?.duplicateEventsDropped ?? 0} 条</p>
          </article>
        </div>

        <div>
          <p className="text-xs font-medium text-(--ui-text-secondary)">命中关键词</p>
          <div className="mt-1.5 flex min-h-6 flex-wrap gap-1.5">
            {matchedKeywords.length ? (
              matchedKeywords.map(keyword => (
                <Badge key={keyword} variant="warn">
                  {keyword}
                </Badge>
              ))
            ) : (
              <span className="text-xs text-(--ui-text-tertiary)">暂无命中</span>
            )}
          </div>
        </div>

        <div className="rounded-lg border border-(--ui-stroke-tertiary) px-3 py-2.5">
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs font-medium text-(--ui-text-secondary)">最后事件</p>
            {session?.lastEventAt && (
              <span className="font-mono text-[0.65rem] text-(--ui-text-tertiary)">
                {session.lastEventAt.replace('T', ' ').slice(0, 19)}
              </span>
            )}
          </div>
          {latestEvent ? (
            <div className="mt-2">
              <p className="text-xs text-(--ui-text-tertiary)">{latestEvent.authorLabel || '匿名观众'}</p>
              <p className="mt-0.5 text-sm text-(--ui-text-primary)">{latestEvent.text || latestEvent.eventType}</p>
            </div>
          ) : (
            <p className="mt-2 text-xs text-(--ui-text-tertiary)">尚未收到新事件</p>
          )}
        </div>
      </div>
    </section>
  )
}

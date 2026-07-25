import type { DouyinLeadClient, LiveEvent, LiveSession } from '@hermes/shared'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import { type DouyinLeadErrorState, douyinLeadErrorState } from './client'

export type LiveRoomMonitorClient = Pick<
  DouyinLeadClient,
  'createLiveSession' | 'listLiveEvents' | 'stopLiveSession'
>

interface LiveRoomMonitorProps {
  className?: string
  client: LiveRoomMonitorClient
  onMonitorError?: () => void
  onOpenOperatorBrowser?: () => void
  onSelectHighIntentLead?: (lead: { nickname: string; comment: string; roomUrl: string }) => void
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

function isCommentEvent(event: LiveEvent): boolean {
  return event.eventType === 'comment' && event.text != null && event.replyable
}

function extractNickname(event: LiveEvent): string {
  return event.authorLabel || event.authorId || '未知用户'
}

function extractComment(event: LiveEvent): string {
  return event.text || ''
}

export function LiveRoomMonitor({
  className,
  client,
  onMonitorError,
  onOpenOperatorBrowser,
  onSelectHighIntentLead
}: LiveRoomMonitorProps) {
  const [roomUrl, setRoomUrl] = useState('')
  const [keywordsText, setKeywordsText] = useState('')
  const [session, setSession] = useState<LiveSession | null>(null)
  const [events, setEvents] = useState<LiveEvent[]>([])
  const [cursor, setCursor] = useState<string | undefined>()
  const [validationError, setValidationError] = useState<DouyinLeadErrorState | null>(null)
  const [selectedLeads, setSelectedLeads] = useState<Set<string>>(new Set())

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

  const commentEvents = useMemo(() => events.filter(isCommentEvent), [events])

  const createSessionMutation = useMutation({
    mutationFn: () => {
      const normalized = roomUrl.trim()

      if (!DOUYIN_LIVE_ROOM.test(normalized)) {
        throw new Error('请输入有效的抖音直播间 URL（https://live.douyin.com/...）')
      }

      return client.createLiveSession({
        keywords: normalizedKeywords(keywordsText),
        roomUrl: normalized
      })
    },
    onError: error => {
      setValidationError(douyinLeadErrorState(error, '无法连接直播间'))
      onMonitorError?.()
    },
    onMutate: () => {
      setValidationError(null)
      setEvents([])
      setCursor(undefined)
    },
    onSuccess: newSession => {
      setSession(newSession)
    }
  })

  const stopSessionMutation = useMutation({
    mutationFn: () => client.stopLiveSession(session!.id),
    onError: error => setValidationError(douyinLeadErrorState(error, '停止监控失败')),
    onSuccess: stopped => {
      setSession(stopped)
    }
  })

  const handleToggleLead = (event: LiveEvent) => {
    const key = event.id
    const newSelected = new Set(selectedLeads)

    if (newSelected.has(key)) {
      newSelected.delete(key)
    } else {
      newSelected.add(key)
      const nickname = extractNickname(event)
      const comment = extractComment(event)
      onSelectHighIntentLead?.({ nickname, comment, roomUrl: session?.roomUrl || roomUrl })
    }

    setSelectedLeads(newSelected)
  }

  const watching = session?.status === 'watching'
  const stopped = session?.status === 'stopped' || session?.status === 'failed'

  return (
    <div className={cn('flex flex-col gap-4', className)}>
      <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
          <Codicon className="text-(--ui-text-tertiary)" name="broadcast" />
          直播间监控
        </h2>
        <p className="mt-1 text-xs text-(--ui-text-tertiary)">
          输入对标直播间 URL，实时监控评论并筛选高意向用户。
        </p>

        <div className="mt-4 grid gap-3">
          <div className="grid gap-1.5">
            <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="room-url">
              直播间 URL
            </label>
            <Input
              disabled={watching}
              id="room-url"
              onChange={event => setRoomUrl(event.target.value)}
              placeholder="https://live.douyin.com/..."
              value={roomUrl}
            />
          </div>

          <div className="grid gap-1.5">
            <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="keywords">
              监控关键词（可选，用逗号或换行分隔）
            </label>
            <Input
              disabled={watching}
              id="keywords"
              onChange={event => setKeywordsText(event.target.value)}
              placeholder="价格, 怎么买, 优惠, 尺码"
              value={keywordsText}
            />
          </div>

          <div className="flex items-center gap-2">
            {!watching ? (
              <Button
                disabled={createSessionMutation.isPending || !roomUrl.trim()}
                onClick={() => createSessionMutation.mutate()}
                size="sm"
              >
                <Codicon name={createSessionMutation.isPending ? 'loading' : 'play'} spinning={createSessionMutation.isPending} />
                {createSessionMutation.isPending ? '连接中…' : '开始监控'}
              </Button>
            ) : (
              <Button
                disabled={stopSessionMutation.isPending}
                onClick={() => stopSessionMutation.mutate()}
                size="sm"
                variant="destructive"
              >
                <Codicon name={stopSessionMutation.isPending ? 'loading' : 'stop'} spinning={stopSessionMutation.isPending} />
                停止监控
              </Button>
            )}

            {session && (
              <Badge variant={connectionVariant(session)}>
                {connectionLabel(session)}
              </Badge>
            )}

            {onOpenOperatorBrowser && (
              <Button onClick={onOpenOperatorBrowser} size="sm" variant="secondary">
                <Codicon name="browser" />
                打开操作浏览器
              </Button>
            )}
          </div>
        </div>

        {validationError && (
          <Alert className="mt-3" variant="destructive">
            <Codicon name="error" />
            <AlertTitle>操作失败</AlertTitle>
            <AlertDescription>{validationError.message}</AlertDescription>
          </Alert>
        )}
      </section>

      <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
        <div className="flex items-center justify-between border-b border-(--ui-stroke-tertiary) px-4 py-3">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
              <Codicon className="text-(--ui-text-tertiary)" name="comment" />
              实时评论
            </h3>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">
              点击评论标记为高意向，将自动记录到右侧列表。
            </p>
          </div>
          <span className="text-xs text-(--ui-text-tertiary)">{commentEvents.length} 条</span>
        </div>

        {eventsQuery.isLoading && commentEvents.length === 0 ? (
          <div className="grid gap-2 p-4">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : commentEvents.length === 0 ? (
          <div className="grid min-h-32 place-items-center px-4 py-8 text-center">
            <div>
              <p className="text-sm text-(--ui-text-secondary)">暂无评论</p>
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                {watching ? '等待观众发言…' : '开始监控后评论将显示在这里'}
              </p>
            </div>
          </div>
        ) : (
          <div className="max-h-96 overflow-y-auto">
            {commentEvents.map(event => {
              const nickname = extractNickname(event)
              const comment = extractComment(event)
              const selected = selectedLeads.has(event.id)

              return (
                <button
                  className={cn(
                    'flex w-full flex-col gap-1 border-b border-(--ui-stroke-tertiary) px-4 py-3 text-left transition-colors last:border-b-0 hover:bg-(--ui-control-hover-background)',
                    selected && 'bg-(--ui-control-active-background)'
                  )}
                  key={event.id}
                  onClick={() => handleToggleLead(event)}
                  type="button"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-(--ui-text-primary)">{nickname}</span>
                    <span className="text-[0.65rem] text-(--ui-text-tertiary)">
                      {new Date(event.observedAt).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}
                    </span>
                  </div>
                  <p className="text-xs leading-5 text-(--ui-text-secondary)">{comment}</p>
                  {selected && (
                    <Badge className="mt-1 w-fit" variant="default">
                      已标记为高意向
                    </Badge>
                  )}
                </button>
              )
            })}
          </div>
        )}
      </section>
    </div>
  )
}

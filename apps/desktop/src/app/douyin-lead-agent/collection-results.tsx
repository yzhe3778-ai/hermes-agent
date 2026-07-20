import type {
  CollectionJob,
  CollectionJobExport,
  CollectionJobLeadResult,
  CollectionJobResultByKind,
  CollectionJobResultKind,
  CommentEvidence,
  ContentItemEvidence,
  CursorPage,
  CursorPagination
} from '@hermes/shared'
import { useInfiniteQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import { collectionJobLabel } from './jobs-table'

type ResultTab = CollectionJobResultKind
type ResultItem = CollectionJobResultByKind[ResultTab]

export interface CollectionResultsClient {
  listJobResults<Kind extends ResultTab>(
    jobId: string,
    kind: Kind,
    input: CursorPagination
  ): Promise<CursorPage<CollectionJobResultByKind[Kind]>>
}

interface CollectionResultsProps {
  className?: string
  client: CollectionResultsClient
  job: CollectionJob
  onClose: () => void
}

export function downloadCollectionExport(result: CollectionJobExport): void {
  const anchor = document.createElement('a')
  let objectUrl: string | null = null

  if (typeof URL.createObjectURL === 'function') {
    const bytes = Uint8Array.from(atob(result.base64), character => character.charCodeAt(0))

    objectUrl = URL.createObjectURL(new Blob([bytes], { type: result.mimeType }))
    anchor.href = objectUrl
  } else {
    anchor.href = `data:${result.mimeType};base64,${result.base64}`
  }

  anchor.download = result.filename
  anchor.click()

  if (objectUrl) {
    URL.revokeObjectURL(objectUrl)
  }
}

function displayDate(value: null | string): string {
  return value ? value.replace('T', ' ').slice(0, 16) : '时间未知'
}

function EmptyResults({ label }: { label: string }) {
  return (
    <div className="grid min-h-32 place-items-center px-4 py-8 text-center">
      <div>
        <p className="text-sm text-(--ui-text-secondary)">暂无{label}</p>
        <p className="mt-1 text-xs text-(--ui-text-tertiary)">采集数据仍会保留在任务数据库中。</p>
      </div>
    </div>
  )
}

function WorkRows({ items }: { items: ContentItemEvidence[] }) {
  if (items.length === 0) {
    return <EmptyResults label="作品" />
  }

  return (
    <div className="divide-y divide-(--ui-stroke-tertiary)">
      {items.map(item => (
        <article className="grid gap-1 px-4 py-3" key={item.id}>
          <a
            className="line-clamp-2 text-sm font-medium text-(--ui-text-primary) hover:underline"
            href={item.url}
            rel="noreferrer"
            target="_blank"
          >
            {item.title || '未命名作品'}
          </a>
          <p className="text-xs text-(--ui-text-tertiary)">
            {item.authorLabel || '作者未知'} · {displayDate(item.publishedAt)}
          </p>
        </article>
      ))}
    </div>
  )
}

function CommentRows({ items }: { items: CommentEvidence[] }) {
  if (items.length === 0) {
    return <EmptyResults label="评论" />
  }

  return (
    <div className="divide-y divide-(--ui-stroke-tertiary)">
      {items.map(item => (
        <article className="grid gap-1.5 px-4 py-3" key={item.id}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-medium text-(--ui-text-secondary)">{item.authorLabel || '评论用户'}</span>
            <span className="font-mono text-[0.68rem] text-(--ui-text-tertiary)">{displayDate(item.publishedAt)}</span>
          </div>
          <p className="whitespace-pre-wrap text-sm leading-5 text-(--ui-text-primary)">{item.text}</p>
          <a
            className="line-clamp-1 text-xs text-(--ui-text-tertiary) hover:text-(--ui-text-secondary) hover:underline"
            href={item.contentItem.url}
            rel="noreferrer"
            target="_blank"
          >
            来源：{item.contentItem.title || item.contentItem.url}
          </a>
        </article>
      ))}
    </div>
  )
}

function LeadRows({ items }: { items: CollectionJobLeadResult[] }) {
  if (items.length === 0) {
    return <EmptyResults label="需求线索" />
  }

  return (
    <div className="divide-y divide-(--ui-stroke-tertiary)">
      {items.map(item => (
        <article className="grid gap-2 px-4 py-3" key={item.lead.id}>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={item.lead.intentScore >= 70 ? 'default' : 'muted'}>意向 {item.lead.intentScore}</Badge>
            <span className="text-xs text-(--ui-text-secondary)">{item.evidence.authorLabel || '评论用户'}</span>
          </div>
          <p className="text-sm leading-5 text-(--ui-text-primary)">{item.evidence.text}</p>
          <p className="text-xs leading-5 text-(--ui-text-tertiary)">{item.lead.rationale}</p>
        </article>
      ))}
    </div>
  )
}

export function CollectionResults({ className, client, job, onClose }: CollectionResultsProps) {
  const [tab, setTab] = useState<ResultTab>('comments')

  const resultQuery = useInfiniteQuery({
    getNextPageParam: (lastPage: CursorPage<ResultItem>) => lastPage.nextCursor,
    initialPageParam: null as null | string,
    queryFn: ({ pageParam }) =>
      client.listJobResults(job.id, tab, {
        ...(pageParam ? { cursor: pageParam } : {}),
        limit: 500
      }),
    queryKey: ['douyin-lead', 'job-results', job.id, tab]
  })

  const resultItems = resultQuery.data?.pages.flatMap(page => page.items) ?? []

  const loadedCount = resultQuery.data ? `${resultItems.length}${resultQuery.hasNextPage ? '+' : ''}` : null

  const tabs: Array<{ count: number | string; id: ResultTab; label: string }> = [
    { count: job.counts.commentsAccepted + job.counts.commentsDuplicate, id: 'comments', label: '评论' },
    { count: job.counts.worksAccepted + job.counts.worksDuplicate, id: 'works', label: '作品' },
    { count: job.counts.leadsCreated, id: 'leads', label: '需求线索' }
  ]

  const visibleTabs = tabs.map(item =>
    item.id === tab && loadedCount !== null ? { ...item, count: loadedCount } : item
  )

  return (
    <section
      aria-label="采集结果"
      className={cn(
        'overflow-hidden rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)',
        className
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Codicon className="text-(--ui-text-tertiary)" name="table" />
            采集结果
          </h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">{collectionJobLabel(job)}</p>
        </div>
        <Button aria-label="关闭采集结果" onClick={onClose} size="xs" variant="text">
          <Codicon name="close" />
          关闭
        </Button>
      </div>
      <div className="flex flex-wrap gap-1 border-b border-(--ui-stroke-tertiary) px-4 py-2">
        {visibleTabs.map(item => (
          <Button
            aria-pressed={tab === item.id}
            key={item.id}
            onClick={() => setTab(item.id)}
            size="xs"
            variant={tab === item.id ? 'secondary' : 'text'}
          >
            {item.label} {item.count}
          </Button>
        ))}
      </div>
      {resultQuery.isPending ? (
        <div className="grid gap-2 p-4">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : resultQuery.error ? (
        <div className="grid min-h-32 place-items-center px-4 py-8 text-center">
          <div>
            <p className="text-sm text-destructive">采集结果加载失败</p>
            <Button onClick={() => void resultQuery.refetch()} size="inline" variant="textStrong">
              重新加载
            </Button>
          </div>
        </div>
      ) : (
        <>
          {tab === 'works' && <WorkRows items={resultItems as ContentItemEvidence[]} />}
          {tab === 'comments' && <CommentRows items={resultItems as CommentEvidence[]} />}
          {tab === 'leads' && <LeadRows items={resultItems as CollectionJobLeadResult[]} />}
          {resultQuery.hasNextPage && (
            <div className="border-t border-(--ui-stroke-tertiary) px-4 py-2 text-center">
              <Button
                disabled={resultQuery.isFetchingNextPage}
                onClick={() => void resultQuery.fetchNextPage()}
                size="xs"
                variant="textStrong"
              >
                {resultQuery.isFetchingNextPage ? '正在加载…' : '加载更多'}
              </Button>
            </div>
          )}
        </>
      )}
    </section>
  )
}

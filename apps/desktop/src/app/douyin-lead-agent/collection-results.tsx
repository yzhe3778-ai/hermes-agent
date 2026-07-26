import type {
  CollectionJob,
  CollectionJobExport,
  CollectionJobLeadResult,
  CollectionJobResultByKind,
  CollectionJobResultKind,
  CommentEvidence,
  ContentItemEvidence,
  CursorPage,
  CursorPagination,
  Lead,
  ProfileLookup
} from '@hermes/shared'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import { collectionJobLabel } from './jobs-table'

type ResultTab = CollectionJobResultKind
type ResultItem = CollectionJobResultByKind[ResultTab]

const INTENT_LABELS: Record<string, string> = {
  budget_mentioned: '提到预算',
  comparison_intent: '正在比较',
  contact_request: '希望联系',
  explicit_need: '明确需求',
  product_question: '产品咨询',
  timeline_mentioned: '有时间要求'
}

export interface CollectionResultsClient {
  analyzeJob(jobId: string): Promise<CollectionJob>
  getJob(jobId: string): Promise<CollectionJob>
  listJobResults<Kind extends ResultTab>(
    jobId: string,
    kind: Kind,
    input: CursorPagination
  ): Promise<CursorPage<CollectionJobResultByKind[Kind]>>
  enqueueLeadProfileLookup(leadId: string): Promise<ProfileLookup>
  updateLeadStatus(leadId: string, status: Lead['status']): Promise<Lead>
}

interface CollectionResultsProps {
  className?: string
  client: CollectionResultsClient
  job: CollectionJob
  onClose: () => void
  onStartProfileLookup: (leadId: string) => Promise<ProfileLookup>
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

function sourceIdentity(item: CommentEvidence): null | { label: string; value: string } {
  if (item.authorVisibleId) {
    return { label: '抖音号', value: item.authorVisibleId }
  }
  if (item.authorId && item.authorIdKind && item.authorIdKind !== 'anonymous_hash') {
    const label = item.authorIdKind === 'open_id' ? 'Open ID' : '平台用户 ID'
    return { label, value: item.authorId }
  }
  return null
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
      {items.map(item => {
        const identity = sourceIdentity(item)
        return (
          <article className="grid gap-1.5 px-4 py-3" key={item.id}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-(--ui-text-secondary)">
                {item.authorLabel || '评论用户'}
              </span>
              <span className="font-mono text-[0.68rem] text-(--ui-text-tertiary)">
                {displayDate(item.publishedAt)}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {identity && (
                <Badge variant="muted">
                  {identity.label} {identity.value}
                </Badge>
              )}
              {item.authorIdKind === 'anonymous_hash' && <Badge variant="muted">匿名采集标识</Badge>}
              {typeof item.likeCount === 'number' && <Badge variant="muted">赞 {item.likeCount}</Badge>}
              {item.authorProfileUrl && (
                <a
                  className="text-xs text-(--ui-text-secondary) hover:underline"
                  href={item.authorProfileUrl}
                  rel="noreferrer"
                  target="_blank"
                >
                  查看公开主页
                </a>
              )}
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
        )
      })}
    </div>
  )
}

function LeadRows({
  analysisModelRef,
  items,
  lookupLoadingLeadId,
  onLookup,
  onStatusChange,
  updatingLeadId
}: {
  analysisModelRef: null | string
  items: CollectionJobLeadResult[]
  lookupLoadingLeadId: null | string
  onLookup: (leadId: string) => void
  onStatusChange: (leadId: string, status: Lead['status']) => void
  updatingLeadId: null | string
}) {
  if (items.length === 0) {
    return <EmptyResults label="需求线索" />
  }

  // 高意向在前，同分按创建顺序保持稳定
  const sorted = [...items].sort((a, b) => b.lead.intentScore - a.lead.intentScore)

  return (
    <div className="divide-y divide-(--ui-stroke-tertiary)">
      {sorted.map(item => {
        const isHighIntent = item.lead.intentScore >= 70
        const lookup = item.profileLookup
        const identity = sourceIdentity(item.evidence)
        const scoringModelRef = item.analysisModelRef ?? analysisModelRef
        const scoringLabel = scoringModelRef?.startsWith('deterministic/') ? '规则' : 'AI'
        const lookupAllowed =
          item.lead.status !== 'dismissed' && (isHighIntent || item.lead.status === 'qualified')
        return (
          <article
            className={cn(
              'grid gap-2 px-4 py-3',
              isHighIntent && 'border-l-2 border-l-(--ui-accent) bg-(--ui-accent-soft, transparent)'
            )}
            key={item.lead.id}
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={isHighIntent ? 'default' : 'muted'}>
                {isHighIntent ? `🔥 ${scoringLabel} 高意向` : `${scoringLabel} 候选`} · 意向{' '}
                {item.lead.intentScore}
              </Badge>
              <span className="text-xs text-(--ui-text-secondary)">{item.evidence.authorLabel || '评论用户'}</span>
            </div>
            <p className="text-sm leading-5 text-(--ui-text-primary)">{item.evidence.text}</p>
            <p className="text-xs leading-5 text-(--ui-text-tertiary)">{item.lead.rationale}</p>
            {item.lead.intentLabels.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {item.lead.intentLabels.map(label => (
                  <Badge key={label} variant="muted">
                    {INTENT_LABELS[label] || label}
                  </Badge>
                ))}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-3 border-t border-(--ui-stroke-tertiary) pt-2">
              <label className="flex items-center gap-2 text-xs text-(--ui-text-secondary)">
                <Checkbox
                  aria-label={`确认高价值用户：${item.evidence.authorLabel || item.lead.id}`}
                  checked={item.lead.status === 'qualified'}
                  disabled={item.lead.status === 'dismissed' || updatingLeadId === item.lead.id}
                  onCheckedChange={checked => {
                    onStatusChange(item.lead.id, checked ? 'qualified' : 'candidate')
                  }}
                />
                确认高价值用户
              </label>
              {item.lead.status === 'qualified' && <Badge>已确认</Badge>}
              {identity ? (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge>
                    {identity.label} {identity.value}
                  </Badge>
                  {item.evidence.authorProfileUrl && (
                    <a
                      className="text-(--ui-text-secondary) hover:underline"
                      href={item.evidence.authorProfileUrl}
                      rel="noreferrer"
                      target="_blank"
                    >
                      查看公开主页
                    </a>
                  )}
                </div>
              ) : lookup?.status === 'verified' && lookup.douyinId ? (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge>抖音号 {lookup.douyinId}</Badge>
                  {lookup.profileUrl && (
                    <a
                      className="text-(--ui-text-secondary) hover:underline"
                      href={lookup.profileUrl}
                      rel="noreferrer"
                      target="_blank"
                    >
                      查看公开主页
                    </a>
                  )}
                </div>
              ) : lookup?.status === 'resolving' ? (
                <Badge variant="warn">正在核对抖音号</Badge>
              ) : lookup?.status === 'queued' ? (
                <Button
                  disabled={lookupLoadingLeadId === item.lead.id}
                  onClick={() => onLookup(item.lead.id)}
                  size="xs"
                  variant="secondary"
                >
                  <Codicon
                    name={lookupLoadingLeadId === item.lead.id ? 'loading' : 'search'}
                    spinning={lookupLoadingLeadId === item.lead.id}
                  />
                  继续核对抖音号
                </Button>
              ) : lookup ? (
                <Badge variant="warn">
                  {lookup.status === 'ambiguous'
                    ? '需要人工核对'
                    : lookup.status === 'blocked'
                      ? '核对受阻'
                      : '未找到公开抖音号'}
                </Badge>
              ) : lookupAllowed ? (
                <Button
                  disabled={lookupLoadingLeadId === item.lead.id}
                  onClick={() => onLookup(item.lead.id)}
                  size="xs"
                  variant="secondary"
                >
                  <Codicon
                    name={lookupLoadingLeadId === item.lead.id ? 'loading' : 'search'}
                    spinning={lookupLoadingLeadId === item.lead.id}
                  />
                  获取抖音号
                </Button>
              ) : null}
              {item.lead.status === 'dismissed' ? (
                <Badge variant="warn">已排除</Badge>
              ) : (
                <Button
                  disabled={updatingLeadId === item.lead.id}
                  onClick={() => onStatusChange(item.lead.id, 'dismissed')}
                  size="xs"
                  variant="text"
                >
                  排除
                </Button>
              )}
            </div>
          </article>
        )
      })}
    </div>
  )
}

export function CollectionResults({
  className,
  client,
  job,
  onClose,
  onStartProfileLookup
}: CollectionResultsProps) {
  const [tab, setTab] = useState<ResultTab>('comments')
  const [analysisRequested, setAnalysisRequested] = useState(false)
  const [analysisRequestedAt, setAnalysisRequestedAt] = useState<string | null>(null)
  const queryClient = useQueryClient()

  const resultQuery = useInfiniteQuery({
    getNextPageParam: (lastPage: CursorPage<ResultItem>) => lastPage.nextCursor,
    initialPageParam: null as null | string,
    queryFn: ({ pageParam }) =>
      client.listJobResults(job.id, tab, {
        ...(pageParam ? { cursor: pageParam } : {}),
        limit: 500
      }),
    queryKey: ['douyin-lead', 'job-results', job.id, tab],
    refetchInterval: tab === 'leads' ? 3_000 : false
  })

  const resultItems = resultQuery.data?.pages.flatMap(page => page.items) ?? []
  const reviewMutation = useMutation({
    mutationFn: ({ leadId, status }: { leadId: string; status: Lead['status'] }) =>
      client.updateLeadStatus(leadId, status),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'job-results', job.id, 'leads'] })
    }
  })
  const lookupMutation = useMutation({
    mutationFn: (leadId: string) => onStartProfileLookup(leadId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'job-results', job.id, 'leads'] })
    }
  })
  const analyzeMutation = useMutation({
    mutationFn: () => client.analyzeJob(job.id),
    onSuccess: async acceptedJob => {
      setAnalysisRequested(true)
      setAnalysisRequestedAt(acceptedJob.latestAnalysisRun?.id ?? acceptedJob.updatedAt)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'job-results', job.id, 'leads'] }),
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'jobs'] })
      ])
    }
  })
  const analysisStatusQuery = useQuery({
    enabled: analysisRequested,
    queryFn: () => client.getJob(job.id),
    queryKey: ['douyin-lead', 'job-analysis-status', job.id],
    refetchInterval: query => {
      const current = query.state.data
      const run = current?.latestAnalysisRun

      if (!analysisRequested || !run) {
        return 2_000
      }

      // 终态停止轮询
      if (run.status === 'completed' || run.status === 'partial' || run.status === 'failed' || run.status === 'cancelled') {
        return false
      }

      return 2_000
    }
  })
  const analysisRun = analysisStatusQuery.data?.latestAnalysisRun ?? job.latestAnalysisRun ?? null
  const deterministicScoring = analysisRun?.modelRef.startsWith('deterministic/') ?? false
  const analysisEngineLabel = deterministicScoring ? '规则' : 'AI'
  const analysisRunTerminal =
    analysisRun &&
    (analysisRun.status === 'completed' ||
      analysisRun.status === 'partial' ||
      analysisRun.status === 'failed' ||
      analysisRun.status === 'cancelled')
  const analysisComplete = analysisRequested && Boolean(analysisRunTerminal)

  useEffect(() => {
    if (!analysisComplete) {
      return
    }
    void Promise.all([
      queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'job-results', job.id, 'leads'] }),
      queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'jobs'] })
    ])
    // 分析完成且产生了线索，自动切到“需求线索”让用户立刻看到高意向结果
    if ((analysisRun?.analyzedCount ?? 0) > 0) {
      setTab('leads')
    }
  }, [analysisComplete, analysisRun?.analyzedCount, job.id, queryClient])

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
        <div className="flex flex-wrap items-center gap-2">
          <Button
            disabled={analyzeMutation.isPending || (analysisRequested && !analysisComplete)}
            onClick={() => analyzeMutation.mutate()}
            size="xs"
            variant="secondary"
          >
            <Codicon name="sparkle" />
            {analyzeMutation.isPending || (analysisRequested && !analysisComplete)
              ? '正在分析已有评论…'
              : analysisComplete
                ? '已有评论分析完成'
                : '分析已有评论'}
          </Button>
          <Button aria-label="关闭采集结果" onClick={onClose} size="xs" variant="text">
            <Codicon name="close" />
            关闭
          </Button>
        </div>
      </div>
      {analyzeMutation.error && (
        <div className="border-b border-destructive/30 bg-destructive/5 px-4 py-2 text-xs text-destructive">
          已有评论分析启动失败，请重试。
        </div>
      )}
      {analysisRun?.status === 'failed' && (
        <div className="border-b border-destructive/30 bg-destructive/5 px-4 py-2 text-xs text-destructive">
          {analysisEngineLabel}分析失败：{analysisRun.errorMessage || '分析引擎没有生成有效结果。'}
          {analysisEngineLabel === 'AI' ? ' 未使用规则评分冒充 AI 结果。' : ''}
        </div>
      )}
      {analysisRun?.status === 'partial' && (
        <div className="border-b border-amber-500/30 bg-amber-500/5 px-4 py-2 text-xs text-amber-700">
          {analysisEngineLabel}分析仅完成 {analysisRun.analyzedCount}/{analysisRun.inputCount}{' '}
          条，其余评论未生成评分。
        </div>
      )}
      {analysisRun && deterministicScoring && analysisRun.status === 'completed' && (
        <div className="border-b border-(--ui-stroke-tertiary) bg-(--ui-fill-secondary) px-4 py-2 text-xs text-(--ui-text-secondary)">
          当前批次使用规则评分（{analysisRun.modelRef}），不是大语言模型评分。
        </div>
      )}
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
          {tab === 'leads' && (
            <>
              {reviewMutation.error && (
                <div className="border-b border-destructive/30 bg-destructive/5 px-4 py-2 text-xs text-destructive">
                  高价值用户状态保存失败，请重试。
                </div>
              )}
              {lookupMutation.error && (
                <div className="border-b border-destructive/30 bg-destructive/5 px-4 py-2 text-xs text-destructive">
                  抖音号核对任务启动失败，请重试。
                </div>
              )}
              <LeadRows
                analysisModelRef={analysisRun?.modelRef ?? null}
                items={resultItems as CollectionJobLeadResult[]}
                lookupLoadingLeadId={lookupMutation.isPending ? (lookupMutation.variables ?? null) : null}
                onLookup={leadId => lookupMutation.mutate(leadId)}
                onStatusChange={(leadId, status) => reviewMutation.mutate({ leadId, status })}
                updatingLeadId={reviewMutation.isPending ? (reviewMutation.variables?.leadId ?? null) : null}
              />
            </>
          )}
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

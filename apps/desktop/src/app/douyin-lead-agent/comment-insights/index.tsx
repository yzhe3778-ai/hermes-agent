import type {
  CommentInsightDetail,
  CommentInsightSummary,
  DouyinLeadClient,
  InsightReviewStatusFilter
} from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { useRouteEnumParam } from '../../hooks/use-route-enum-param'
import { useRouteStringParam } from '../../hooks/use-route-string-param'
import { cn } from '@/lib/utils'

import { douyinLeadErrorState } from '../client'

export type CommentInsightsClient = Pick<
  DouyinLeadClient,
  | 'batchReviewCommentInsights'
  | 'getCommentInsight'
  | 'listCommentInsights'
  | 'listJobs'
  | 'reviewCommentInsight'
>

const DEMAND_LABELS: Record<string, string> = {
  budget_inquiry: '预算询价',
  comparison: '比较选择',
  contact_request: '希望联系',
  explicit_need: '明确需求',
  product_question: '产品咨询',
  timeline_need: '时间要求',
  unclear: '需求不明'
}

function demandLabel(value: string): string {
  return DEMAND_LABELS[value] || value
}

function shortText(value: string, max = 72): string {
  const text = value.trim()
  return text.length > max ? `${text.slice(0, max)}…` : text
}

interface CommentInsightsProps {
  className?: string
  client: CommentInsightsClient
}

export function CommentInsights({ className, client }: CommentInsightsProps) {
  const queryClient = useQueryClient()
  const [selectedJobId, setSelectedJobId] = useRouteStringParam('job')
  const [selectedInsightId, setSelectedInsightId] = useRouteStringParam('comment')
  const [reviewFilter, setReviewFilter] = useRouteEnumParam<InsightReviewStatusFilter | 'all'>(
    'review',
    ['all', 'reviewed', 'unreviewed'],
    'all'
  )
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [actionError, setActionError] = useState<string | null>(null)

  const jobsQuery = useQuery({
    queryFn: () => client.listJobs({ limit: 50 }),
    queryKey: ['douyin-lead', 'jobs', 'comment-insights']
  })

  const jobs = jobsQuery.data?.items ?? []
  const effectiveJobId = selectedJobId || jobs.find(job => job.status === 'completed')?.id || jobs[0]?.id || null

  useEffect(() => {
    if (!selectedJobId && effectiveJobId) {
      setSelectedJobId(effectiveJobId)
    }
  }, [effectiveJobId, selectedJobId, setSelectedJobId])

  const insightsQuery = useQuery({
    enabled: Boolean(effectiveJobId),
    queryFn: () =>
      client.listCommentInsights({
        collectionJobId: effectiveJobId || undefined,
        limit: 100,
        ...(reviewFilter === 'all' ? {} : { reviewStatus: reviewFilter })
      }),
    queryKey: ['douyin-lead', 'comment-insights', effectiveJobId, reviewFilter]
  })

  const insights = insightsQuery.data?.items ?? []
  const activeInsightId = selectedInsightId && insights.some(item => item.id === selectedInsightId)
    ? selectedInsightId
    : insights[0]?.id || null

  useEffect(() => {
    if (activeInsightId && activeInsightId !== selectedInsightId) {
      setSelectedInsightId(activeInsightId)
    }
  }, [activeInsightId, selectedInsightId, setSelectedInsightId])

  const detailQuery = useQuery({
    enabled: Boolean(activeInsightId),
    queryFn: () => client.getCommentInsight(activeInsightId as string),
    queryKey: ['douyin-lead', 'comment-insight', activeInsightId]
  })

  const reviewMutation = useMutation({
    mutationFn: (input: { insightId: string; isRealDemand?: boolean; note?: string }) =>
      client.reviewCommentInsight(input.insightId, {
        isRealDemand: input.isRealDemand,
        note: input.note
      }),
    onError: error => setActionError(douyinLeadErrorState(error, '人工复核保存失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'comment-insights'] }),
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'comment-insight', activeInsightId] })
      ])
    }
  })

  const batchReviewMutation = useMutation({
    mutationFn: (input: { insightIds: string[]; isRealDemand: boolean; note: string }) =>
      client.batchReviewCommentInsights({
        insightIds: input.insightIds,
        isRealDemand: input.isRealDemand,
        note: input.note
      }),
    onError: error => setActionError(douyinLeadErrorState(error, '批量复核失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: async () => {
      setSelectedIds([])
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'comment-insights'] }),
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'comment-insight'] })
      ])
    }
  })

  const detail: CommentInsightDetail | null = detailQuery.data ?? null
  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds])

  const toggleSelected = (insightId: string, checked: boolean) => {
    setSelectedIds(current => {
      if (checked) {
        return current.includes(insightId) ? current : [...current, insightId]
      }
      return current.filter(id => id !== insightId)
    })
  }

  return (
    <main className={cn('min-h-0 flex-1 overflow-hidden', className)}>
      <div className="mx-auto grid h-full w-full max-w-6xl grid-rows-[auto_minmax(0,1fr)] gap-4 px-4 py-5 sm:px-6 sm:py-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">评论洞察</h2>
            <p className="mt-1 text-sm text-(--ui-text-secondary)">
              基于真实分析批次展示公开评论证据、AI 判断与人工复核。页面打开不会启动采集或发送回复。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="选择采集任务"
              className="h-8 rounded-md border border-(--ui-stroke-tertiary) bg-(--ui-card-background) px-2 text-sm"
              onChange={event => {
                setSelectedJobId(event.target.value || null)
                setSelectedInsightId(null)
                setSelectedIds([])
              }}
              value={effectiveJobId || ''}
            >
              {jobs.length === 0 ? <option value="">暂无任务</option> : null}
              {jobs.map(job => (
                <option key={job.id} value={job.id}>
                  {job.kind === 'video_comments' ? '指定视频' : '关键词'} · {job.status} · 评论{' '}
                  {job.counts.commentsAccepted + job.counts.commentsDuplicate}
                </option>
              ))}
            </select>
            <div className="flex gap-1 rounded-md bg-(--ui-surface-secondary) p-1">
              {(
                [
                  ['all', '全部'],
                  ['unreviewed', '未复核'],
                  ['reviewed', '已复核']
                ] as const
              ).map(([id, label]) => (
                <Button
                  aria-pressed={reviewFilter === id}
                  key={id}
                  onClick={() => setReviewFilter(id)}
                  size="xs"
                  variant={reviewFilter === id ? 'secondary' : 'text'}
                >
                  {label}
                </Button>
              ))}
            </div>
          </div>
        </div>

        {actionError ? (
          <Alert variant="destructive">
            <Codicon name="error" />
            <AlertTitle>操作未完成</AlertTitle>
            <AlertDescription>
              <p>{actionError}</p>
            </AlertDescription>
          </Alert>
        ) : null}

        <div className="grid min-h-0 gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(18rem,0.9fr)]">
          <section className="min-h-0 overflow-hidden rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-(--ui-stroke-tertiary) px-4 py-3">
              <div>
                <h3 className="text-sm font-semibold">证据表格</h3>
                <p className="text-xs text-(--ui-text-tertiary)">
                  {insightsQuery.isPending ? '加载中…' : `${insights.length} 条洞察`}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button
                  disabled={selectedIds.length === 0 || batchReviewMutation.isPending}
                  onClick={() =>
                    batchReviewMutation.mutate({
                      insightIds: selectedIds,
                      isRealDemand: true,
                      note: '批量加入人工复核'
                    })
                  }
                  size="xs"
                  variant="secondary"
                >
                  加入人工复核
                </Button>
                <Button
                  disabled={selectedIds.length === 0 || batchReviewMutation.isPending}
                  onClick={() =>
                    batchReviewMutation.mutate({
                      insightIds: selectedIds,
                      isRealDemand: false,
                      note: '批量标记为非需求'
                    })
                  }
                  size="xs"
                  variant="secondary"
                >
                  标记为非需求
                </Button>
                <Button disabled size="xs" title="完整导出服务将在后续单元接入" variant="text">
                  导出当前筛选（后续接入）
                </Button>
              </div>
            </div>

            {insightsQuery.isPending ? (
              <div className="grid gap-2 p-4">
                <Skeleton className="h-16 w-full" />
                <Skeleton className="h-16 w-full" />
              </div>
            ) : insightsQuery.error ? (
              <div className="grid min-h-40 place-items-center px-4 py-10 text-center">
                <div>
                  <p className="text-sm text-destructive">评论洞察加载失败</p>
                  <Button onClick={() => void insightsQuery.refetch()} size="inline" variant="textStrong">
                    重新加载
                  </Button>
                </div>
              </div>
            ) : insights.length === 0 ? (
              <div className="grid min-h-40 place-items-center px-4 py-10 text-center">
                <div>
                  <p className="text-sm text-(--ui-text-secondary)">当前筛选下还没有评论洞察</p>
                  <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                    请先在任务中心完成采集，并创建或等待分析批次完成。
                  </p>
                </div>
              </div>
            ) : (
              <div className="max-h-full overflow-y-auto">
                <table className="w-full min-w-[42rem] border-collapse text-left text-sm">
                  <thead className="sticky top-0 bg-(--ui-card-background)">
                    <tr className="border-b border-(--ui-stroke-tertiary) text-xs text-(--ui-text-tertiary)">
                      <th className="px-3 py-2 font-medium">选择</th>
                      <th className="px-3 py-2 font-medium">评论内容</th>
                      <th className="px-3 py-2 font-medium">来源作品</th>
                      <th className="px-3 py-2 font-medium">需求判断</th>
                      <th className="px-3 py-2 font-medium">证据</th>
                      <th className="px-3 py-2 font-medium">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {insights.map((item: CommentInsightSummary) => {
                      const active = item.id === activeInsightId
                      const judgement = item.effectiveInsight
                      return (
                        <tr
                          className={cn(
                            'border-b border-(--ui-stroke-tertiary) align-top',
                            active && 'bg-(--ui-control-active-background)/40'
                          )}
                          key={item.id}
                        >
                          <td className="px-3 py-3">
                            <Checkbox
                              aria-label={`选择洞察 ${item.id}`}
                              checked={selectedSet.has(item.id)}
                              onCheckedChange={checked => toggleSelected(item.id, checked === true)}
                            />
                          </td>
                          <td className="px-3 py-3">
                            <button
                              className="text-left"
                              onClick={() => setSelectedInsightId(item.id)}
                              type="button"
                            >
                              <p className="font-medium text-(--ui-text-primary)">
                                {shortText(item.evidence.text)}
                              </p>
                              <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                                {item.evidence.authorLabel || '作者未知'}
                              </p>
                            </button>
                          </td>
                          <td className="px-3 py-3 text-xs text-(--ui-text-secondary)">
                            {shortText(item.evidence.contentItem.title || item.evidence.contentItem.url, 40)}
                          </td>
                          <td className="px-3 py-3">
                            <div className="flex flex-wrap gap-1">
                              <Badge variant={judgement.isRealDemand ? 'default' : 'muted'}>
                                {demandLabel(judgement.demandType)}
                              </Badge>
                              <Badge variant="muted">意向 {judgement.intentScore}</Badge>
                              {item.reviewed ? <Badge>已复核</Badge> : <Badge variant="muted">AI 原判</Badge>}
                            </div>
                          </td>
                          <td className="px-3 py-3 text-xs text-(--ui-text-secondary)">
                            {shortText(judgement.evidenceSpans[0] || judgement.rationale, 48)}
                          </td>
                          <td className="px-3 py-3">
                            <Button onClick={() => setSelectedInsightId(item.id)} size="xs" variant="textStrong">
                              查看详情
                            </Button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <aside className="min-h-0 overflow-y-auto rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
            <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
              <h3 className="text-sm font-semibold">评论详情</h3>
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">原评论、AI 证据和人工修正同屏展示。</p>
            </div>
            {!activeInsightId ? (
              <div className="grid min-h-40 place-items-center px-4 py-10 text-center text-sm text-(--ui-text-secondary)">
                选择左侧一条洞察查看详情
              </div>
            ) : detailQuery.isPending ? (
              <div className="grid gap-2 p-4">
                <Skeleton className="h-20 w-full" />
                <Skeleton className="h-28 w-full" />
              </div>
            ) : detailQuery.error || !detail ? (
              <div className="grid min-h-40 place-items-center px-4 py-10 text-center">
                <p className="text-sm text-destructive">详情加载失败</p>
              </div>
            ) : (
              <div className="grid gap-4 p-4">
                <section className="grid gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-(--ui-text-tertiary)">
                    原评论与公开来源
                  </h4>
                  <p className="whitespace-pre-wrap text-sm leading-6 text-(--ui-text-primary)">
                    {detail.evidence.text}
                  </p>
                  <p className="text-xs text-(--ui-text-tertiary)">
                    {detail.evidence.authorLabel || '作者未知'} ·{' '}
                    <a
                      className="hover:underline"
                      href={detail.evidence.contentItem.url}
                      rel="noreferrer"
                      target="_blank"
                    >
                      {detail.evidence.contentItem.title || '打开作品'}
                    </a>
                  </p>
                </section>

                <section className="grid gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-(--ui-text-tertiary)">
                    AI 判断与证据
                  </h4>
                  <div className="flex flex-wrap gap-1">
                    <Badge>{demandLabel(detail.aiInsight.demandType)}</Badge>
                    <Badge variant="muted">意向 {detail.aiInsight.intentScore}</Badge>
                    <Badge variant="muted">置信度 {Math.round(detail.aiInsight.confidence * 100)}%</Badge>
                  </div>
                  <p className="text-sm leading-6 text-(--ui-text-secondary)">{detail.aiInsight.rationale}</p>
                  {detail.aiInsight.evidenceSpans.length > 0 ? (
                    <p className="rounded-md bg-(--ui-surface-secondary) px-3 py-2 text-xs leading-5 text-(--ui-text-secondary)">
                      证据片段：{detail.aiInsight.evidenceSpans.join(' / ')}
                    </p>
                  ) : null}
                </section>

                <section className="grid gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-(--ui-text-tertiary)">
                    当前生效判断
                  </h4>
                  <div className="flex flex-wrap gap-1">
                    <Badge variant={detail.effectiveInsight.isRealDemand ? 'default' : 'muted'}>
                      {detail.effectiveInsight.isRealDemand ? '真实需求' : '非需求/待定'}
                    </Badge>
                    <Badge variant="muted">{demandLabel(detail.effectiveInsight.demandType)}</Badge>
                  </div>
                  {detail.effectiveInsight.reviewNote ? (
                    <p className="text-sm text-(--ui-text-secondary)">备注：{detail.effectiveInsight.reviewNote}</p>
                  ) : (
                    <p className="text-xs text-(--ui-text-tertiary)">尚无人工备注，当前展示 AI 原判或最近复核结果。</p>
                  )}
                </section>

                <section className="grid gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-(--ui-text-tertiary)">
                    人工复核
                  </h4>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      disabled={reviewMutation.isPending}
                      onClick={() =>
                        reviewMutation.mutate({
                          insightId: detail.id,
                          isRealDemand: true,
                          note: '人工确认真实需求'
                        })
                      }
                      size="xs"
                      variant="secondary"
                    >
                      确认为真实需求
                    </Button>
                    <Button
                      disabled={reviewMutation.isPending}
                      onClick={() =>
                        reviewMutation.mutate({
                          insightId: detail.id,
                          isRealDemand: false,
                          note: '人工标记为非需求'
                        })
                      }
                      size="xs"
                      variant="secondary"
                    >
                      标记为非需求
                    </Button>
                  </div>
                  <p className="text-xs leading-5 text-(--ui-text-tertiary)">
                    人工复核追加写入，不会覆盖 AI 原值。生成回复草稿仍进入回复审核，不能从这里发送。
                  </p>
                  {detail.reviews.length > 0 ? (
                    <div className="grid gap-2">
                      {detail.reviews.map(review => (
                        <article
                          className="rounded-md border border-(--ui-stroke-tertiary) px-3 py-2 text-xs leading-5"
                          key={review.id}
                        >
                          <p className="font-medium text-(--ui-text-primary)">{review.reviewer}</p>
                          <p className="text-(--ui-text-secondary)">{review.note || '无备注'}</p>
                          <p className="text-(--ui-text-tertiary)">{review.createdAt.replace('T', ' ').slice(0, 19)}</p>
                        </article>
                      ))}
                    </div>
                  ) : null}
                </section>
              </div>
            )}
          </aside>
        </div>
      </div>
    </main>
  )
}

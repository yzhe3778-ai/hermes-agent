import type { DemandRadarTopic, DouyinLeadClient } from '@hermes/shared'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Checkbox } from '@/components/ui/checkbox'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import { useRouteStringParam } from '../../hooks/use-route-string-param'
import { douyinLeadErrorState } from '../client'

export type DemandRadarClient = Pick<DouyinLeadClient, 'getDemandRadar'>

const EXCLUSION_LABELS: Record<string, string> = {
  analysis_not_completed: '分析尚未完成',
  coverage_incomplete: '覆盖率不足',
  partial_analysis: '部分分析',
  taxonomy_version_mismatch: '分类版本不同'
}

function percent(value: number): string {
  return `${Math.round(value * 100)}%`
}

function signed(value: null | number, kind: 'count' | 'rate'): string {
  if (value === null) {return '暂无上一批次'}
  const rendered = kind === 'rate' ? `${Math.abs(value * 100).toFixed(1)} 个百分点` : String(Math.abs(value))

  if (value === 0) {return kind === 'rate' ? '比例持平' : '数量持平'}

  return `${value > 0 ? '增加' : '减少'} ${rendered}`
}

function TopicCard({ topic }: { topic: DemandRadarTopic }) {
  const maxCount = Math.max(1, ...topic.series.map(point => point.supportCount))

  return (
    <article className="rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">{topic.name}</h3>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">{topic.summary}</p>
        </div>
        <div className="flex gap-2">
          <Badge variant="default">{topic.latest.supportCount} 条</Badge>
          <Badge variant="muted">支持率 {percent(topic.latest.supportRate)}</Badge>
        </div>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(15rem,0.9fr)]">
        <div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-(--ui-text-secondary)">
            <span>数量：{signed(topic.change.supportCountDelta, 'count')}</span>
            <span>比例：{signed(topic.change.supportRateDelta, 'rate')}</span>
            <span>平均置信度 {percent(topic.latest.averageConfidence)}</span>
          </div>
          <div
            aria-label={`${topic.name}趋势`}
            className="mt-3 flex h-24 items-end gap-2 border-b border-(--ui-stroke-tertiary) pb-1"
          >
            {topic.series.map(point => (
              <div className="flex min-w-0 flex-1 flex-col items-center justify-end gap-1" key={point.analysisRunId}>
                <span className="text-[0.65rem] text-(--ui-text-tertiary)">{percent(point.supportRate)}</span>
                <span
                  className={cn(
                    'w-full max-w-10 bg-primary/70',
                    point.partial && 'border border-dashed border-amber-500 bg-amber-500/25'
                  )}
                  style={{ height: `${Math.max(8, (point.supportCount / maxCount) * 54)}px` }}
                  title={`${point.supportCount} 条，支持率 ${percent(point.supportRate)}`}
                />
                <span className="max-w-full truncate text-[0.6rem] text-(--ui-text-tertiary)">
                  {new Date(point.dataAsOf).toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' })}
                </span>
              </div>
            ))}
          </div>
          <p className="mt-2 text-[0.65rem] text-(--ui-text-tertiary)">柱高表示支持评论数；上方数字是同批次支持率。</p>
        </div>

        <div>
          <p className="text-xs font-medium text-(--ui-text-secondary)">代表证据</p>
          {topic.representativeEvidence.length === 0 ? (
            <p className="mt-2 text-xs text-(--ui-text-tertiary)">当前主题没有可展示的公开证据。</p>
          ) : (
            <ul className="mt-2 space-y-2">
              {topic.representativeEvidence.map(evidence => (
                <li className="rounded-md bg-(--ui-bg-tertiary) p-2" key={evidence.id}>
                  <p className="line-clamp-2 text-xs leading-5 text-(--ui-text-primary)">{evidence.text}</p>
                  <a
                    className="mt-1 block truncate text-[0.65rem] text-primary hover:underline"
                    href={evidence.contentItem.url}
                    rel="noreferrer"
                    target="_blank"
                  >
                    {evidence.contentItem.title || '查看公开来源'}
                  </a>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </article>
  )
}

export function DemandRadarPage({ className, client }: { className?: string; client: DemandRadarClient }) {
  const [comparisonKey, setComparisonKey] = useRouteStringParam('cohort')
  const [includePartial, setIncludePartial] = useState(false)

  const radarQuery = useQuery({
    placeholderData: previous => previous,
    queryFn: () => client.getDemandRadar({ comparisonKey: comparisonKey || undefined, includePartial, limit: 8 }),
    queryKey: ['douyin-lead', 'demand-radar', comparisonKey, includePartial]
  })

  const radar = radarQuery.data

  useEffect(() => {
    if (!comparisonKey && radar?.comparisonKey) {setComparisonKey(radar.comparisonKey)}
  }, [comparisonKey, radar?.comparisonKey, setComparisonKey])

  const error = radarQuery.error ? douyinLeadErrorState(radarQuery.error, '需求雷达加载失败。') : null

  return (
    <main className={cn('min-h-0 flex-1 overflow-y-auto', className)}>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-5 sm:px-6 sm:py-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">需求雷达</h2>
            <p className="mt-1 text-sm text-(--ui-text-secondary)">
              只比较范围和分类版本一致的完整分析批次，同时展示支持数、支持率、覆盖率与公开证据。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="选择可比较研究组"
              className="h-8 max-w-72 rounded-md border border-(--ui-stroke-tertiary) bg-(--ui-card-background) px-2 text-sm"
              onChange={event => setComparisonKey(event.target.value || null)}
              value={radar?.comparisonKey || comparisonKey || ''}
            >
              {!radar?.availableComparisons.length ? <option value="">暂无可比较批次</option> : null}
              {radar?.availableComparisons.map(item => (
                <option key={item.comparisonKey} value={item.comparisonKey}>
                  {item.label} · {item.eligibleRunCount} 批
                </option>
              ))}
            </select>
            <label className="flex items-center gap-2 text-xs text-(--ui-text-secondary)">
              <Checkbox checked={includePartial} onCheckedChange={checked => setIncludePartial(checked === true)} />
              显示部分批次
            </label>
          </div>
        </div>

        {error ? (
          <Alert variant="destructive">
            <Codicon name="error" />
            <AlertTitle>需求雷达不可用</AlertTitle>
            <AlertDescription>{error.message}</AlertDescription>
          </Alert>
        ) : null}

        {radarQuery.isPending ? (
          <div className="grid gap-3">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-56 w-full" />
          </div>
        ) : !radar || radar.includedRuns.length === 0 ? (
          <section className="grid min-h-56 place-items-center rounded-xl border border-dashed border-(--ui-stroke-secondary) px-5 text-center">
            <div>
              <p className="text-sm font-medium">还没有可比较的完整分析批次</p>
              <p className="mt-2 max-w-xl text-xs leading-5 text-(--ui-text-tertiary)">
                同一研究范围至少完成一个分析批次后才会出现主题；有两个以上批次时才会显示变化。页面打开不会启动采集或分析。
              </p>
            </div>
          </section>
        ) : (
          <>
            <section className="grid gap-3 rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4 md:grid-cols-[minmax(0,1fr)_auto]">
              <div>
                <h3 className="text-sm font-semibold">比较范围</h3>
                <div className="mt-2 flex flex-wrap gap-2">
                  {radar.includedRuns.map(run => (
                    <Badge key={run.analysisRunId} variant={run.partial ? 'warn' : 'muted'}>
                      {new Date(run.dataAsOf).toLocaleDateString('zh-CN')} · 覆盖 {percent(run.coverage)}
                      {run.partial ? ' · 部分' : ''}
                    </Badge>
                  ))}
                </div>
              </div>
              <div className="text-xs text-(--ui-text-tertiary)">分类版本 {radar.taxonomyVersion}</div>
            </section>

            {radar.excludedRuns.length > 0 ? (
              <Alert>
                <Codicon name="info" />
                <AlertTitle>{radar.excludedRuns.length} 个批次未进入默认趋势</AlertTitle>
                <AlertDescription>
                  <div className="mt-1 flex flex-wrap gap-2">
                    {radar.excludedRuns.map(run => (
                      <Badge key={run.analysisRunId} variant="muted">
                        {EXCLUSION_LABELS[run.reason]} · 覆盖 {percent(run.coverage)}
                      </Badge>
                    ))}
                  </div>
                </AlertDescription>
              </Alert>
            ) : null}

            <section className="grid gap-3">
              {radar.topics.length === 0 ? (
                <div className="rounded-xl border border-(--ui-stroke-tertiary) p-8 text-center text-sm text-(--ui-text-secondary)">
                  完整分析有效，但没有识别到真实需求主题。
                </div>
              ) : (
                radar.topics.map(topic => <TopicCard key={topic.clusterKey} topic={topic} />)
              )}
            </section>
          </>
        )}
      </div>
    </main>
  )
}

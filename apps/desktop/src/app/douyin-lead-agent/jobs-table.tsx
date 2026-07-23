import type { CollectionJob } from '@hermes/shared'
import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'

export type JobCommand = 'cancel' | 'pause' | 'start'

interface JobsTableProps {
  busyJobId: string | null
  exportingJobId: string | null
  jobs: CollectionJob[]
  loading: boolean
  onCommand: (job: CollectionJob, command: JobCommand) => void
  onExport: (job: CollectionJob) => void
  onViewResults: (job: CollectionJob) => void
  selectedJobId: string | null
}

export function analysisCoverageLabel(job: CollectionJob): string | null {
  const run = job.latestAnalysisRun
  if (!run) {
    if (job.status === 'completed' && (job.query.researchMode || 'collect_and_analyze') === 'collect_only') {
      return '已采集，待分析'
    }
    return null
  }
  if (run.status === 'running' || run.status === 'queued') {
    return `分析中 ${run.analyzedCount}/${run.inputCount || '?'}`
  }
  if (run.status === 'partial') {
    return `部分分析 ${run.analyzedCount}/${run.inputCount}`
  }
  if (run.status === 'completed') {
    return `分析完成 ${run.analyzedCount}/${run.inputCount}`
  }
  if (run.status === 'failed') {
    return '分析失败'
  }
  return run.status
}

function jobState(job: CollectionJob): { label: string; variant: 'default' | 'destructive' | 'muted' | 'warn' } {
  if (job.status === 'failed' && job.errorCode === 'COLLECTOR_EMPTY_RESULT') {
    return { label: '采集完成但无数据', variant: 'warn' }
  }

  if (job.status === 'completed') {
    const coverage = analysisCoverageLabel(job)
    if (coverage) {
      return {
        label: coverage,
        variant: coverage.startsWith('分析完成') ? 'default' : 'warn'
      }
    }
    return job.counts.leadsCreated > 0
      ? { label: '线索评分已完成', variant: 'default' }
      : { label: '采集已完成，待评分', variant: 'warn' }
  }

  const labels: Record<Exclude<CollectionJob['status'], 'completed'>, string> = {
    cancelled: '已取消',
    draft: '待开始',
    failed: '采集失败',
    paused: '已暂停',
    queued: '排队中',
    running: '采集中'
  }

  return {
    label: labels[job.status],
    variant: job.status === 'failed' ? 'destructive' : job.status === 'draft' ? 'muted' : 'warn'
  }
}

export function collectionJobLabel(job: CollectionJob): string {
  if ('videoUrl' in job.query) {
    const videoId = job.query.videoUrl.split('/').filter(Boolean).at(-1)

    return `指定视频 · ${videoId || job.query.videoUrl}`
  }

  return job.query.keywords.join('、')
}

function EmptyResultReason({ job }: { job: CollectionJob }) {
  const [expanded, setExpanded] = useState(false)

  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
      <Button onClick={() => setExpanded(value => !value)} size="inline" variant="textStrong">
        {expanded ? '收起原因' : '查看原因'}
      </Button>
      {expanded && (
        <p className="basis-full leading-5 text-(--ui-text-secondary)">
          {job.errorMessage || '采集器没有返回可导入的公开作品或评论，请检查关键词、登录态或平台页面后再决定是否重试。'}
        </p>
      )}
    </div>
  )
}

function JobActions({
  busy,
  job,
  onCommand
}: {
  busy: boolean
  job: CollectionJob
  onCommand: JobsTableProps['onCommand']
}) {
  const canStart = job.status === 'draft' || job.status === 'paused'
  const canPause = job.status === 'running'
  const canCancel = ['draft', 'queued', 'running', 'paused'].includes(job.status)

  if (!canStart && !canPause && !canCancel) {
    return null
  }

  return (
    <div className="flex items-center justify-end gap-1">
      {canStart && (
        <Button disabled={busy} onClick={() => onCommand(job, 'start')} size="xs" variant="secondary">
          <Codicon name={busy ? 'loading' : 'play'} spinning={busy} />
          开始采集
        </Button>
      )}
      {canPause && (
        <Button disabled={busy} onClick={() => onCommand(job, 'pause')} size="xs" variant="secondary">
          暂停
        </Button>
      )}
      {canCancel && (
        <Button disabled={busy} onClick={() => onCommand(job, 'cancel')} size="xs" variant="text">
          取消
        </Button>
      )}
    </div>
  )
}

export function JobsTable({
  busyJobId,
  exportingJobId,
  jobs,
  loading,
  onCommand,
  onExport,
  onViewResults,
  selectedJobId
}: JobsTableProps) {
  return (
    <section className="overflow-hidden rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="search-fuzzy" />
            采集任务
          </h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">采集完成和线索评分完成是两个独立状态。</p>
        </div>
        <span className="text-xs text-(--ui-text-tertiary)">{jobs.length} 个</span>
      </div>

      {loading && jobs.length === 0 ? (
        <div className="grid gap-2 p-4">
          <Skeleton className="h-14 w-full" />
          <Skeleton className="h-14 w-full" />
        </div>
      ) : jobs.length === 0 ? (
        <div className="grid min-h-40 place-items-center px-4 py-8 text-center">
          <div>
            <p className="text-sm text-(--ui-text-secondary)">还没有采集任务</p>
            <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">先在上方填写关键词，再由你手动开始采集。</p>
          </div>
        </div>
      ) : (
        <div className="grid gap-px bg-(--ui-stroke-tertiary)">
          {jobs.map(job => {
            const state = jobState(job)
            const emptyResult = job.status === 'failed' && job.errorCode === 'COLLECTOR_EMPTY_RESULT'
            const maximumComments = job.query.worksLimit * job.query.commentsPerWork
            const collectedWorks = job.counts.worksAccepted + job.counts.worksDuplicate
            const collectedComments = job.counts.commentsAccepted + job.counts.commentsDuplicate

            return (
              <article
                className="grid gap-3 bg-(--ui-card-background) px-4 py-3 lg:grid-cols-[minmax(0,1fr)_auto_auto] lg:items-center"
                key={job.id}
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="truncate text-sm font-medium text-(--ui-text-primary)">{collectionJobLabel(job)}</p>
                    <Badge variant={state.variant}>{state.label}</Badge>
                  </div>
                  <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                    作品 {collectedWorks}/{job.query.worksLimit}，评论 {collectedComments}/{maximumComments}，候选线索{' '}
                    {job.counts.leadsCreated}
                  </p>
                  {emptyResult ? (
                    <EmptyResultReason job={job} />
                  ) : (
                    job.errorMessage && <p className="mt-1 text-xs text-destructive">{job.errorMessage}</p>
                  )}
                </div>
                <span className="font-mono text-[0.68rem] text-(--ui-text-tertiary)">
                  {job.updatedAt.replace('T', ' ').slice(0, 16)}
                </span>
                <div className="flex flex-wrap items-center justify-end gap-1">
                  {job.status === 'completed' && (
                    <>
                      <Button onClick={() => onViewResults(job)} size="xs" variant="secondary">
                        <Codicon name="table" />
                        {selectedJobId === job.id ? '收起结果' : '查看结果'}
                      </Button>
                      <Button disabled={exportingJobId !== null} onClick={() => onExport(job)} size="xs" variant="text">
                        <Codicon
                          name={exportingJobId === job.id ? 'loading' : 'file-excel'}
                          spinning={exportingJobId === job.id}
                        />
                        导出 Excel
                      </Button>
                    </>
                  )}
                  <JobActions busy={busyJobId === job.id} job={job} onCommand={onCommand} />
                </div>
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}

import type {
  CollectionJob,
  CreateReportExportInput,
  DouyinLeadClient,
  ReportExport,
  ReportPreview
} from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import { douyinLeadErrorState } from '../client'
import { downloadCollectionExport } from '../collection-results'
import { useRouteStringParam } from '../../hooks/use-route-string-param'

export type ReportExportClient = Pick<
  DouyinLeadClient,
  'createReportExport' | 'createReportPreview' | 'downloadReportExport' | 'listJobs' | 'listReportExports'
>

interface ReportExportPageProps {
  className?: string
  client: ReportExportClient
}

function jobLabel(job: CollectionJob): string {
  if ('videoUrl' in job.query) {
    const videoId = job.query.videoUrl.split('/').filter(Boolean).at(-1)
    return `指定视频 · ${videoId || job.query.videoUrl}`
  }
  return job.query.keywords.join('、')
}

export function ReportExportPage({ className, client }: ReportExportPageProps) {
  const queryClient = useQueryClient()
  const [selectedJobParam, setSelectedJobParam] = useRouteStringParam('job')
  const [selectedJobIds, setSelectedJobIds] = useState<string[]>([])
  const [includePartialAnalysis, setIncludePartialAnalysis] = useState(false)
  const [confirmEmpty, setConfirmEmpty] = useState(false)
  const [preview, setPreview] = useState<ReportPreview | null>(null)
  const [lastExport, setLastExport] = useState<ReportExport | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const jobsQuery = useQuery({
    queryFn: () => client.listJobs({ limit: 50 }),
    queryKey: ['douyin-lead', 'jobs', 'report-export']
  })
  const historyQuery = useQuery({
    queryFn: () => client.listReportExports({ limit: 20 }),
    queryKey: ['douyin-lead', 'report-exports']
  })

  const jobs = jobsQuery.data?.items ?? []

  useEffect(() => {
    if (selectedJobIds.length > 0) {
      return
    }
    if (selectedJobParam && jobs.some(job => job.id === selectedJobParam)) {
      setSelectedJobIds([selectedJobParam])
      return
    }
    const firstCompleted = jobs.find(job => job.status === 'completed')
    if (firstCompleted) {
      setSelectedJobIds([firstCompleted.id])
      setSelectedJobParam(firstCompleted.id)
    }
  }, [jobs, selectedJobIds.length, selectedJobParam, setSelectedJobParam])

  const selectedJobs = useMemo(
    () => jobs.filter(job => selectedJobIds.includes(job.id)),
    [jobs, selectedJobIds]
  )

  const previewMutation = useMutation({
    mutationFn: () =>
      client.createReportPreview({
        collectionJobIds: selectedJobIds,
        includePartialAnalysis
      }),
    onError: error => setActionError(douyinLeadErrorState(error, '预览失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: result => {
      setPreview(result)
      setLastExport(null)
    }
  })

  const exportMutation = useMutation({
    mutationFn: (input: CreateReportExportInput) => client.createReportExport(input),
    onError: error => setActionError(douyinLeadErrorState(error, '导出失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: async exportRecord => {
      setLastExport(exportRecord)
      await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'report-exports'] })
    }
  })

  const downloadMutation = useMutation({
    mutationFn: (exportId: string) => client.downloadReportExport(exportId),
    onError: error => setActionError(douyinLeadErrorState(error, '下载失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: result => {
      downloadCollectionExport({
        base64: result.base64,
        filename: result.filename,
        mimeType: result.mimeType
      })
      setLastExport(result.export)
    }
  })

  const toggleJob = (jobId: string, checked: boolean) => {
    setSelectedJobIds(current => {
      const next = checked
        ? current.includes(jobId)
          ? current
          : [...current, jobId]
        : current.filter(id => id !== jobId)
      setSelectedJobParam(next[0] || null)
      return next
    })
    setPreview(null)
  }

  const resultBanner = lastExport

  return (
    <main className={cn('min-h-0 flex-1 overflow-y-auto', className)}>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-5 sm:px-6 sm:py-6">
        <div>
          <h2 className="text-lg font-semibold">报告导出</h2>
          <p className="mt-1 text-sm text-(--ui-text-secondary)">
            先预检任务与分析状态，再导出公开证据和需求线索。页面打开不会启动采集或发送回复。
          </p>
        </div>

        {actionError ? (
          <Alert variant="destructive">
            <Codicon name="error" />
            <AlertTitle>导出操作未完成</AlertTitle>
            <AlertDescription>
              <p>{actionError}</p>
            </AlertDescription>
          </Alert>
        ) : null}

        {resultBanner ? (
          <Alert variant={resultBanner.status === 'completed' ? 'success' : 'destructive'}>
            <Codicon name={resultBanner.status === 'completed' ? 'pass' : 'error'} />
            <AlertTitle>
              {resultBanner.status === 'completed' ? '导出已完成' : '导出失败'}
            </AlertTitle>
            <AlertDescription>
              <p>
                {resultBanner.status === 'completed'
                  ? `${resultBanner.filename} · ${resultBanner.relativePath || '本地 exports'} · ${resultBanner.byteSize || 0} bytes`
                  : resultBanner.errorMessage || '导出失败'}
              </p>
              {resultBanner.status === 'completed' ? (
                <div className="mt-2 flex flex-wrap gap-2">
                  <Button
                    disabled={downloadMutation.isPending}
                    onClick={() => downloadMutation.mutate(resultBanner.id)}
                    size="xs"
                    variant="secondary"
                  >
                    打开文件
                  </Button>
                  <Button
                    disabled={exportMutation.isPending || selectedJobIds.length === 0}
                    onClick={() =>
                      exportMutation.mutate({
                        collectionJobIds: selectedJobIds,
                        confirmEmpty,
                        includePartialAnalysis
                      })
                    }
                    size="xs"
                    variant="text"
                  >
                    重新导出
                  </Button>
                  <span className="text-xs text-(--ui-text-tertiary)">
                    打开所在文件夹将通过受限 Desktop IPC 接入；当前先提供文件下载。
                  </span>
                </div>
              ) : (
                <div className="mt-2">
                  <Button
                    disabled={exportMutation.isPending || selectedJobIds.length === 0}
                    onClick={() =>
                      exportMutation.mutate({
                        collectionJobIds: selectedJobIds,
                        confirmEmpty,
                        includePartialAnalysis
                      })
                    }
                    size="xs"
                    variant="secondary"
                  >
                    重试导出
                  </Button>
                </div>
              )}
            </AlertDescription>
          </Alert>
        ) : null}

        <div className="grid gap-4 xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.4fr)_minmax(16rem,0.8fr)]">
          <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
            <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
              <h3 className="text-sm font-semibold">数据来源</h3>
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">支持单任务或多任务合并，分别展示采集与分析状态。</p>
            </div>
            {jobsQuery.isPending ? (
              <div className="grid gap-2 p-4">
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
              </div>
            ) : jobs.length === 0 ? (
              <div className="grid min-h-40 place-items-center px-4 py-8 text-center text-sm text-(--ui-text-secondary)">
                暂无任务可导出
              </div>
            ) : (
              <div className="divide-y divide-(--ui-stroke-tertiary)">
                {jobs.map(job => {
                  const checked = selectedJobIds.includes(job.id)
                  const analysis = job.latestAnalysisRun
                  return (
                    <label className="flex cursor-pointer items-start gap-3 px-4 py-3" key={job.id}>
                      <Checkbox
                        checked={checked}
                        onCheckedChange={value => toggleJob(job.id, value === true)}
                      />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-(--ui-text-primary)">{jobLabel(job)}</p>
                        <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                          采集 {job.status} · 评论 {job.counts.commentsAccepted + job.counts.commentsDuplicate} · 线索{' '}
                          {job.counts.leadsCreated}
                        </p>
                        <div className="mt-2 flex flex-wrap gap-1">
                          <Badge variant="muted">{job.status}</Badge>
                          <Badge variant={analysis?.status === 'completed' ? 'default' : 'muted'}>
                            {analysis
                              ? `${analysis.status} ${analysis.analyzedCount}/${analysis.inputCount}`
                              : '未分析'}
                          </Badge>
                        </div>
                      </div>
                    </label>
                  )
                })}
              </div>
            )}
          </section>

          <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-(--ui-stroke-tertiary) px-4 py-3">
              <div>
                <h3 className="text-sm font-semibold">导出前预览</h3>
                <p className="mt-1 text-xs text-(--ui-text-tertiary)">核对范围、工作表和完整性检查后再导出。</p>
              </div>
              <Button
                disabled={selectedJobIds.length === 0 || previewMutation.isPending}
                onClick={() => previewMutation.mutate()}
                size="xs"
                variant="secondary"
              >
                {previewMutation.isPending ? '预检中…' : '生成预览'}
              </Button>
            </div>
            {!preview ? (
              <div className="grid min-h-48 place-items-center px-4 py-10 text-center text-sm text-(--ui-text-secondary)">
                选择任务后点击“生成预览”
              </div>
            ) : (
              <div className="grid gap-4 p-4">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {[
                    ['任务', preview.counts.jobs],
                    ['作品', preview.counts.works],
                    ['评论', preview.counts.comments],
                    ['需求线索', preview.counts.leads]
                  ].map(([label, value]) => (
                    <article className="rounded-lg border border-(--ui-stroke-tertiary) p-3" key={label}>
                      <p className="text-xs text-(--ui-text-tertiary)">{label}</p>
                      <p className="mt-1 text-lg font-semibold">{value}</p>
                    </article>
                  ))}
                </div>
                <div>
                  <p className="text-xs font-medium text-(--ui-text-secondary)">工作表</p>
                  <div className="mt-2 flex flex-wrap gap-1">
                    {preview.sheetNames.map(name => (
                      <Badge key={name} variant="muted">
                        {name}
                      </Badge>
                    ))}
                  </div>
                </div>
                <div>
                  <p className="text-xs font-medium text-(--ui-text-secondary)">完整性检查</p>
                  {preview.issues.length === 0 ? (
                    <p className="mt-2 text-sm text-(--ui-text-secondary)">未发现问题，可以导出。</p>
                  ) : (
                    <ul className="mt-2 grid gap-2">
                      {preview.issues.map((issue, index) => (
                        <li
                          className={cn(
                            'rounded-md px-3 py-2 text-xs leading-5',
                            issue.level === 'error'
                              ? 'bg-destructive/10 text-destructive'
                              : 'bg-amber-500/10 text-amber-700 dark:text-amber-300'
                          )}
                          key={`${issue.code}-${issue.jobId || 'global'}-${index}`}
                        >
                          {issue.message}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                {preview.requiresPartialConfirmation ? (
                  <Alert variant="warning">
                    <Codicon name="warning" />
                    <AlertTitle>分析未完整</AlertTitle>
                    <AlertDescription>
                      <p>可等待完整分析，或勾选“导出部分分析”后继续。</p>
                    </AlertDescription>
                  </Alert>
                ) : null}
              </div>
            )}
          </section>

          <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
            <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
              <h3 className="text-sm font-semibold">Excel 设置</h3>
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">默认保留公开昵称和来源链接，不导出内部 ID 与私密字段。</p>
            </div>
            <div className="grid gap-4 p-4">
              <label className="flex items-start gap-2 text-sm">
                <Checkbox
                  checked={includePartialAnalysis}
                  onCheckedChange={value => {
                    setIncludePartialAnalysis(value === true)
                    setPreview(null)
                  }}
                />
                <span>导出部分分析（任务摘要会标记）</span>
              </label>
              <label className="flex items-start gap-2 text-sm">
                <Checkbox checked={confirmEmpty} onCheckedChange={value => setConfirmEmpty(value === true)} />
                <span>允许导出空表（需二次确认）</span>
              </label>
              <div className="rounded-md bg-(--ui-surface-secondary) px-3 py-2 text-xs leading-5 text-(--ui-text-secondary)">
                默认工作表：任务摘要、作品、评论、需求线索、字段说明。Cookie、凭据和平台内部 ID 永不进入字段清单。
              </div>
              <Button
                disabled={selectedJobIds.length === 0 || exportMutation.isPending}
                onClick={() =>
                  exportMutation.mutate({
                    collectionJobIds: selectedJobIds,
                    confirmEmpty,
                    includePartialAnalysis
                  })
                }
              >
                {exportMutation.isPending ? '正在导出…' : `导出 ${selectedJobs.length || 0} 个任务`}
              </Button>
            </div>
          </section>
        </div>

        <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
          <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
            <h3 className="text-sm font-semibold">导出历史</h3>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">仅展示友好相对位置，不暴露完整本地路径。</p>
          </div>
          {historyQuery.isPending ? (
            <div className="grid gap-2 p-4">
              <Skeleton className="h-12 w-full" />
            </div>
          ) : (historyQuery.data?.items.length || 0) === 0 ? (
            <div className="grid min-h-28 place-items-center px-4 py-8 text-sm text-(--ui-text-secondary)">
              还没有导出记录
            </div>
          ) : (
            <div className="divide-y divide-(--ui-stroke-tertiary)">
              {(historyQuery.data?.items || []).map(item => (
                <article className="flex flex-wrap items-center justify-between gap-3 px-4 py-3" key={item.id}>
                  <div>
                    <p className="text-sm font-medium">{item.filename}</p>
                    <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                      {item.relativePath || '路径不可用'} · {item.status}
                      {item.byteSize ? ` · ${item.byteSize} bytes` : ''}
                    </p>
                  </div>
                  {item.status === 'completed' ? (
                    <Button
                      disabled={downloadMutation.isPending}
                      onClick={() => downloadMutation.mutate(item.id)}
                      size="xs"
                      variant="secondary"
                    >
                      下载
                    </Button>
                  ) : (
                    <Badge variant="muted">{item.errorCode || item.status}</Badge>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </main>
  )
}

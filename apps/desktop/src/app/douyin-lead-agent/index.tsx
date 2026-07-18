import type { CollectionJob, DouyinLeadClient, DouyinLeadConfig, DouyinLeadHealth } from '@hermes/shared'
import type * as React from 'react'
import { useCallback, useEffect, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import type { SetStatusbarItemGroup } from '../shell/statusbar-controls'

import { douyinLeadClient } from './client'
import { DOUYIN_LEAD_PROFILE_ID, ensureDouyinLeadProfile } from './profile'
import { ReadinessPanel } from './readiness-panel'

export type DouyinLeadReadClient = Pick<DouyinLeadClient, 'getConfig' | 'getHealth' | 'listJobs'>

export interface LaunchDouyinLeadAgentRequest {
  cwd: string
  profileId: string
  prompt: string
}

interface DouyinLeadAgentViewProps extends React.ComponentProps<'section'> {
  client?: DouyinLeadReadClient
  cwd: string
  ensureProfile?: () => Promise<{ created: boolean; profileId: string }>
  onLaunchAgent: (request: LaunchDouyinLeadAgentRequest) => Promise<boolean>
  setStatusbarItemGroup?: SetStatusbarItemGroup
}

const AGENT_START_PROMPT =
  '请打开抖音获客工作台，先读取当前就绪状态和已有任务。只做分析和草稿，不发送回复、不启动采集，等待我确认下一步。'

const JOB_STATUS_LABEL: Record<CollectionJob['status'], string> = {
  cancelled: '已取消',
  completed: '已完成',
  draft: '草稿',
  failed: '失败',
  paused: '已暂停',
  queued: '排队中',
  running: '采集中'
}

function LicenseBanner({ config, loading }: { config: DouyinLeadConfig | null; loading: boolean }) {
  if (loading && !config) {
    return <Skeleton className="h-[4.75rem] rounded-lg" />
  }

  if (config?.commercialUseAuthorized) {
    return (
      <Alert variant="success">
        <Codicon name="verified" />
        <AlertTitle>商业授权已记录</AlertTitle>
        <AlertDescription>
          <p>授权引用：{config.commercialAuthorizationRef || '已在 Hermes 配置中记录'}</p>
        </AlertDescription>
      </Alert>
    )
  }

  const works = config?.pocLimits.works ?? 3
  const comments = config?.pocLimits.commentsPerWork ?? 20

  return (
    <Alert variant="warning">
      <Codicon name="warning" />
      <AlertTitle>当前仅限内部 POC</AlertTitle>
      <AlertDescription>
        <p>
          最多 {works} 个作品，每个作品 {comments} 条评论。未记录 MediaCrawler 商业授权前，不用于商业化批量采集。
        </p>
      </AlertDescription>
    </Alert>
  )
}

function EmptyPanel({
  className,
  description,
  icon,
  title
}: {
  className?: string
  description: string
  icon: string
  title: string
}) {
  return (
    <section
      className={cn(
        'flex min-h-44 flex-col rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4',
        className
      )}
    >
      <div className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
        <Codicon className="text-(--ui-text-tertiary)" name={icon} />
        {title}
      </div>
      <div className="grid flex-1 place-items-center py-5 text-center">
        <div>
          <p className="text-sm text-(--ui-text-secondary)">{description}</p>
          <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">
            完成前置配置后，数据会在这里按审核状态出现。
          </p>
        </div>
      </div>
    </section>
  )
}

function CollectionJobsPanel({ jobs, loading }: { jobs: CollectionJob[]; loading: boolean }) {
  return (
    <section className="flex min-h-52 flex-col rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4 lg:col-span-7">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
          <Codicon className="text-(--ui-text-tertiary)" name="search-fuzzy" />
          采集任务
        </div>
        <span className="text-xs text-(--ui-text-tertiary)">{jobs.length} 个</span>
      </div>

      {loading && jobs.length === 0 ? (
        <div className="grid flex-1 content-center gap-2 py-5">
          <Skeleton className="h-9 w-full" />
          <Skeleton className="h-9 w-full" />
        </div>
      ) : jobs.length === 0 ? (
        <div className="grid flex-1 place-items-center py-5 text-center">
          <div>
            <p className="text-sm text-(--ui-text-secondary)">还没有采集任务</p>
            <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">
              下一步将在这里配置关键词、排除词和样本上限。
            </p>
          </div>
        </div>
      ) : (
        <div className="mt-3 grid gap-2">
          {jobs.slice(0, 5).map(job => (
            <article
              className="grid gap-1 rounded-lg bg-(--ui-bg-quaternary) px-3 py-2.5 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center"
              key={job.id}
            >
              <div className="min-w-0">
                <p className="truncate text-sm text-(--ui-text-primary)">{job.query.keywords.join('、')}</p>
                <p className="mt-0.5 text-xs text-(--ui-text-tertiary)">
                  {job.counts.commentsAccepted} 条评论，{job.counts.leadsCreated} 条线索
                </p>
              </div>
              <span className="text-xs font-medium text-(--ui-text-secondary)">{JOB_STATUS_LABEL[job.status]}</span>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}

export function DouyinLeadAgentView({
  className,
  client = douyinLeadClient,
  cwd,
  ensureProfile = ensureDouyinLeadProfile,
  onLaunchAgent,
  setStatusbarItemGroup: _setStatusbarItemGroup,
  ...props
}: DouyinLeadAgentViewProps) {
  const [health, setHealth] = useState<DouyinLeadHealth | null>(null)
  const [config, setConfig] = useState<DouyinLeadConfig | null>(null)
  const [jobs, setJobs] = useState<CollectionJob[]>([])
  const [loading, setLoading] = useState(true)
  const [launching, setLaunching] = useState(false)
  const [serviceError, setServiceError] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setServiceError('')

    try {
      const [nextHealth, nextConfig, nextJobs] = await Promise.all([
        client.getHealth(),
        client.getConfig(),
        client.listJobs({ limit: 20 })
      ])

      setHealth(nextHealth)
      setConfig(nextConfig)
      setJobs(nextJobs.items)
    } catch (error) {
      setServiceError(error instanceof Error ? error.message : '抖音获客服务暂时不可用。')
    } finally {
      setLoading(false)
    }
  }, [client])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const openAgent = useCallback(async () => {
    setLaunching(true)
    setServiceError('')

    try {
      const { profileId } = await ensureProfile()
      const launched = await onLaunchAgent({ cwd, profileId, prompt: AGENT_START_PROMPT })

      if (!launched) {
        throw new Error('Hermes 未能打开抖音获客 Agent 会话。')
      }
    } catch (error) {
      setServiceError(error instanceof Error ? error.message : '打开抖音获客 Agent 失败。')
    } finally {
      setLaunching(false)
    }
  }, [cwd, ensureProfile, onLaunchAgent])

  return (
    <section
      className={cn(
        'flex h-full min-h-0 flex-col overflow-hidden bg-(--ui-chat-surface-background) text-(--ui-text-primary)',
        className
      )}
      {...props}
    >
      <header className="shrink-0 border-b border-(--ui-stroke-tertiary) px-5 py-4 sm:px-6 sm:py-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-lg font-semibold">
              <Codicon className="text-(--ui-text-tertiary)" name="comment-discussion" />
              <h1>抖音获客</h1>
            </div>
            <p className="mt-1 max-w-3xl text-sm leading-5 text-(--ui-text-secondary)">
              采集公开评论，识别真实需求，再依据知识库生成待人工审核的回复草稿。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              aria-label="刷新状态"
              disabled={loading}
              onClick={() => void refresh()}
              size="sm"
              variant="secondary"
            >
              <Codicon name="refresh" spinning={loading} />
              刷新
            </Button>
            <Button disabled={launching} onClick={() => void openAgent()} size="sm">
              <Codicon name={launching ? 'loading' : 'robot'} spinning={launching} />
              {launching ? '正在打开…' : '打开 Agent'}
            </Button>
          </div>
        </div>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 px-4 py-5 sm:px-6 sm:py-6">
          {serviceError && (
            <Alert variant="destructive">
              <Codicon name="error" />
              <AlertTitle>工作台状态加载失败</AlertTitle>
              <AlertDescription>
                <p>{serviceError}</p>
                <Button onClick={() => void refresh()} size="inline" variant="textStrong">
                  重新检查
                </Button>
              </AlertDescription>
            </Alert>
          )}

          <LicenseBanner config={config} loading={loading} />
          <ReadinessPanel config={config} health={health} loading={loading} />

          <div className="grid gap-3 lg:grid-cols-12">
            <CollectionJobsPanel jobs={jobs} loading={loading} />
            <EmptyPanel className="lg:col-span-5" description="还没有候选线索" icon="filter-filled" title="需求线索" />
            <EmptyPanel className="lg:col-span-5" description="尚未附加直播间" icon="radio-tower" title="直播监听" />
            <EmptyPanel
              className="lg:col-span-7"
              description="没有待审核回复"
              icon="comment-draft"
              title="回复审核队列"
            />
          </div>
        </div>
      </main>
    </section>
  )
}

export { DOUYIN_LEAD_PROFILE_ID }

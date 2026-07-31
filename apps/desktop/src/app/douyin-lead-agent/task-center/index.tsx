import { type CreateCollectionJobInput, type DouyinLeadClient, type DouyinLeadHealth } from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Skeleton } from '@/components/ui/skeleton'

import { douyinLeadErrorState } from '../client'
import { CollectionResults, downloadCollectionExport } from '../collection-results'
import { type JobCommand, JobsTable } from '../jobs-table'
import { ensureDouyinLeadProfile } from '../profile'
import { ReadinessPanel } from '../readiness-panel'
import { TaskBuilder } from '../task-builder'
import { useRouteStringParam } from '../../hooks/use-route-string-param'

import { IdentityOverview, LicenseBanner, TaskStatusSummary } from './status-overview'

export type TaskCenterClient = Pick<
  DouyinLeadClient,
  | 'analyzeJob'
  | 'cancelJob'
  | 'createJob'
  | 'enqueueLeadProfileLookup'
  | 'exportJobResults'
  | 'getConfig'
  | 'getHealth'
  | 'getJob'
  | 'listJobResults'
  | 'listJobs'
  | 'listResearchProjects'
  | 'openCollectorLogin'
  | 'pauseJob'
  | 'prepareCommentDirectMessageAction'
  | 'prepareCommentDirectMessageBatch'
  | 'approveDirectMessageAction'
  | 'restartCollectorService'
  | 'startCollectorService'
  | 'startJob'
  | 'stopCollectorService'
  | 'updateLeadStatus'
>

interface TaskCenterProps {
  client: TaskCenterClient
  cwd: string
  ensureProfile?: () => Promise<{ created: boolean; profileId: string }>
  onLaunchAgent: (request: {
    cwd: string
    keepSessionActive?: boolean
    presentation?: 'current' | 'window'
    preserveWorkspace?: boolean
    profileId: string
    prompt: string
  }) => Promise<boolean>
}

interface WorkspaceActionError {
  code: string | null
  message: string
}

const QUERY_KEYS = {
  config: ['douyin-lead', 'config'] as const,
  health: ['douyin-lead', 'health'] as const,
  jobs: ['douyin-lead', 'jobs'] as const,
  profile: ['douyin-lead', 'profile'] as const,
  researchProjects: ['douyin-lead', 'research-projects'] as const
}

const AGENT_START_PROMPT =
  '请先调用 skill_view 加载 douyin-lead:douyin-lead-analysis，再读取抖音获客工作台当前就绪状态和已有任务。只做分析和草稿，不发送回复、不启动采集，等待我确认下一步。'

const OPERATOR_BROWSER_PROMPT =
  '请打开 Hermes 内置浏览器访问 https://www.douyin.com/，仅用于我手动扫码登录和检查登录状态。不要采集，不要点击发布、发送、关注、点赞或其他外部写操作，打开后等待我确认。'

function resolveActionError(error: unknown): WorkspaceActionError {
  return douyinLeadErrorState(error, '抖音需求研究服务暂时不可用。')
}

export function resolveHealthRefetchInterval(health: DouyinLeadHealth | undefined): number | false {
  if (['starting', 'running', 'stopping'].includes(health?.collectorService.crawlerState ?? '')) {
    return 1_000
  }

  if (health?.checks.operatorBrowser.state !== 'ready') {
    return 2_000
  }

  return 10_000
}

export function TaskCenter({ client, cwd, ensureProfile = ensureDouyinLeadProfile, onLaunchAgent }: TaskCenterProps) {
  const queryClient = useQueryClient()
  const [launching, setLaunching] = useState<null | 'agent' | 'operator'>(null)
  const [actionError, setActionError] = useState<WorkspaceActionError | null>(null)
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)
  const [researchProjectId] = useRouteStringParam('researchProject')

  const profileQuery = useQuery({
    queryFn: () => ensureProfile(),
    queryKey: QUERY_KEYS.profile,
    staleTime: Number.POSITIVE_INFINITY
  })

  const workspaceReady = profileQuery.isSuccess

  const healthQuery = useQuery({
    enabled: workspaceReady,
    queryFn: () => client.getHealth(),
    queryKey: QUERY_KEYS.health,
    refetchInterval: query => resolveHealthRefetchInterval(query.state.data)
  })

  const configQuery = useQuery({
    enabled: workspaceReady,
    queryFn: () => client.getConfig(),
    queryKey: QUERY_KEYS.config
  })

  const jobsQuery = useQuery({
    enabled: workspaceReady,
    queryFn: () => client.listJobs({ limit: 20 }),
    queryKey: QUERY_KEYS.jobs,
    refetchInterval: query =>
      (query.state.data?.items ?? []).some(job => ['queued', 'running'].includes(job.status)) ? 3_000 : false
  })

  const researchProjectsQuery = useQuery({
    enabled: workspaceReady,
    queryFn: () => client.listResearchProjects(),
    queryKey: QUERY_KEYS.researchProjects,
    staleTime: 30_000
  })

  const selectedResearchProject =
    researchProjectsQuery.data?.items.find(project => project.id === researchProjectId) ?? null

  const invalidateTaskCenter = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.health }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.jobs })
    ])
  }

  const createJobMutation = useMutation({
    mutationFn: (input: CreateCollectionJobInput) => client.createJob(input),
    onError: error => setActionError(resolveActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: invalidateTaskCenter
  })

  const collectorServiceMutation = useMutation({
    mutationFn: (command: 'restart' | 'start' | 'stop') => {
      if (command === 'restart') {
        return client.restartCollectorService()
      }

      return command === 'start' ? client.startCollectorService() : client.stopCollectorService()
    },
    onError: error => setActionError(resolveActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.health })
  })

  const collectorLoginMutation = useMutation({
    mutationFn: () => client.openCollectorLogin(),
    onError: error => setActionError(resolveActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.health })
  })

  const jobCommandMutation = useMutation({
    mutationFn: ({ command, jobId }: { command: JobCommand; jobId: string }) => {
      if (command === 'start') {
        return client.startJob(jobId)
      }

      return command === 'pause' ? client.pauseJob(jobId) : client.cancelJob(jobId)
    },
    onError: error => setActionError(resolveActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: invalidateTaskCenter
  })

  const exportJobMutation = useMutation({
    mutationFn: (jobId: string) => client.exportJobResults(jobId),
    onError: error => setActionError(resolveActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: downloadCollectionExport
  })

  const refresh = async () => {
    setActionError(null)

    if (!profileQuery.data && !(await profileQuery.refetch()).data) {
      return
    }
    await Promise.all([healthQuery.refetch(), configQuery.refetch(), jobsQuery.refetch(), researchProjectsQuery.refetch()])
  }

  const launchAgent = async (kind: 'agent' | 'operator', prompt: string, presentation?: 'current' | 'window') => {
    setLaunching(kind)
    setActionError(null)

    try {
      const profile = profileQuery.data ?? (await profileQuery.refetch()).data

      if (!profile) {
        throw new Error('Hermes 未能初始化抖音获客 Agent profile。')
      }

      const launched = await onLaunchAgent({
        cwd,
        ...(presentation ? { presentation } : {}),
        ...(kind === 'operator' ? { preserveWorkspace: true } : {}),
        profileId: profile.profileId,
        prompt
      })

      if (!launched) {
        throw new Error('Hermes 未能打开抖音获客 Agent 会话。')
      }
    } catch (error) {
      setActionError(resolveActionError(error))
    } finally {
      setLaunching(null)
    }
  }

  const startCommentProfileLookup = async (leadId: string) => {
    const lookup = await client.enqueueLeadProfileLookup(leadId)
    const profile = profileQuery.data ?? (await profileQuery.refetch()).data

    if (!profile) {
      throw new Error('Hermes 未能初始化抖音获客 Agent profile。')
    }

    const prompt = [
      '请调用 skill_view 加载 douyin-native-profile-id-handoff，并处理唯一指定的公开资料核对任务。',
      `lookup_id: ${lookup.id}`,
      `lead_id: ${leadId}`,
      `source_url: ${lookup.sourceUrl}`,
      '先用 douyin_lead_get_profile_lookup 重新读取 lookup，再用 douyin_lead_get_lead 读取对应评论证据。',
      '这是任务中心的公开视频评论线索；lookup 的 room_url/source_url 表示来源视频，不是直播间。',
      '只读定位这条公开评论并进入对应公开主页，核对页面可见的抖音号后写回 lookup。',
      '遇到评论找不到、重名、登录墙、验证码或风控，必须记录 ambiguous/not_found/blocked/failed 并停止；不要关注、点赞、私信或发送任何内容。'
    ].join('\n')
    const launched = await onLaunchAgent({
      cwd,
      presentation: 'window',
      profileId: profile.profileId,
      prompt
    })

    if (!launched) {
      throw new Error('资料核对任务已入队，但未能打开核对 Agent。')
    }
    return lookup
  }

  const startCommentDirectMessage = async (leadId: string, messageText: string) => {
    const profile = profileQuery.data ?? (await profileQuery.refetch()).data

    if (!profile) {
      throw new Error('Hermes 未能初始化抖音获客 Agent profile，尚未创建私信审批。')
    }
    const operatorBrowser = (await client.getHealth()).checks.operatorBrowser

    if (operatorBrowser.state !== 'ready') {
      throw new Error(`${operatorBrowser.message} 尚未创建私信审批。`)
    }
    const prepared = await client.prepareCommentDirectMessageAction(leadId, { messageText })
    const approved = await client.approveDirectMessageAction(prepared.id, {
      expiresInSeconds: 300
    })

    const prompt = [
      '请先调用 skill_view 加载 douyin-approved-template-dm，再加载 douyin-lead:douyin-dm-lead-recommendation，并处理唯一指定的私信动作。',
      `action_id: ${approved.id}`,
      '所有目标主页、抖音号和私信正文都必须通过插件工具按 action_id 重新读取，不得使用提示词中的其他信息替代。',
      '只使用当前运行会话绑定的 Hermes Desktop 内置浏览器；使用 browser_navigate、browser_snapshot 和语义 browser_action，禁止调用 Chrome DevTools MCP 或外部 Chrome。',
      '打开动作绑定的目标用户主页，核对主页链接和页面可见抖音号完全一致后，再领取唯一一次发送许可。',
      '只发送已批准的原文，不得改写、追加或发送第二条。遇到目标不一致、审批过期、验证码、风控或结果不确定，记录结果并停止；不得重发。'
    ].join('\n')
    const launched = await onLaunchAgent({
      cwd,
      keepSessionActive: true,
      profileId: profile.profileId,
      prompt
    })

    if (!launched) {
      throw new Error('私信动作已批准，但未能打开执行 Agent；请在审批有效期内从动作记录恢复执行。')
    }
    return approved
  }

  const startCommentDirectMessageBatch = async (jobId: string, messageText: string) => {
    const profile = profileQuery.data ?? (await profileQuery.refetch()).data

    if (!profile) {
      throw new Error('Hermes 未能初始化抖音获客 Agent profile，尚未创建批量私信审批。')
    }
    const operatorBrowser = (await client.getHealth()).checks.operatorBrowser

    if (operatorBrowser.state !== 'ready') {
      throw new Error(`${operatorBrowser.message} 尚未创建批量私信审批。`)
    }
    const result = await client.prepareCommentDirectMessageBatch(jobId, {
      expiresInSeconds: 900,
      messageText
    })
    if (result.actions.length === 0) {
      return result
    }

    const prompt = [
      '请先调用 skill_view 加载 douyin-approved-template-dm，再加载 douyin-lead:douyin-dm-lead-batch，并按顺序处理这一组已批准私信动作。',
      `action_ids: ${JSON.stringify(result.actions.map(action => action.id))}`,
      '提示词只提供动作 ID；所有目标主页、抖音号和统一私信正文必须通过插件工具逐个重新读取。',
      '只使用当前运行会话绑定的 Hermes Desktop 内置浏览器；使用 browser_navigate、browser_snapshot 和语义 browser_action，禁止调用 Chrome DevTools MCP 或外部 Chrome。',
      '每位用户只允许领取一次发送许可。目标不一致时记录并跳过；遇到登录墙、验证码、平台风控或浏览器断开时停止整批，不得重发。'
    ].join('\n')
    const launched = await onLaunchAgent({
      cwd,
      keepSessionActive: true,
      profileId: profile.profileId,
      prompt
    })
    if (!launched) {
      throw new Error('批量私信动作已批准，但未能打开执行 Agent；请在审批有效期内恢复。')
    }
    return result
  }

  const queryError = profileQuery.error || healthQuery.error || configQuery.error || jobsQuery.error
  const serviceError = actionError?.message || (queryError ? resolveActionError(queryError).message : '')
  const collectorBrowserBusy = actionError?.code === 'COLLECTOR_BROWSER_BUSY'
  const collectorOrphaned =
    healthQuery.data?.collectorService.ownership === 'external' &&
    healthQuery.data.collectorService.message.includes('上一 Hermes 进程留下')
  const readinessLoading =
    profileQuery.isPending || (workspaceReady && (healthQuery.isPending || configQuery.isPending))

  const refreshing = profileQuery.isFetching || healthQuery.isFetching || configQuery.isFetching || jobsQuery.isFetching

  const jobs = jobsQuery.data?.items ?? []
  const selectedJob = jobs.find(job => job.id === selectedJobId) ?? null

  return (
    <main className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 px-4 py-5 sm:px-6 sm:py-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">任务中心</h2>
            <p className="mt-1 text-sm text-(--ui-text-secondary)">
              查看真实运行状态，创建并手动启动受限的只读采集任务。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              aria-label="刷新状态"
              disabled={refreshing}
              onClick={() => void refresh()}
              size="sm"
              variant="secondary"
            >
              <Codicon name="refresh" spinning={refreshing} />
              刷新
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button aria-label="采集服务控制" size="sm" variant="secondary">
                  <Codicon name="server-process" />
                  采集服务
                  <Codicon name="chevron-down" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-40">
                <DropdownMenuItem
                  disabled={collectorServiceMutation.isPending || !configQuery.data?.collectorConfigured}
                  onSelect={() => collectorServiceMutation.mutate('start')}
                >
                  启动服务
                </DropdownMenuItem>
                <DropdownMenuItem
                  disabled={
                    collectorServiceMutation.isPending ||
                    !configQuery.data?.collectorConfigured ||
                    healthQuery.data?.collectorService.ownership === 'external'
                  }
                  onSelect={() => collectorServiceMutation.mutate('restart')}
                >
                  重启服务
                </DropdownMenuItem>
                <DropdownMenuItem
                  disabled={
                    collectorServiceMutation.isPending ||
                    (healthQuery.data?.collectorService.ownership !== 'owned' && !collectorOrphaned)
                  }
                  onSelect={() => collectorServiceMutation.mutate('stop')}
                  variant="destructive"
                >
                  {collectorOrphaned ? '清理残留服务' : '停止服务'}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <Button
              disabled={launching !== null}
              onClick={() => void launchAgent('agent', AGENT_START_PROMPT)}
              size="sm"
            >
              <Codicon name={launching === 'agent' ? 'loading' : 'robot'} spinning={launching === 'agent'} />
              {launching === 'agent' ? '正在打开…' : '打开 Agent'}
            </Button>
          </div>
        </div>

        {serviceError && (
          <Alert variant="destructive">
            <Codicon name="error" />
            <AlertTitle>
              {collectorBrowserBusy ? '请先退出采集登录浏览器' : actionError ? '操作未完成' : '工作台数据加载失败'}
            </AlertTitle>
            <AlertDescription>
              <p>
                {collectorBrowserBusy
                  ? '登录已经保存。请完全退出 Google Chrome for Testing 后，再点击“我已退出，重新检查”；只关闭标签页不够。'
                  : serviceError}
              </p>
              <Button onClick={() => void refresh()} size="inline" variant="textStrong">
                {collectorBrowserBusy ? '我已退出，重新检查' : '重新检查'}
              </Button>
            </AlertDescription>
          </Alert>
        )}

        {collectorOrphaned && !serviceError ? (
          <Alert variant="warning">
            <Codicon name="warning" />
            <AlertTitle>检测到上次退出后残留的采集服务</AlertTitle>
            <AlertDescription>
              <p>当前没有采集任务运行时，可以安全停止这一个由上一 Hermes 启动且已登记的 MediaCrawler 进程。</p>
              <Button
                disabled={collectorServiceMutation.isPending}
                onClick={() => collectorServiceMutation.mutate('stop')}
                size="inline"
                variant="textStrong"
              >
                {collectorServiceMutation.isPending ? '正在清理…' : '清理残留服务'}
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}

        <TaskStatusSummary health={healthQuery.data ?? null} jobs={jobs} />
        <LicenseBanner config={configQuery.data ?? null} loading={configQuery.isPending} />
        <IdentityOverview
          collectorBusy={collectorServiceMutation.isPending}
          collectorConfigured={configQuery.data?.collectorConfigured === true}
          collectorStatus={healthQuery.data?.collectorService ?? null}
          health={healthQuery.data ?? null}
          loginBusy={collectorLoginMutation.isPending}
          onOpenCollectorLogin={() => collectorLoginMutation.mutate()}
          // Keep the operator browser in this Desktop session. A secondary
          // chat window resumes the stored session with a new runtime id, so
          // the workspace health check would query one session while the
          // browser rail answers another.
          onOpenOperatorBrowser={() => void launchAgent('operator', OPERATOR_BROWSER_PROMPT)}
          onStartCollector={() => collectorServiceMutation.mutate('start')}
          operatorBusy={launching === 'operator'}
        />
        <ReadinessPanel
          config={configQuery.data ?? null}
          health={healthQuery.data ?? null}
          loading={readinessLoading}
        />

        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.85fr)_minmax(20rem,1fr)]">
          <JobsTable
            busyJobId={jobCommandMutation.isPending ? (jobCommandMutation.variables?.jobId ?? null) : null}
            exportingJobId={exportJobMutation.isPending ? (exportJobMutation.variables ?? null) : null}
            jobs={jobs}
            loading={jobsQuery.isPending}
            onCommand={(job, command) => {
              if (!jobCommandMutation.isPending) {
                jobCommandMutation.mutate({ command, jobId: job.id })
              }
            }}
            onExport={job => {
              if (!exportJobMutation.isPending) {
                exportJobMutation.mutate(job.id)
              }
            }}
            onViewResults={job => setSelectedJobId(current => (current === job.id ? null : job.id))}
            selectedJobId={selectedJobId}
          />
          {configQuery.data ? (
            <TaskBuilder
              config={configQuery.data}
              onCreate={input => createJobMutation.mutateAsync(input)}
              pending={createJobMutation.isPending}
              researchProject={selectedResearchProject}
            />
          ) : (
            <Skeleton className="h-80 rounded-xl" />
          )}
        </div>

        {selectedJob && (
          <CollectionResults
            client={client}
            job={selectedJob}
            onClose={() => setSelectedJobId(null)}
            onStartDirectMessage={startCommentDirectMessage}
            onStartDirectMessageBatch={startCommentDirectMessageBatch}
            onStartProfileLookup={startCommentProfileLookup}
          />
        )}
      </div>
    </main>
  )
}

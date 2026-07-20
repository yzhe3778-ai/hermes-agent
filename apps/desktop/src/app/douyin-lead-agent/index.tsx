import {
  type CollectorServiceStatus,
  type CreateCollectionJobInput,
  type DouyinLeadClient,
  type DouyinLeadConfig,
  type DouyinLeadHealth,
  type ReadinessCheck
} from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type * as React from 'react'
import { useCallback, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import type { SetStatusbarItemGroup } from '../shell/statusbar-controls'

import { douyinLeadClient, douyinLeadErrorState } from './client'
import { CollectionResults, downloadCollectionExport } from './collection-results'
import { type JobCommand, JobsTable } from './jobs-table'
import { LeadTable } from './lead-table'
import { LiveMonitor } from './live-monitor'
import { DOUYIN_LEAD_PROFILE_ID, ensureDouyinLeadProfile } from './profile'
import { ReadinessPanel } from './readiness-panel'
import { ReplyReview } from './reply-review'
import { TaskBuilder } from './task-builder'

export type DouyinLeadWorkspaceClient = Pick<
  DouyinLeadClient,
  | 'approveDraft'
  | 'cancelJob'
  | 'createJob'
  | 'createLiveSession'
  | 'getConfig'
  | 'getHealth'
  | 'getLead'
  | 'getReplyAction'
  | 'exportJobResults'
  | 'listJobResults'
  | 'listJobs'
  | 'listLeads'
  | 'listLiveEvents'
  | 'listReplyActions'
  | 'openCollectorLogin'
  | 'pauseJob'
  | 'prepareReplyAction'
  | 'rejectDraft'
  | 'requestReplyApproval'
  | 'reviseDraft'
  | 'startJob'
  | 'startCollectorService'
  | 'stopLiveSession'
  | 'stopCollectorService'
  | 'restartCollectorService'
  | 'executeReplyAction'
  | 'verifyReplyAction'
>

type DraftReviewCommand =
  | { draftId: string; kind: 'approve' | 'reject' }
  | { draftId: string; kind: 'revise'; text: string }

type ReplyActionCommand =
  | { draftId: string; kind: 'prepare' }
  | { actionId: string; kind: 'approve' | 'execute' | 'verify' }

interface WorkspaceActionError {
  code: string | null
  message: string
}

export interface LaunchDouyinLeadAgentRequest {
  cwd: string
  presentation?: 'current' | 'window'
  profileId: string
  prompt: string
}

interface DouyinLeadAgentViewProps extends React.ComponentProps<'section'> {
  client?: DouyinLeadWorkspaceClient
  cwd: string
  ensureProfile?: () => Promise<{ created: boolean; profileId: string }>
  onLaunchAgent: (request: LaunchDouyinLeadAgentRequest) => Promise<boolean>
  setStatusbarItemGroup?: SetStatusbarItemGroup
}

const QUERY_KEYS = {
  config: ['douyin-lead', 'config'] as const,
  health: ['douyin-lead', 'health'] as const,
  jobs: ['douyin-lead', 'jobs'] as const,
  leads: ['douyin-lead', 'leads'] as const,
  profile: ['douyin-lead', 'profile'] as const,
  replyActions: ['douyin-lead', 'reply-actions'] as const
}

const AGENT_START_PROMPT =
  '请先调用 skill_view 加载 douyin-lead:douyin-lead-analysis，再读取抖音获客工作台当前就绪状态和已有任务。只做分析和草稿，不发送回复、不启动采集，等待我确认下一步。'

const OPERATOR_BROWSER_PROMPT =
  '请打开 Hermes 内置浏览器访问 https://www.douyin.com/，仅用于我手动扫码登录和检查登录状态。不要采集，不要点击发布、发送、关注、点赞或其他外部写操作，打开后等待我确认。'

const COLLECTOR_LOGIN_DATE_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric'
})

function errorMessage(error: unknown): string {
  return douyinLeadErrorState(error, '抖音获客服务暂时不可用。').message
}

function workspaceActionError(error: unknown): WorkspaceActionError {
  return douyinLeadErrorState(error, '抖音获客服务暂时不可用。')
}

function serviceErrorTitle(collectorBrowserBusy: boolean, actionError: WorkspaceActionError | null): string {
  if (collectorBrowserBusy) {
    return '请先退出采集登录浏览器'
  }

  return actionError ? '操作未完成' : '工作台数据加载失败'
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

function collectorStateLabel(status: CollectorServiceStatus | null): string {
  if (!status) {
    return '检查中'
  }

  if (status.serviceState === 'ready') {
    return '服务已就绪'
  }

  if (status.serviceState === 'running') {
    return '正在采集'
  }

  if (status.serviceState === 'starting') {
    return '正在启动'
  }

  if (status.serviceState === 'stopping') {
    return '正在停止'
  }

  if (status.serviceState === 'error') {
    return '服务异常'
  }

  return '服务未启动'
}

function collectorLoginLabel(status: CollectorServiceStatus | null): string {
  if (status?.loginState === 'verified_by_run') {
    return '登录可用（已验证）'
  }

  if (status?.loginState === 'saved') {
    return '登录已保存'
  }

  if (status?.loginState === 'awaiting_user') {
    return '待扫码确认'
  }

  if (status?.loginState === 'error') {
    return '登录需检查'
  }

  return '尚未打开'
}

function collectorLoginExpiryLabel(expiresAt: string | null | undefined): string | null {
  if (!expiresAt) {
    return null
  }

  const value = new Date(expiresAt)

  if (Number.isNaN(value.getTime())) {
    return null
  }

  return COLLECTOR_LOGIN_DATE_FORMATTER.format(value)
}

function collectorStateVariant(
  status: CollectorServiceStatus | null,
  collectorIdle: boolean
): 'default' | 'destructive' | 'warn' {
  if (status?.serviceState === 'error') {
    return 'destructive'
  }

  return collectorIdle ? 'default' : 'warn'
}

function operatorBrowserLabel(check: ReadinessCheck | null): string {
  if (check?.state === 'ready') {
    return '操作浏览器已连接'
  }

  if (check?.code === 'OPERATOR_BROWSER_LOGIN_REQUIRED') {
    return '等待扫码登录'
  }

  if (check?.code === 'OPERATOR_BROWSER_NOT_DOUYIN') {
    return '请打开抖音'
  }

  if (check?.code === 'OPERATOR_BROWSER_CHECK_INCOMPLETE') {
    return '正在检查登录'
  }

  return '操作浏览器未连接'
}

function ModeOverview({
  collectorBusy,
  collectorConfigured,
  collectorStatus,
  health,
  loginBusy,
  operatorBusy,
  onOpenCollectorLogin,
  onOpenOperatorBrowser,
  onStartCollector
}: {
  collectorBusy: boolean
  collectorConfigured: boolean
  collectorStatus: CollectorServiceStatus | null
  health: DouyinLeadHealth | null
  loginBusy: boolean
  operatorBusy: boolean
  onOpenCollectorLogin: () => void
  onOpenOperatorBrowser: () => void
  onStartCollector: () => void
}) {
  const collectorIdle = collectorStatus?.serviceState === 'ready' && collectorStatus.crawlerState === 'idle'
  const loginExpiresOn = collectorLoginExpiryLabel(collectorStatus?.loginExpiresAt)

  const collectorNeedsStart =
    !collectorStatus || ['stopped', 'error'].includes(collectorStatus.serviceState)

  const operatorCheck = health?.checks.operatorBrowser ?? null
  const operatorReady = operatorCheck?.state === 'ready'

  return (
    <section aria-label="抖音获客两种工作模式" className="grid gap-3 lg:grid-cols-2">
      <article className="grid gap-4 rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-(--ui-control-active-background) text-(--ui-text-secondary)">
              <Codicon name="database" />
            </span>
            <div>
              <h2 className="text-sm font-semibold">批量线索采集</h2>
              <p className="mt-1 text-xs leading-5 text-(--ui-text-secondary)">
                MediaCrawler 按关键词批量读取公开作品和评论，适合先找需求、再做筛选。
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <Badge variant={collectorStateVariant(collectorStatus, collectorIdle)}>
              {collectorStateLabel(collectorStatus)}
            </Badge>
            {collectorStatus?.ownership === 'external' && <Badge variant="muted">外部运行</Badge>}
          </div>
        </div>
        <div className="grid gap-1 rounded-lg bg-(--ui-bg-quaternary) px-3 py-2.5 text-xs text-(--ui-text-secondary)">
          <div className="flex items-center justify-between gap-3">
            <span>采集进程</span>
            <span>{collectorIdle ? '当前空闲' : collectorStatus?.message || '正在检查服务状态'}</span>
          </div>
          <div className="flex items-center justify-between gap-3">
            <span>独立登录态</span>
            <span>{collectorLoginLabel(collectorStatus)}</span>
          </div>
          {collectorStatus?.loginMessage && (
            <p className="border-t border-(--ui-stroke-tertiary) pt-2 leading-5">
              {collectorStatus.loginMessage}
              {loginExpiresOn ? ` 当前凭据有效期参考：${loginExpiresOn}。` : ''}
            </p>
          )}
        </div>
        {collectorStatus?.loginBrowserOpen && (
          <div
            className="grid gap-1 rounded-lg border border-primary/30 bg-[color-mix(in_srgb,var(--dt-card)_96%,var(--dt-primary)_4%)] px-3 py-2.5 text-xs leading-5 text-(--ui-text-secondary)"
            role="status"
          >
            <strong className="text-(--ui-text-primary)">下一步：完全退出 Google Chrome for Testing</strong>
            <span>只关闭标签页不够；登录态会保留。完全退出浏览器后，再点击“开始采集”。</span>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          {collectorNeedsStart && (
            <Button
              disabled={!collectorConfigured || collectorBusy}
              onClick={onStartCollector}
              size="sm"
              variant="secondary"
            >
              <Codicon name={collectorBusy ? 'loading' : 'debug-start'} spinning={collectorBusy} />
              启动采集服务
            </Button>
          )}
          <Button
            disabled={!collectorConfigured || loginBusy || collectorStatus?.crawlerState === 'running'}
            onClick={onOpenCollectorLogin}
            size="sm"
          >
            <Codicon name={loginBusy ? 'loading' : 'device-camera'} spinning={loginBusy} />
            {collectorStatus?.loginState === 'not_opened' || collectorStatus?.loginState === 'error'
              ? '扫码登录并保存'
              : '检查或更换登录'}
          </Button>
          <p className="basis-full text-xs text-(--ui-text-tertiary)">
            登录只需完成一次，以后会自动复用；如果登录窗口仍打开，需要先完全退出该浏览器，不能只关闭标签页。
          </p>
          <p className="basis-full text-xs text-(--ui-text-tertiary)">
            本页不依赖“企业获客”的 Docker 服务；MediaCrawler 会由 Hermes 按需启动并连接本机采集端口。
          </p>
        </div>
      </article>

      <article className="grid gap-4 rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-(--ui-control-active-background) text-(--ui-text-secondary)">
              <Codicon name="globe" />
            </span>
            <div>
              <h2 className="text-sm font-semibold">实时互动与回复</h2>
              <p className="mt-1 text-xs leading-5 text-(--ui-text-secondary)">
                Hermes 内置浏览器监听直播评论、核对目标，并只执行经过人工批准的一次回复。
              </p>
            </div>
          </div>
          <Badge variant={operatorReady ? 'default' : 'warn'}>{operatorBrowserLabel(operatorCheck)}</Badge>
        </div>
        <div className="grid gap-1 rounded-lg bg-(--ui-bg-quaternary) px-3 py-2.5 text-xs text-(--ui-text-secondary)">
          <div className="flex items-center justify-between gap-3">
            <span>浏览器身份</span>
            <span>Hermes 专用持久化 profile</span>
          </div>
          <div className="flex items-center justify-between gap-3">
            <span>外部操作</span>
            <span>草稿审核后逐次批准</span>
          </div>
        </div>
        {!operatorReady && (
          <div
            className="grid gap-1 rounded-lg border border-primary/30 bg-[color-mix(in_srgb,var(--dt-card)_96%,var(--dt-primary)_4%)] px-3 py-2.5 text-xs leading-5 text-(--ui-text-secondary)"
            role="status"
          >
            <strong className="text-(--ui-text-primary)">下一步：打开操作浏览器并停留在抖音页面</strong>
            <span>{operatorCheck?.message || '登录一次后，Hermes 会继续复用同一份持久化登录态。'}</span>
          </div>
        )}
        <Button className="justify-self-start" disabled={operatorBusy} onClick={onOpenOperatorBrowser} size="sm">
          <Codicon name={operatorBusy ? 'loading' : 'browser'} spinning={operatorBusy} />
          {operatorReady ? '查看操作浏览器' : '打开操作浏览器'}
        </Button>
      </article>
    </section>
  )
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

export function DouyinLeadAgentView({
  className,
  client = douyinLeadClient,
  cwd,
  ensureProfile = ensureDouyinLeadProfile,
  onLaunchAgent,
  setStatusbarItemGroup: _setStatusbarItemGroup,
  ...props
}: DouyinLeadAgentViewProps) {
  const queryClient = useQueryClient()

  const refreshHealthAfterMonitorError = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.health })
  }, [queryClient])

  const [launching, setLaunching] = useState<null | 'agent' | 'operator'>(null)
  const [actionError, setActionError] = useState<WorkspaceActionError | null>(null)
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)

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
    refetchInterval: query => {
      const jobs = query.state.data?.items ?? []

      return jobs.some(job => ['queued', 'running'].includes(job.status)) ? 3_000 : false
    }
  })

  const leadsQuery = useQuery({
    enabled: workspaceReady,
    queryFn: async () => {
      const page = await client.listLeads({ limit: 50 })

      return Promise.all(page.items.map(lead => client.getLead(lead.id)))
    },
    queryKey: QUERY_KEYS.leads
  })

  const replyActionsQuery = useQuery({
    enabled: workspaceReady,
    queryFn: async () => {
      const page = await client.listReplyActions({ limit: 50 })

      return Promise.all(page.items.map(action => client.getReplyAction(action.actionId)))
    },
    queryKey: QUERY_KEYS.replyActions,
    refetchInterval: query => {
      const actions = query.state.data ?? []

      return actions.some(({ action }) => ['target_verified', 'dispatched'].includes(action.status)) ? 2_000 : false
    }
  })

  const invalidateWorkspace = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.health }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.jobs }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.leads }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.replyActions })
    ])
  }

  const createJobMutation = useMutation({
    mutationFn: (input: CreateCollectionJobInput) => client.createJob(input),
    onError: error => setActionError(workspaceActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: invalidateWorkspace
  })

  const collectorServiceMutation = useMutation({
    mutationFn: (command: 'restart' | 'start' | 'stop') => {
      if (command === 'restart') {
        return client.restartCollectorService()
      }

      return command === 'start' ? client.startCollectorService() : client.stopCollectorService()
    },
    onError: error => setActionError(workspaceActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: QUERY_KEYS.health })
    }
  })

  const collectorLoginMutation = useMutation({
    mutationFn: () => client.openCollectorLogin(),
    onError: error => setActionError(workspaceActionError(error)),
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
    onError: error => setActionError(workspaceActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: invalidateWorkspace
  })

  const exportJobMutation = useMutation({
    mutationFn: (jobId: string) => client.exportJobResults(jobId),
    onError: error => setActionError(workspaceActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: downloadCollectionExport
  })

  const draftReviewMutation = useMutation({
    mutationFn: (command: DraftReviewCommand) => {
      if (command.kind === 'revise') {
        return client.reviseDraft(command.draftId, { text: command.text })
      }

      if (command.kind === 'approve') {
        return client.approveDraft(command.draftId)
      }

      return client.rejectDraft(command.draftId)
    },
    onError: error => setActionError(workspaceActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.leads })
  })

  const replyActionMutation = useMutation({
    mutationFn: async (command: ReplyActionCommand) => {
      if (command.kind === 'prepare') {
        await client.prepareReplyAction(command.draftId)

        return
      }

      if (command.kind === 'approve') {
        await client.requestReplyApproval(command.actionId, { expiresInSeconds: 300 })

        return
      }

      if (command.kind === 'execute') {
        await client.executeReplyAction(command.actionId)

        return
      }

      await client.verifyReplyAction(command.actionId)
    },
    onError: error => setActionError(workspaceActionError(error)),
    onMutate: () => setActionError(null),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: QUERY_KEYS.health }),
        queryClient.invalidateQueries({ queryKey: QUERY_KEYS.replyActions })
      ])
    }
  })

  const refresh = async () => {
    setActionError(null)

    if (!profileQuery.data) {
      const profile = await profileQuery.refetch()

      if (!profile.data) {
        return
      }
    }

    await Promise.all([
      healthQuery.refetch(),
      configQuery.refetch(),
      jobsQuery.refetch(),
      leadsQuery.refetch(),
      replyActionsQuery.refetch()
    ])
  }

  const launchAgent = async (
    kind: 'agent' | 'operator',
    prompt: string,
    presentation: LaunchDouyinLeadAgentRequest['presentation'] = 'current'
  ) => {
    setLaunching(kind)
    setActionError(null)

    try {
      const profile = profileQuery.data ?? (await profileQuery.refetch()).data

      if (!profile) {
        throw new Error('Hermes 未能初始化抖音获客 Agent profile。')
      }

      const { profileId } = profile

      const launched = await onLaunchAgent({
        cwd,
        ...(presentation === 'window' ? { presentation } : {}),
        profileId,
        prompt
      })

      if (!launched) {
        throw new Error('Hermes 未能打开抖音获客 Agent 会话。')
      }
    } catch (error) {
      setActionError(workspaceActionError(error))
    } finally {
      setLaunching(null)
    }
  }

  const openAgent = () => launchAgent('agent', AGENT_START_PROMPT)
  const openOperatorBrowser = () => launchAgent('operator', OPERATOR_BROWSER_PROMPT, 'window')

  const queryError =
    profileQuery.error ||
    healthQuery.error ||
    configQuery.error ||
    jobsQuery.error ||
    leadsQuery.error ||
    replyActionsQuery.error

  const serviceError = actionError?.message || (queryError ? errorMessage(queryError) : '')
  const collectorBrowserBusy = actionError?.code === 'COLLECTOR_BROWSER_BUSY'

  const readinessLoading =
    profileQuery.isPending ||
    (workspaceReady && (healthQuery.isPending || configQuery.isPending))

  const refreshing =
    profileQuery.isFetching ||
    healthQuery.isFetching ||
    configQuery.isFetching ||
    jobsQuery.isFetching ||
    leadsQuery.isFetching ||
    replyActionsQuery.isFetching

  const jobs = jobsQuery.data?.items ?? []
  const selectedJob = jobs.find(job => job.id === selectedJobId) ?? null
  const leads = leadsQuery.data ?? []
  const replyActions = replyActionsQuery.data ?? []

  const replyActionBusyKey = replyActionMutation.isPending
    ? replyActionMutation.variables?.kind === 'prepare'
      ? replyActionMutation.variables.draftId
      : replyActionMutation.variables?.actionId
    : null

  const operatorBrowserReady = healthQuery.data?.checks.operatorBrowser.state === 'ready'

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
                  <Codicon name="debug-start" />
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
                  <Codicon name="sync" />
                  重启服务
                </DropdownMenuItem>
                <DropdownMenuItem
                  disabled={
                    collectorServiceMutation.isPending || healthQuery.data?.collectorService.ownership !== 'owned'
                  }
                  onSelect={() => collectorServiceMutation.mutate('stop')}
                  variant="destructive"
                >
                  <Codicon name="debug-stop" />
                  停止服务
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <Button disabled={launching !== null} onClick={() => void openAgent()} size="sm">
              <Codicon name={launching === 'agent' ? 'loading' : 'robot'} spinning={launching === 'agent'} />
              {launching === 'agent' ? '正在打开…' : '打开 Agent'}
            </Button>
          </div>
        </div>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 px-4 py-5 sm:px-6 sm:py-6">
          {serviceError && (
            <Alert variant="destructive">
              <Codicon name="error" />
              <AlertTitle>{serviceErrorTitle(collectorBrowserBusy, actionError)}</AlertTitle>
              <AlertDescription>
                <p>
                  {collectorBrowserBusy
                    ? '登录已经保存。请完全退出 Google Chrome for Testing（只关闭标签页不够），然后重新检查。'
                    : serviceError}
                </p>
                <Button onClick={() => void refresh()} size="inline" variant="textStrong">
                  {collectorBrowserBusy ? '我已退出，重新检查' : '重新检查'}
                </Button>
              </AlertDescription>
            </Alert>
          )}

          <LicenseBanner config={configQuery.data ?? null} loading={configQuery.isPending} />
          <ModeOverview
            collectorBusy={collectorServiceMutation.isPending}
            collectorConfigured={configQuery.data?.collectorConfigured === true}
            collectorStatus={healthQuery.data?.collectorService ?? null}
            health={healthQuery.data ?? null}
            loginBusy={collectorLoginMutation.isPending}
            onOpenCollectorLogin={() => collectorLoginMutation.mutate()}
            onOpenOperatorBrowser={() => void openOperatorBrowser()}
            onStartCollector={() => collectorServiceMutation.mutate('start')}
            operatorBusy={launching === 'operator'}
          />
          <ReadinessPanel
            config={configQuery.data ?? null}
            health={healthQuery.data ?? null}
            loading={readinessLoading}
          />

          {configQuery.data ? (
            <TaskBuilder
              config={configQuery.data}
              onCreate={input => createJobMutation.mutateAsync(input)}
              pending={createJobMutation.isPending}
            />
          ) : (
            <Skeleton className="h-80 rounded-xl" />
          )}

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

          {selectedJob && (
            <CollectionResults client={client} job={selectedJob} onClose={() => setSelectedJobId(null)} />
          )}

          <LeadTable leads={leads} loading={leadsQuery.isPending} />

          <div className="grid gap-3 lg:grid-cols-12">
            <LiveMonitor
              className="lg:col-span-5"
              client={client}
              onMonitorError={refreshHealthAfterMonitorError}
              onOpenOperatorBrowser={() => void openOperatorBrowser()}
              operatorBrowserCheck={healthQuery.data?.checks.operatorBrowser ?? null}
            />
            <ReplyReview
              actions={replyActions}
              busyActionKey={replyActionBusyKey ?? null}
              busyDraftId={draftReviewMutation.isPending ? (draftReviewMutation.variables?.draftId ?? null) : null}
              className="lg:col-span-7"
              leads={leads}
              loading={leadsQuery.isPending}
              onApprove={async draftId => {
                if (!draftReviewMutation.isPending) {
                  await draftReviewMutation.mutateAsync({ draftId, kind: 'approve' })
                }
              }}
              onExecuteAction={async actionId => {
                if (!replyActionMutation.isPending) {
                  await replyActionMutation.mutateAsync({ actionId, kind: 'execute' })
                }
              }}
              onPrepareAction={async draftId => {
                if (!replyActionMutation.isPending) {
                  await replyActionMutation.mutateAsync({ draftId, kind: 'prepare' })
                }
              }}
              onReject={async draftId => {
                if (!draftReviewMutation.isPending) {
                  await draftReviewMutation.mutateAsync({ draftId, kind: 'reject' })
                }
              }}
              onRequestActionApproval={async actionId => {
                if (!replyActionMutation.isPending) {
                  await replyActionMutation.mutateAsync({ actionId, kind: 'approve' })
                }
              }}
              onRevise={async (draftId, text) => {
                if (!draftReviewMutation.isPending) {
                  await draftReviewMutation.mutateAsync({ draftId, kind: 'revise', text })
                }
              }}
              onVerifyAction={async actionId => {
                if (!replyActionMutation.isPending) {
                  await replyActionMutation.mutateAsync({ actionId, kind: 'verify' })
                }
              }}
              operatorBrowserReady={operatorBrowserReady}
            />
          </div>
        </div>
      </main>
    </section>
  )
}

export { DOUYIN_LEAD_PROFILE_ID }

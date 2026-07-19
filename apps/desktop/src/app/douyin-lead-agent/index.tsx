import type { CreateCollectionJobInput, DouyinLeadClient, DouyinLeadConfig } from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type * as React from 'react'
import { useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import type { SetStatusbarItemGroup } from '../shell/statusbar-controls'

import { douyinLeadClient } from './client'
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
  | 'listJobs'
  | 'listLeads'
  | 'listLiveEvents'
  | 'listReplyActions'
  | 'pauseJob'
  | 'prepareReplyAction'
  | 'rejectDraft'
  | 'requestReplyApproval'
  | 'reviseDraft'
  | 'startJob'
  | 'stopLiveSession'
  | 'executeReplyAction'
  | 'verifyReplyAction'
>

type DraftReviewCommand =
  | { draftId: string; kind: 'approve' | 'reject' }
  | { draftId: string; kind: 'revise'; text: string }

type ReplyActionCommand =
  | { draftId: string; kind: 'prepare' }
  | { actionId: string; kind: 'approve' | 'execute' | 'verify' }

export interface LaunchDouyinLeadAgentRequest {
  cwd: string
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

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '抖音获客服务暂时不可用。'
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
  const [launching, setLaunching] = useState(false)
  const [actionError, setActionError] = useState('')

  const profileQuery = useQuery({
    queryFn: () => ensureProfile(),
    queryKey: QUERY_KEYS.profile,
    staleTime: Number.POSITIVE_INFINITY
  })

  const workspaceReady = profileQuery.isSuccess

  const healthQuery = useQuery({
    enabled: workspaceReady,
    queryFn: () => client.getHealth(),
    queryKey: QUERY_KEYS.health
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
    onError: error => setActionError(errorMessage(error)),
    onMutate: () => setActionError(''),
    onSuccess: invalidateWorkspace
  })

  const jobCommandMutation = useMutation({
    mutationFn: ({ command, jobId }: { command: JobCommand; jobId: string }) => {
      if (command === 'start') {
        return client.startJob(jobId)
      }

      return command === 'pause' ? client.pauseJob(jobId) : client.cancelJob(jobId)
    },
    onError: error => setActionError(errorMessage(error)),
    onMutate: () => setActionError(''),
    onSuccess: invalidateWorkspace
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
    onError: error => setActionError(errorMessage(error)),
    onMutate: () => setActionError(''),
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
    onError: error => setActionError(errorMessage(error)),
    onMutate: () => setActionError(''),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: QUERY_KEYS.health }),
        queryClient.invalidateQueries({ queryKey: QUERY_KEYS.replyActions })
      ])
    }
  })

  const refresh = async () => {
    setActionError('')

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

  const openAgent = async () => {
    setLaunching(true)
    setActionError('')

    try {
      const profile = profileQuery.data ?? (await profileQuery.refetch()).data

      if (!profile) {
        throw new Error('Hermes 未能初始化抖音获客 Agent profile。')
      }

      const { profileId } = profile
      const launched = await onLaunchAgent({ cwd, profileId, prompt: AGENT_START_PROMPT })

      if (!launched) {
        throw new Error('Hermes 未能打开抖音获客 Agent 会话。')
      }
    } catch (error) {
      setActionError(errorMessage(error))
    } finally {
      setLaunching(false)
    }
  }

  const queryError =
    profileQuery.error ||
    healthQuery.error ||
    configQuery.error ||
    jobsQuery.error ||
    leadsQuery.error ||
    replyActionsQuery.error

  const serviceError = actionError || (queryError ? errorMessage(queryError) : '')

  const readinessLoading =
    profileQuery.isPending || (workspaceReady && (healthQuery.isPending || configQuery.isPending))

  const refreshing =
    profileQuery.isFetching ||
    healthQuery.isFetching ||
    configQuery.isFetching ||
    jobsQuery.isFetching ||
    leadsQuery.isFetching ||
    replyActionsQuery.isFetching

  const jobs = jobsQuery.data?.items ?? []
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
              <AlertTitle>工作台数据加载失败</AlertTitle>
              <AlertDescription>
                <p>{serviceError}</p>
                <Button onClick={() => void refresh()} size="inline" variant="textStrong">
                  重新检查
                </Button>
              </AlertDescription>
            </Alert>
          )}

          <LicenseBanner config={configQuery.data ?? null} loading={configQuery.isPending} />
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
            jobs={jobs}
            loading={jobsQuery.isPending}
            onCommand={(job, command) => {
              if (!jobCommandMutation.isPending) {
                jobCommandMutation.mutate({ command, jobId: job.id })
              }
            }}
          />

          <LeadTable leads={leads} loading={leadsQuery.isPending} />

          <div className="grid gap-3 lg:grid-cols-12">
            <LiveMonitor className="lg:col-span-5" client={client} />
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

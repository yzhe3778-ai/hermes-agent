import type { DirectMessageAction, DouyinLeadClient, LiveLead, MessageRuleInput } from '@hermes/shared'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { cn } from '@/lib/utils'

import { DmSender } from './dm-sender'
import { AutomationPolicyPanel } from './automation-policy-panel'
import { KnowledgeBase } from './knowledge-base'
import { LeadIdList } from './lead-id-list'
import { LiveRoomMonitor } from './live-room-monitor'

export type LeadGenFlowClient = Pick<
  DouyinLeadClient,
  | 'approveDirectMessageAction'
  | 'claimNextDirectMessageAutomationTask'
  | 'createLiveSession'
  | 'createMessageRule'
  | 'ensureLiveLeadDraft'
  | 'getDirectMessageAutomationPolicy'
  | 'listLiveEvents'
  | 'listLiveLeads'
  | 'listLiveSessions'
  | 'listMessageRules'
  | 'prepareDirectMessageAction'
  | 'retryProfileLookup'
  | 'reviseDraft'
  | 'stopLiveSession'
  | 'tripDirectMessageAutomationCircuit'
  | 'updateDirectMessageAutomationPolicy'
  | 'updateMessageRule'
>

interface LeadGenFlowProps {
  className?: string
  client: LeadGenFlowClient
  cwd: string
  onLaunchAgent: (request: {
    cwd: string
    keepSessionActive?: boolean
    presentation?: 'current' | 'window'
    preserveWorkspace?: boolean
    profileId: string
    prompt: string
  }) => Promise<boolean>
  onOpenCommentHandoff?: () => void
}

const PROFILE_ID = 'douyin-lead-agent'

const OPERATOR_BROWSER_PROMPT =
  '请打开 Hermes 内置浏览器访问 https://www.douyin.com/，仅用于我手动扫码登录和检查登录状态。不要采集，不要点击发布、发送、关注、点赞或其他外部写操作，打开后等待我确认。'

function needsFastRefresh(leads: LiveLead[]): boolean {
  return leads.some(
    lead =>
      ['queued', 'resolving'].includes(lead.lookup?.status ?? '') ||
      lead.directMessageActions.some(action => ['approved', 'target_verified', 'dispatched'].includes(action.status))
  )
}

export function LeadGenFlow({ className, client, cwd, onLaunchAgent, onOpenCommentHandoff = () => {} }: LeadGenFlowProps) {
  const queryClient = useQueryClient()
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const automaticTaskRunning = useRef(false)

  const rulesQuery = useQuery({
    queryFn: () => client.listMessageRules(),
    queryKey: ['douyin-lead', 'message-rules']
  })

  const leadsQuery = useQuery({
    queryFn: () => client.listLiveLeads({ limit: 200 }),
    queryKey: ['douyin-lead', 'live-leads'],
    refetchInterval: query => (needsFastRefresh(query.state.data?.items ?? []) ? 2_000 : 10_000)
  })

  const automationPolicyQuery = useQuery({
    queryFn: () => client.getDirectMessageAutomationPolicy(),
    queryKey: ['douyin-lead', 'direct-message-automation-policy'],
    refetchInterval: query => (query.state.data?.mode === 'automatic' ? 4_000 : false)
  })

  const rules = useMemo(() => rulesQuery.data?.items ?? [], [rulesQuery.data?.items])
  const leads = leadsQuery.data?.items ?? []
  const target = leads.find(lead => lead.id === selectedLeadId) ?? null

  const qualificationKeywords = useMemo(
    () => [...new Set(rules.filter(rule => rule.enabled).flatMap(rule => rule.keywords))],
    [rules]
  )

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'live-leads'] }),
      queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'message-rules'] })
    ])
  }

  const createRule = async (input: MessageRuleInput) => {
    await client.createMessageRule(input)
    await refresh()
  }

  const updateRule = async (ruleId: string, input: MessageRuleInput) => {
    await client.updateMessageRule(ruleId, input)
    await refresh()
  }

  const launchLookup = async (lead: LiveLead) => {
    if (!lead.lookup) {
      throw new Error('该高价值用户缺少公开昵称，无法创建 ID 核对任务。')
    }

    const launched = await onLaunchAgent({
      cwd,
      presentation: 'window',
      profileId: PROFILE_ID,
      prompt: [
        '请调用 skill_view 加载 douyin-native-profile-id-handoff，并处理唯一指定的公开资料核对任务。',
        `lookup_id: ${lead.lookup.id}`,
        lead.lookup.profileUrl
          ? '该评论已采集到公开主页链接。必须直接打开插件记录的主页链接进行核对，不得按昵称重新搜索；只读核对可见抖音号后写入结构化结果并停止。'
          : '所有目标信息必须通过插件工具重新读取。只读核对公开主页和可见抖音号，写入结构化结果后停止。'
      ].join('\n')
    })

    if (!launched) {
      throw new Error('ID 核对任务已保留，但未能打开核对 Agent。')
    }
  }

  const retryLookup = async (lead: LiveLead) => {
    if (!lead.lookup) {
      throw new Error('ID 核对任务不存在。')
    }

    await client.retryProfileLookup(lead.lookup.id)
    await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'live-leads'] })
    const refreshed = (await client.listLiveLeads({ limit: 200 })).items.find(item => item.id === lead.id)
    await launchLookup(refreshed ?? lead)
  }

  const selectDm = async (lead: LiveLead) => {
    setError(null)
    setSelectedLeadId(lead.id)

    if (lead.lookup?.status === 'verified' && lead.drafts.length === 0) {
      try {
        await client.ensureLiveLeadDraft(lead.id)
        await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'live-leads'] })
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : '私信草稿生成失败。')
      }
    }
  }

  const launchDmAction = async (action: DirectMessageAction) => {
    const launched = await onLaunchAgent({
      cwd,
      keepSessionActive: true,
      profileId: PROFILE_ID,
      prompt: [
        '请先调用 skill_view 加载 douyin-approved-template-dm，再加载 douyin-dm-lead-recommendation，并处理唯一指定的私信动作。',
        `action_id: ${action.id}`,
        '所有目标、草稿、审批和状态必须通过插件工具重新读取。若动作已越过发送边界，只做回读核验，绝不重发。'
      ].join('\n')
    })

    if (!launched) {
      throw new Error('批准记录已保存，但未能打开执行 Agent；可稍后点击“恢复 Agent 执行”。')
    }
  }

  const launchAutomaticTask = async (
    task: { actionId: string; kind: 'direct_message' } | { kind: 'profile_lookup'; lookupId: string }
  ) => {
    const prompt =
      task.kind === 'profile_lookup'
        ? [
            '请调用 skill_view 加载 douyin-live-auto-outreach，并处理唯一指定的自动公开资料核对任务。',
            `lookup_id: ${task.lookupId}`,
            '只可读取持久化任务中的公开主页；不得按昵称搜索，不得进行任何外部写操作。'
          ].join('\n')
        : [
            '请调用 skill_view 加载 douyin-live-auto-outreach，并执行唯一指定的自动私信动作。',
            `action_id: ${task.actionId}`,
            '只从插件读取目标、审批和正文。发送前核对公开主页与抖音号；遇验证码、风控、身份不符、浏览器失联或回读不确定时写入结构化结果并停止。'
          ].join('\n')

    return onLaunchAgent({
      cwd,
      keepSessionActive: task.kind === 'direct_message',
      presentation: task.kind === 'profile_lookup' ? 'window' : undefined,
      profileId: PROFILE_ID,
      prompt
    })
  }

  const changeAutomationMode = async (mode: 'automatic' | 'manual') => {
    setError(null)
    await client.updateDirectMessageAutomationPolicy({ mode })
    await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'direct-message-automation-policy'] })
    await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'live-leads'] })
  }

  useEffect(() => {
    const policy = automationPolicyQuery.data
    if (!policy || policy.mode !== 'automatic' || policy.circuitBreakerOpen || automaticTaskRunning.current) {
      return
    }
    automaticTaskRunning.current = true
    let cancelled = false

    void (async () => {
      try {
        const task = await client.claimNextDirectMessageAutomationTask()
        if (cancelled || task.kind === 'idle') {
          return
        }
        const launched = await launchAutomaticTask(task)
        if (!launched) {
          await client.tripDirectMessageAutomationCircuit({
            reason: '自动执行浏览器未能启动，已停止全自动模式。'
          })
        }
      } catch (reason) {
        if (!cancelled) {
          setError(reason instanceof Error ? reason.message : '自动任务领取失败。')
        }
      } finally {
        automaticTaskRunning.current = false
        if (!cancelled) {
          await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'direct-message-automation-policy'] })
          await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'live-leads'] })
        }
      }
    })()

    return () => {
      cancelled = true
    }
  }, [automationPolicyQuery.data, client, cwd, launchAutomaticTask, queryClient])

  const confirmDm = async (lead: LiveLead, message: string) => {
    setError(null)
    const draft = lead.drafts.find(item => !['rejected', 'superseded'].includes(item.status))

    if (!draft) {
      throw new Error('私信草稿不存在。')
    }

    if (message !== draft.text) {
      await client.reviseDraft(draft.id, { text: message })
    }

    const prepared = await client.prepareDirectMessageAction(lead.id)

    const approved = await client.approveDirectMessageAction(prepared.id, {
      expiresInSeconds: 300
    })

    await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'live-leads'] })
    await queryClient.invalidateQueries({
      queryKey: ['douyin-lead', 'direct-message-automation-policy']
    })
    await launchDmAction(approved)
  }

  const loadingError = rulesQuery.error || leadsQuery.error

  return (
    <div className={cn('grid gap-5 lg:grid-cols-2', className)}>
      <div className="flex flex-col gap-5">
        <LiveRoomMonitor
          client={client}
          onOpenOperatorBrowser={() =>
            void onLaunchAgent({
              cwd,
              presentation: 'current',
              preserveWorkspace: true,
              profileId: PROFILE_ID,
              prompt: OPERATOR_BROWSER_PROMPT
            })
          }
          qualificationKeywords={qualificationKeywords}
        />
        <LeadIdList
          entries={leads}
          onLaunchLookup={launchLookup}
          onRetryLookup={retryLookup}
          onSelectDm={lead => void selectDm(lead)}
        />
      </div>

      <div className="flex flex-col gap-5">
        <section className="border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-sm font-semibold">评论线索承接</p>
              <p className="mt-1 max-w-xl text-xs leading-5 text-(--ui-text-secondary)">
                仅用于自有账号下的已核验评论。完成账号归属、知识依据和人工文案确认后，才能进入单次发送核验。
              </p>
            </div>
            <Button onClick={onOpenCommentHandoff} size="sm" variant="outline">
              查看承接条件
            </Button>
          </div>
        </section>
        <AutomationPolicyPanel onChangeMode={changeAutomationMode} policy={automationPolicyQuery.data ?? null} />
        <KnowledgeBase onCreate={createRule} onUpdate={updateRule} rules={rules} />
        <DmSender
          automationPolicy={automationPolicyQuery.data ?? null}
          onConfirm={confirmDm}
          onResume={launchDmAction}
          target={target}
        />
        {(error || loadingError || automationPolicyQuery.error) && (
          <Alert variant="destructive">
            <Codicon name="error" />
            <AlertTitle>获客流程数据未就绪</AlertTitle>
            <AlertDescription>
              {error ||
                (loadingError instanceof Error
                  ? loadingError.message
                  : automationPolicyQuery.error instanceof Error
                    ? automationPolicyQuery.error.message
                    : '请稍后重试。')}
            </AlertDescription>
          </Alert>
        )}
      </div>
    </div>
  )
}

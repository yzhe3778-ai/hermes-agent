import type * as React from 'react'
import { useCallback, useEffect, useMemo, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { createCronJob, getCronJobs } from '@/hermes'
import { cn } from '@/lib/utils'
import { notify, notifyError } from '@/store/notifications'

import type { SetStatusbarItemGroup } from '../shell/statusbar-controls'

import {
  type KnowledgeFile,
  leadAgentClient,
  type LeadAgentConfig,
  type LeadJob,
  type LeadResearchStrategy,
  type LeadReviewQueueItem
} from './client'
import { ensureLeadAcquisitionProfile, LEAD_PROFILE_ID } from './profile'

const DEFAULT_PROMPT = '找杭州做宠物用品、有出口欧美经验的中型工厂，筛30家，做2999海外获客诊断外联名单。'

const RESEARCH_STRATEGIES: Array<{
  description: string
  id: LeadResearchStrategy
  label: string
}> = [
  {
    id: 'hybrid',
    label: '混合型（推荐）',
    description: 'Tavily 先建候选池，再用浏览器逐家核验；兼顾成本、速度和证据质量。'
  },
  {
    id: 'api',
    label: 'API 型',
    description: '只使用 Tavily 搜索与提取，成本和覆盖范围可预测；证据不足的企业保留 Review。'
  },
  {
    id: 'browser',
    label: '浏览器型',
    description: '只用浏览器搜索与核验，不消耗 Tavily 配额；适合小批量或需人工可见路径的任务。'
  }
]

function researchStrategyLabel(strategy: LeadResearchStrategy | undefined): string {
  return RESEARCH_STRATEGIES.find(item => item.id === (strategy ?? 'hybrid'))?.label ?? '混合型（推荐）'
}

interface LeadAgentViewProps extends React.ComponentProps<'section'> {
  onLaunchAgent: (request: { cwd: string; profileId: string; prompt: string }) => Promise<boolean>
  setStatusbarItemGroup?: SetStatusbarItemGroup
}

function statusLabel(status: string): string {
  const labels: Record<string, string> = {
    approved: '已人工批准',
    approved_partial: '已批准首批，目标待补齐',
    agent_queued: 'Agent 排队中',
    data_review_required: '数据未通过门槛',
    draft_ready: 'Excel 与草稿已就绪',
    needs_review: '需补充条件',
    monitoring: '回复巡检中',
    research_failed: '研究失败，待查看',
    research_pending: '待 Agent 研究',
    research_running: 'Agent 正在研究',
    sending: '发件进行中'
  }

  return labels[status] || status
}

function ReadinessCard({ label, note, ready }: { label: string; note: string; ready: boolean }) {
  return (
    <div className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium">{label}</span>
        <span
          className={cn(
            'rounded-full px-2 py-0.5 text-[0.68rem]',
            ready ? 'bg-emerald-500/15 text-emerald-600' : 'bg-amber-500/15 text-amber-600'
          )}
        >
          {ready ? '已就绪' : '待配置'}
        </span>
      </div>
      <p className="mt-2 text-xs leading-5 text-(--ui-text-secondary)">{note}</p>
    </div>
  )
}

export function LeadAgentView({
  className,
  onLaunchAgent,
  setStatusbarItemGroup: _setStatusbarItemGroup,
  ...props
}: LeadAgentViewProps) {
  const [config, setConfig] = useState<LeadAgentConfig | null>(null)
  const [jobs, setJobs] = useState<LeadJob[]>([])
  const [knowledge, setKnowledge] = useState<KnowledgeFile[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [prompt, setPrompt] = useState(DEFAULT_PROMPT)
  const [researchStrategy, setResearchStrategy] = useState<LeadResearchStrategy>('hybrid')
  const [datasetPath, setDatasetPath] = useState('')
  const [reviewItems, setReviewItems] = useState<LeadReviewQueueItem[]>([])
  const [reviewLoading, setReviewLoading] = useState(false)
  const [reviewError, setReviewError] = useState('')
  const [reviewRevision, setReviewRevision] = useState(0)
  const [selectedCompanies, setSelectedCompanies] = useState<string[]>([])
  const [gmailConfirmed, setGmailConfirmed] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)
  const [serviceError, setServiceError] = useState('')

  const selected = useMemo(() => jobs.find(job => job.id === selectedId) ?? jobs[0] ?? null, [jobs, selectedId])
  const selectedArtifactPath = selected?.artifact?.output_path ?? ''

  const refresh = useCallback(async () => {
    setLoading(true)
    setServiceError('')

    try {
      const [nextConfig, nextJobs, nextKnowledge] = await Promise.all([
        leadAgentClient.getConfig(),
        leadAgentClient.listJobs(),
        leadAgentClient.getKnowledge()
      ])

      setConfig(nextConfig)
      setJobs(nextJobs.jobs)
      setKnowledge(nextKnowledge.files)
      setReviewRevision(current => current + 1)
      setSelectedId(current =>
        current && nextJobs.jobs.some(job => job.id === current) ? current : (nextJobs.jobs[0]?.id ?? null)
      )
    } catch (error) {
      setServiceError(error instanceof Error ? error.message : String(error))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  useEffect(() => {
    const active = jobs.some(job => ['agent_queued', 'research_running'].includes(job.status))

    if (!active) {
      return
    }

    const timer = window.setInterval(() => {
      void leadAgentClient
        .listJobs()
        .then(result => setJobs(result.jobs))
        .catch(() => undefined)
    }, 5000)

    return () => window.clearInterval(timer)
  }, [jobs])

  useEffect(() => {
    setDatasetPath(selected?.dataset_path || '')
    setSelectedCompanies([])
  }, [selected?.dataset_path, selected?.id])

  useEffect(() => {
    let cancelled = false

    setReviewItems([])
    setReviewError('')

    if (!selectedArtifactPath) {
      setReviewLoading(false)

      return
    }

    setReviewLoading(true)
    void leadAgentClient
      .getReviewQueue(selected.id)
      .then(result => {
        if (!cancelled) {
          setReviewItems(result.items)
        }
      })
      .catch(error => {
        if (!cancelled) {
          setReviewError(error instanceof Error ? error.message : String(error))
        }
      })
      .finally(() => {
        if (!cancelled) {
          setReviewLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [reviewRevision, selected?.id, selectedArtifactPath])

  const upsertJob = useCallback((job: LeadJob) => {
    setJobs(current => [job, ...current.filter(item => item.id !== job.id)])
    setSelectedId(job.id)
  }, [])

  const ensureProfile = useCallback(async () => {
    await ensureLeadAcquisitionProfile()
  }, [])

  const launchJob = useCallback(
    async (job: LeadJob) => {
      try {
        await ensureProfile()
        const queuedJob = job.approved ? job : await leadAgentClient.queueResearch(job.id)
        upsertJob(queuedJob)
        const instruction = await leadAgentClient.getAgentPrompt(job.id)

        const launched = await onLaunchAgent({
          cwd: config?.project_root || '',
          profileId: LEAD_PROFILE_ID,
          prompt: instruction.prompt
        })

        if (!launched) {
          throw new Error('Hermes 未能创建 Agent 会话')
        }

        notify({
          kind: 'success',
          title: job.approved ? '已进入 Gmail 发件准备' : '企业获客 Agent 已开始',
          message: job.approved
            ? 'Agent 会逐家准备，并在真正发送前再次等待确认。'
            : '研究进度会自动回写，完成后自动生成 Excel。'
        })
      } catch (error) {
        if (!job.approved) {
          await leadAgentClient
            .recordResearchEvent(job.id, 'failed', error instanceof Error ? error.message : String(error))
            .then(upsertJob)
            .catch(() => undefined)
        }

        throw error
      }
    },
    [config?.project_root, ensureProfile, onLaunchAgent, upsertJob]
  )

  const createTask = useCallback(async () => {
    setBusy('create')

    try {
      const job = await leadAgentClient.createJob(prompt, researchStrategy)
      upsertJob(job)

      if (job.status === 'research_pending') {
        await launchJob(job)
      } else {
        notify({
          kind: job.artifact ? 'success' : 'warning',
          title: '获客任务已创建',
          message: job.artifact
            ? `已匹配真实数据，生成 ${job.artifact.rows} 家 Excel。`
            : '条件还不完整，请确认城市和行业后再启动研究。'
        })
      }
    } catch (error) {
      notifyError(error, '创建或启动任务失败')
    } finally {
      setBusy(null)
    }
  }, [launchJob, prompt, researchStrategy, upsertJob])

  const startAgent = useCallback(async () => {
    if (!selected) {
      return
    }

    setBusy('agent')

    try {
      await launchJob(selected)
    } catch (error) {
      notifyError(error, '启动 Agent 失败')
    } finally {
      setBusy(null)
    }
  }, [launchJob, selected])

  const attachDataset = useCallback(async () => {
    if (!selected || !datasetPath.trim()) {
      return
    }

    setBusy('dataset')

    try {
      upsertJob(await leadAgentClient.attachDataset(selected.id, datasetPath.trim()))
      notify({
        kind: 'success',
        title: 'Excel 已生成',
        message: '只有符合 Ready + 公开邮箱 + MX 的企业进入 Agent 队列。'
      })
    } catch (error) {
      notifyError(error, '绑定真实数据失败')
    } finally {
      setBusy(null)
    }
  }, [datasetPath, selected, upsertJob])

  const approveSelected = useCallback(async () => {
    if (!selected || selectedCompanies.length === 0) {
      return
    }

    setBusy('approve')

    try {
      const approvedJob = await leadAgentClient.approveJob(selected.id, selectedCompanies)
      upsertJob(approvedJob)
      const gap = approvedJob.approval_scope?.remaining_gap ?? 0
      notify({
        kind: 'success',
        title: approvedJob.approval_scope?.mode === 'partial' ? '首批审核已记录' : '审核已记录',
        message:
          gap > 0
            ? `已批准 ${selectedCompanies.length} 家进入首批发件；完整目标仍缺 ${gap} 家，尚未发送邮件。`
            : `已批准 ${selectedCompanies.length} 家；尚未发送任何邮件。`
      })
    } catch (error) {
      notifyError(error, '记录审核失败')
    } finally {
      setBusy(null)
    }
  }, [selected, selectedCompanies, upsertJob])

  const syncFeishu = useCallback(async () => {
    if (!selected) {
      return
    }

    setBusy('feishu')

    try {
      if (config?.feishu.mode === 'hermes_lark_cli') {
        await ensureProfile()
        const instruction = await leadAgentClient.getFeishuAgentPrompt(selected.id)

        const launched = await onLaunchAgent({
          cwd: config.project_root,
          profileId: LEAD_PROFILE_ID,
          prompt: instruction.prompt
        })

        if (!launched) {
          throw new Error('Hermes 未能创建飞书同步 Agent 会话')
        }

        notify({
          kind: 'success',
          title: '飞书同步 Agent 已启动',
          message: 'Agent 会先核验用户授权和真实字段，再按线索ID幂等写入。'
        })

        return
      }

      const result = await leadAgentClient.syncFeishu(selected.id)
      notify({
        kind: result.failed ? 'warning' : 'success',
        title: '飞书同步完成',
        message: `成功 ${result.synced} 条，失败 ${result.failed} 条。`
      })
      await refresh()
    } catch (error) {
      notifyError(error, '飞书同步失败')
    } finally {
      setBusy(null)
    }
  }, [config, ensureProfile, onLaunchAgent, refresh, selected])

  const createReplyCron = useCallback(async () => {
    if (!selected) {
      return
    }

    setBusy('cron')

    try {
      const cronName = `获客回复巡检-${selected.id}`
      const cronSchedule = '30 9,16 * * 1-5'
      const existingCron = (await getCronJobs()).find(job => job.name === cronName)

      const cron =
        existingCron ??
        (await createCronJob({
          deliver: 'local',
          name: cronName,
          schedule: cronSchedule,
          prompt: `执行企业获客回复巡检。任务 ID：${selected.id}。企业获客数据目录：${config?.project_root || ''}。先读取 b2b-export-lead-research、lark-shared 和 lark-base 技能。只检查已批准且已发送企业的 Gmail 新回复、退信或明确退订，不自动回信、不自动重发。先运行 python -m capabilities.lead_agent.cli show ${selected.id} 获取当前已发送企业。对每个真实结果，通过 python -m capabilities.lead_agent.cli record-outreach ${selected.id} --company "企业名称" --type replied/bounced/opted_out/no_reply --detail "可追溯细节" 回写。飞书同步时运行 python -m capabilities.lead_agent.cli feishu-payload ${selected.id}，按线索ID用 lark-cli base +record-search 和 +record-upsert 幂等更新，最后通过 python -m capabilities.lead_agent.cli record-feishu-sync ${selected.id} --records-json '[...]' 回写真实成功/失败数。`
        }))

      upsertJob(
        await leadAgentClient.recordReplyCron(selected.id, {
          cron_job_id: cron.id,
          enabled: cron.enabled,
          name: cron.name || cronName,
          schedule: cronSchedule
        })
      )
      notify({
        kind: 'success',
        title: existingCron ? '巡检任务已恢复关联' : '巡检任务已创建',
        message: '工作日 09:30 和 16:30 执行，不自动回信。'
      })
    } catch (error) {
      notifyError(error, '创建巡检任务失败')
    } finally {
      setBusy(null)
    }
  }, [config?.project_root, selected, upsertJob])

  return (
    <section
      className={cn(
        'flex h-full min-h-0 flex-col overflow-hidden bg-(--ui-chat-surface-background) text-(--ui-text-primary)',
        className
      )}
      {...props}
    >
      <header className="shrink-0 border-b border-(--ui-stroke-tertiary) px-6 py-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 text-lg font-semibold">
              <Codicon name="target" />
              企业获客 Agent
            </div>
            <p className="mt-1 text-sm text-(--ui-text-secondary)">
              一句话创建真实企业研究任务，生成 Excel 和待人工审核的外联草稿。
            </p>
          </div>
          <Button onClick={() => void refresh()} size="sm" variant="secondary">
            {loading ? '连接中…' : '刷新状态'}
          </Button>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto flex max-w-7xl flex-col gap-5">
          {serviceError && (
            <div className="rounded-xl border border-red-500/35 bg-red-500/10 p-4 text-sm">
              <div className="font-medium">企业获客能力暂时不可用</div>
              <p className="mt-1 text-(--ui-text-secondary)">{serviceError}</p>
              <p className="mt-2 font-mono text-xs">
                企业获客已作为 Hermes 内置能力运行，无需 Docker 或外部项目目录。请检查 Hermes 后端是否已启动，然后点击“刷新状态”。
              </p>
            </div>
          )}

          <div className="grid gap-3 lg:grid-cols-4">
            <ReadinessCard
              label="真实搜索"
              note={config?.search.note || '检查中…'}
              ready={Boolean(config?.search.ready)}
            />
            <ReadinessCard
              label="本地知识库"
              note={config ? `${config.knowledge.count} 份销售、SEO/GEO 与邮件资料` : '检查中…'}
              ready={Boolean(config?.knowledge.ready)}
            />
            <ReadinessCard
              label="Gmail 专用浏览器"
              note={gmailConfirmed ? '已由用户确认完成登录。' : config?.gmail.note || '待用户登录'}
              ready={gmailConfirmed}
            />
            <ReadinessCard
              label="飞书多维表格"
              note={
                config?.feishu.ready
                  ? config.feishu.target
                    ? `${config.feishu.target.base_title} / ${config.feishu.target.table_name} · ${config.feishu.note}`
                    : config.feishu.note
                  : `缺少：${config?.feishu.missing.join(', ') || '检查中'}`
              }
              ready={Boolean(config?.feishu.ready)}
            />
          </div>

          <div className="rounded-2xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-5">
            <div className="mb-3 flex items-center gap-2 font-medium">
              <Codicon name="sparkle" />
              用一句话建任务
            </div>
            <Textarea className="min-h-28" onChange={event => setPrompt(event.target.value)} value={prompt} />
            <div className="mt-4">
              <div className="mb-2 text-sm font-medium">检索方式</div>
              <div className="grid gap-2 md:grid-cols-3">
                {RESEARCH_STRATEGIES.map(strategy => (
                  <button
                    className={cn(
                      'rounded-xl border p-3 text-left transition-colors hover:bg-(--ui-control-hover-background)',
                      researchStrategy === strategy.id
                        ? 'border-(--ui-focus-ring) bg-(--ui-control-active-background)'
                        : 'border-(--ui-stroke-tertiary)'
                    )}
                    key={strategy.id}
                    onClick={() => setResearchStrategy(strategy.id)}
                    type="button"
                  >
                    <div className="text-sm font-medium">{strategy.label}</div>
                    <div className="mt-1 text-xs leading-5 text-(--ui-text-secondary)">{strategy.description}</div>
                  </button>
                ))}
              </div>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button
                disabled={!prompt.trim() || busy === 'create' || Boolean(serviceError)}
                onClick={() => void createTask()}
              >
                {busy === 'create' ? '正在创建并启动…' : '一句话创建并启动 Agent'}
              </Button>
              <Button
                disabled={
                  !selected ||
                  busy === 'agent' ||
                  (selected.approved
                    ? !gmailConfirmed
                    : !['research_pending', 'research_failed'].includes(selected.status))
                }
                onClick={() => void startAgent()}
                variant="secondary"
              >
                {busy === 'agent'
                  ? '正在创建 Agent…'
                  : selected?.approved
                    ? '进入 Gmail 发件准备'
                    : selected?.status === 'data_review_required' && selected.data_quality
                      ? `继续补齐 ${Math.max(
                          (selected.data_quality.required_queue_ready_count ??
                            selected.parsed.sendable_target_count ??
                            selected.parsed.target_count) - selected.data_quality.queue_ready_count,
                          0
                        )} 家`
                      : '交给企业获客 Agent'}
              </Button>
            </div>
          </div>

          <div className="grid min-h-[420px] gap-4 xl:grid-cols-[320px_1fr]">
            <aside className="rounded-2xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-3">
              <div className="mb-2 px-2 text-sm font-medium">
                任务记录 <span className="text-(--ui-text-tertiary)">{jobs.length}</span>
              </div>
              <div className="flex max-h-[560px] flex-col gap-1 overflow-y-auto">
                {jobs.map(job => (
                  <button
                    className={cn(
                      'rounded-xl border border-transparent p-3 text-left hover:bg-(--ui-control-hover-background)',
                      selected?.id === job.id && 'border-(--ui-stroke-tertiary) bg-(--ui-control-active-background)'
                    )}
                    key={job.id}
                    onClick={() => setSelectedId(job.id)}
                    type="button"
                  >
                    <div className="truncate text-sm font-medium">
                      {job.parsed.city || '待确认'} · {job.parsed.industry || '待确认'}
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2 text-xs text-(--ui-text-tertiary)">
                      <span>{statusLabel(job.status)}</span>
                      <span>{researchStrategyLabel(job.research_strategy)} · {job.parsed.target_count} 家</span>
                    </div>
                  </button>
                ))}
                {!loading && jobs.length === 0 && (
                  <div className="px-2 py-8 text-center text-sm text-(--ui-text-tertiary)">还没有任务</div>
                )}
              </div>
            </aside>

            <main className="rounded-2xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-5">
              {selected ? (
                <div className="flex flex-col gap-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">
                        {selected.parsed.city} · {selected.parsed.industry}
                      </h2>
                      <p className="mt-1 font-mono text-xs text-(--ui-text-tertiary)">{selected.id}</p>
                    </div>
                    <span className="rounded-full bg-(--ui-control-active-background) px-3 py-1 text-xs">
                      {statusLabel(selected.status)}
                    </span>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    {[
                      ['候选名单', `${selected.artifact?.rows ?? 0}/${selected.parsed.target_count} 家`],
                      [
                        '严格可发送',
                        `${selected.artifact?.queue_ready ?? 0}/${selected.parsed.sendable_target_count ?? selected.parsed.target_count} 家`
                      ],
                      ['严格 Ready', `${selected.data_quality?.strict_ready_count ?? 0} 家`],
                      ['出口市场', selected.parsed.export_markets.join('、') || '待核验'],
                      ['检索方式', researchStrategyLabel(selected.research_strategy)]
                    ].map(([label, value]) => (
                      <div className="rounded-xl bg-(--ui-chat-surface-background) p-3" key={label}>
                        <div className="text-xs text-(--ui-text-tertiary)">{label}</div>
                        <div className="mt-1 text-sm font-medium">{value}</div>
                      </div>
                    ))}
                  </div>

                  {selected.research?.last_message && (
                    <div className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-chat-surface-background) p-3 text-sm">
                      <div className="text-xs font-medium text-(--ui-text-tertiary)">Agent 研究进度</div>
                      <div className="mt-1">{selected.research.last_message}</div>
                    </div>
                  )}

                  {selected.research?.retrospective && (
                    <div className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-chat-surface-background) p-3 text-sm">
                      <div className="text-xs font-medium text-(--ui-text-tertiary)">系统自进化复盘</div>
                      <div className="mt-1 text-xs text-(--ui-text-secondary)">
                        候选 {selected.research.retrospective.candidate_actual}/
                        {selected.research.retrospective.candidate_target}
                        {' · '}可发送 {selected.research.retrospective.sendable_actual}/
                        {selected.research.retrospective.sendable_target}
                        {' · '}失败代码 {selected.research.retrospective.failure_codes.join('、') || '无'}
                      </div>
                    </div>
                  )}

                  {selected.data_quality && !selected.data_quality.passed && (
                    <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3 text-sm">
                      <div className="font-medium">
                        {(selected.data_quality.queue_ready_count ?? 0) > 0
                          ? '完整目标未达标，但严格 Ready 企业可以先做小批次审批'
                          : '数据尚不能进入人工审批'}
                      </div>
                      <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-(--ui-text-secondary)">
                        {selected.data_quality.blocking_issues.map(issue => (
                          <li key={issue}>{issue}</li>
                        ))}
                      </ul>
                      {(selected.data_quality.queue_ready_count ?? 0) > 0 && !selected.approved && (
                        <p className="mt-2 text-xs text-(--ui-text-secondary)">
                          下方只展示通过 Ready、公开业务邮箱和 MX 门槛的企业；批准首批不会把剩余缺口标成已完成。
                        </p>
                      )}
                    </div>
                  )}

                  <div>
                    <div className="mb-2 text-sm font-medium">1. 真实数据与 Excel</div>
                    <div className="flex flex-col gap-2 sm:flex-row">
                      <Input
                        onChange={event => setDatasetPath(event.target.value)}
                        placeholder="项目内 CSV 绝对路径"
                        value={datasetPath}
                      />
                      <Button
                        disabled={!datasetPath.trim() || busy === 'dataset'}
                        onClick={() => void attachDataset()}
                        variant="secondary"
                      >
                        绑定并生成 Excel
                      </Button>
                    </div>
                    {selected.artifact && (
                      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-(--ui-text-secondary)">
                        <span>真实企业 {selected.artifact.rows} 家</span>
                        <span>·</span>
                        <span>可审批队列 {selected.artifact.queue_ready} 家</span>
                        <Button
                          onClick={() => void window.hermesDesktop?.revealPath?.(selected.artifact!.output_path)}
                          size="sm"
                          variant="textStrong"
                        >
                          在 Finder 中打开 Excel
                        </Button>
                      </div>
                    )}
                  </div>

                  {selected.approved && (
                    <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/10 p-3 text-sm">
                      <div className="font-medium">人工审核已记录，仍需在 Gmail 点击发送前再次确认</div>
                      <div className="mt-1 text-xs text-(--ui-text-secondary)">
                        已批准 {selected.outreach_summary?.approved_count ?? selected.approved_company_names.length} 家
                        · 已发送 {selected.outreach_summary?.sent_count ?? 0} 家
                      </div>
                    </div>
                  )}

                  {selected.artifact && (
                    <div>
                      <div className="mb-2 flex items-center justify-between gap-2 text-sm font-medium">
                        <span>2. 人工审核发送队列（邮箱、证据与草稿）</span>
                        {!selected.approved && reviewItems.length > 0 && (
                          <button
                            className="text-xs text-(--ui-accent)"
                            onClick={() => setSelectedCompanies(reviewItems.slice(0, 5).map(item => item.company_name))}
                            type="button"
                          >
                            选择前 5 家
                          </button>
                        )}
                      </div>
                      <div className="max-h-96 space-y-2 overflow-y-auto rounded-xl border border-(--ui-stroke-tertiary) p-2">
                        {reviewLoading && (
                          <div className="p-3 text-xs text-(--ui-text-tertiary)">正在读取审核依据…</div>
                        )}
                        {reviewError && <div className="p-3 text-xs text-red-500">{reviewError}</div>}
                        {!reviewLoading && !reviewError && reviewItems.length === 0 && (
                          <div className="p-3 text-xs text-(--ui-text-tertiary)">没有满足严格门槛的可审核企业。</div>
                        )}
                        {reviewItems.map(item => (
                          <div
                            className="grid grid-cols-[auto_minmax(0,1fr)] gap-3 rounded-lg bg-(--ui-chat-surface-background) p-3 text-xs"
                            key={item.company_name}
                          >
                            <input
                              aria-label={`审核 ${item.company_name}`}
                              checked={
                                selected.approved
                                  ? selected.approved_company_names.includes(item.company_name)
                                  : selectedCompanies.includes(item.company_name)
                              }
                              disabled={selected.approved}
                              onChange={event =>
                                setSelectedCompanies(current =>
                                  event.target.checked
                                    ? [...current, item.company_name]
                                    : current.filter(company => company !== item.company_name)
                                )
                              }
                              type="checkbox"
                            />
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-medium">{item.company_name}</span>
                                <span className="rounded-full bg-(--ui-control-active-background) px-2 py-0.5 text-[0.68rem]">
                                  {item.email_kind}
                                </span>
                                {item.sent && <span className="text-emerald-600">已发送</span>}
                              </div>
                              <div className="mt-1 break-all font-mono text-(--ui-text-secondary)">{item.email}</div>
                              <div className="mt-1 text-(--ui-text-secondary)">主题：{item.subject}</div>
                              <div className="mt-1 text-(--ui-text-tertiary)">
                                {item.public_listing} · {item.mx_status}
                              </div>
                              <div className="mt-2 line-clamp-2 text-(--ui-text-secondary)">
                                出口证据：{item.export_evidence}
                              </div>
                              <div className="mt-1 line-clamp-2 text-(--ui-text-secondary)">
                                规模证据：{item.scale_evidence}
                              </div>
                              <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
                                {item.evidence_urls.map((url, index) => (
                                  <a
                                    className="text-(--ui-accent) hover:underline"
                                    href={url}
                                    key={url}
                                    rel="noreferrer"
                                    target="_blank"
                                  >
                                    公开证据 {index + 1}
                                  </a>
                                ))}
                              </div>
                              {item.email_warning && (
                                <div className="mt-2 rounded-md bg-amber-500/10 px-2 py-1.5 text-amber-700 dark:text-amber-400">
                                  {item.email_warning}
                                </div>
                              )}
                              <details className="mt-2 text-(--ui-text-secondary)">
                                <summary className="cursor-pointer text-(--ui-accent)">预览邮件正文</summary>
                                <div className="mt-2 whitespace-pre-wrap rounded-md border border-(--ui-stroke-tertiary) p-2 leading-5">
                                  {item.body}
                                </div>
                              </details>
                            </div>
                          </div>
                        ))}
                      </div>
                      {!selected.approved && (
                        <div className="mt-2 flex items-center gap-2">
                          <Button
                            disabled={selectedCompanies.length === 0 || busy === 'approve'}
                            onClick={() => void approveSelected()}
                            variant="secondary"
                          >
                            记录人工批准（{selectedCompanies.length}）
                          </Button>
                          <span className="text-xs text-(--ui-text-tertiary)">此操作不会发邮件。</span>
                        </div>
                      )}
                    </div>
                  )}

                  <div>
                    <div className="mb-2 text-sm font-medium">3. Gmail 发送、飞书记录与回复巡检</div>
                    <label className="mb-3 flex items-center gap-2 text-sm">
                      <input
                        checked={gmailConfirmed}
                        onChange={event => setGmailConfirmed(event.target.checked)}
                        type="checkbox"
                      />
                      我已在企业获客 Agent 的专用浏览器中登录 Gmail
                    </label>
                    <ol className="mb-3 list-decimal space-y-1 pl-5 text-xs text-(--ui-text-secondary)">
                      <li>人工批准严格 Ready 企业，启动 Gmail Agent；真正点击发送前再次确认。</li>
                      <li>每封出现 Gmail 可见发送结果后，系统记录会话 URL 和发送时间。</li>
                      <li>把真实已发送记录幂等写入飞书，再创建工作日回复巡检。</li>
                    </ol>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        disabled={!gmailConfirmed || !selected.approved || busy === 'agent'}
                        onClick={() => void startAgent()}
                      >
                        {busy === 'agent' ? '正在启动 Gmail Agent…' : '启动 Gmail 发件 Agent'}
                      </Button>
                      <Button
                        disabled={
                          !config?.feishu.ready ||
                          !selected.approved ||
                          (selected.outreach_summary?.sent_count ?? 0) < 1 ||
                          busy === 'feishu'
                        }
                        onClick={() => void syncFeishu()}
                        variant="secondary"
                      >
                        {config?.feishu.mode === 'hermes_lark_cli' ? '启动飞书同步 Agent' : '同步到飞书多维表格'}
                      </Button>
                      <Button
                        disabled={
                          !gmailConfirmed ||
                          !config?.feishu.ready ||
                          !selected.approved ||
                          (selected.outreach_summary?.sent_count ?? 0) < 1 ||
                          selected.feishu.synced < 1 ||
                          Boolean(selected.reply_cron) ||
                          busy === 'cron'
                        }
                        onClick={() => void createReplyCron()}
                        variant="secondary"
                      >
                        {selected.reply_cron ? '回复巡检已创建' : '创建工作日回复巡检'}
                      </Button>
                    </div>
                    {selected.approved && (selected.outreach_summary?.sent_count ?? 0) < 1 && (
                      <p className="mt-2 text-xs text-(--ui-text-tertiary)">
                        至少真实发送 1 封后才能同步飞书或创建回复巡检。
                      </p>
                    )}
                    {(selected.outreach_summary?.sent_count ?? 0) > 0 && selected.feishu.synced < 1 && (
                      <p className="mt-2 text-xs text-(--ui-text-tertiary)">
                        先启动飞书同步 Agent；完成后刷新状态，至少成功写入 1 条才能创建回复巡检。
                      </p>
                    )}
                    {selected.reply_cron && (
                      <p className="mt-2 text-xs text-(--ui-text-secondary)">
                        Hermes Cron：{selected.reply_cron.name} · {selected.reply_cron.schedule}
                      </p>
                    )}
                  </div>
                </div>
              ) : (
                <div className="grid min-h-80 place-items-center text-sm text-(--ui-text-tertiary)">
                  创建任务后，这里会显示真实数据、Excel 和审批流程。
                </div>
              )}
            </main>
          </div>

          <div className="rounded-2xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-5">
            <div className="mb-3 text-sm font-medium">已挂载的本地知识库</div>
            <div className="grid gap-2 lg:grid-cols-2">
              {knowledge.map(file => (
                <div
                  className="flex items-center justify-between gap-3 rounded-xl bg-(--ui-chat-surface-background) px-3 py-2 text-xs"
                  key={file.path}
                >
                  <span className="truncate">{file.path}</span>
                  <span className={file.exists ? 'text-emerald-600' : 'text-red-500'}>
                    {file.exists ? '可用' : '缺失'}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

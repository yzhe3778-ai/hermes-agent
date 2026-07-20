import {
  type Approval,
  latestCompletedChinaDaysRange,
  type OptimizationPlan,
  type PatrolReport,
  type PatrolRun,
  type PatrolSchedule,
  type PlanExecution,
  type ProductSummary,
  type ScheduledPlanExecution,
  type StoreBrainAuditEvent,
  type StoreBrainSessionBridge,
  type StoreExperiment
} from '@hermes/shared'
import { useCallback, useEffect, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'

import type { StoreBrainM0Client } from './client'

function renderValue(value: unknown): string {
  if (Array.isArray(value)) {
    return value.join('、') || '空'
  }

  if (value === null || value === undefined) {
    return '未设置'
  }

  return String(value)
}

function formatFen(value: null | number): string {
  return value === null ? '未授权' : `¥${(value / 100).toFixed(2)}`
}

function defaultScheduledLocalValue(): string {
  const value = new Date(Date.now() + 15 * 60 * 1_000)
  value.setSeconds(0, 0)

  return new Date(value.getTime() - value.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}

export function patrolReportMarkdown(report: PatrolReport): string {
  const range = report.range
    ? `${report.range.from} 至 ${report.range.to}（${report.range.timezone}）`
    : '经营指标未授权'

  const priorities =
    report.priorities.length > 0
      ? report.priorities
          .map(
            (item, index) =>
              `${index + 1}. ${item.productTitle} / ${item.dimension}（${item.opportunityScore} 分）：${item.recommendation}`
          )
          .join('\n')
      : '暂无可执行优先建议'

  return [
    '# AI 店脑巡店报告',
    '',
    `- 报告 ID：${report.id}`,
    `- 数据截止：${report.dataAsOf}`,
    `- 指标区间：${range}`,
    `- 门店经营总览：${report.metricCompleteness.storeAggregateAvailable ? '已同步' : '暂不可用'}`,
    `- 商品级指标覆盖：${report.metricCompleteness.authorizedProductCount}/${report.metricCompleteness.totalProductCount} 个商品`,
    `- 在售商品：${report.summary.activeProducts}/${report.summary.totalProducts}`,
    `- 营业额：${formatFen(report.summary.grossMerchandiseValueFen)}`,
    `- 订单：${report.summary.orders ?? '未授权'}`,
    `- 客单价：${formatFen(report.summary.unitPriceFen)}`,
    `- 核销金额：${formatFen(report.summary.verifiedAmountFen ?? null)}`,
    `- 核销券数：${report.summary.verifiedOrders ?? '未授权'}`,
    `- 退款金额：${formatFen(report.summary.refundAmountFen ?? null)}`,
    `- 转化率：${report.summary.conversionRate === null ? '未授权' : `${(report.summary.conversionRate * 100).toFixed(2)}%`}`,
    '',
    '## 本轮优先事项',
    '',
    priorities,
    '',
    '> 指标为授权后台聚合值；建议仅用于人工决策，不代表因果提升。'
  ].join('\n')
}

export function PatrolApprovalTab({
  client,
  products,
  sessionBridge
}: {
  client: StoreBrainM0Client
  products: ProductSummary[]
  sessionBridge: StoreBrainSessionBridge
}) {
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [busyId, setBusyId] = useState<null | string>(null)
  const [confirmed, setConfirmed] = useState<Record<string, boolean>>({})
  const [error, setError] = useState<null | string>(null)
  const [executions, setExecutions] = useState<Record<string, PlanExecution>>({})
  const [notes, setNotes] = useState<Record<string, string>>({})
  const [plans, setPlans] = useState<Record<string, OptimizationPlan>>({})
  const [report, setReport] = useState<null | PatrolReport>(null)
  const [auditEvents, setAuditEvents] = useState<StoreBrainAuditEvent[]>([])
  const [cronExpression, setCronExpression] = useState('0 9 * * *')
  const [experiments, setExperiments] = useState<StoreExperiment[]>([])
  const [runs, setRuns] = useState<PatrolRun[]>([])
  const [schedule, setSchedule] = useState<null | PatrolSchedule>(null)
  const [scheduledExecutions, setScheduledExecutions] = useState<ScheduledPlanExecution[]>([])
  const [scheduledTimes, setScheduledTimes] = useState<Record<string, string>>({})
  const storeId = products[0]?.storeId ?? ''

  const loadApprovals = useCallback(async () => {
    const page = await client.listApprovals({ limit: 100 })

    const entries = await Promise.all(
      page.items.map(async approval => [approval.planId, await client.getOptimizationPlan(approval.planId)] as const)
    )

    setApprovals(page.items)
    setPlans(Object.fromEntries(entries))
  }, [client])

  const loadOperations = useCallback(async () => {
    if (!storeId) {
      return
    }

    const nextSchedule = await client.getPatrolSchedule(storeId)

    const [auditPage, experimentPages, scheduledPage] = await Promise.all([
      client.listAuditEvents({ limit: 100 }),
      Promise.all(products.map(product => client.listExperiments(product.id, { limit: 20 }))),
      client.listScheduledExecutions({ limit: 100 })
    ])

    setSchedule(nextSchedule)

    if (nextSchedule) {
      setCronExpression(nextSchedule.cronExpression === 'manual' ? '0 9 * * *' : nextSchedule.cronExpression)
      const runPage = await client.listPatrolRuns(nextSchedule.id, { limit: 50 })
      setRuns(runPage.items)
    }

    setAuditEvents(auditPage.items)
    setExperiments(experimentPages.flatMap(page => page.items))
    setScheduledExecutions(scheduledPage.items)
  }, [client, products, storeId])

  useEffect(() => {
    let cancelled = false
    void loadApprovals().catch(caught => {
      if (!cancelled) {
        setError(caught instanceof Error ? caught.message : '审批队列加载失败。')
      }
    })
    void loadOperations().catch(caught => {
      if (!cancelled) {
        setError(caught instanceof Error ? caught.message : '运行记录加载失败。')
      }
    })

    return () => {
      cancelled = true
    }
  }, [loadApprovals, loadOperations])

  async function saveSchedule() {
    if (!storeId || busyId) {
      return
    }

    setBusyId('schedule')
    setError(null)

    try {
      const saved = await client.updatePatrolSchedule(storeId, {
        cronExpression: cronExpression.trim(),
        enabled: schedule?.enabled ?? true,
        timezone: 'Asia/Shanghai'
      })

      setSchedule(saved)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '巡店计划保存失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function toggleSchedule() {
    if (!storeId || busyId) {
      return
    }

    setBusyId('schedule')
    setError(null)

    try {
      const saved = await client.updatePatrolSchedule(storeId, {
        cronExpression:
          schedule?.cronExpression === 'manual' ? cronExpression : (schedule?.cronExpression ?? cronExpression),
        enabled: !(schedule?.enabled ?? false),
        timezone: schedule?.timezone ?? 'Asia/Shanghai'
      })

      setSchedule(saved)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '巡店计划状态更新失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function deleteSchedule() {
    if (!storeId || !schedule || busyId || !window.confirm('删除 Hermes Cron 巡店计划？历史运行和审计会保留。')) {
      return
    }

    setBusyId('schedule')
    setError(null)

    try {
      await client.deletePatrolSchedule(storeId)
      setSchedule(null)
      setRuns([])
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '巡店计划删除失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function startPatrol() {
    if (!storeId || busyId) {
      return
    }

    setBusyId('patrol')
    setError(null)

    try {
      const status = await sessionBridge.verify()

      if (status.state !== 'connected') {
        throw new Error(status.statusMessage)
      }

      const range = latestCompletedChinaDaysRange()
      const snapshot = await sessionBridge.readSnapshot({ range })

      if (snapshot.selectedStoreId !== storeId) {
        throw new Error('当前登录门店与 AI 店脑工作区不一致。')
      }

      const sync = await client.startSync({
        range,
        resources: ['account', 'stores', 'products', 'business_metrics'],
        storeId
      })

      await client.ingestReadSnapshot(sync.id, snapshot)
      const run = await client.startPatrol(storeId)
      setRuns(current => [run, ...current.filter(item => item.id !== run.id)])
      await loadOperations()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '立即巡店失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function viewReport(run: PatrolRun) {
    if (busyId) {
      return
    }

    setBusyId(run.id)
    setError(null)

    try {
      setReport(await client.getPatrolReport(run.id))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '巡店报告加载失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function copyReport() {
    if (!report) {
      return
    }

    try {
      await navigator.clipboard.writeText(patrolReportMarkdown(report))
    } catch {
      setError('复制失败，请使用导出报告。')
    }
  }

  function exportReport() {
    if (!report) {
      return
    }

    const payload = patrolReportMarkdown(report)
    const url = URL.createObjectURL(new Blob([payload], { type: 'text/markdown;charset=utf-8' }))
    const anchor = document.createElement('a')
    anchor.download = `${report.id}.md`
    anchor.href = url
    anchor.click()
    URL.revokeObjectURL(url)
  }

  async function startExperiment(execution: PlanExecution) {
    if (busyId) {
      return
    }

    setBusyId(execution.id)
    setError(null)

    try {
      const experiment = await client.startExperiment(execution.planId)
      setExperiments(current => [experiment, ...current.filter(item => item.id !== experiment.id)])
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '实验创建失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function reviewExperiment(experiment: StoreExperiment, decision: 'keep' | 'rerun' | 'rollback') {
    const note = notes[experiment.id]?.trim()

    if (!note || busyId) {
      return
    }

    setBusyId(experiment.id)
    setError(null)

    try {
      const completed = await client.completeExperiment(experiment.id, { decision, note })
      setExperiments(current => current.map(item => (item.id === experiment.id ? completed : item)))

      if (decision === 'rollback') {
        await loadApprovals()
      }

      await loadOperations()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '实验复盘失败。')
    } finally {
      setBusyId(null)
    }
  }

  function exportAudit() {
    const payload = JSON.stringify(auditEvents, null, 2)
    const url = URL.createObjectURL(new Blob([payload], { type: 'application/json' }))
    const anchor = document.createElement('a')
    anchor.download = `ai-store-brain-audit-${new Date().toISOString().slice(0, 10)}.json`
    anchor.href = url
    anchor.click()
    URL.revokeObjectURL(url)
  }

  async function approveAndExecute(approval: Approval) {
    const plan = plans[approval.planId]

    if (!plan || !confirmed[approval.id] || busyId) {
      return
    }

    setBusyId(approval.id)
    setError(null)

    try {
      await client.approveApproval(approval.id, {
        confirmed: true,
        expectedPlanFingerprint: plan.baseline.fingerprint,
        ...(notes[approval.id]?.trim() ? { note: notes[approval.id].trim() } : {})
      })
      const prepared = await client.executePlan(plan.id)
      // The main process consumes the grant before clicking the platform and
      // verifies the result afterwards. The renderer never decides write authority.
      await sessionBridge.executeApprovedPlan(prepared.authorization)
      const verified = await client.getExecution(prepared.id)

      setExecutions(current => ({ ...current, [approval.id]: verified }))
      setApprovals(current => current.map(item => (item.id === approval.id ? { ...item, status: 'consumed' } : item)))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '审批执行未完成。')
      await loadApprovals().catch(() => undefined)
    } finally {
      setBusyId(null)
    }
  }

  async function approveAndSchedule(approval: Approval) {
    const plan = plans[approval.planId]
    const localValue = scheduledTimes[approval.id]

    if (!plan || !confirmed[approval.id] || !localValue || busyId) {
      return
    }

    setBusyId(approval.id)
    setError(null)

    try {
      const executeAt = new Date(localValue)

      if (Number.isNaN(executeAt.getTime())) {
        throw new Error('请选择有效的预约执行时间。')
      }

      const scheduled = await sessionBridge.scheduleApprovedPlan({
        approvalId: approval.id,
        confirmed: true,
        executeAt: executeAt.toISOString(),
        expectedPlanFingerprint: plan.baseline.fingerprint,
        ...(notes[approval.id]?.trim() ? { note: notes[approval.id].trim() } : {})
      })

      setScheduledExecutions(current => [scheduled, ...current.filter(item => item.id !== scheduled.id)])
      setApprovals(current =>
        current.map(item =>
          item.id === approval.id ? { ...item, approvedAt: new Date().toISOString(), status: 'approved' } : item
        )
      )
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '批准并预约未完成。')
      await loadApprovals().catch(() => undefined)
    } finally {
      setBusyId(null)
    }
  }

  async function reject(approval: Approval) {
    const plan = plans[approval.planId]
    const note = notes[approval.id]?.trim()

    if (!plan || !note || busyId) {
      return
    }

    setBusyId(approval.id)
    setError(null)

    try {
      const rejected = await client.rejectApproval(approval.id, {
        expectedPlanFingerprint: plan.baseline.fingerprint,
        note
      })

      setApprovals(current => current.map(item => (item.id === approval.id ? rejected : item)))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '驳回失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function requestRevision(approval: Approval) {
    const plan = plans[approval.planId]
    const note = notes[approval.id]?.trim()

    if (!plan || !note || busyId) {
      return
    }

    setBusyId(approval.id)
    setError(null)

    try {
      const revised = await client.requestApprovalRevision(approval.id, {
        expectedPlanFingerprint: plan.baseline.fingerprint,
        note
      })

      setApprovals(current => current.map(item => (item.id === approval.id ? revised : item)))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '请求修改失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function rollback(execution: PlanExecution) {
    if (busyId) {
      return
    }

    setBusyId(execution.id)
    setError(null)

    try {
      await client.createRollback(execution.id)
      await loadApprovals()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '回滚审批创建失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function retryFailed(execution: PlanExecution) {
    if (busyId) {
      return
    }

    setBusyId(execution.id)
    setError(null)

    try {
      await client.retryExecution(execution.id)
      await loadApprovals()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '失败字段重试审批创建失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function verifyManualHandling(execution: PlanExecution) {
    const plan = plans[execution.planId]
    const product = products.find(item => item.id === plan?.productId)

    if (!plan || !product || busyId) {
      return
    }

    setBusyId(execution.id)
    setError(null)

    try {
      const status = await sessionBridge.verify()

      if (status.state !== 'connected') {
        throw new Error(status.statusMessage)
      }

      const snapshot = await sessionBridge.readSnapshot()

      const platformProduct = snapshot.products.find(item => item.platformProductId === product.platformProductId)

      if (!platformProduct) {
        throw new Error('当前门店重读结果中没有找到该商品。')
      }

      const verified = await client.verifyManualExecution(execution.id, {
        content: platformProduct.content,
        platformProductId: platformProduct.platformProductId
      })

      setExecutions(current => ({ ...current, [execution.approvalId]: verified }))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '人工处理后的线上重读验证失败。')
    } finally {
      setBusyId(null)
    }
  }

  async function verifyPendingReview(execution: PlanExecution) {
    const plan = plans[execution.planId]
    const product = products.find(item => item.id === plan?.productId)

    if (!plan || !product || busyId) {
      return
    }

    setBusyId(execution.id)
    setError(null)

    try {
      const verified = await sessionBridge.verifyPendingReview({
        executionId: execution.id,
        platformProductId: product.platformProductId
      })

      setExecutions(current => ({ ...current, [execution.approvalId]: verified }))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '平台审核结果重读失败。')
    } finally {
      setBusyId(null)
    }
  }

  const pending = approvals.filter(approval => approval.status === 'pending')

  return (
    <div className="grid gap-4" data-testid="patrol-approval-tab">
      <Alert>
        <Codicon name="lock" />
        <AlertTitle>平台写入默认关闭，每个方案都要人工审批</AlertTitle>
        <AlertDescription>
          当前真实站点适配器只开放单个低风险标题字段；价格、封面、上下架和批量写入仍保持关闭。若平台要求异步审核，提交前会再次确认；新标题在线验真前不会开放恢复审批。
        </AlertDescription>
      </Alert>

      <section className="rounded-xl border bg-background p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">巡店计划</h2>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">
              映射 Hermes Cron {schedule?.cronJobId ? `· Job ${schedule.cronJobId}` : '· 尚未创建'}
              ；到期任务只允许同步后分析、生成草稿和提醒。
            </p>
          </div>
          <div className="flex gap-2">
            <Button disabled={busyId !== null} onClick={() => void startPatrol()} size="sm">
              <Codicon name="run" />
              立即巡店
            </Button>
            {schedule && (
              <Button disabled={busyId !== null} onClick={() => void toggleSchedule()} size="sm" variant="outline">
                {schedule.enabled ? '暂停计划' : '恢复计划'}
              </Button>
            )}
            {schedule && (
              <Button disabled={busyId !== null} onClick={() => void deleteSchedule()} size="sm" variant="outline">
                删除计划
              </Button>
            )}
          </div>
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-[1fr_auto]">
          <Input
            aria-label="巡店 Cron 表达式"
            onChange={event => setCronExpression(event.target.value)}
            placeholder="0 9 * * *"
            value={cronExpression}
          />
          <Button
            disabled={!cronExpression.trim() || busyId !== null}
            onClick={() => void saveSchedule()}
            size="sm"
            variant="outline"
          >
            <Codicon name="save" />
            保存巡店计划
          </Button>
        </div>
        <p className="mt-2 text-xs text-(--ui-text-tertiary)">
          时区：Asia/Shanghai · 自动动作：验证新鲜度、诊断、草稿、提醒；禁止自动批准或写平台。
        </p>
        {schedule && (
          <p className="mt-2 text-xs text-(--ui-text-tertiary)">
            下次运行：{schedule.nextRunAt ? new Date(schedule.nextRunAt).toLocaleString('zh-CN') : '已暂停'} ·
            上次运行：{schedule.lastRunAt ? new Date(schedule.lastRunAt).toLocaleString('zh-CN') : '尚未运行'}
          </p>
        )}
      </section>

      {runs.length > 0 && (
        <section className="rounded-xl border bg-background p-5">
          <h2 className="text-sm font-semibold">巡店运行记录</h2>
          <div className="mt-3 grid gap-2">
            {runs.map(run => (
              <div className="rounded-lg border px-3 py-2 text-sm" key={run.id}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>{run.id}</span>
                  <div className="flex items-center gap-2">
                    <span className="text-(--ui-text-tertiary)">
                      {run.status} · 诊断 {run.diagnosesCreated} 条 · {run.durationMs ?? '—'} ms
                    </span>
                    <Button
                      disabled={busyId !== null || ['queued', 'running'].includes(run.status)}
                      onClick={() => void viewReport(run)}
                      size="sm"
                      variant="outline"
                    >
                      查看报告
                    </Button>
                  </div>
                </div>
                <details className="mt-2 rounded-md bg-muted/25 px-3 py-2 text-xs">
                  <summary className="cursor-pointer text-(--ui-text-secondary)">运行轨迹与失败摘要</summary>
                  <p className="mt-2 break-all text-(--ui-text-tertiary)">
                    Trace：{run.traceId ?? '旧记录未提供'} · 模型：{run.modelRef ?? '旧记录未提供'} · 成本：¥
                    {((run.costFen ?? 0) / 100).toFixed(2)}
                  </p>
                  {run.errorCode && (
                    <p className="mt-1 text-destructive">
                      {run.errorCode}：{run.errorMessage ?? '未提供失败摘要'}
                    </p>
                  )}
                  <ol className="mt-2 grid gap-1">
                    {(run.steps ?? []).map((step, index) => (
                      <li key={`${step.name}-${step.productId ?? index}`}>
                        {index + 1}. {step.name} · {step.status} · {step.detail}
                      </li>
                    ))}
                  </ol>
                </details>
              </div>
            ))}
          </div>
        </section>
      )}

      {report && (
        <section className="rounded-xl border bg-background p-5" data-testid="patrol-report">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold">巡店报告</h2>
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                数据截止 {new Date(report.dataAsOf).toLocaleString('zh-CN')} · 门店总览{' '}
                {report.metricCompleteness.storeAggregateAvailable ? '已同步' : '暂不可用'} · 商品级指标{' '}
                {report.metricCompleteness.authorizedProductCount}/{report.metricCompleteness.totalProductCount}
              </p>
            </div>
            <div className="flex gap-2">
              <Button onClick={() => void copyReport()} size="sm" variant="outline">
                <Codicon name="copy" />
                复制报告
              </Button>
              <Button onClick={exportReport} size="sm" variant="outline">
                <Codicon name="export" />
                导出报告
              </Button>
            </div>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-4">
            <div className="rounded-lg bg-muted/35 p-3">
              <p className="text-xs text-(--ui-text-tertiary)">营业额</p>
              <p className="mt-1 text-sm font-semibold">{formatFen(report.summary.grossMerchandiseValueFen)}</p>
            </div>
            <div className="rounded-lg bg-muted/35 p-3">
              <p className="text-xs text-(--ui-text-tertiary)">订单</p>
              <p className="mt-1 text-sm font-semibold">{report.summary.orders ?? '未授权'}</p>
            </div>
            <div className="rounded-lg bg-muted/35 p-3">
              <p className="text-xs text-(--ui-text-tertiary)">客单价</p>
              <p className="mt-1 text-sm font-semibold">{formatFen(report.summary.unitPriceFen)}</p>
            </div>
            <div className="rounded-lg bg-muted/35 p-3">
              <p className="text-xs text-(--ui-text-tertiary)">转化率</p>
              <p className="mt-1 text-sm font-semibold">
                {report.summary.conversionRate === null
                  ? '未授权'
                  : `${(report.summary.conversionRate * 100).toFixed(2)}%`}
              </p>
            </div>
          </div>
          <div className="mt-4 grid gap-2">
            <h3 className="text-xs font-semibold">本轮最多先做 3 件事</h3>
            {report.priorities.map((priority, index) => (
              <div className="rounded-lg border p-3 text-sm" key={`${priority.productId}-${priority.dimension}`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">
                    {index + 1}. {priority.productTitle} · {priority.dimension}
                  </span>
                  <Badge variant="outline">{priority.opportunityScore} 分</Badge>
                </div>
                <p className="mt-1 text-xs text-(--ui-text-secondary)">{priority.recommendation}</p>
                <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                  证据 {priority.evidenceIds.length} 条 · {priority.severity}
                </p>
              </div>
            ))}
            {report.priorities.length === 0 && <p className="text-sm text-(--ui-text-tertiary)">暂无可执行优先建议</p>}
          </div>
          <p className="mt-4 text-xs text-(--ui-text-tertiary)">
            指标区间：
            {report.range
              ? `${new Date(report.range.from).toLocaleDateString('zh-CN')} 至 ${new Date(report.range.to).toLocaleDateString('zh-CN')}（${report.range.timezone}）`
              : '经营指标未授权'}
            。建议用于人工决策，不宣称因果提升。
          </p>
        </section>
      )}

      <section className="rounded-xl border bg-background p-5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">待审批方案</h2>
          <Badge variant="outline">{pending.length} 条</Badge>
        </div>
        <div className="mt-4 grid gap-3">
          {pending.map(approval => {
            const plan = plans[approval.planId]
            const product = products.find(item => item.id === plan?.productId)

            if (!plan) {
              return null
            }

            return (
              <article className="rounded-xl border p-4" key={approval.id}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold">{product?.content.title ?? plan.productId}</p>
                    <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                      审批 {approval.id} · 到期 {new Date(approval.expiresAt).toLocaleString('zh-CN')}
                    </p>
                  </div>
                  <Badge>低风险单字段</Badge>
                </div>
                <div className="mt-3 grid gap-2">
                  {plan.changes.map(change => (
                    <div
                      className="grid gap-1 rounded-lg bg-muted/35 p-3 text-sm sm:grid-cols-[6rem_1fr]"
                      key={change.field}
                    >
                      <span className="text-(--ui-text-tertiary)">{change.field}</span>
                      <span>
                        {renderValue(plan.baseline.content[change.field === 'title' ? 'title' : 'description'])} →{' '}
                        {renderValue(change.proposedValue)}
                      </span>
                    </div>
                  ))}
                </div>
                <div className="mt-3 rounded-lg border border-dashed p-3 text-xs text-(--ui-text-secondary)">
                  目标：{plan.strategy.targetMetric}（{plan.strategy.expectedDirection}） · 建议实验{' '}
                  {plan.strategy.suggestedExperimentDays} 天<br />
                  停止条件：{plan.strategy.stopCondition}
                  <br />
                  回滚点：{plan.strategy.rollbackPoint}
                </div>
                <Input
                  aria-label={`审批批注 ${approval.id}`}
                  className="mt-3"
                  onChange={event => setNotes(current => ({ ...current, [approval.id]: event.target.value }))}
                  placeholder="审批批注；驳回时必填"
                  value={notes[approval.id] ?? ''}
                />
                <label className="mt-3 flex items-start gap-2 text-sm">
                  <input
                    checked={confirmed[approval.id] === true}
                    onChange={event => setConfirmed(current => ({ ...current, [approval.id]: event.target.checked }))}
                    type="checkbox"
                  />
                  我已核对字段 Diff、线上基线和风险，并确认批准后立即执行或按所选时间预约。
                </label>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button
                    disabled={!confirmed[approval.id] || busyId !== null}
                    onClick={() => void approveAndExecute(approval)}
                    size="sm"
                  >
                    <Codicon name="run-all" />
                    批准并执行
                  </Button>
                  <Input
                    aria-label={`预约执行时间 ${approval.id}`}
                    className="h-8 w-auto"
                    min={defaultScheduledLocalValue()}
                    onChange={event =>
                      setScheduledTimes(current => ({ ...current, [approval.id]: event.target.value }))
                    }
                    type="datetime-local"
                    value={scheduledTimes[approval.id] ?? ''}
                  />
                  <Button
                    disabled={!confirmed[approval.id] || !scheduledTimes[approval.id] || busyId !== null}
                    onClick={() => void approveAndSchedule(approval)}
                    size="sm"
                    variant="outline"
                  >
                    <Codicon name="clock" />
                    批准并预约
                  </Button>
                  <Button
                    disabled={!notes[approval.id]?.trim() || busyId !== null}
                    onClick={() => void reject(approval)}
                    size="sm"
                    variant="outline"
                  >
                    <Codicon name="close" />
                    驳回
                  </Button>
                  <Button
                    disabled={!notes[approval.id]?.trim() || busyId !== null}
                    onClick={() => void requestRevision(approval)}
                    size="sm"
                    variant="outline"
                  >
                    <Codicon name="edit" />
                    请求修改
                  </Button>
                </div>
              </article>
            )
          })}
          {pending.length === 0 && (
            <div className="grid min-h-36 place-items-center rounded-xl border border-dashed text-sm text-(--ui-text-tertiary)">
              当前没有待审批方案
            </div>
          )}
        </div>
      </section>

      {scheduledExecutions.length > 0 && (
        <section className="rounded-xl border bg-background p-5" data-testid="scheduled-executions">
          <h2 className="text-sm font-semibold">预约执行</h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">
            到点由 Hermes Desktop 领取一次性授权；桌面端关闭时会在下次启动后处理。失败即停止，不自动反复写平台。
          </p>
          <div className="mt-3 grid gap-2">
            {scheduledExecutions.map(item => (
              <div
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-sm"
                key={item.id}
              >
                <span>
                  {new Date(item.executeAt).toLocaleString('zh-CN')} · {item.planId}
                </span>
                <span className="text-(--ui-text-tertiary)">
                  {item.status}
                  {item.errorCode ? ` · ${item.errorCode}` : ''}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {Object.values(executions).length > 0 && (
        <section className="rounded-xl border bg-background p-5">
          <h2 className="text-sm font-semibold">本次执行与重读验证</h2>
          <div className="mt-3 grid gap-3">
            {Object.values(executions).map(execution => (
              <article className="rounded-lg border p-3" key={execution.id}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">{execution.id}</span>
                  <Badge variant="outline">{execution.status}</Badge>
                </div>
                <p className="mt-2 text-xs text-(--ui-text-tertiary)">
                  {execution.fieldResults.map(item => `${item.field}: ${item.status}`).join(' · ')}
                </p>
                {execution.status === 'running' &&
                  execution.fieldResults.some(item => item.status === 'pending_review') && (
                    <Button
                      className="mt-3"
                      disabled={busyId !== null}
                      onClick={() => void verifyPendingReview(execution)}
                      size="sm"
                      variant="outline"
                    >
                      <Codicon name="sync" />
                      检查平台审核结果
                    </Button>
                  )}
                {['succeeded', 'partial'].includes(execution.status) && (
                  <Button
                    className="mt-3"
                    disabled={busyId !== null}
                    onClick={() => void rollback(execution)}
                    size="sm"
                    variant="outline"
                  >
                    <Codicon name="discard" />
                    创建回滚审批
                  </Button>
                )}
                {['failed', 'partial', 'verification_unknown'].includes(execution.status) && (
                  <Button
                    className="mt-3"
                    disabled={busyId !== null}
                    onClick={() => void retryFailed(execution)}
                    size="sm"
                    variant="outline"
                  >
                    <Codicon name="debug-rerun" />
                    重试失败字段
                  </Button>
                )}
                {['failed', 'partial', 'verification_unknown'].includes(execution.status) && (
                  <Button
                    className="ml-2 mt-3"
                    disabled={busyId !== null}
                    onClick={() => void verifyManualHandling(execution)}
                    size="sm"
                    variant="outline"
                  >
                    <Codicon name="verified" />
                    人工处理后重读
                  </Button>
                )}
                {execution.status === 'succeeded' && (
                  <Button
                    className="ml-2 mt-3"
                    disabled={busyId !== null}
                    onClick={() => void startExperiment(execution)}
                    size="sm"
                    variant="outline"
                  >
                    <Codicon name="beaker" />
                    开始效果实验
                  </Button>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {experiments.length > 0 && (
        <section className="rounded-xl border bg-background p-5">
          <h2 className="text-sm font-semibold">效果实验</h2>
          <div className="mt-3 grid gap-2">
            {experiments.map(experiment => (
              <div className="rounded-lg border px-3 py-3 text-sm" key={experiment.id}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>
                    {experiment.metric} · {experiment.planId}
                  </span>
                  <Badge variant="outline">{experiment.status}</Badge>
                </div>
                <p className="mt-2 text-xs text-(--ui-text-tertiary)">
                  变量：{experiment.strategy.variables.join('、')} · 周期 {experiment.strategy.durationDays} 天 · 利润线{' '}
                  {(experiment.strategy.profitGuardRate * 100).toFixed(0)}%
                </p>
                <p className="mt-1 text-xs text-(--ui-text-tertiary)">停止条件：{experiment.strategy.stopCondition}</p>
                {experiment.result && (
                  <p className="mt-2 text-xs text-(--ui-text-secondary)">{experiment.result.interpretation}</p>
                )}
                {experiment.status === 'running' && (
                  <>
                    <Input
                      aria-label={`实验复盘说明 ${experiment.id}`}
                      className="mt-3"
                      onChange={event => setNotes(current => ({ ...current, [experiment.id]: event.target.value }))}
                      placeholder="填写观察结果和复盘说明"
                      value={notes[experiment.id] ?? ''}
                    />
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Button
                        disabled={!notes[experiment.id]?.trim() || busyId !== null}
                        onClick={() => void reviewExperiment(experiment, 'keep')}
                        size="sm"
                        variant="outline"
                      >
                        保留方案
                      </Button>
                      <Button
                        disabled={!notes[experiment.id]?.trim() || busyId !== null}
                        onClick={() => void reviewExperiment(experiment, 'rerun')}
                        size="sm"
                        variant="outline"
                      >
                        再实验
                      </Button>
                      <Button
                        disabled={!notes[experiment.id]?.trim() || busyId !== null}
                        onClick={() => void reviewExperiment(experiment, 'rollback')}
                        size="sm"
                        variant="outline"
                      >
                        转回滚审批
                      </Button>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-xl border bg-background p-5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">审计中心</h2>
          <Button disabled={auditEvents.length === 0} onClick={exportAudit} size="sm" variant="outline">
            <Codicon name="export" />
            导出审计
          </Button>
        </div>
        <div className="mt-3 grid gap-2">
          {auditEvents.slice(0, 20).map(event => (
            <div
              className="grid gap-1 rounded-lg border px-3 py-2 text-sm sm:grid-cols-[10rem_1fr_auto]"
              key={event.id}
            >
              <span className="text-(--ui-text-tertiary)">{event.action}</span>
              <span>{event.summary}</span>
              <Badge variant="outline">{event.outcome}</Badge>
            </div>
          ))}
          {auditEvents.length === 0 && <p className="text-sm text-(--ui-text-tertiary)">暂无审计记录</p>}
        </div>
      </section>

      {error && <p className="rounded-lg border border-destructive/40 p-3 text-sm text-destructive">{error}</p>}
    </div>
  )
}

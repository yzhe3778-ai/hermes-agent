import type {
  Approval,
  OptimizationPlan,
  PatrolRun,
  PatrolSchedule,
  PlanExecution,
  ProductSummary,
  StoreBrainAuditEvent,
  StoreBrainSessionBridge,
  StoreExperiment
} from '@hermes/shared'
import { useCallback, useEffect, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'

import type { StoreBrainM0Client } from './client'

function renderValue(value: unknown): string {
  if (Array.isArray(value)) {return value.join('、') || '空'}

  if (value === null || value === undefined) {return '未设置'}

  return String(value)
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
  const [auditEvents, setAuditEvents] = useState<StoreBrainAuditEvent[]>([])
  const [cronExpression, setCronExpression] = useState('0 9 * * *')
  const [experiments, setExperiments] = useState<StoreExperiment[]>([])
  const [runs, setRuns] = useState<PatrolRun[]>([])
  const [schedule, setSchedule] = useState<null | PatrolSchedule>(null)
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
    if (!storeId) {return}
    const nextSchedule = await client.getPatrolSchedule(storeId)

    const [auditPage, experimentPages] = await Promise.all([
      client.listAuditEvents({ limit: 100 }),
      Promise.all(products.map(product => client.listExperiments(product.id, { limit: 20 })))
    ])

    setSchedule(nextSchedule)

    if (nextSchedule) {
      setCronExpression(nextSchedule.cronExpression === 'manual' ? '0 9 * * *' : nextSchedule.cronExpression)
      const runPage = await client.listPatrolRuns(nextSchedule.id, { limit: 50 })
      setRuns(runPage.items)
    }

    setAuditEvents(auditPage.items)
    setExperiments(experimentPages.flatMap(page => page.items))
  }, [client, products, storeId])

  useEffect(() => {
    let cancelled = false
    void loadApprovals().catch(caught => {
      if (!cancelled) {setError(caught instanceof Error ? caught.message : '审批队列加载失败。')}
    })
    void loadOperations().catch(caught => {
      if (!cancelled) {setError(caught instanceof Error ? caught.message : '运行记录加载失败。')}
    })

    return () => {
      cancelled = true
    }
  }, [loadApprovals, loadOperations])

  async function saveSchedule() {
    if (!storeId || busyId) {return}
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
    if (!storeId || busyId) {return}
    setBusyId('schedule')
    setError(null)

    try {
      const saved = await client.updatePatrolSchedule(storeId, {
        cronExpression: schedule?.cronExpression === 'manual' ? cronExpression : schedule?.cronExpression ?? cronExpression,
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
    if (
      !storeId ||
      !schedule ||
      busyId ||
      !window.confirm('删除 Hermes Cron 巡店计划？历史运行和审计会保留。')
    ) {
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
    if (!storeId || busyId) {return}
    setBusyId('patrol')
    setError(null)

    try {
      const status = await sessionBridge.verify()

      if (status.state !== 'connected') {throw new Error(status.statusMessage)}
      const snapshot = await sessionBridge.readSnapshot()

      if (snapshot.selectedStoreId !== storeId) {throw new Error('当前登录门店与 AI 店脑工作区不一致。')}
      const to = new Date()
      const from = new Date(to.getTime() - 7 * 24 * 60 * 60 * 1_000)

      const sync = await client.startSync({
        range: { from: from.toISOString(), timezone: 'Asia/Shanghai', to: to.toISOString() },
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

  async function startExperiment(execution: PlanExecution) {
    if (busyId) {return}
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

  async function reviewExperiment(
    experiment: StoreExperiment,
    decision: 'keep' | 'rerun' | 'rollback'
  ) {
    const note = notes[experiment.id]?.trim()

    if (!note || busyId) {return}
    setBusyId(experiment.id)
    setError(null)

    try {
      const completed = await client.completeExperiment(experiment.id, { decision, note })
      setExperiments(current => current.map(item => (item.id === experiment.id ? completed : item)))

      if (decision === 'rollback') {await loadApprovals()}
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

    if (!plan || !confirmed[approval.id] || busyId) {return}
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

  async function reject(approval: Approval) {
    const plan = plans[approval.planId]
    const note = notes[approval.id]?.trim()

    if (!plan || !note || busyId) {return}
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

    if (!plan || !note || busyId) {return}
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
    if (busyId) {return}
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
    if (busyId) {return}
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

    if (!plan || !product || busyId) {return}
    setBusyId(execution.id)
    setError(null)

    try {
      const status = await sessionBridge.verify()

      if (status.state !== 'connected') {throw new Error(status.statusMessage)}
      const snapshot = await sessionBridge.readSnapshot()

      const platformProduct = snapshot.products.find(
        item => item.platformProductId === product.platformProductId
      )

      if (!platformProduct) {throw new Error('当前门店重读结果中没有找到该商品。')}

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

  const pending = approvals.filter(approval => approval.status === 'pending')

  return (
    <div className="grid gap-4" data-testid="patrol-approval-tab">
      <Alert>
        <Codicon name="lock" />
        <AlertTitle>平台写入默认关闭，每个方案都要人工审批</AlertTitle>
        <AlertDescription>
          当前真实站点适配器只开放单个低风险标题字段；价格、封面、上下架和批量写入仍保持关闭。执行前重验基线，执行后重读线上值。
        </AlertDescription>
      </Alert>

      <section className="rounded-xl border bg-background p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">巡店计划</h2>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">
              映射 Hermes Cron {schedule?.cronJobId ? `· Job ${schedule.cronJobId}` : '· 尚未创建'}；到期任务只允许同步后分析、生成草稿和提醒。
            </p>
          </div>
          <div className="flex gap-2">
            <Button disabled={busyId !== null} onClick={() => void startPatrol()} size="sm"><Codicon name="run" />立即巡店</Button>
            {schedule && <Button disabled={busyId !== null} onClick={() => void toggleSchedule()} size="sm" variant="outline">{schedule.enabled ? '暂停计划' : '恢复计划'}</Button>}
            {schedule && <Button disabled={busyId !== null} onClick={() => void deleteSchedule()} size="sm" variant="outline">删除计划</Button>}
          </div>
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-[1fr_auto]">
          <Input aria-label="巡店 Cron 表达式" onChange={event => setCronExpression(event.target.value)} placeholder="0 9 * * *" value={cronExpression} />
          <Button disabled={!cronExpression.trim() || busyId !== null} onClick={() => void saveSchedule()} size="sm" variant="outline"><Codicon name="save" />保存巡店计划</Button>
        </div>
        <p className="mt-2 text-xs text-(--ui-text-tertiary)">时区：Asia/Shanghai · 自动动作：验证新鲜度、诊断、草稿、提醒；禁止自动批准或写平台。</p>
        {schedule && <p className="mt-2 text-xs text-(--ui-text-tertiary)">下次运行：{schedule.nextRunAt ? new Date(schedule.nextRunAt).toLocaleString('zh-CN') : '已暂停'} · 上次运行：{schedule.lastRunAt ? new Date(schedule.lastRunAt).toLocaleString('zh-CN') : '尚未运行'}</p>}
      </section>

      {runs.length > 0 && (
        <section className="rounded-xl border bg-background p-5">
          <h2 className="text-sm font-semibold">巡店运行记录</h2>
          <div className="mt-3 grid gap-2">
            {runs.map(run => <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-sm" key={run.id}><span>{run.id}</span><span className="text-(--ui-text-tertiary)">{run.status} · 诊断 {run.diagnosesCreated} 条</span></div>)}
          </div>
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

            if (!plan) {return null}

            return (
              <article className="rounded-xl border p-4" key={approval.id}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold">{product?.content.title ?? plan.productId}</p>
                    <p className="mt-1 text-xs text-(--ui-text-tertiary)">审批 {approval.id} · 到期 {new Date(approval.expiresAt).toLocaleString('zh-CN')}</p>
                  </div>
                  <Badge>低风险单字段</Badge>
                </div>
                <div className="mt-3 grid gap-2">
                  {plan.changes.map(change => (
                    <div className="grid gap-1 rounded-lg bg-muted/35 p-3 text-sm sm:grid-cols-[6rem_1fr]" key={change.field}>
                      <span className="text-(--ui-text-tertiary)">{change.field}</span>
                      <span>{renderValue(plan.baseline.content[change.field === 'title' ? 'title' : 'description'])} → {renderValue(change.proposedValue)}</span>
                    </div>
                  ))}
                </div>
                <div className="mt-3 rounded-lg border border-dashed p-3 text-xs text-(--ui-text-secondary)">
                  目标：{plan.strategy.targetMetric}（{plan.strategy.expectedDirection}） · 建议实验 {plan.strategy.suggestedExperimentDays} 天<br />
                  停止条件：{plan.strategy.stopCondition}<br />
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
                  我已核对字段 Diff、线上基线和风险，并确认批准后立即执行。
                </label>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button disabled={!confirmed[approval.id] || busyId !== null} onClick={() => void approveAndExecute(approval)} size="sm"><Codicon name="run-all" />批准并执行</Button>
                  <Button disabled={!notes[approval.id]?.trim() || busyId !== null} onClick={() => void reject(approval)} size="sm" variant="outline"><Codicon name="close" />驳回</Button>
                  <Button disabled={!notes[approval.id]?.trim() || busyId !== null} onClick={() => void requestRevision(approval)} size="sm" variant="outline"><Codicon name="edit" />请求修改</Button>
                </div>
              </article>
            )
          })}
          {pending.length === 0 && <div className="grid min-h-36 place-items-center rounded-xl border border-dashed text-sm text-(--ui-text-tertiary)">当前没有待审批方案</div>}
        </div>
      </section>

      {Object.values(executions).length > 0 && (
        <section className="rounded-xl border bg-background p-5">
          <h2 className="text-sm font-semibold">本次执行与重读验证</h2>
          <div className="mt-3 grid gap-3">
            {Object.values(executions).map(execution => (
              <article className="rounded-lg border p-3" key={execution.id}>
                <div className="flex items-center justify-between gap-2"><span className="text-sm font-medium">{execution.id}</span><Badge variant="outline">{execution.status}</Badge></div>
                <p className="mt-2 text-xs text-(--ui-text-tertiary)">{execution.fieldResults.map(item => `${item.field}: ${item.status}`).join(' · ')}</p>
                {['succeeded', 'partial'].includes(execution.status) && <Button className="mt-3" disabled={busyId !== null} onClick={() => void rollback(execution)} size="sm" variant="outline"><Codicon name="discard" />创建回滚审批</Button>}
                {['failed', 'partial', 'verification_unknown'].includes(execution.status) && <Button className="mt-3" disabled={busyId !== null} onClick={() => void retryFailed(execution)} size="sm" variant="outline"><Codicon name="debug-rerun" />重试失败字段</Button>}
                {['failed', 'partial', 'verification_unknown'].includes(execution.status) && <Button className="ml-2 mt-3" disabled={busyId !== null} onClick={() => void verifyManualHandling(execution)} size="sm" variant="outline"><Codicon name="verified" />人工处理后重读</Button>}
                {execution.status === 'succeeded' && <Button className="ml-2 mt-3" disabled={busyId !== null} onClick={() => void startExperiment(execution)} size="sm" variant="outline"><Codicon name="beaker" />开始效果实验</Button>}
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
                <div className="flex flex-wrap items-center justify-between gap-2"><span>{experiment.metric} · {experiment.planId}</span><Badge variant="outline">{experiment.status}</Badge></div>
                <p className="mt-2 text-xs text-(--ui-text-tertiary)">变量：{experiment.strategy.variables.join('、')} · 周期 {experiment.strategy.durationDays} 天 · 利润线 {(experiment.strategy.profitGuardRate * 100).toFixed(0)}%</p>
                <p className="mt-1 text-xs text-(--ui-text-tertiary)">停止条件：{experiment.strategy.stopCondition}</p>
                {experiment.result && <p className="mt-2 text-xs text-(--ui-text-secondary)">{experiment.result.interpretation}</p>}
                {experiment.status === 'running' && (
                  <>
                    <Input aria-label={`实验复盘说明 ${experiment.id}`} className="mt-3" onChange={event => setNotes(current => ({ ...current, [experiment.id]: event.target.value }))} placeholder="填写观察结果和复盘说明" value={notes[experiment.id] ?? ''} />
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Button disabled={!notes[experiment.id]?.trim() || busyId !== null} onClick={() => void reviewExperiment(experiment, 'keep')} size="sm" variant="outline">保留方案</Button>
                      <Button disabled={!notes[experiment.id]?.trim() || busyId !== null} onClick={() => void reviewExperiment(experiment, 'rerun')} size="sm" variant="outline">再实验</Button>
                      <Button disabled={!notes[experiment.id]?.trim() || busyId !== null} onClick={() => void reviewExperiment(experiment, 'rollback')} size="sm" variant="outline">转回滚审批</Button>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-xl border bg-background p-5">
        <div className="flex items-center justify-between gap-2"><h2 className="text-sm font-semibold">审计中心</h2><Button disabled={auditEvents.length === 0} onClick={exportAudit} size="sm" variant="outline"><Codicon name="export" />导出审计</Button></div>
        <div className="mt-3 grid gap-2">
          {auditEvents.slice(0, 20).map(event => <div className="grid gap-1 rounded-lg border px-3 py-2 text-sm sm:grid-cols-[10rem_1fr_auto]" key={event.id}><span className="text-(--ui-text-tertiary)">{event.action}</span><span>{event.summary}</span><Badge variant="outline">{event.outcome}</Badge></div>)}
          {auditEvents.length === 0 && <p className="text-sm text-(--ui-text-tertiary)">暂无审计记录</p>}
        </div>
      </section>

      {error && <p className="rounded-lg border border-destructive/40 p-3 text-sm text-destructive">{error}</p>}
    </div>
  )
}

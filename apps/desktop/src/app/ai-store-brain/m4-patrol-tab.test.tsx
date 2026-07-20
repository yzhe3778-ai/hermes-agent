import type { Approval, OptimizationPlan, ProductSummary } from '@hermes/shared'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { PatrolApprovalTab } from './patrol-tab'

afterEach(() => cleanup())

const capturedAt = '2026-07-20T00:00:00Z'

const content = {
  benefits: [],
  coverImageUrl: null,
  description: '下午茶',
  priceFen: 8800,
  tags: [],
  title: '双人下午茶'
}

const product: ProductSummary = {
  content,
  freshnessAt: capturedAt,
  id: 'product-1',
  metrics: {
    conversionRate: null,
    grossMerchandiseValueFen: null,
    impressions: null,
    orders: null,
    range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
    refunds: null,
    unitPriceFen: null,
    visitors: null
  },
  platformDisplayedSales: 32,
  platformProductId: 'platform-1',
  status: 'active',
  storeId: 'store-1',
  updatedAt: capturedAt
}

const plan: OptimizationPlan = {
  baseline: { capturedAt, content, fingerprint: 'fingerprint-1', productId: product.id },
  changes: [
    {
      field: 'title',
      proposedValue: '杭州双人功夫茶体验',
      rationale: '低风险单字段测试',
      sourceEvidenceIds: []
    }
  ],
  createdAt: capturedAt,
  economics: { costFen: null, minMarginRate: 0.3 },
  id: 'plan-1',
  peerGroupId: null,
  productId: product.id,
  strategy: {
    expectedDirection: 'increase',
    riskNote: '先验证单一变量',
    rollbackPoint: '恢复执行前快照',
    stopCondition: '转化连续两天下降时停止',
    suggestedExperimentDays: 7,
    targetMetric: 'conversion_rate'
  },
  status: 'pending_approval',
  updatedAt: capturedAt,
  validation: [{ code: 'READY', field: null, message: '检查通过', severity: 'info' }]
}

const approval: Approval = {
  approvedAt: null,
  createdAt: capturedAt,
  expiresAt: '2026-07-21T00:00:00Z',
  id: 'approval-1',
  planId: plan.id,
  reviewerNote: null,
  status: 'pending'
}

describe('巡店与审批页', () => {
  it('必须明确确认后才用一次性授权执行，并能创建回滚审批', async () => {
    const execution = {
      approvalId: approval.id,
      baselineFingerprint: plan.baseline.fingerprint,
      completedAt: capturedAt,
      createdAt: capturedAt,
      fieldResults: [
        { errorCode: null, field: 'title' as const, status: 'succeeded' as const, verifiedAt: capturedAt }
      ],
      id: 'execution-1',
      planId: plan.id,
      rollbackOfExecutionId: null,
      status: 'succeeded' as const
    }

    const client = {
      approveApproval: vi.fn(async () => ({ ...approval, approvedAt: capturedAt, status: 'approved' as const })),
      createRollback: vi.fn(async () => ({ ...plan, id: 'rollback-plan-1', status: 'pending_approval' as const })),
      getOptimizationPlan: vi.fn(async () => plan),
      listApprovals: vi.fn(async () => ({ items: [approval], nextCursor: null })),
      rejectApproval: vi.fn()
    }

    const sessionBridge = { executeApprovedPlan: vi.fn(async () => execution) }

    render(<PatrolApprovalTab client={client as never} products={[product]} sessionBridge={sessionBridge as never} />)

    await screen.findByText('双人下午茶')
    const approveButton = screen.getByRole('button', { name: '批准并执行' })
    expect(approveButton.hasAttribute('disabled')).toBe(true)
    fireEvent.click(screen.getByRole('checkbox', { name: /我已核对字段 Diff/ }))
    fireEvent.click(approveButton)

    expect(await screen.findByText(/title: succeeded/)).toBeTruthy()
    expect(client.approveApproval).toHaveBeenCalledWith(
      approval.id,
      expect.objectContaining({ confirmed: true, expectedPlanFingerprint: plan.baseline.fingerprint })
    )
    expect(sessionBridge.executeApprovedPlan).toHaveBeenCalledWith(plan.id)
    expect(JSON.stringify(sessionBridge.executeApprovedPlan.mock.calls)).not.toContain('token')

    fireEvent.click(screen.getByRole('button', { name: '创建回滚审批' }))
    await waitFor(() => expect(client.createRollback).toHaveBeenCalledWith('execution-1'))
  })

  it('人工确认后可预约执行，并展示到点失败不自动重试的说明', async () => {
    const scheduled = {
      approvalId: approval.id,
      completedAt: null,
      createdAt: capturedAt,
      errorCode: null,
      executeAt: '2026-07-20T10:00:00Z',
      executionId: null,
      id: 'scheduled-1',
      planId: plan.id,
      status: 'pending' as const
    }

    const client = {
      getOptimizationPlan: vi.fn(async () => plan),
      getPatrolSchedule: vi.fn(async () => null),
      listApprovals: vi.fn(async () => ({ items: [approval], nextCursor: null })),
      listAuditEvents: vi.fn(async () => ({ items: [], nextCursor: null })),
      listExperiments: vi.fn(async () => ({ items: [], nextCursor: null })),
      listScheduledExecutions: vi.fn(async () => ({ items: [], nextCursor: null }))
    }

    const sessionBridge = {
      scheduleApprovedPlan: vi.fn(async () => scheduled)
    }

    render(<PatrolApprovalTab client={client as never} products={[product]} sessionBridge={sessionBridge as never} />)

    await screen.findByText('双人下午茶')
    fireEvent.click(screen.getByRole('checkbox', { name: /我已核对字段 Diff/ }))
    fireEvent.change(screen.getByLabelText(`预约执行时间 ${approval.id}`), {
      target: { value: '2026-07-20T18:00' }
    })
    fireEvent.click(screen.getByRole('button', { name: '批准并预约' }))

    expect(await screen.findByTestId('scheduled-executions')).toBeTruthy()
    expect(screen.getByText(/失败即停止/)).toBeTruthy()
    expect(sessionBridge.scheduleApprovedPlan).toHaveBeenCalledWith(
      expect.objectContaining({
        approvalId: approval.id,
        confirmed: true,
        expectedPlanFingerprint: plan.baseline.fingerprint
      })
    )
  })

  it('平台异步审核期间只允许重读，在线验真后才开放回滚', async () => {
    const pendingExecution = {
      approvalId: approval.id,
      baselineFingerprint: plan.baseline.fingerprint,
      completedAt: null,
      createdAt: capturedAt,
      fieldResults: [
        { errorCode: null, field: 'title' as const, status: 'pending_review' as const, verifiedAt: capturedAt }
      ],
      id: 'execution-review-1',
      planId: plan.id,
      rollbackOfExecutionId: null,
      status: 'running' as const
    }

    const succeededExecution = {
      ...pendingExecution,
      completedAt: capturedAt,
      fieldResults: [
        { errorCode: null, field: 'title' as const, status: 'succeeded' as const, verifiedAt: capturedAt }
      ],
      status: 'succeeded' as const
    }

    const client = {
      approveApproval: vi.fn(async () => ({ ...approval, approvedAt: capturedAt, status: 'approved' as const })),
      getOptimizationPlan: vi.fn(async () => plan),
      listApprovals: vi.fn(async () => ({ items: [approval], nextCursor: null }))
    }

    const sessionBridge = {
      executeApprovedPlan: vi.fn(async () => pendingExecution),
      verifyPendingReview: vi.fn(async () => succeededExecution)
    }

    render(<PatrolApprovalTab client={client as never} products={[product]} sessionBridge={sessionBridge as never} />)

    await screen.findByText('双人下午茶')
    fireEvent.click(screen.getByRole('checkbox', { name: /我已核对字段 Diff/ }))
    fireEvent.click(screen.getByRole('button', { name: '批准并执行' }))

    expect(await screen.findByText(/title: pending_review/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: '创建回滚审批' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '检查平台审核结果' }))

    await waitFor(() =>
      expect(sessionBridge.verifyPendingReview).toHaveBeenCalledWith({
        executionId: pendingExecution.id,
        platformProductId: product.platformProductId
      })
    )
    expect(await screen.findByText(/title: succeeded/)).toBeTruthy()
    expect(screen.getByRole('button', { name: '创建回滚审批' })).toBeTruthy()
  })

  it('人工处理后的线上快照由主进程读取，Renderer 只传执行与商品编号', async () => {
    const failedExecution = {
      approvalId: approval.id,
      baselineFingerprint: plan.baseline.fingerprint,
      completedAt: capturedAt,
      createdAt: capturedAt,
      fieldResults: [
        { errorCode: 'PLATFORM_WRITE_FAILED', field: 'title' as const, status: 'failed' as const, verifiedAt: capturedAt }
      ],
      id: 'execution-manual-1',
      planId: plan.id,
      rollbackOfExecutionId: null,
      status: 'failed' as const
    }

    const succeededExecution = {
      ...failedExecution,
      fieldResults: [
        { errorCode: null, field: 'title' as const, status: 'succeeded' as const, verifiedAt: capturedAt }
      ],
      status: 'succeeded' as const
    }

    const client = {
      approveApproval: vi.fn(async () => ({ ...approval, approvedAt: capturedAt, status: 'approved' as const })),
      getOptimizationPlan: vi.fn(async () => plan),
      listApprovals: vi.fn(async () => ({ items: [approval], nextCursor: null }))
    }

    const sessionBridge = {
      executeApprovedPlan: vi.fn(async () => failedExecution),
      verifyManualHandling: vi.fn(async () => succeededExecution)
    }

    render(<PatrolApprovalTab client={client as never} products={[product]} sessionBridge={sessionBridge as never} />)

    await screen.findByText('双人下午茶')
    fireEvent.click(screen.getByRole('checkbox', { name: /我已核对字段 Diff/ }))
    fireEvent.click(screen.getByRole('button', { name: '批准并执行' }))
    expect(await screen.findByText(/title: failed/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '人工处理后重读' }))

    await waitFor(() =>
      expect(sessionBridge.verifyManualHandling).toHaveBeenCalledWith({
        executionId: failedExecution.id,
        platformProductId: product.platformProductId
      })
    )
    expect(JSON.stringify(sessionBridge.verifyManualHandling.mock.calls)).not.toContain(content.title)
    expect(await screen.findByText(/title: succeeded/)).toBeTruthy()
  })

  it('驳回和请求修改都要求原因，并把批注保存在审批结果中', async () => {
    const secondPlan = { ...plan, id: 'plan-2' }
    const secondApproval = { ...approval, id: 'approval-2', planId: secondPlan.id }

    const rejectApproval = vi.fn(async (_id: string, input: { note?: string }) => ({
      ...approval,
      reviewerNote: input.note ?? null,
      status: 'rejected' as const
    }))

    const requestApprovalRevision = vi.fn(async (_id: string, input: { note?: string }) => ({
      ...secondApproval,
      reviewerNote: input.note ?? null,
      status: 'rejected' as const
    }))

    const client = {
      getOptimizationPlan: vi.fn(async (id: string) => (id === secondPlan.id ? secondPlan : plan)),
      listApprovals: vi.fn(async () => ({ items: [approval, secondApproval], nextCursor: null })),
      rejectApproval,
      requestApprovalRevision
    }

    render(<PatrolApprovalTab client={client as never} products={[product]} sessionBridge={{} as never} />)

    await screen.findAllByText('双人下午茶')
    expect(screen.getAllByRole('button', { name: '驳回' })[0].hasAttribute('disabled')).toBe(true)
    expect(screen.getAllByRole('button', { name: '请求修改' })[1].hasAttribute('disabled')).toBe(true)

    fireEvent.change(screen.getByLabelText('审批批注 approval-1'), { target: { value: '标题承诺缺少依据' } })
    fireEvent.click(screen.getAllByRole('button', { name: '驳回' })[0])
    await waitFor(() =>
      expect(rejectApproval).toHaveBeenCalledWith(approval.id, {
        expectedPlanFingerprint: plan.baseline.fingerprint,
        note: '标题承诺缺少依据'
      })
    )

    fireEvent.change(screen.getByLabelText('审批批注 approval-2'), { target: { value: '请只保留标题单变量' } })
    fireEvent.click(screen.getByRole('button', { name: '请求修改' }))
    await waitFor(() =>
      expect(requestApprovalRevision).toHaveBeenCalledWith(secondApproval.id, {
        expectedPlanFingerprint: secondPlan.baseline.fingerprint,
        note: '请只保留标题单变量'
      })
    )
  })
})

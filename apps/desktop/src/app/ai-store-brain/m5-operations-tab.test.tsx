import type { ProductSummary } from '@hermes/shared'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { PatrolApprovalTab, patrolReportMarkdown } from './patrol-tab'

afterEach(() => cleanup())

const capturedAt = '2026-07-20T00:00:00Z'

const product: ProductSummary = {
  content: { benefits: [], coverImageUrl: null, description: '下午茶', priceFen: 8800, tags: [], title: '双人下午茶' },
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

describe('巡店计划、运行与审计', () => {
  it('区分尚未创建计划与已保存但尚未绑定 Cron', async () => {
    const schedule = {
      cronExpression: '0 9 * * *',
      cronJobId: null,
      enabled: false,
      id: 'schedule-local-only',
      lastRunAt: capturedAt,
      nextRunAt: null,
      storeId: product.storeId,
      timezone: 'Asia/Shanghai'
    }

    const client = {
      getPatrolSchedule: vi.fn(async () => schedule),
      listApprovals: vi.fn(async () => ({ items: [], nextCursor: null })),
      listAuditEvents: vi.fn(async () => ({ items: [], nextCursor: null })),
      listExperiments: vi.fn(async () => ({ items: [], nextCursor: null })),
      listPatrolRuns: vi.fn(async () => ({ items: [], nextCursor: null })),
      listScheduledExecutions: vi.fn(async () => ({ items: [], nextCursor: null }))
    }

    render(<PatrolApprovalTab client={client as never} products={[product]} sessionBridge={{} as never} />)

    expect(await screen.findByText(/本地计划已保存，Cron 尚未绑定/)).toBeTruthy()
    expect(screen.queryByText(/映射 Hermes Cron · 尚未创建/)).toBeNull()
    expect(screen.getByRole('button', { name: '恢复计划' })).toBeTruthy()
  })

  it('保存 Hermes Cron 映射，并在立即巡店前验证会话和重新同步', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)

    let storedSchedule = null as null | {
      cronExpression: string
      cronJobId: string
      enabled: boolean
      id: string
      lastRunAt: null
      nextRunAt: string
      storeId: string
      timezone: string
    }

    const run = {
      completedAt: capturedAt,
      createdAt: capturedAt,
      diagnosesCreated: 5,
      id: 'patrol-run-1',
      scheduleId: 'schedule-1',
      status: 'succeeded' as const
    }

    const client = {
      deletePatrolSchedule: vi.fn(async () => {
        storedSchedule = null

        return true
      }),
      getPatrolSchedule: vi.fn(async () => storedSchedule),
      getPatrolReport: vi.fn(async () => ({
        dataAsOf: capturedAt,
        generatedAt: capturedAt,
        id: 'report-patrol-run-1',
        metricCompleteness: { authorizedProductCount: 0, totalProductCount: 1 },
        priorities: [
          {
            dimension: 'title' as const,
            evidenceIds: ['evidence-1'],
            opportunityScore: 88,
            productId: product.id,
            productTitle: product.content.title,
            recommendation: '先明确核心权益，再做单变量标题实验。',
            severity: 'opportunity' as const
          }
        ],
        range: null,
        runId: run.id,
        storeId: product.storeId,
        summary: {
          activeProducts: 1,
          conversionRate: null,
          diagnosesCreated: 5,
          grossMerchandiseValueFen: null,
          orders: null,
          refunds: null,
          totalProducts: 1,
          unitPriceFen: null
        }
      })),
      listApprovals: vi.fn(async () => ({ items: [], nextCursor: null })),
      listAuditEvents: vi.fn(async () => ({
        items: [
          {
            action: 'patrol.run',
            actorLabel: 'Hermes Desktop / AI 店脑',
            correlationId: null,
            createdAt: capturedAt,
            entityId: run.id,
            entityType: 'patrol_run',
            id: 'audit-1',
            outcome: 'success' as const,
            summary: '只读巡店完成，未配置任何自动平台写入。'
          }
        ],
        nextCursor: null
      })),
      listExperiments: vi.fn(async () => ({ items: [], nextCursor: null })),
      listPatrolRuns: vi.fn(async () => ({ items: [run], nextCursor: null })),
      listScheduledExecutions: vi.fn(async () => ({ items: [], nextCursor: null })),
      startPatrol: vi.fn(async () => run),
      updatePatrolSchedule: vi.fn(async (_storeId, input) => {
        storedSchedule = {
          cronExpression: input.cronExpression,
          cronJobId: 'cron-1',
          enabled: input.enabled,
          id: 'schedule-1',
          lastRunAt: null,
          nextRunAt: '2026-07-21T01:00:00Z',
          storeId: product.storeId,
          timezone: input.timezone
        }

        return storedSchedule
      })
    }

    const sessionBridge = {
      syncAuthorizedSnapshot: vi.fn(async () => ({
        completedAt: capturedAt,
        id: 'sync-1',
        resources: [],
        status: 'succeeded',
        storeId: product.storeId
      }))
    }

    render(<PatrolApprovalTab client={client as never} products={[product]} sessionBridge={sessionBridge as never} />)

    expect(await screen.findByText(/只读巡店完成/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('巡店 Cron 表达式'), { target: { value: '30 8 * * *' } })
    fireEvent.click(screen.getByRole('button', { name: '保存巡店计划' }))
    await waitFor(() =>
      expect(client.updatePatrolSchedule).toHaveBeenCalledWith(product.storeId, {
        cronExpression: '30 8 * * *',
        enabled: true,
        timezone: 'Asia/Shanghai'
      })
    )
    expect(await screen.findByText(/Job cron-1/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: '删除计划' }))
    await waitFor(() => expect(client.deletePatrolSchedule).toHaveBeenCalledWith(product.storeId))

    fireEvent.click(screen.getByRole('button', { name: '立即巡店' }))
    await waitFor(() => expect(client.startPatrol).toHaveBeenCalledWith(product.storeId))
    expect(sessionBridge.syncAuthorizedSnapshot).toHaveBeenCalledWith({
      expectedStoreId: product.storeId,
      range: expect.objectContaining({ timezone: 'Asia/Shanghai' })
    })
    expect(JSON.stringify(sessionBridge.syncAuthorizedSnapshot.mock.calls)).not.toContain(product.content.title)
    expect(await screen.findByText(/succeeded · 诊断 5 条/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: '查看报告' }))
    expect(await screen.findByTestId('patrol-report')).toBeTruthy()
    expect(screen.getByText(/先明确核心权益/)).toBeTruthy()
    expect(screen.getAllByText('未授权').length).toBeGreaterThan(0)
  })

  it('展示实验策略，并要求填写复盘说明后才能形成非因果结论', async () => {
    const running = {
      baseline: { conversionRate: 0.1 },
      baselineRange: { from: '2026-07-13T00:00:00Z', timezone: 'Asia/Shanghai', to: capturedAt },
      createdAt: capturedAt,
      endsAt: null,
      id: 'experiment-1',
      metric: 'conversion_rate' as const,
      planId: 'plan-1',
      result: null,
      startsAt: capturedAt,
      status: 'running' as const,
      strategy: {
        durationDays: 7,
        profitGuardRate: 0.3,
        stopCondition: '转化连续两天下降时停止',
        targetDirection: 'increase' as const,
        variables: ['title' as const]
      }
    }

    let experiment = running

    const completed = {
      ...running,
      endsAt: '2026-07-27T00:00:00Z',
      result: {
        decision: 'keep' as const,
        interpretation: '当前只有前后相关性数据，不能证明本次改动造成了指标变化。',
        note: '继续观察',
        observed: { conversionRate: 0.12 }
      },
      status: 'completed' as const
    }

    const client = {
      completeExperiment: vi.fn(async () => {
        experiment = completed as never

        return completed
      }),
      getPatrolSchedule: vi.fn(async () => null),
      listApprovals: vi.fn(async () => ({ items: [], nextCursor: null })),
      listAuditEvents: vi.fn(async () => ({ items: [], nextCursor: null })),
      listExperiments: vi.fn(async () => ({ items: [experiment], nextCursor: null })),
      listScheduledExecutions: vi.fn(async () => ({ items: [], nextCursor: null }))
    }

    render(<PatrolApprovalTab client={client as never} products={[product]} sessionBridge={{} as never} />)

    expect(await screen.findByText(/变量：title · 周期 7 天/)).toBeTruthy()
    const keep = screen.getByRole('button', { name: '保留方案' })
    expect(keep.hasAttribute('disabled')).toBe(true)
    fireEvent.change(screen.getByLabelText('实验复盘说明 experiment-1'), { target: { value: '继续观察' } })
    fireEvent.click(keep)
    expect(await screen.findByText(/不能证明本次改动造成/)).toBeTruthy()
    expect(client.completeExperiment).toHaveBeenCalledWith('experiment-1', {
      decision: 'keep',
      note: '继续观察'
    })
  })

  it('导出的 Markdown 保留数据截止、指标口径和非因果声明', () => {
    const markdown = patrolReportMarkdown({
      dataAsOf: capturedAt,
      generatedAt: capturedAt,
      id: 'report-1',
      metricCompleteness: { authorizedProductCount: 1, totalProductCount: 1 },
      priorities: [],
      range: { from: '2026-07-13T00:00:00Z', timezone: 'Asia/Shanghai', to: capturedAt },
      runId: 'run-1',
      storeId: product.storeId,
      summary: {
        activeProducts: 1,
        conversionRate: 0.1,
        diagnosesCreated: 2,
        grossMerchandiseValueFen: 120_000,
        orders: 12,
        refunds: 0,
        totalProducts: 1,
        unitPriceFen: 10_000
      }
    })

    expect(markdown).toContain(`数据截止：${capturedAt}`)
    expect(markdown).toContain('指标覆盖：1/1 个商品')
    expect(markdown).toContain('¥1200.00')
    expect(markdown).toContain('不代表因果提升')
  })
})

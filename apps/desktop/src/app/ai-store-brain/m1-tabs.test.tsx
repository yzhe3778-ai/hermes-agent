import type { ProductSummary, StoreOverview } from '@hermes/shared'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ProductDiagnosisTab } from './diagnosis-tab'
import { StoreOverviewTab } from './overview-tab'

afterEach(() => cleanup())

const capturedAt = '2026-07-20T00:00:00Z'

const product: ProductSummary = {
  content: {
    benefits: [],
    coverImageUrl: null,
    description: '下午茶',
    priceFen: 8800,
    tags: [],
    title: '双人下午茶'
  },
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

const unavailableOverview: StoreOverview = {
  freshnessAt: capturedAt,
  grossMerchandiseValueFen: { changeRate: null, completeness: 'unavailable', evidenceIds: [], value: null },
  orders: { changeRate: null, completeness: 'unavailable', evidenceIds: [], value: null },
  range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
  storeId: 'store-1',
  unitPriceFen: { changeRate: null, completeness: 'unavailable', evidenceIds: [], value: null },
  visitors: { changeRate: null, completeness: 'unavailable', evidenceIds: [], value: null }
}

describe('AI 店脑 M1 标签页', () => {
  it('经营指标不可用时保留缺失值，并明确区分平台展示已售', () => {
    render(<StoreOverviewTab overview={unavailableOverview} products={[product]} />)

    expect(screen.getByText('商品已同步，经营指标暂不可用')).toBeTruthy()
    expect(screen.getAllByText('暂不可用').length).toBeGreaterThan(4)
    expect(screen.getByText('平台展示已售合计')).toBeTruthy()
    expect(screen.getByText('32')).toBeTruthy()
    expect(screen.getByText('成本未配置，暂不估算')).toBeTruthy()
  })

  it('展示门店聚合的核销与退款指标，不伪装成商品级指标', () => {
    const complete = (value: number, changeRate: number | null = null) => ({
      changeRate,
      completeness: 'complete' as const,
      evidenceIds: ['store-metric-evidence-1'],
      value
    })

    const overview: StoreOverview = {
      ...unavailableOverview,
      conversionRate: complete(0.125, 0.25),
      grossMerchandiseValueFen: complete(83_780, 0.6038),
      orders: complete(11, -0.2667),
      refundAmountFen: complete(78_900, 40.9681),
      unitPriceFen: complete(7_616),
      verifiedAmountFen: complete(1_880, -0.9193),
      verifiedOrders: complete(1, -0.8333),
      visitors: { changeRate: null, completeness: 'unavailable', evidenceIds: ['store-metric-evidence-1'], value: null }
    }

    render(<StoreOverviewTab overview={overview} products={[product]} />)

    expect(screen.queryByText('商品已同步，经营指标暂不可用')).toBeNull()
    expect(screen.getByText('核销金额')).toBeTruthy()
    expect(screen.getByText('核销券数')).toBeTruthy()
    expect(screen.getByText('退款金额')).toBeTruthy()
    expect(screen.getByText('访问转化率')).toBeTruthy()
    expect(screen.getByText('12.5%')).toBeTruthy()
    expect(screen.getAllByText('完整').length).toBeGreaterThanOrEqual(6)
  })

  it('从当前商品生成带证据与机会值的诊断', async () => {
    const diagnosis = {
      createdAt: capturedAt,
      dimension: 'cover' as const,
      evidence: [{ capturedAt, id: 'evidence-1', label: '商品快照', source: 'douyin_life' as const }],
      id: 'diagnosis-1',
      opportunityScore: 88,
      productId: product.id,
      rationale: '当前同步结果没有可验证的商品封面素材。',
      recommendation: '先从本店已授权素材中选择真实图片。',
      severity: 'warning' as const
    }

    const client = {
      listDiagnoses: vi.fn(async () => ({ items: [], nextCursor: null })),
      regenerateDiagnoses: vi.fn(async () => ({ items: [diagnosis], nextCursor: null }))
    }

    render(<ProductDiagnosisTab client={client as never} products={[product]} />)

    await waitFor(() => expect(client.listDiagnoses).toHaveBeenCalledOnce())
    fireEvent.click(screen.getByRole('button', { name: '生成诊断' }))

    expect(await screen.findByText('机会值 88')).toBeTruthy()
    expect(screen.getByText('当前同步结果没有可验证的商品封面素材。')).toBeTruthy()
    expect(screen.getByText(/证据 1 项/)).toBeTruthy()
  })

  it('可查看证据、进入同行/优化流程，并把历史版本作为新草稿参考', async () => {
    const evidence = {
      capturedAt,
      id: 'evidence-1',
      label: '商品快照',
      source: 'douyin_life' as const
    }

    const diagnosis = {
      createdAt: capturedAt,
      dimension: 'title' as const,
      evidence: [evidence],
      id: 'diagnosis-1',
      opportunityScore: 76,
      productId: product.id,
      rationale: '标题未突出双人权益。',
      recommendation: '以单变量方式验证标题。',
      severity: 'opportunity' as const
    }

    const version = {
      capturedAt: '2026-07-13T00:00:00Z',
      content: { ...product.content, priceFen: Number.NaN, title: '历史双人茶位' },
      fingerprint: 'history-fingerprint',
      id: 'version-1',
      productId: product.id
    }

    const client = {
      getEvidence: vi.fn(async () => evidence),
      listDiagnoses: vi.fn(async () => ({ items: [diagnosis], nextCursor: null })),
      listProductVersions: vi.fn(async () => [version]),
      regenerateDiagnoses: vi.fn()
    }

    const onOpenOptimizer = vi.fn()
    const onOpenPeers = vi.fn()

    render(
      <ProductDiagnosisTab
        client={client as never}
        onOpenOptimizer={onOpenOptimizer}
        onOpenPeers={onOpenPeers}
        products={[product]}
      />
    )

    fireEvent.click(await screen.findByRole('button', { name: '查看证据：商品快照' }))
    expect(await screen.findByText('诊断证据')).toBeTruthy()
    expect(screen.getByText('evidence-1')).toBeTruthy()
    expect(client.getEvidence).toHaveBeenCalledWith('evidence-1')
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))

    expect(screen.getByText(/金额暂不可用/)).toBeTruthy()
    expect(screen.queryByText(/NaN/)).toBeNull()

    fireEvent.click(await screen.findByRole('button', { name: '查找可比同行' }))
    expect(onOpenPeers).toHaveBeenCalledWith(product.id)
    fireEvent.click(screen.getByRole('button', { name: '生成优化方案' }))
    expect(onOpenOptimizer).toHaveBeenCalledWith({ diagnosisIds: [diagnosis.id], productId: product.id })
    fireEvent.click(screen.getByRole('button', { name: '作为新草稿编辑' }))
    expect(onOpenOptimizer).toHaveBeenLastCalledWith({ diagnosisIds: [], productId: product.id, version })
  })
})

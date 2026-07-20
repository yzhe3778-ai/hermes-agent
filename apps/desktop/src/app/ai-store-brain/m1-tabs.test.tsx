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
  it('经营指标未授权时保留缺失值，并明确区分平台展示已售', () => {
    render(<StoreOverviewTab overview={unavailableOverview} products={[product]} />)

    expect(screen.getByText('商品已同步，生意经指标待授权')).toBeTruthy()
    expect(screen.getAllByText('未授权').length).toBeGreaterThan(4)
    expect(screen.getByText('平台展示已售合计')).toBeTruthy()
    expect(screen.getByText('32')).toBeTruthy()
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
})

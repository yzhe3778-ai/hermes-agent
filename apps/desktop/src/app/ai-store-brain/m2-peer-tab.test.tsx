import type { PeerSample, ProductSummary } from '@hermes/shared'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { PeerBenchmarkTab } from './peer-tab'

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

const samples: PeerSample[] = [1, 2].map(index => ({
  capturedAt,
  city: '杭州',
  distanceMeters: 800 + index,
  id: `sample-${index}`,
  priceKind: 'exact',
  priceFen: index === 1 ? 7800 : 9800,
  priceMaxFen: null,
  priceMinFen: null,
  priceUnit: 'package',
  qualityScore: 90,
  sourceLabel: '公开商品页',
  sourcePublishedAt: capturedAt,
  sourceUrl: `https://example.com/${index}`,
  storeName: `同行门店 ${index}`,
  summary: '公开页面结构化摘要，不含大段原文。',
  tags: ['下午茶', '双人'],
  title: `同行套餐 ${index}`
}))

describe('同行对标页', () => {
  it('选择 2 到 5 个公开样本后生成结构化差距，不复制同行原文', async () => {
    const client = {
      createPeerSample: vi.fn(),
      generatePeerComparison: vi.fn(async () => ({
        commonTags: ['下午茶', '双人'],
        createdAt: capturedAt,
        gapSummary: ['本商品价格与同行样本中位数接近，优先比较封面、标题和权益表达。'],
        id: 'comparison-1',
        medianPeerPriceFen: 8800,
        peerGroupId: 'group-1',
        productId: product.id,
        sampleCount: 2
      })),
      listPeerSamples: vi.fn(async () => ({ items: samples, nextCursor: null })),
      savePeerGroup: vi.fn(async () => ({
        createdAt: capturedAt,
        id: 'group-1',
        name: '双人下午茶 · 同行样本组',
        productId: product.id,
        sampleIds: samples.map(sample => sample.id),
        updatedAt: capturedAt
      }))
    }

    render(<PeerBenchmarkTab client={client as never} products={[product]} />)

    await waitFor(() => expect(client.listPeerSamples).toHaveBeenCalledOnce())
    fireEvent.click(await screen.findByRole('button', { name: /同行门店 1/ }))
    fireEvent.click(screen.getByRole('button', { name: /同行门店 2/ }))
    fireEvent.click(screen.getByRole('button', { name: '一键对标（已选 2/5）' }))

    expect(await screen.findByText('对标结论')).toBeTruthy()
    expect(screen.getByText(/同行价格中位数/)).toBeTruthy()
    expect(screen.getByText(/优先比较封面、标题和权益表达/)).toBeTruthy()
    expect(client.savePeerGroup).toHaveBeenCalledWith({
      name: '双人下午茶 · 同行样本组',
      productId: product.id,
      sampleIds: ['sample-1', 'sample-2']
    })
  })

  it('一键启动专用 Agent 查找公开同行，并支持完成后刷新样本', async () => {
    const onDiscover = vi.fn(async () => undefined)

    const client = {
      createPeerSample: vi.fn(),
      listPeerSamples: vi
        .fn()
        .mockResolvedValueOnce({ items: [], nextCursor: null })
        .mockResolvedValueOnce({ items: samples, nextCursor: null })
    }

    render(<PeerBenchmarkTab client={client as never} onDiscover={onDiscover} products={[product]} />)

    await waitFor(() => expect(client.listPeerSamples).toHaveBeenCalledOnce())
    fireEvent.click(screen.getByRole('button', { name: 'AI 搜索公开同行' }))
    await waitFor(() => expect(onDiscover).toHaveBeenCalledWith(product))
    expect(await screen.findByText(/Agent 已开始查找 2—5 个公开 HTTPS/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: '刷新样本' }))
    expect(await screen.findByRole('button', { name: /同行门店 1/ })).toBeTruthy()
    expect(client.listPeerSamples).toHaveBeenCalledTimes(2)
  })

  it('明确显示起售价口径，不把它伪装成精确套餐价', async () => {
    const startingSample: PeerSample = {
      ...samples[0],
      priceFen: null,
      priceKind: 'starting_from',
      priceMinFen: 1900,
      priceUnit: 'unknown'
    }

    const client = {
      createPeerSample: vi.fn(),
      listPeerSamples: vi.fn(async () => ({ items: [startingSample], nextCursor: null }))
    }

    render(<PeerBenchmarkTab client={client as never} products={[product]} />)

    expect(await screen.findByText('¥19.00起（单位未说明）', { exact: false })).toBeTruthy()
  })

  it('把城市、距离和价格带作为服务端筛选条件提交', async () => {
    const client = {
      createPeerSample: vi.fn(),
      listPeerSamples: vi.fn(async () => ({ items: samples, nextCursor: null }))
    }

    render(<PeerBenchmarkTab client={client as never} products={[product]} />)
    await waitFor(() => expect(client.listPeerSamples).toHaveBeenCalledOnce())

    fireEvent.change(screen.getByLabelText('筛选同行样本'), { target: { value: '功夫茶' } })
    fireEvent.change(screen.getByLabelText('同行城市'), { target: { value: '成都' } })
    fireEvent.change(screen.getByLabelText('最大距离（米）'), { target: { value: '3000' } })
    fireEvent.change(screen.getByLabelText('最低价格（元）'), { target: { value: '68' } })
    fireEvent.change(screen.getByLabelText('最高价格（元）'), { target: { value: '128' } })
    fireEvent.click(screen.getByRole('button', { name: '应用筛选' }))

    await waitFor(() =>
      expect(client.listPeerSamples).toHaveBeenLastCalledWith({
        city: '成都',
        limit: 100,
        maxDistanceMeters: 3000,
        maxPriceFen: 12800,
        minPriceFen: 6800,
        productId: product.id,
        query: '功夫茶'
      })
    )
  })
})

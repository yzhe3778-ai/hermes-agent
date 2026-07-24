import type { OptimizationPlan, ProductSummary } from '@hermes/shared'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ProductOptimizerTab } from './optimizer-tab'

afterEach(() => cleanup())

const capturedAt = '2026-07-20T00:00:00Z'

const product: ProductSummary = {
  content: {
    benefits: [],
    coverImageUrl: null,
    description: '下午功夫茶',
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

const plan: OptimizationPlan = {
  baseline: {
    capturedAt,
    content: product.content,
    fingerprint: 'baseline-1',
    productId: product.id
  },
  changes: [],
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
  status: 'draft',
  updatedAt: capturedAt,
  validation: []
}

describe('优化方案页', () => {
  it('保存可校验草稿，并且只有明确确认后才向 Yunwu 提交图生图', async () => {
    const client = {
      createAssetTask: vi.fn(async () => ({
        completedAt: null,
        costFen: null,
        creditBalanceAfter: null,
        creditBalanceBefore: null,
        creditsConsumed: null,
        createdAt: capturedAt,
        id: 'asset-task-1',
        modelRef: 'gemini-3.1-flash-lite-image',
        outputAssetIds: ['asset-owned-1'],
        outputs: [
          {
            byteSize: 1024,
            height: 1024,
            id: 'asset-owned-1',
            mimeType: 'image/png' as const,
            width: 1024
          }
        ],
        planId: plan.id,
        provider: 'yunwu' as const,
        referenceAssetIds: ['owned-asset-1'],
        status: 'succeeded' as const,
        submitId: null
      })),
      createOptimizationPlan: vi.fn(async () => plan),
      getAssetTask: vi.fn(async () => ({
        completedAt: capturedAt,
        costFen: null,
        creditBalanceAfter: null,
        creditBalanceBefore: null,
        creditsConsumed: null,
        createdAt: capturedAt,
        id: 'asset-task-1',
        modelRef: 'gemini-3.1-flash-lite-image',
        outputAssetIds: ['asset-owned-1'],
        outputs: [
          {
            byteSize: 1024,
            height: 2048,
            id: 'asset-owned-1',
            mimeType: 'image/png' as const,
            width: 2048
          }
        ],
        planId: plan.id,
        provider: 'yunwu' as const,
        referenceAssetIds: ['owned-asset-1'],
        status: 'succeeded' as const,
        submitId: null
      })),
      getAssetOutput: vi.fn(async () => ({
        dataUrl: 'data:image/png;base64,aGVsbG8=',
        id: 'asset-owned-1',
        mimeType: 'image/png' as const
      })),
      listOwnedAssets: vi.fn(async () => ({
        items: [
          {
            byteSize: 1024,
            createdAt: capturedAt,
            id: 'owned-asset-1',
            mimeType: 'image/png' as const,
            originalName: 'tea.png',
            reviewStatus: 'approved' as const,
            reviewedAt: capturedAt,
            sha256: 'a'.repeat(64)
          }
        ],
        nextCursor: null
      })),
      updateOptimizationPlan: vi.fn(async (_id, input) => ({
        ...plan,
        changes: input.changes,
        updatedAt: '2026-07-20T00:01:00Z'
      })),
      validateOptimizationPlan: vi.fn(async () => ({
        ...plan,
        status: 'ready_for_approval' as const,
        updatedAt: '2026-07-20T00:02:00Z',
        validation: [
          {
            code: 'READY',
            field: null,
            message: '事实、格式和利润保护检查通过，可提交审批。',
            severity: 'info' as const
          }
        ]
      }))
    }

    render(<ProductOptimizerTab client={client as never} products={[product]} />)

    fireEvent.click(screen.getByRole('checkbox', { name: '封面' }))
    fireEvent.click(screen.getByRole('button', { name: '建立优化草稿' }))
    await waitFor(() => expect(client.createOptimizationPlan).toHaveBeenCalledOnce())
    expect(client.createOptimizationPlan).toHaveBeenCalledWith(
      expect.objectContaining({
        fields: ['title', 'description', 'tags', 'price', 'cover'],
        minMarginRate: 0.3,
        productId: product.id,
        strategy: expect.objectContaining({
          suggestedExperimentDays: 7,
          targetMetric: 'conversion_rate'
        })
      })
    )

    fireEvent.click(await screen.findByRole('checkbox', { name: '选用参考素材 tea.png' }))
    expect(screen.getByText('gemini-3.1-flash-lite-image · 固定 1:1、单张；生成结果仍需人工选择后才能进入方案。')).toBeTruthy()
    expect(screen.getByText(/已选 1 张本店参考图，将使用 Yunwu 图生图/)).toBeTruthy()
    expect(screen.getByRole('button', { name: '确认并生成 1 张' }).hasAttribute('disabled')).toBe(true)
    expect(client.createAssetTask).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('checkbox', { name: /我确认本次将向 Yunwu 发送提示词和所选本店图片/ }))
    fireEvent.click(screen.getByRole('button', { name: '确认并生成 1 张' }))
    await waitFor(() => expect(client.createAssetTask).toHaveBeenCalledOnce())
    expect(client.createAssetTask).toHaveBeenCalledWith(
      expect.objectContaining({
        confirmed: true,
        modelRef: 'gemini-3.1-flash-lite-image',
        planId: plan.id,
        referenceAssetIds: ['owned-asset-1']
      })
    )

    expect(await screen.findByRole('img', { name: 'Yunwu 生成的商品封面候选' })).toBeTruthy()
    expect(screen.getByText('Provider：Yunwu · gemini-3.1-flash-lite-image')).toBeTruthy()
    expect(client.getAssetOutput).toHaveBeenCalledWith('asset-task-1', 'asset-owned-1')
    fireEvent.click(screen.getByRole('checkbox', { name: /人工选用此素材进入方案/ }))

    fireEvent.change(screen.getByLabelText('优化标题'), { target: { value: '杭州双人功夫茶体验' } })
    fireEvent.change(screen.getByLabelText('商品成本'), { target: { value: '60' } })
    fireEvent.click(screen.getByRole('button', { name: '保存草稿' }))
    await waitFor(() => expect(client.updateOptimizationPlan).toHaveBeenCalledOnce())
    expect(client.updateOptimizationPlan).toHaveBeenCalledWith(
      plan.id,
      expect.objectContaining({
        changes: expect.arrayContaining([expect.objectContaining({ field: 'cover', proposedValue: 'asset-owned-1' })]),
        costFen: 6000,
        expectedUpdatedAt: capturedAt,
        strategy: expect.objectContaining({ stopCondition: expect.any(String), targetMetric: 'conversion_rate' })
      })
    )

    fireEvent.click(screen.getByRole('button', { name: '检查事实与利润' }))
    expect(await screen.findByText('事实、格式和利润保护检查通过，可提交审批。')).toBeTruthy()
    expect(client.validateOptimizationPlan).toHaveBeenCalledWith(plan.id)
  })

  it('已有草稿时切换商品必须确认，确认后清空上一商品草稿', async () => {
    const secondProduct: ProductSummary = {
      ...product,
      content: { ...product.content, title: '二店双人茶位' },
      id: 'product-2',
      platformProductId: 'platform-2'
    }

    const client = {
      createOptimizationPlan: vi.fn(async () => plan),
      listOwnedAssets: vi.fn(async () => ({ items: [], nextCursor: null }))
    }

    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)

    render(<ProductOptimizerTab client={client as never} products={[product, secondProduct]} />)
    fireEvent.click(screen.getByRole('button', { name: '建立优化草稿' }))
    await waitFor(() => expect(client.createOptimizationPlan).toHaveBeenCalledOnce())
    expect(screen.getByText('草稿')).toBeTruthy()

    const select = screen.getByLabelText('优化商品') as HTMLSelectElement
    fireEvent.change(select, { target: { value: secondProduct.id } })
    expect(select.value).toBe(product.id)
    expect(screen.getAllByText(product.content.title).length).toBeGreaterThan(0)

    fireEvent.change(select, { target: { value: secondProduct.id } })
    await waitFor(() => expect(select.value).toBe(secondProduct.id))
    expect(screen.getAllByText(secondProduct.content.title).length).toBeGreaterThan(0)
    expect(screen.queryByText('草稿')).toBeNull()
    expect(confirm).toHaveBeenCalledTimes(2)
  })

  it('从诊断历史进入时预填历史内容，但方案基线仍由后端取当前线上版本', async () => {
    const version = {
      capturedAt: '2026-07-13T00:00:00Z',
      content: { ...product.content, description: '历史简介', title: '历史双人茶位' },
      fingerprint: 'history-fingerprint',
      id: 'version-1',
      productId: product.id
    }

    const client = {
      createOptimizationPlan: vi.fn(async () => plan),
      listOwnedAssets: vi.fn(async () => ({ items: [], nextCursor: null }))
    }

    render(
      <ProductOptimizerTab
        client={client as never}
        initialDiagnosisIds={['diagnosis-1']}
        initialProductId={product.id}
        initialVersion={version}
        products={[product]}
      />
    )

    expect((screen.getByLabelText('优化标题') as HTMLInputElement).value).toBe('历史双人茶位')
    expect((screen.getByLabelText('优化简介') as HTMLTextAreaElement).value).toBe('历史简介')
    fireEvent.click(screen.getByRole('button', { name: '建立优化草稿' }))
    await waitFor(() =>
      expect(client.createOptimizationPlan).toHaveBeenCalledWith(
        expect.objectContaining({ diagnosisIds: ['diagnosis-1'], productId: product.id })
      )
    )
  })
})

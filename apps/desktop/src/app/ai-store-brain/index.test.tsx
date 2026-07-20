import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { AiStoreBrainView } from './index'

afterEach(() => cleanup())

describe('AI 店脑页面壳', () => {
  it('展示固定五 Tab，并在未登录时锁定业务数据', () => {
    render(<AiStoreBrainView />)

    expect(screen.getByRole('tab', { name: '经营总览' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '商品诊断' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '同行对标' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '优化方案' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '巡店与审批' })).toBeTruthy()
    expect(screen.getByText('连接抖音来客后启用此工作区')).toBeTruthy()
    expect(screen.getByText('尚未同步')).toBeTruthy()
  })

  it('切换 Tab 后保持数据门禁并更新页面说明', () => {
    render(<AiStoreBrainView />)

    fireEvent.mouseDown(screen.getByRole('tab', { name: '同行对标' }), { button: 0 })

    expect(screen.getByText('选择真正可比的同行样本，解释差距但不照搬。')).toBeTruthy()
    expect(screen.getByText('连接抖音来客后启用此工作区')).toBeTruthy()
  })

  it('把登录动作交给专用会话桥接层', async () => {
    const onConnect = vi.fn().mockResolvedValue(undefined)
    render(<AiStoreBrainView onConnect={onConnect} />)

    fireEvent.click(screen.getAllByRole('button', { name: '登录抖音来客' })[0])

    await waitFor(() => expect(onConnect).toHaveBeenCalledTimes(1))
  })

  it('用稳定专用 Profile 打开只读 AI 店脑 Agent 会话', async () => {
    const ensureProfile = vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))
    const onLaunchAgent = vi.fn(async () => true)
    render(
      <AiStoreBrainView cwd="/workspace/store" ensureProfile={ensureProfile} onLaunchAgent={onLaunchAgent} />
    )

    fireEvent.click(screen.getByRole('button', { name: '打开 AI 店脑 Agent' }))

    await waitFor(() => expect(onLaunchAgent).toHaveBeenCalledOnce())
    expect(onLaunchAgent).toHaveBeenCalledWith({
      cwd: '/workspace/store',
      profileId: 'ai-store-brain',
      prompt: expect.stringContaining('不要读取或索要 Cookie')
    })
  })

  it('从首次同步读取真实结构化快照并展示商品，同时保持经营指标未授权', async () => {
    const capturedAt = '2026-07-20T04:00:00.000Z'

    const capabilities = {
      canReadBusinessMetrics: false,
      canReadProducts: true,
      canWriteBenefits: false,
      canWriteDescription: false,
      canWriteImages: false,
      canWritePrice: false,
      canWriteTags: false,
      canWriteTitle: false
    }

    const sessionStatus = {
      account: null,
      capabilities,
      connectedAt: capturedAt,
      lastVerifiedAt: capturedAt,
      selectedStore: null,
      state: 'connected' as const,
      statusMessage: '登录已验证'
    }

    const businessStatus = {
      account: { displayName: '测试茶府', id: 'account-1', maskedIdentity: null },
      capabilities,
      connectedAt: capturedAt,
      lastVerifiedAt: capturedAt,
      selectedStore: {
        accountId: 'account-1',
        city: null,
        id: 'store-1',
        name: '测试茶府',
        status: 'active' as const
      },
      state: 'connected' as const,
      statusMessage: '账号、门店和商品只读数据已验证。'
    }

    const product = {
      content: {
        benefits: [],
        coverImageUrl: null,
        description: '双人下午茶套餐',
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
      platformProductId: 'douyin-product-1',
      status: 'active' as const,
      storeId: 'store-1',
      updatedAt: capturedAt
    }

    let ingested = false

    const overview = {
      freshnessAt: capturedAt,
      grossMerchandiseValueFen: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null },
      orders: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null },
      range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
      storeId: 'store-1',
      unitPriceFen: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null },
      visitors: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null }
    }

    const client = {
      getConnection: vi.fn(async () => (ingested ? businessStatus : { ...sessionStatus, state: 'disconnected' as const })),
      getHealth: vi.fn(),
      getOverview: vi.fn(async () => overview),
      getProduct: vi.fn(),
      getSyncRun: vi.fn(),
      ingestReadSnapshot: vi.fn(async () => {
        ingested = true

        return {
          completedAt: capturedAt,
          createdAt: capturedAt,
          cursor: null,
          id: 'sync-1',
          range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
          resources: [],
          startedAt: capturedAt,
          status: 'partial' as const,
          storeId: 'store-1'
        }
      }),
      listProducts: vi.fn(async () => ({ items: [product], nextCursor: null })),
      listDiagnoses: vi.fn(async () => ({ items: [], nextCursor: null })),
      listProductVersions: vi.fn(async () => []),
      listStores: vi.fn(),
      regenerateDiagnoses: vi.fn(async () => ({ items: [], nextCursor: null })),
      selectStore: vi.fn(),
      startSync: vi.fn(async input => ({
        completedAt: null,
        createdAt: capturedAt,
        cursor: null,
        id: 'sync-1',
        range: input.range,
        resources: [],
        startedAt: null,
        status: 'queued' as const,
        storeId: input.storeId
      }))
    }

    const sessionBridge = {
      cancelCookieImport: vi.fn(async () => false),
      commitCookieImport: vi.fn(),
      disconnect: vi.fn(),
      openLogin: vi.fn(),
      readSnapshot: vi.fn(async () => ({
        account: businessStatus.account,
        capturedAt,
        metrics: [],
        products: [
          {
            content: product.content,
            platformDisplayedSales: product.platformDisplayedSales,
            platformProductId: product.platformProductId,
            status: product.status,
            storeId: product.storeId
          }
        ],
        selectedStoreId: 'store-1',
        stores: [businessStatus.selectedStore]
      })),
      selectCookieFile: vi.fn(),
      status: vi.fn(async () => sessionStatus),
      verify: vi.fn()
    }

    render(
      <AiStoreBrainView
        client={client as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={sessionBridge as never}
      />
    )

    const firstSync = await screen.findByRole('button', { name: '首次同步' })
    fireEvent.click(firstSync)

    await screen.findByText('商品已同步，经营指标暂不可用')
    expect(screen.getAllByText('暂不可用').length).toBeGreaterThan(0)
    expect(client.startSync).toHaveBeenCalledOnce()
    expect(client.ingestReadSnapshot).toHaveBeenCalledOnce()

    fireEvent.mouseDown(screen.getByRole('tab', { name: '商品诊断' }), { button: 0 })
    expect((await screen.findAllByText('双人下午茶')).length).toBeGreaterThan(0)
    expect(screen.getByText(/88\.00/)).toBeTruthy()
    expect(screen.getByText(/已售 32/)).toBeTruthy()
  })
})

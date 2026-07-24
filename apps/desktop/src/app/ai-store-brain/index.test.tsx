import { latestCompletedChinaDaysRange } from '@hermes/shared'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { AiStoreBrainView } from './index'

afterEach(() => cleanup())

function connectedFixture(capturedAt: string) {
  const store = { accountId: 'account-1', city: '成都', id: 'store-1', name: '测试茶府', status: 'active' as const }

  return {
    account: { displayName: '测试茶府', id: 'account-1', maskedIdentity: null },
    capabilities: {
      canReadBusinessMetrics: true,
      canReadProducts: true,
      canWriteBenefits: false,
      canWriteDescription: false,
      canWriteImages: false,
      canWritePrice: false,
      canWriteTags: false,
      canWriteTitle: false
    },
    connectedAt: capturedAt,
    lastVerifiedAt: capturedAt,
    selectedStore: store,
    state: 'connected' as const,
    statusMessage: '已连接'
  }
}

function disconnectedFixture() {
  return {
    account: null,
    capabilities: {
      canReadBusinessMetrics: false,
      canReadProducts: false,
      canWriteBenefits: false,
      canWriteDescription: false,
      canWriteImages: false,
      canWritePrice: false,
      canWriteTags: false,
      canWriteTitle: false
    },
    connectedAt: null,
    lastVerifiedAt: null,
    selectedStore: null,
    state: 'disconnected' as const,
    statusMessage: '尚未连接抖音来客'
  }
}

function dataClientFixture(connection: ReturnType<typeof connectedFixture>, overrides: Record<string, unknown> = {}) {
  const capturedAt = connection.lastVerifiedAt
  const metric = { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null }

  return {
    getConnection: vi.fn(async () => connection),
    getOverview: vi.fn(async () => ({
      freshnessAt: capturedAt,
      grossMerchandiseValueFen: metric,
      orders: metric,
      range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
      storeId: connection.selectedStore.id,
      unitPriceFen: metric,
      visitors: metric
    })),
    listProducts: vi.fn(async () => ({ items: [], nextCursor: null })),
    listStores: vi.fn(async () => [connection.selectedStore]),
    ...overrides
  }
}

describe('AI 店脑页面壳', () => {
  it('展示固定五 Tab，并在未登录时锁定业务数据', async () => {
    const connection = disconnectedFixture()
    render(
      <AiStoreBrainView
        client={{ getConnection: vi.fn(async () => connection) } as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={{ status: vi.fn(async () => connection) } as never}
      />
    )

    expect(screen.getByRole('tab', { name: '经营总览' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '商品诊断' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '同行对标' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '优化方案' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '巡店与审批' })).toBeTruthy()
    expect(await screen.findByText('连接抖音来客后启用此工作区')).toBeTruthy()
    expect(screen.getByText('尚未同步')).toBeTruthy()
  })

  it('切换 Tab 后保持数据门禁并更新页面说明', async () => {
    const connection = disconnectedFixture()
    render(
      <AiStoreBrainView
        client={{ getConnection: vi.fn(async () => connection) } as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={{ status: vi.fn(async () => connection) } as never}
      />
    )

    fireEvent.mouseDown(screen.getByRole('tab', { name: '同行对标' }), { button: 0 })

    expect(await screen.findByText('选择真正可比的同行样本，解释差距但不照搬。')).toBeTruthy()
    expect(await screen.findByText('连接抖音来客后启用此工作区')).toBeTruthy()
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
    render(<AiStoreBrainView cwd="/workspace/store" ensureProfile={ensureProfile} onLaunchAgent={onLaunchAgent} />)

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
      grossMerchandiseValueFen: {
        changeRate: null,
        completeness: 'unavailable' as const,
        evidenceIds: [],
        value: null
      },
      orders: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null },
      range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
      storeId: 'store-1',
      unitPriceFen: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null },
      visitors: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null }
    }

    const client = {
      getConnection: vi.fn(async () =>
        ingested ? businessStatus : { ...sessionStatus, state: 'disconnected' as const }
      ),
      getHealth: vi.fn(),
      getOverview: vi.fn(async () => overview),
      getProduct: vi.fn(),
      getSyncRun: vi.fn(),
      listProducts: vi.fn(async () => ({ items: [product], nextCursor: null })),
      listDiagnoses: vi.fn(async () => ({ items: [], nextCursor: null })),
      listProductVersions: vi.fn(async () => []),
      listStores: vi.fn(),
      regenerateDiagnoses: vi.fn(async () => ({ items: [], nextCursor: null })),
      selectStore: vi.fn()
    }

    const sessionBridge = {
      cancelCookieImport: vi.fn(async () => false),
      commitCookieImport: vi.fn(),
      disconnect: vi.fn(),
      openLogin: vi.fn(),
      selectCookieFile: vi.fn(),
      status: vi.fn(async () => sessionStatus),
      syncAuthorizedSnapshot: vi.fn(async () => {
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
    expect(sessionBridge.syncAuthorizedSnapshot).toHaveBeenCalledOnce()
    expect(JSON.stringify(sessionBridge.syncAuthorizedSnapshot.mock.calls)).not.toContain('products')

    fireEvent.mouseDown(screen.getByRole('tab', { name: '商品诊断' }), { button: 0 })
    expect((await screen.findAllByText('双人下午茶')).length).toBeGreaterThan(0)
    expect(screen.getByText(/88\.00/)).toBeTruthy()
    expect(screen.getByText(/已售 32/)).toBeTruthy()
  })

  it('未登录时不读取商品数据', async () => {
    const client = {
      getConnection: vi.fn(async () => ({
        account: null,
        capabilities: {
          canReadBusinessMetrics: false,
          canReadProducts: false,
          canWriteBenefits: false,
          canWriteDescription: false,
          canWriteImages: false,
          canWritePrice: false,
          canWriteTags: false,
          canWriteTitle: false
        },
        connectedAt: null,
        lastVerifiedAt: null,
        selectedStore: null,
        state: 'disconnected' as const,
        statusMessage: '尚未连接'
      })),
      getOverview: vi.fn(),
      listProducts: vi.fn(),
      listStores: vi.fn()
    }

    const sessionBridge = {
      status: vi.fn(async () => await client.getConnection())
    }

    render(
      <AiStoreBrainView
        client={client as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={sessionBridge as never}
      />
    )

    await waitFor(() => expect(client.getConnection).toHaveBeenCalled())
    expect(client.listStores).not.toHaveBeenCalled()
    expect(client.listProducts).not.toHaveBeenCalled()
    expect(client.getOverview).not.toHaveBeenCalled()
  })

  it('在验证会话和读取经营数据期间显示真实加载态', async () => {
    const capturedAt = '2026-07-20T04:00:00.000Z'
    const connection = connectedFixture(capturedAt)
    let resolveProducts: ((value: { items: never[]; nextCursor: null }) => void) | undefined

    const products = new Promise<{ items: never[]; nextCursor: null }>(resolve => {
      resolveProducts = resolve
    })

    const client = dataClientFixture(connection, {
      listProducts: vi.fn(async () => await products)
    })

    render(
      <AiStoreBrainView
        client={client as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={{ status: vi.fn(async () => connection) } as never}
      />
    )

    expect((await screen.findByRole('status')).textContent).toContain('正在读取授权数据')

    await act(async () => resolveProducts?.({ items: [], nextCursor: null }))
    expect(await screen.findByText('等待首次同步')).toBeTruthy()
  })

  it('已连接但没有商品时展示真实空态', async () => {
    const connection = connectedFixture('2026-07-20T04:00:00.000Z')
    const client = dataClientFixture(connection)

    render(
      <AiStoreBrainView
        client={client as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={{ status: vi.fn(async () => connection) } as never}
      />
    )

    expect(await screen.findByText('等待首次同步')).toBeTruthy()
    expect(screen.getByText('AI 店脑不会用模拟经营数据填充页面。')).toBeTruthy()
  })

  it('授权数据读取失败时显示原因，并可显式重试恢复', async () => {
    const connection = connectedFixture('2026-07-20T04:00:00.000Z')
    let failing = true

    const listProducts = vi.fn(async () => {
      if (failing) {
        throw new Error('授权接口暂时不可用')
      }

      return { items: [], nextCursor: null }
    })

    const client = dataClientFixture(connection, { listProducts })

    render(
      <AiStoreBrainView
        client={client as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={{ status: vi.fn(async () => connection) } as never}
      />
    )

    expect(await screen.findByText('经营数据加载失败')).toBeTruthy()
    expect(screen.getByText('授权接口暂时不可用')).toBeTruthy()
    failing = false
    fireEvent.click(screen.getByRole('button', { name: '重新加载' }))
    expect(await screen.findByText('等待首次同步')).toBeTruthy()
    expect(listProducts.mock.calls.length).toBeGreaterThanOrEqual(2)
  })

  it('业务连接读取失败时显示数据错误，不把已验证会话误报为待选门店', async () => {
    const connection = connectedFixture('2026-07-20T04:00:00.000Z')

    const client = dataClientFixture(connection, {
      getConnection: vi.fn(async () => {
        throw new Error('Hermes 后台繁忙')
      })
    })

    render(
      <AiStoreBrainView
        client={client as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={{ status: vi.fn(async () => connection) } as never}
      />
    )

    expect(await screen.findByText('经营数据加载失败')).toBeTruthy()
    expect(screen.getByText('Hermes 后台繁忙')).toBeTruthy()
    expect(screen.queryByText('登录已验证，等待确认账号与门店')).toBeNull()
  })

  it('短暂刷新失败时保留上次成功数据并明确标记为非实时', async () => {
    const capturedAt = '2026-07-20T04:00:00.000Z'
    const connection = connectedFixture(capturedAt)

    const product = {
      content: {
        benefits: [],
        coverImageUrl: null,
        description: '双人下午茶套餐',
        priceFen: 8800,
        tags: [],
        title: '上次成功读取的商品'
      },
      freshnessAt: capturedAt,
      id: 'product-cached',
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
      platformDisplayedSales: 0,
      platformProductId: 'platform-cached',
      status: 'active' as const,
      storeId: connection.selectedStore.id,
      updatedAt: capturedAt
    }

    const goodClient = dataClientFixture(connection, {
      listProducts: vi.fn(async () => ({ items: [product], nextCursor: null }))
    })

    const failingClient = dataClientFixture(connection, {
      getConnection: vi.fn(async () => {
        throw new Error('刷新超时')
      })
    })

    const ensureProfile = vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))
    const sessionBridge = { status: vi.fn(async () => connection) }

    const view = render(
      <AiStoreBrainView
        client={goodClient as never}
        ensureProfile={ensureProfile}
        sessionBridge={sessionBridge as never}
      />
    )

    expect(await screen.findByText('上次成功读取的商品')).toBeTruthy()
    view.rerender(
      <AiStoreBrainView
        client={failingClient as never}
        ensureProfile={ensureProfile}
        sessionBridge={sessionBridge as never}
      />
    )

    expect(await screen.findByText('服务暂时繁忙，正在显示上次成功读取的数据')).toBeTruthy()
    expect(screen.getByText('上次成功读取的商品')).toBeTruthy()
    expect(screen.getByText(/恢复连接前请勿将页面内容视为实时数据/)).toBeTruthy()
    expect(screen.getByLabelText('当前门店').hasAttribute('disabled')).toBe(true)
  })

  it('把诊断商品上下文带入同行对标和优化方案 Tab', async () => {
    const capturedAt = '2026-07-20T04:00:00.000Z'

    const capabilities = {
      canReadBusinessMetrics: true,
      canReadProducts: true,
      canWriteBenefits: false,
      canWriteDescription: false,
      canWriteImages: false,
      canWritePrice: false,
      canWriteTags: false,
      canWriteTitle: false
    }

    const store = { accountId: 'account-1', city: '成都', id: 'store-1', name: '测试茶府', status: 'active' as const }

    const connection = {
      account: { displayName: '测试茶府', id: 'account-1', maskedIdentity: null },
      capabilities,
      connectedAt: capturedAt,
      lastVerifiedAt: capturedAt,
      selectedStore: store,
      state: 'connected' as const,
      statusMessage: '已连接'
    }

    const product = {
      content: {
        benefits: ['双人茶位'],
        coverImageUrl: null,
        description: '双人功夫茶套餐',
        priceFen: 8800,
        tags: ['功夫茶'],
        title: '联动测试商品'
      },
      freshnessAt: capturedAt,
      id: 'product-workflow',
      metrics: {
        conversionRate: 0.08,
        grossMerchandiseValueFen: 8800,
        impressions: 100,
        orders: 1,
        range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
        refunds: 0,
        unitPriceFen: 8800,
        visitors: 12
      },
      platformDisplayedSales: 32,
      platformProductId: 'douyin-product-workflow',
      status: 'active' as const,
      storeId: store.id,
      updatedAt: capturedAt
    }

    const diagnosis = {
      createdAt: capturedAt,
      dimension: 'title' as const,
      evidence: [{ capturedAt, id: 'evidence-1', label: '商品快照', source: 'douyin_life' as const }],
      id: 'diagnosis-workflow',
      opportunityScore: 82,
      productId: product.id,
      rationale: '标题可以更清楚地表达双人权益。',
      recommendation: '建立单变量标题实验。',
      severity: 'opportunity' as const
    }

    const overview = {
      freshnessAt: capturedAt,
      grossMerchandiseValueFen: {
        changeRate: null,
        completeness: 'complete' as const,
        evidenceIds: ['evidence-1'],
        value: 8800
      },
      orders: { changeRate: null, completeness: 'complete' as const, evidenceIds: ['evidence-1'], value: 1 },
      range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
      storeId: store.id,
      unitPriceFen: {
        changeRate: null,
        completeness: 'complete' as const,
        evidenceIds: ['evidence-1'],
        value: 8800
      },
      visitors: { changeRate: null, completeness: 'complete' as const, evidenceIds: ['evidence-1'], value: 12 }
    }

    const client = {
      getConnection: vi.fn(async () => connection),
      getOverview: vi.fn(async () => overview),
      listDiagnoses: vi.fn(async () => ({ items: [diagnosis], nextCursor: null })),
      listOwnedAssets: vi.fn(async () => ({ items: [], nextCursor: null })),
      listPeerSamples: vi.fn(async () => ({ items: [], nextCursor: null })),
      listProducts: vi.fn(async () => ({ items: [product], nextCursor: null })),
      listProductVersions: vi.fn(async () => []),
      listStores: vi.fn(async () => [store])
    }

    const sessionBridge = { status: vi.fn(async () => connection) }

    render(
      <AiStoreBrainView
        client={client as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={sessionBridge as never}
      />
    )

    await screen.findByText('联动测试商品')
    fireEvent.mouseDown(screen.getByRole('tab', { name: '商品诊断' }), { button: 0 })
    fireEvent.click(await screen.findByRole('button', { name: '查找可比同行' }))
    expect(await screen.findByTestId('peer-benchmark-tab')).toBeTruthy()
    expect(screen.getByRole('tab', { name: '同行对标' }).getAttribute('data-state')).toBe('active')
    expect(client.listPeerSamples).toHaveBeenCalledWith({ limit: 100, productId: product.id })

    fireEvent.mouseDown(screen.getByRole('tab', { name: '商品诊断' }), { button: 0 })
    fireEvent.click(await screen.findByRole('button', { name: '生成优化方案' }))
    expect(await screen.findByTestId('product-optimizer-tab')).toBeTruthy()
    expect(screen.getByRole('tab', { name: '优化方案' }).getAttribute('data-state')).toBe('active')
    expect((screen.getByLabelText('优化标题') as HTMLInputElement).value).toBe('联动测试商品')
  })

  it('切换门店后只加载目标门店数据，断开前要求确认', async () => {
    const capturedAt = '2026-07-20T04:00:00.000Z'

    const capabilities = {
      canReadBusinessMetrics: true,
      canReadProducts: true,
      canWriteBenefits: false,
      canWriteDescription: false,
      canWriteImages: false,
      canWritePrice: false,
      canWriteTags: false,
      canWriteTitle: false
    }

    const stores = [
      { accountId: 'account-1', city: '成都', id: 'store-1', name: '一店', status: 'active' as const },
      { accountId: 'account-1', city: '成都', id: 'store-2', name: '二店', status: 'active' as const }
    ]

    const businessStatus = (store = stores[0]) => ({
      account: { displayName: '测试账号', id: 'account-1', maskedIdentity: null },
      capabilities,
      connectedAt: capturedAt,
      lastVerifiedAt: capturedAt,
      selectedStore: store,
      state: 'connected' as const,
      statusMessage: '已连接'
    })

    const sessionStatus = {
      ...businessStatus(),
      account: null,
      selectedStore: null
    }

    const productFor = (storeId: string, title: string) => ({
      content: { benefits: [], coverImageUrl: null, description: title, priceFen: 8800, tags: [], title },
      freshnessAt: capturedAt,
      id: `product-${storeId}`,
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
      platformDisplayedSales: 0,
      platformProductId: `platform-${storeId}`,
      status: 'active' as const,
      storeId,
      updatedAt: capturedAt
    })

    const overviewFor = (storeId: string) => ({
      freshnessAt: capturedAt,
      grossMerchandiseValueFen: {
        changeRate: null,
        completeness: 'unavailable' as const,
        evidenceIds: [],
        value: null
      },
      orders: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null },
      range: { from: capturedAt, timezone: 'Asia/Shanghai', to: capturedAt },
      storeId,
      unitPriceFen: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null },
      visitors: { changeRate: null, completeness: 'unavailable' as const, evidenceIds: [], value: null }
    })

    const client = {
      getConnection: vi.fn(async () => businessStatus()),
      getOverview: vi.fn(async (storeId: string) => overviewFor(storeId)),
      listProducts: vi.fn(async ({ storeId }: { storeId: string }) => ({
        items: [productFor(storeId, storeId === 'store-1' ? '一店商品' : '二店商品')],
        nextCursor: null
      })),
      listStores: vi.fn(async () => stores),
      selectStore: vi.fn(async () => businessStatus(stores[1]))
    }

    const sessionBridge = {
      disconnect: vi.fn(async () => ({
        ...sessionStatus,
        connectedAt: null,
        lastVerifiedAt: null,
        state: 'disconnected' as const,
        statusMessage: '已断开'
      })),
      status: vi.fn(async () => sessionStatus)
    }

    render(
      <AiStoreBrainView
        client={client as never}
        ensureProfile={vi.fn(async () => ({ created: false, profileId: 'ai-store-brain' }))}
        sessionBridge={sessionBridge as never}
      />
    )

    expect(await screen.findByText('一店商品')).toBeTruthy()
    const expectedRange = latestCompletedChinaDaysRange()
    expect(client.getOverview).toHaveBeenCalledWith('store-1', expectedRange)
    fireEvent.change(screen.getByLabelText('当前门店'), { target: { value: 'store-2' } })
    expect(await screen.findByText('二店商品')).toBeTruthy()
    expect(client.selectStore).toHaveBeenCalledWith('store-2')
    expect(client.listProducts).toHaveBeenLastCalledWith({ limit: 100, storeId: 'store-2' })
    expect(client.getOverview).toHaveBeenLastCalledWith('store-2', expectedRange)

    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    fireEvent.click(screen.getByRole('button', { name: '断开' }))
    expect(sessionBridge.disconnect).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '断开' }))
    await waitFor(() => expect(sessionBridge.disconnect).toHaveBeenCalledOnce())
    expect(confirm).toHaveBeenCalledTimes(2)
  })
})

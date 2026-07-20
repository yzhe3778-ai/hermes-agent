import { StoreBrainApiError, type StoreBrainReadSnapshot } from '@hermes/shared'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { HermesApiRequest } from '@/global'

import { DesktopStoreBrainClient } from './client'

const snapshot: StoreBrainReadSnapshot = {
  account: { displayName: '测试门店', id: 'account-1', maskedIdentity: null },
  capturedAt: '2026-07-20T00:00:00Z',
  metrics: [],
  products: [
    {
      content: {
        benefits: [],
        coverImageUrl: null,
        description: '下午茶',
        priceFen: 8800,
        tags: [],
        title: '双人下午茶'
      },
      platformDisplayedSales: 32,
      platformProductId: 'platform-1',
      status: 'active',
      storeId: 'store-1'
    }
  ],
  selectedStoreId: 'store-1',
  stores: [{ accountId: 'account-1', city: null, id: 'store-1', name: '测试门店', status: 'active' }]
}

describe('DesktopStoreBrainClient', () => {
  const api = vi.fn<(request: HermesApiRequest) => Promise<unknown>>(async () => ({}))

  beforeEach(() => {
    api.mockClear()
    vi.stubGlobal('window', { hermesDesktop: { api } })
  })

  afterEach(() => vi.unstubAllGlobals())

  it('只通过 AI 店脑 profile 的认证插件 API 传递结构化数据', async () => {
    const client = new DesktopStoreBrainClient()
    const range = {
      from: '2026-07-13T00:00:00Z',
      timezone: 'Asia/Shanghai',
      to: '2026-07-20T00:00:00Z'
    }

    await client.getHealth()
    await client.getConnection()
    await client.listStores()
    await client.selectStore('store/a?')
    await client.startSync({ range, resources: ['account', 'stores', 'products'], storeId: 'store-1' })
    await client.ingestReadSnapshot('sync/a?', snapshot)
    await client.getSyncRun('sync/a?')
    await client.listProducts({ cursor: 'cursor 1', limit: 50, query: '下午茶', status: 'active', storeId: 'store-1' })
    await client.getProduct('product/a?')
    await client.getOverview('store-1', range)

    const requests = api.mock.calls.map(([request]) => request)
    expect(requests).toHaveLength(10)
    for (const request of requests) {
      expect(request.path.startsWith('/api/plugins/ai-store-brain/')).toBe(true)
      expect(request.profile).toBe('ai-store-brain')
      expect(JSON.stringify(request).toLowerCase()).not.toContain('cookie')
      expect(JSON.stringify(request).toLowerCase()).not.toContain('token')
    }
    expect(requests).toContainEqual({
      body: snapshot,
      method: 'POST',
      path: '/api/plugins/ai-store-brain/sync-runs/sync%2Fa%3F/ingest',
      profile: 'ai-store-brain'
    })
    expect(requests).toContainEqual({
      method: 'PUT',
      path: '/api/plugins/ai-store-brain/stores/store%2Fa%3F/select',
      profile: 'ai-store-brain'
    })
    expect(requests.find(request => request.path.includes('/products?'))?.path).toBe(
      '/api/plugins/ai-store-brain/products?cursor=cursor+1&limit=50&query=%E4%B8%8B%E5%8D%88%E8%8C%B6&status=active&storeId=store-1'
    )
  })

  it('把结构化后端错误转换为稳定错误，不回显畸形响应', async () => {
    api.mockRejectedValueOnce(
      new Error('409: {"code":"SYNC_ALREADY_RUNNING","correlationId":"corr-1","message":"已有同步","retryable":false}')
    )
    const client = new DesktopStoreBrainClient()
    const structured = await client
      .startSync({
        range: { from: '2026-07-13T00:00:00Z', timezone: 'Asia/Shanghai', to: '2026-07-20T00:00:00Z' },
        storeId: 'store-1'
      })
      .catch(value => value)

    expect(structured).toBeInstanceOf(StoreBrainApiError)
    expect(structured).toMatchObject({
      code: 'SYNC_ALREADY_RUNNING',
      correlationId: 'corr-1',
      message: '已有同步',
      status: 409
    })

    api.mockRejectedValueOnce(new Error('500: Bearer super-secret upstream response'))
    const malformed = await client.getHealth().catch(value => value)
    expect(malformed).toMatchObject({ code: 'AGENT_UNAVAILABLE', status: 500 })
    expect(malformed.message).not.toContain('super-secret')
    expect(malformed.message).not.toContain('Bearer')
  })
})

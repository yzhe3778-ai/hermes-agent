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
    await client.listProductVersions('product/a?')
    await client.listDiagnoses('product/a?', { cursor: 'diagnosis 1', limit: 20 })
    await client.regenerateDiagnoses('product/a?')
    await client.getEvidence('evidence/a?')
    await client.createPeerSample({
      capturedAt: range.to,
      productId: 'product/a?',
      sourceLabel: '公开页',
      sourceUrl: 'https://example.com/product',
      storeName: '同行门店',
      summary: '结构化摘要',
      tags: ['下午茶'],
      title: '同行商品'
    })
    await client.listPeerSamples({ limit: 20, maxDistanceMeters: 2000, productId: 'product/a?' })
    await client.savePeerGroup({ name: '同行组', productId: 'product/a?', sampleIds: ['peer-1', 'peer-2'] })
    await client.generatePeerComparison('group/a?')
    await client.createOptimizationPlan({
      diagnosisIds: [],
      fields: ['title', 'price'],
      productId: 'product/a?'
    })
    await client.getOptimizationPlan('plan/a?')
    await client.updateOptimizationPlan('plan/a?', {
      changes: [
        {
          field: 'title',
          proposedValue: '杭州双人下午茶',
          rationale: '突出城市和人数',
          sourceEvidenceIds: []
        }
      ],
      expectedUpdatedAt: range.to
    })
    await client.validateOptimizationPlan('plan/a?')
    await client.createAssetTask({
      aspectRatio: '1:1',
      count: 1,
      creditConfirmed: true,
      modelRef: '5.0',
      planId: 'plan/a?',
      prompt: '本店下午茶封面',
      referenceAssetIds: []
    })
    await client.getAssetTask('asset/a?')
    await client.getAssetOutput('asset/a?', 'output/a?')
    await client.importOwnedAsset({
      contentBase64: 'aGVsbG8=',
      mimeType: 'image/png',
      originalName: '本店素材.png'
    })
    await client.listOwnedAssets({ limit: 20 })
    await client.reviewOwnedAsset('owned/a?', 'approve')
    await client.requestApproval('plan/a?')
    await client.listApprovals({ limit: 20 })
    await client.listScheduledExecutions({ limit: 20 })
    await client.getApproval('approval/a?')
    await client.approveApproval('approval/a?', {
      confirmed: true,
      expectedPlanFingerprint: 'fingerprint-1'
    })
    await client.rejectApproval('approval/b?', {
      expectedPlanFingerprint: 'fingerprint-2',
      note: '需要修改'
    })
    await client.requestApprovalRevision('approval/c?', {
      expectedPlanFingerprint: 'fingerprint-3',
      note: '请保留现有草稿并修改'
    })
    await client.executePlan('plan/a?')
    await client.getExecution('execution/a?')
    await client.verifyExecution('execution/a?', {
      authorizationToken: 'one-time-execution-grant',
      result: {
        baselineFingerprint: 'fingerprint-1',
        executionId: 'execution/a?',
        fieldResults: [{ errorCode: null, field: 'title', status: 'succeeded', verifiedAt: range.to }],
        idempotencyKey: 'idempotency-1',
        postWriteContent: snapshot.products[0].content,
        preWriteContent: snapshot.products[0].content
      }
    })
    await client.createRollback('execution/a?')
    await client.retryExecution('execution/a?')
    await client.verifyManualExecution('execution/a?', {
      content: snapshot.products[0].content,
      platformProductId: snapshot.products[0].platformProductId
    })
    await client.getPatrolSchedule('store/a?')
    await client.updatePatrolSchedule('store/a?', {
      cronExpression: '0 9 * * *',
      enabled: true,
      timezone: 'Asia/Shanghai'
    })
    await client.deletePatrolSchedule('store/b?')
    await client.startPatrol('store/a?')
    await client.listPatrolRuns('schedule/a?', { limit: 20 })
    await client.getPatrolReport('run/a?')
    await client.startExperiment('plan/a?')
    await client.completeExperiment('experiment/a?', { decision: 'keep', note: '继续观察' })
    await client.listExperiments('product/a?', { limit: 20 })
    await client.listAuditEvents({ entityType: 'patrol_run', limit: 20 })
    await client.getOverview('store-1', range)

    const requests = api.mock.calls.map(([request]) => request)
    expect(requests).toHaveLength(51)

    for (const request of requests) {
      expect(request.path.startsWith('/api/plugins/ai-store-brain/')).toBe(true)
      expect(request.profile).toBe('ai-store-brain')
      expect(JSON.stringify(request).toLowerCase()).not.toContain('cookie')

      if (!request.path.includes('/verify')) {
        expect(JSON.stringify(request).toLowerCase()).not.toContain('token')
      }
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
    expect(requests).toContainEqual({
      path: '/api/plugins/ai-store-brain/assets/dreamina/asset%2Fa%3F/outputs/output%2Fa%3F',
      profile: 'ai-store-brain'
    })
    expect(requests.find(request => request.path.includes('/products?'))?.path).toBe(
      '/api/plugins/ai-store-brain/products?cursor=cursor+1&limit=50&query=%E4%B8%8B%E5%8D%88%E8%8C%B6&status=active&storeId=store-1'
    )
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/ai-store-brain/products/product%2Fa%3F/diagnoses',
      profile: 'ai-store-brain'
    })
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

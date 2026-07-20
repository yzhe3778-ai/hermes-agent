import { describe, expect, it } from 'vitest'

import { isStoreBrainErrorCode, StoreBrainApiError } from './errors'
import { latestCompletedChinaDaysRange } from './range'
import {
  canReadStoreBrainData,
  canTransitionApproval,
  canTransitionOptimizationPlan,
  canTransitionSyncRun
} from './states'
import type { StoreBrainConnectionStatus } from './types'

const CAPABILITIES = {
  canReadBusinessMetrics: true,
  canReadProducts: true,
  canWriteBenefits: false,
  canWriteDescription: false,
  canWriteImages: false,
  canWritePrice: false,
  canWriteTags: false,
  canWriteTitle: false
} as const

describe('AI 店脑平台自然日区间', () => {
  it('近 7 日映射为北京时间前 7 个完整自然日', () => {
    expect(latestCompletedChinaDaysRange(7, new Date('2026-07-20T09:00:00Z'))).toEqual({
      from: '2026-07-12T16:00:00.000Z',
      timezone: 'Asia/Shanghai',
      to: '2026-07-19T16:00:00.000Z'
    })
  })
})

function connection(
  overrides: Partial<StoreBrainConnectionStatus> = {}
): StoreBrainConnectionStatus {
  return {
    account: { displayName: '测试账号', id: 'account-1', maskedIdentity: null },
    capabilities: CAPABILITIES,
    connectedAt: '2026-07-20T00:00:00Z',
    lastVerifiedAt: '2026-07-20T00:01:00Z',
    selectedStore: {
      accountId: 'account-1',
      city: '杭州',
      id: 'store-1',
      name: '测试门店',
      status: 'active'
    },
    state: 'connected',
    statusMessage: '已连接',
    ...overrides
  }
}

describe('AI 店脑连接门禁契约', () => {
  it('只有已验证账号且已选择门店时允许读取经营数据', () => {
    expect(canReadStoreBrainData(connection())).toBe(true)
    expect(canReadStoreBrainData(connection({ account: null }))).toBe(false)
    expect(canReadStoreBrainData(connection({ selectedStore: null }))).toBe(false)
    expect(canReadStoreBrainData(connection({ state: 'expired' }))).toBe(false)
  })
})

describe('AI 店脑工作流状态契约', () => {
  it('同步任务终态不可被重新启动', () => {
    expect(canTransitionSyncRun('queued', 'running')).toBe(true)
    expect(canTransitionSyncRun('running', 'partial')).toBe(true)
    expect(canTransitionSyncRun('succeeded', 'running')).toBe(false)
    expect(canTransitionSyncRun('failed', 'running')).toBe(false)
  })

  it('优化方案必须先校验和审批再执行', () => {
    expect(canTransitionOptimizationPlan('draft', 'validating')).toBe(true)
    expect(canTransitionOptimizationPlan('validating', 'ready_for_approval')).toBe(true)
    expect(canTransitionOptimizationPlan('ready_for_approval', 'pending_approval')).toBe(true)
    expect(canTransitionOptimizationPlan('pending_approval', 'approved')).toBe(true)
    expect(canTransitionOptimizationPlan('approved', 'executing')).toBe(true)
    expect(canTransitionOptimizationPlan('draft', 'executing')).toBe(false)
  })

  it('一次审批被消费后不可重放', () => {
    expect(canTransitionApproval('pending', 'approved')).toBe(true)
    expect(canTransitionApproval('approved', 'consumed')).toBe(true)
    expect(canTransitionApproval('consumed', 'approved')).toBe(false)
    expect(canTransitionApproval('expired', 'approved')).toBe(false)
  })
})

describe('AI 店脑错误契约', () => {
  it('只接受稳定的结构化错误码并保留关联编号', () => {
    expect(isStoreBrainErrorCode('SESSION_EXPIRED')).toBe(true)
    expect(isStoreBrainErrorCode('RISK_CONTROL_DETECTED')).toBe(true)
    expect(isStoreBrainErrorCode('EXECUTION_NOT_AUTHORIZED')).toBe(true)
    expect(isStoreBrainErrorCode('DATA_NOT_AUTHORIZED')).toBe(true)
    expect(isStoreBrainErrorCode('PLATFORM_REVIEW_REQUIRED')).toBe(true)
    expect(isStoreBrainErrorCode('upstream said no')).toBe(false)

    const error = new StoreBrainApiError(
      {
        code: 'BASELINE_CONFLICT',
        correlationId: 'corr-1',
        message: '线上商品已变化',
        retryable: false
      },
      409
    )
    expect(error).toMatchObject({
      code: 'BASELINE_CONFLICT',
      correlationId: 'corr-1',
      retryable: false,
      status: 409
    })
  })
})

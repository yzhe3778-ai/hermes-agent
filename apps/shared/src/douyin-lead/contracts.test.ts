import { describe, expect, it } from 'vitest'

import {
  canTransitionCollectionJob,
  canTransitionReplyAction,
  isRetryableReplyAction,
  isTerminalReplyAction
} from './states'
import { isDouyinLeadErrorCode } from './errors'

describe('douyin lead state contracts', () => {
  it('allows only declared collection job transitions', () => {
    expect(canTransitionCollectionJob('draft', 'queued')).toBe(true)
    expect(canTransitionCollectionJob('running', 'paused')).toBe(true)
    expect(canTransitionCollectionJob('paused', 'queued')).toBe(true)
    expect(canTransitionCollectionJob('completed', 'running')).toBe(false)
    expect(canTransitionCollectionJob('cancelled', 'queued')).toBe(false)
  })

  it('never treats an ambiguous dispatched action as retryable', () => {
    expect(canTransitionReplyAction('dispatched', 'approved')).toBe(false)
    expect(canTransitionReplyAction('dispatched', 'verified')).toBe(true)
    expect(canTransitionReplyAction('dispatched', 'unknown')).toBe(true)
    expect(isTerminalReplyAction('unknown')).toBe(true)
    expect(isRetryableReplyAction('unknown')).toBe(false)
    expect(isRetryableReplyAction('pending_approval')).toBe(true)
  })
})

describe('douyin lead error contracts', () => {
  it('recognizes stable workflow error codes', () => {
    expect(isDouyinLeadErrorCode('COLLECTOR_UNAVAILABLE')).toBe(true)
    expect(isDouyinLeadErrorCode('COLLECTOR_RECOVERY_REQUIRED')).toBe(true)
    expect(isDouyinLeadErrorCode('ACTION_ALREADY_DISPATCHED')).toBe(true)
    expect(isDouyinLeadErrorCode('some upstream message')).toBe(false)
  })
})

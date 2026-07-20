import type {
  ApprovalStatus,
  OptimizationPlanStatus,
  StoreBrainConnectionStatus,
  SyncRunStatus
} from './types'

const SYNC_TRANSITIONS: Readonly<Record<SyncRunStatus, readonly SyncRunStatus[]>> = {
  cancelled: [],
  failed: [],
  partial: [],
  queued: ['running', 'cancelled'],
  running: ['succeeded', 'partial', 'failed', 'cancelled'],
  succeeded: []
}

const PLAN_TRANSITIONS: Readonly<Record<OptimizationPlanStatus, readonly OptimizationPlanStatus[]>> = {
  approved: ['executing', 'superseded'],
  draft: ['validating', 'superseded'],
  executed: [],
  executing: ['executed', 'partially_failed'],
  needs_revision: ['draft', 'superseded'],
  partially_failed: [],
  pending_approval: ['approved', 'rejected', 'superseded'],
  ready_for_approval: ['pending_approval', 'draft', 'superseded'],
  rejected: ['draft', 'superseded'],
  superseded: [],
  validating: ['needs_revision', 'ready_for_approval']
}

const APPROVAL_TRANSITIONS: Readonly<Record<ApprovalStatus, readonly ApprovalStatus[]>> = {
  approved: ['consumed', 'expired'],
  consumed: [],
  expired: [],
  pending: ['approved', 'rejected', 'expired'],
  rejected: []
}

export function canReadStoreBrainData(status: StoreBrainConnectionStatus): boolean {
  return status.state === 'connected' && status.account !== null && status.selectedStore !== null
}

export function canTransitionSyncRun(from: SyncRunStatus, to: SyncRunStatus): boolean {
  return SYNC_TRANSITIONS[from].includes(to)
}

export function canTransitionOptimizationPlan(
  from: OptimizationPlanStatus,
  to: OptimizationPlanStatus
): boolean {
  return PLAN_TRANSITIONS[from].includes(to)
}

export function canTransitionApproval(from: ApprovalStatus, to: ApprovalStatus): boolean {
  return APPROVAL_TRANSITIONS[from].includes(to)
}

import type { CollectionJobStatus, ReplyActionStatus } from './types'

const COLLECTION_TRANSITIONS: Readonly<Record<CollectionJobStatus, ReadonlySet<CollectionJobStatus>>> = {
  cancelled: new Set(),
  completed: new Set(),
  draft: new Set(['queued', 'cancelled']),
  failed: new Set(),
  paused: new Set(['queued', 'cancelled']),
  queued: new Set(['running', 'cancelled']),
  running: new Set(['paused', 'completed', 'failed', 'cancelled'])
}

const REPLY_ACTION_TRANSITIONS: Readonly<Record<ReplyActionStatus, ReadonlySet<ReplyActionStatus>>> = {
  approved: new Set(['target_verified']),
  dispatched: new Set(['verified', 'verification_failed', 'unknown']),
  pending_approval: new Set(['approved']),
  target_verified: new Set(['dispatched']),
  unknown: new Set(),
  verification_failed: new Set(),
  verified: new Set()
}

const TERMINAL_REPLY_ACTIONS: ReadonlySet<ReplyActionStatus> = new Set([
  'verified',
  'verification_failed',
  'unknown'
])

export function canTransitionCollectionJob(from: CollectionJobStatus, to: CollectionJobStatus): boolean {
  return COLLECTION_TRANSITIONS[from].has(to)
}

export function canTransitionReplyAction(from: ReplyActionStatus, to: ReplyActionStatus): boolean {
  return REPLY_ACTION_TRANSITIONS[from].has(to)
}

export function isTerminalReplyAction(status: ReplyActionStatus): boolean {
  return TERMINAL_REPLY_ACTIONS.has(status)
}

export function isRetryableReplyAction(status: ReplyActionStatus): boolean {
  return status === 'pending_approval' || status === 'approved' || status === 'target_verified'
}

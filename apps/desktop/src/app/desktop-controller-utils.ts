import type { SessionInfo } from '@/hermes'

interface LeadAgentLaunchModeInput {
  keepSessionActive?: boolean
  presentation: 'current' | 'window'
  preserveWorkspace?: boolean
}

export type LeadAgentLaunchMode = 'active-session' | 'new-window' | 'restore-workspace'

export function resolveLeadAgentLaunchMode({
  keepSessionActive = false,
  presentation,
  preserveWorkspace = false
}: LeadAgentLaunchModeInput): LeadAgentLaunchMode {
  if (keepSessionActive) {
    return 'active-session'
  }

  if (presentation !== 'window' && preserveWorkspace) {
    return 'restore-workspace'
  }

  return 'new-window'
}

// Cheap signature compare so a poll only swaps the atom (and re-renders the
// sidebar) when the visible rows actually changed.
export function sameCronSignature(a: SessionInfo[], b: SessionInfo[]): boolean {
  if (a.length !== b.length) {
    return false
  }

  return a.every((session, i) => session.id === b[i]?.id && session.title === b[i]?.title)
}

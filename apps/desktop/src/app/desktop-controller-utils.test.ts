import { describe, expect, it } from 'vitest'

import type { SessionInfo } from '@/hermes'

import { resolveLeadAgentLaunchMode, sameCronSignature } from './desktop-controller-utils'

const session = (id: string, title: string | null): SessionInfo => ({ id, title }) as SessionInfo

describe('sameCronSignature', () => {
  it('is false when the lengths differ', () => {
    expect(sameCronSignature([session('a', 't')], [])).toBe(false)
  })

  it('is true when ids and titles match in order', () => {
    const a = [session('a', 'one'), session('b', 'two')]
    const b = [session('a', 'one'), session('b', 'two')]
    expect(sameCronSignature(a, b)).toBe(true)
  })

  it('is false when a title changed', () => {
    const a = [session('a', 'one')]
    const b = [session('a', 'renamed')]
    expect(sameCronSignature(a, b)).toBe(false)
  })

  it('is false when order differs', () => {
    const a = [session('a', 't'), session('b', 't')]
    const b = [session('b', 't'), session('a', 't')]
    expect(sameCronSignature(a, b)).toBe(false)
  })
})

describe('resolveLeadAgentLaunchMode', () => {
  it('keeps browser-bound agent work in the active Desktop session', () => {
    expect(
      resolveLeadAgentLaunchMode({
        keepSessionActive: true,
        presentation: 'current',
        preserveWorkspace: true
      })
    ).toBe('active-session')
  })

  it('restores the workspace for non-browser background work', () => {
    expect(
      resolveLeadAgentLaunchMode({
        keepSessionActive: false,
        presentation: 'current',
        preserveWorkspace: true
      })
    ).toBe('restore-workspace')
  })

  it('opens an independent window when requested', () => {
    expect(
      resolveLeadAgentLaunchMode({
        keepSessionActive: false,
        presentation: 'window',
        preserveWorkspace: false
      })
    ).toBe('new-window')
  })
})

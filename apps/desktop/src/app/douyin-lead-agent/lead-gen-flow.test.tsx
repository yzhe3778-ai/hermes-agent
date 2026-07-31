import type { DirectMessageAction, DirectMessageAutomationPolicy, LiveLead, MessageRule } from '@hermes/shared'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { LeadGenFlow } from './lead-gen-flow'

const rule: MessageRule = {
  createdAt: '2026-07-26T08:00:00Z',
  enabled: true,
  id: 'rule-1',
  keywords: ['报价'],
  name: '报价咨询',
  replyTemplate: '你好，可以给你介绍方案。',
  updatedAt: '2026-07-26T08:00:00Z',
  version: 2
}

const lead: LiveLead = {
  authorId: 'author-1',
  authorLabel: '测试用户',
  authorProfileUrl: 'https://www.douyin.com/user/example',
  createdAt: '2026-07-26T08:01:00Z',
  directMessageActions: [],
  drafts: [
    {
      createdAt: '2026-07-26T08:02:00Z',
      id: 'draft-1',
      knowledgeRefs: [{ id: 'rule-1', label: '报价咨询', version: 'message-rule:rule-1:v2' }],
      leadId: 'lead-1',
      modelRef: 'deterministic/message-rule-template',
      policyFindings: [],
      status: 'needs_review',
      text: '你好，可以给你介绍方案。',
      textSha256: 'message-sha',
      updatedAt: '2026-07-26T08:02:00Z'
    }
  ],
  id: 'lead-1',
  intentLabels: ['keyword_match'],
  intentScore: 100,
  liveEventId: 'event-1',
  liveSessionId: 'session-1',
  lookup: {
    attemptCount: 1,
    claimedAt: '2026-07-26T08:01:30Z',
    createdAt: '2026-07-26T08:01:00Z',
    douyinId: 'public-douyin-id',
    failureCode: null,
    failureMessage: null,
    id: 'lookup-1',
    leadId: 'lead-1',
    liveEventId: 'event-1',
    nickname: '测试用户',
    profileUrl: 'https://www.douyin.com/user/example',
    resolvedAt: '2026-07-26T08:01:45Z',
    roomUrl: 'https://live.douyin.com/123',
    source: 'live-lead-qualification',
    sourceUrl: 'https://live.douyin.com/123',
    status: 'verified',
    updatedAt: '2026-07-26T08:01:45Z'
  },
  matchedKeywords: ['报价'],
  messageRule: { id: 'rule-1', name: '报价咨询', version: 2 },
  observedAt: '2026-07-26T08:01:00Z',
  rationale: '命中关键词规则：报价咨询',
  status: 'qualified',
  text: '想了解一下报价',
  updatedAt: '2026-07-26T08:01:00Z'
}

const pendingAction: DirectMessageAction = {
  approvalExpiresAt: null,
  approvalId: null,
  authorizationKind: 'manual',
  createdAt: '2026-07-26T08:03:00Z',
  dispatchedAt: null,
  draftId: 'draft-1',
  id: 'action-1',
  leadId: 'lead-1',
  localDate: '2026-07-26',
  lookupId: 'lookup-1',
  messageRuleId: 'rule-1',
  messageRuleVersion: 2,
  messageSha256: 'message-sha',
  messageText: '你好，可以给你介绍方案。',
  status: 'pending_approval',
  targetDouyinId: 'public-douyin-id',
  targetFingerprint: 'target-fingerprint',
  targetNickname: '测试用户',
  targetProfileUrl: 'https://www.douyin.com/user/example',
  updatedAt: '2026-07-26T08:03:00Z',
  verification: null
}

const policy: DirectMessageAutomationPolicy = {
  circuitBreakerOpen: false,
  circuitBreakerReason: null,
  dailyCap: 10,
  dailySent: 0,
  eligibleForAutomatic: false,
  enabledRuleIds: [],
  minimumVerifiedManualSends: 1,
  mode: 'manual',
  remainingDailyCap: 10,
  updatedAt: '2026-07-26T08:00:00Z',
  verifiedManualSends: 0
}

const createLiveSession = vi.fn()
const createMessageRule = vi.fn()
const ensureLiveLeadDraft = vi.fn()
const getDirectMessageAutomationPolicy = vi.fn()
const listLiveEvents = vi.fn()
const listLiveLeads = vi.fn()
const listLiveSessions = vi.fn()
const listMessageRules = vi.fn()
const prepareDirectMessageAction = vi.fn()
const approveDirectMessageAction = vi.fn()
const claimNextDirectMessageAutomationTask = vi.fn()
const retryProfileLookup = vi.fn()
const reviseDraft = vi.fn()
const stopLiveSession = vi.fn()
const updateMessageRule = vi.fn()
const updateDirectMessageAutomationPolicy = vi.fn()
const tripDirectMessageAutomationCircuit = vi.fn()
const onLaunchAgent = vi.fn()

const client = {
  approveDirectMessageAction,
  claimNextDirectMessageAutomationTask,
  createLiveSession,
  createMessageRule,
  ensureLiveLeadDraft,
  getDirectMessageAutomationPolicy,
  listLiveEvents,
  listLiveLeads,
  listLiveSessions,
  listMessageRules,
  prepareDirectMessageAction,
  retryProfileLookup,
  reviseDraft,
  stopLiveSession,
  tripDirectMessageAutomationCircuit,
  updateDirectMessageAutomationPolicy,
  updateMessageRule
}

function renderFlow(currentLead: LiveLead = lead, automationPolicy: DirectMessageAutomationPolicy = policy) {
  listMessageRules.mockResolvedValue({ items: [rule], nextCursor: null })
  listLiveLeads.mockResolvedValue({ items: [currentLead], nextCursor: null })
  getDirectMessageAutomationPolicy.mockResolvedValue(automationPolicy)
  listLiveSessions.mockResolvedValue({ items: [], nextCursor: null })

  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } }
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <LeadGenFlow client={client} cwd="/workspaces/hermes" onLaunchAgent={onLaunchAgent} />
    </QueryClientProvider>
  )
}

beforeEach(() => {
  prepareDirectMessageAction.mockResolvedValue(pendingAction)
  approveDirectMessageAction.mockResolvedValue({
    ...pendingAction,
    approvalExpiresAt: '2026-07-26T08:08:00Z',
    approvalId: 'approval-1',
    status: 'approved'
  })
  onLaunchAgent.mockResolvedValue(true)
  claimNextDirectMessageAutomationTask.mockResolvedValue({ kind: 'idle', reason: 'queue_empty' })
  updateDirectMessageAutomationPolicy.mockResolvedValue(policy)
  tripDirectMessageAutomationCircuit.mockResolvedValue(policy)
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('LeadGenFlow', () => {
  it('keeps comment handoff as a later, explicit acquisition step', async () => {
    const onOpenCommentHandoff = vi.fn()
    const queryClient = new QueryClient({ defaultOptions: { mutations: { retry: false }, queries: { retry: false } } })
    listMessageRules.mockResolvedValue({ items: [rule], nextCursor: null })
    listLiveLeads.mockResolvedValue({ items: [lead], nextCursor: null })
    getDirectMessageAutomationPolicy.mockResolvedValue(policy)
    listLiveSessions.mockResolvedValue({ items: [], nextCursor: null })

    render(
      <QueryClientProvider client={queryClient}>
        <LeadGenFlow client={client} cwd="/workspaces/hermes" onLaunchAgent={onLaunchAgent} onOpenCommentHandoff={onOpenCommentHandoff} />
      </QueryClientProvider>
    )

    fireEvent.click(await screen.findByRole('button', { name: '查看承接条件' }))
    expect(onOpenCommentHandoff).toHaveBeenCalledOnce()
  })

  it('restores persisted rules and automatically qualified users without launching an agent', async () => {
    renderFlow()

    expect(await screen.findByText('测试用户')).toBeTruthy()
    expect(screen.getAllByText('报价').length).toBeGreaterThan(0)
    expect(screen.getByText('ID 已验证')).toBeTruthy()
    expect(listMessageRules).toHaveBeenCalledTimes(1)
    expect(listLiveLeads).toHaveBeenCalledWith({ limit: 200 })
    expect(onLaunchAgent).not.toHaveBeenCalled()
  })

  it('persists approval before launching a single action-id-only DM agent', async () => {
    renderFlow()
    fireEvent.click(await screen.findByRole('button', { name: '审核私信' }))
    fireEvent.click(await screen.findByRole('button', { name: '确认并启动单次发送' }))

    expect(await screen.findByText('确认发送这条私信？')).toBeTruthy()
    expect(screen.getByText(/来源评论：想了解一下报价/)).toBeTruthy()
    expect(screen.getByText(/规则：报价咨询 v2/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '确认批准并启动' }))

    await waitFor(() => expect(onLaunchAgent).toHaveBeenCalledTimes(1))
    expect(prepareDirectMessageAction).toHaveBeenCalledWith('lead-1')
    expect(approveDirectMessageAction).toHaveBeenCalledWith('action-1', {
      expiresInSeconds: 300
    })
    expect(approveDirectMessageAction.mock.invocationCallOrder[0]).toBeLessThan(
      onLaunchAgent.mock.invocationCallOrder[0]
    )
    const request = onLaunchAgent.mock.calls[0][0]
    expect(request.keepSessionActive).toBe(true)
    expect(request).not.toHaveProperty('presentation')
    expect(request.prompt).toContain('douyin-approved-template-dm')
    expect(request.prompt).toContain('action_id: action-1')
    expect(request.prompt).not.toContain('public-douyin-id')
    expect(request.prompt).not.toContain('你好，可以给你介绍方案。')
    expect(request.prompt).not.toContain('测试用户')
  })

  it('offers read-only verification after the send boundary and never creates a new action', async () => {
    renderFlow({
      ...lead,
      directMessageActions: [
        {
          ...pendingAction,
          approvalExpiresAt: '2026-07-26T08:08:00Z',
          approvalId: 'approval-1',
          dispatchedAt: '2026-07-26T08:04:00Z',
          status: 'unknown'
        }
      ]
    })

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    expect(await screen.findByText('发送结果不确定，只能回读核验')).toBeTruthy()
    expect(screen.queryByRole('button', { name: '确认并启动单次发送' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '启动只读核验' }))

    await waitFor(() => expect(onLaunchAgent).toHaveBeenCalledTimes(1))
    expect(prepareDirectMessageAction).not.toHaveBeenCalled()
    expect(approveDirectMessageAction).not.toHaveBeenCalled()
    expect(onLaunchAgent.mock.calls[0][0].prompt).toContain('action_id: action-1')
    expect(onLaunchAgent.mock.calls[0][0].prompt).toContain('只做回读核验')
  })

  it('requires an explicit confirmation before changing to automatic mode', async () => {
    const eligiblePolicy = { ...policy, eligibleForAutomatic: true, verifiedManualSends: 1 }
    updateDirectMessageAutomationPolicy.mockResolvedValue({ ...eligiblePolicy, mode: 'automatic' })
    renderFlow(lead, eligiblePolicy)

    await screen.findByText('1/1')
    fireEvent.click(screen.getByRole('button', { name: '全自动' }))
    expect(await screen.findByText('开启全自动私信？')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '开启全自动' }))

    await waitFor(() => expect(updateDirectMessageAutomationPolicy).toHaveBeenCalledWith({ mode: 'automatic' }))
  })

  it('launches an automatic worker with only the persisted action id', async () => {
    const automaticPolicy = {
      ...policy,
      eligibleForAutomatic: true,
      mode: 'automatic' as const,
      verifiedManualSends: 1
    }
    claimNextDirectMessageAutomationTask.mockResolvedValue({ kind: 'direct_message', actionId: 'auto-action-1' })
    renderFlow(lead, automaticPolicy)

    await waitFor(() => expect(onLaunchAgent).toHaveBeenCalledTimes(1))
    const request = onLaunchAgent.mock.calls[0][0]
    expect(request.prompt).toContain('action_id: auto-action-1')
    expect(request.prompt).not.toContain('public-douyin-id')
    expect(request.prompt).not.toContain('你好，可以给你介绍方案。')
    expect(request.prompt).not.toContain('测试用户')
  })
})

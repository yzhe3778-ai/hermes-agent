import { DouyinLeadApiError } from '@hermes/shared'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { HermesApiRequest } from '@/global'

import { DesktopDouyinLeadClient } from './client'

describe('DesktopDouyinLeadClient', () => {
  const api = vi.fn<(request: HermesApiRequest) => Promise<unknown>>(async () => ({}))

  beforeEach(() => {
    api.mockClear()
    vi.stubGlobal('window', { hermesDesktop: { api } })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('routes every operation through the authenticated Hermes plugin API', async () => {
    const client = new DesktopDouyinLeadClient(() => 'desktop-session-1')

    await client.getHealth()
    await client.getConfig()
    await client.getCollectorService()
    await client.startCollectorService()
    await client.restartCollectorService()
    await client.stopCollectorService()
    await client.openCollectorLogin()
    await client.updateConfig({ collectorBaseUrl: 'https://collector.example.com' })
    await client.createJob({
      kind: 'keyword_search',
      query: {
        commentsPerWork: 20,
        excludedKeywords: [],
        keywords: ['木门 装修'],
        language: 'zh-CN',
        poc: true,
        replyTone: '专业、克制',
        targetAudience: '公开评论中的装修需求用户',
        worksLimit: 3
      }
    })
    await client.listJobs({ cursor: 'job cursor', limit: 20, status: 'running' })
    await client.getJob('job/a?')
    await client.listJobEvents('job/a?', { cursor: '2', limit: 100 })
    await client.listJobResults('job/a?', 'works', { cursor: 'work cursor', limit: 40 })
    await client.listJobResults('job/a?', 'comments', { cursor: 'comment cursor', limit: 50 })
    await client.listJobResults('job/a?', 'leads', { cursor: 'lead result cursor', limit: 60 })
    await client.exportJobResults('job/a?')
    await client.analyzeJob('job/a?')
    await client.listCommentInsights({ collectionJobId: 'job/a?', limit: 20 })
    await client.getCommentInsight('insight/a?')
    await client.getDemandRadar({ comparisonKey: 'cohort/a?', includePartial: true, limit: 6, researchProjectId: 'project/a?' })
    await client.createResearchProject({ commentsPerWork: 20, keywords: ['木门'], name: '木门装修', worksLimit: 3 })
    await client.listResearchProjects({ includeArchived: true })
    await client.regenerateDemandBrief('run/a?')
    await client.startJob('job/a?')
    await client.pauseJob('job/a?')
    await client.cancelJob('job/a?')
    await client.listLeads({ cursor: 'lead cursor', limit: 25, minIntentScore: 70, status: 'qualified' })
    await client.updateLeadStatus('lead/a?', 'qualified')
    await client.getLead('lead/a?')
    await client.generateDrafts('lead/a?', {
      knowledgeBaseIds: ['kb-1'],
      language: 'zh-CN',
      tone: '专业、克制'
    })
    await client.approveDraft('draft/a?')
    await client.rejectDraft('draft/a?')
    await client.reviseDraft('draft/a?', { text: '新的待审核版本' })
    await client.prepareReplyAction('draft/a?')
    await client.createLiveSession({ keywords: ['报价'], roomUrl: 'https://live.douyin.com/123' })
    await client.listLiveSessions({ limit: 20 })
    await client.createMessageRule({
      enabled: true,
      keywords: ['报价'],
      name: '报价咨询',
      replyTemplate: '你好，可以给你介绍方案。'
    })
    await client.updateMessageRule('rule/a?', {
      enabled: false,
      keywords: ['报价'],
      name: '报价咨询',
      replyTemplate: '你好，可以给你介绍方案。'
    })
    await client.listMessageRules()
    await client.listLiveLeads({ limit: 80 })
    await client.getLiveLead('lead/a?')
    await client.ensureLiveLeadDraft('lead/a?')
    await client.prepareDirectMessageAction('lead/a?')
    await client.prepareCommentDirectMessageAction('lead/a?', { messageText: '你好，想和你沟通一下需求。' })
    await client.prepareCommentDirectMessageBatch('job/a?', {
      expiresInSeconds: 300,
      messageText: '统一回复模板'
    })
    await client.approveDirectMessageAction('dm/a?', { expiresInSeconds: 300 })
    await client.getDirectMessageAction('dm/a?')
    await client.listDirectMessageActions({ limit: 40 })
    await client.getDirectMessageAutomationPolicy()
    await client.updateDirectMessageAutomationPolicy({ mode: 'automatic' })
    await client.claimNextDirectMessageAutomationTask()
    await client.tripDirectMessageAutomationCircuit({ reason: 'browser unavailable' })
    await client.enqueueLeadProfileLookup('lead/a?')
    await client.enqueueProfileLookup({ nickname: '需要报价', roomUrl: 'https://live.douyin.com/123' })
    await client.listProfileLookups({ limit: 25 })
    await client.retryProfileLookup('lookup/a?')
    await client.stopLiveSession('live/a?')
    await client.listLiveEvents('live/a?', { cursor: 'event cursor', eventType: 'comment', limit: 50 })
    await client.listReplyActions({ cursor: 'reply cursor', limit: 30, status: 'pending_approval' })
    await client.getReplyAction('action/a?')
    await client.requestReplyApproval('action/a?', { expiresInSeconds: 300 })
    await client.executeReplyAction('action/a?')
    await client.verifyReplyAction('action/a?')

    expect(api).toHaveBeenCalledTimes(63)
    const requests = api.mock.calls.map(([request]) => request)

    for (const request of requests) {
      expect(request.path.startsWith('/api/plugins/douyin-lead/')).toBe(true)
      expect(request.profile).toBe('douyin-lead-agent')
      expect(JSON.stringify(request)).not.toContain('127.0.0.1')
      expect(request.path).not.toContain('collector.example.com')
    }

    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/health?operatorSessionId=desktop-session-1',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/collector/service',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/collector/service/start',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/collector/service/restart',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/collector/service/stop',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/collector/login/open',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/jobs/job%2Fa%3F',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/jobs/job%2Fa%3F/results?cursor=work+cursor&kind=works&limit=40',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/jobs/job%2Fa%3F/results?cursor=comment+cursor&kind=comments&limit=50',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/jobs/job%2Fa%3F/results?cursor=lead+result+cursor&kind=leads&limit=60',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/jobs/job%2Fa%3F/exports/xlsx',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/jobs/job%2Fa%3F/analyze',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/comment-insights?collectionJobId=job%2Fa%3F&limit=20',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/comment-insights/insight%2Fa%3F',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/demand-radar?comparisonKey=cohort%2Fa%3F&includePartial=true&limit=6&researchProjectId=project%2Fa%3F',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { commentsPerWork: 20, keywords: ['木门'], name: '木门装修', worksLimit: 3 },
      method: 'POST',
      path: '/api/plugins/douyin-lead/research-projects',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/research-projects?includeArchived=true',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/demand-radar/briefs/run%2Fa%3F',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { status: 'qualified' },
      method: 'PATCH',
      path: '/api/plugins/douyin-lead/leads/lead%2Fa%3F/status',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: {
        keywords: ['报价'],
        operatorSessionId: 'desktop-session-1',
        roomUrl: 'https://live.douyin.com/123'
      },
      method: 'POST',
      path: '/api/plugins/douyin-lead/live-sessions',
      profile: 'douyin-lead-agent'
    })
    expect(requests.find(request => request.path.includes('/live-sessions/live%2Fa%3F/events'))?.path).toBe(
      '/api/plugins/douyin-lead/live-sessions/live%2Fa%3F/events?cursor=event+cursor&eventType=comment&limit=50&operatorSessionId=desktop-session-1'
    )
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/live-sessions?limit=20',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: {
        enabled: true,
        keywords: ['报价'],
        name: '报价咨询',
        replyTemplate: '你好，可以给你介绍方案。'
      },
      method: 'POST',
      path: '/api/plugins/douyin-lead/message-rules',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/live-leads?limit=80',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/live-leads/lead%2Fa%3F/direct-message-actions',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { messageText: '你好，想和你沟通一下需求。' },
      method: 'POST',
      path: '/api/plugins/douyin-lead/leads/lead%2Fa%3F/direct-message-actions',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { expiresInSeconds: 300, messageText: '统一回复模板' },
      method: 'POST',
      path: '/api/plugins/douyin-lead/jobs/job%2Fa%3F/direct-message-batches',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { expiresInSeconds: 300 },
      method: 'POST',
      path: '/api/plugins/douyin-lead/direct-message-actions/dm%2Fa%3F/approve',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/direct-message-automation-policy',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { mode: 'automatic' },
      method: 'PATCH',
      path: '/api/plugins/douyin-lead/direct-message-automation-policy',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/direct-message-automation-policy/next-task',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { reason: 'browser unavailable' },
      method: 'POST',
      path: '/api/plugins/douyin-lead/direct-message-automation-policy/circuit-break',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/leads/lead%2Fa%3F/profile-lookup',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { nickname: '需要报价', roomUrl: 'https://live.douyin.com/123' },
      method: 'POST',
      path: '/api/plugins/douyin-lead/profile-lookups',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/profile-lookups?limit=25',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/profile-lookups/lookup%2Fa%3F/retry',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { text: '新的待审核版本' },
      method: 'POST',
      path: '/api/plugins/douyin-lead/drafts/draft%2Fa%3F/revisions',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/drafts/draft%2Fa%3F/reply-actions',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      path: '/api/plugins/douyin-lead/reply-actions/action%2Fa%3F',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { operatorSessionId: 'desktop-session-1' },
      method: 'POST',
      path: '/api/plugins/douyin-lead/reply-actions/action%2Fa%3F/execute',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      body: { operatorSessionId: 'desktop-session-1' },
      method: 'POST',
      path: '/api/plugins/douyin-lead/reply-actions/action%2Fa%3F/verify',
      profile: 'douyin-lead-agent'
    })
    expect(requests).toContainEqual({
      method: 'POST',
      path: '/api/plugins/douyin-lead/reply-actions/action%2Fa%3F/request-approval',
      body: { expiresInSeconds: 300 },
      profile: 'douyin-lead-agent'
    })
    expect(requests.find(request => request.path.includes('/jobs?'))?.path).toBe(
      '/api/plugins/douyin-lead/jobs?cursor=job+cursor&limit=20&status=running'
    )
  })

  it('does not start live monitoring without an active Desktop session', async () => {
    const client = new DesktopDouyinLeadClient(() => null)

    const error = await client.createLiveSession({ roomUrl: 'https://live.douyin.com/123' }).catch(value => value)

    expect(error).toMatchObject({ code: 'OPERATOR_BROWSER_UNAVAILABLE', status: 409 })
    expect(api).not.toHaveBeenCalled()
  })

  it('does not execute or verify a reply without an active Desktop session', async () => {
    const client = new DesktopDouyinLeadClient(() => null)

    const executeError = await client.executeReplyAction('action-1').catch(value => value)
    const verifyError = await client.verifyReplyAction('action-1').catch(value => value)

    expect(executeError).toMatchObject({ code: 'OPERATOR_BROWSER_UNAVAILABLE', status: 409 })
    expect(verifyError).toMatchObject({ code: 'OPERATOR_BROWSER_UNAVAILABLE', status: 409 })
    expect(api).not.toHaveBeenCalled()
  })

  it('normalizes structured backend failures into stable domain errors', async () => {
    api.mockRejectedValueOnce(
      new Error('409: {"code":"INVALID_STATE_TRANSITION","message":"任务状态不允许该操作","retryable":false}')
    )
    const client = new DesktopDouyinLeadClient()

    const error = await client.startJob('job-1').catch(value => value)

    expect(error).toBeInstanceOf(DouyinLeadApiError)
    expect(error).toMatchObject({
      code: 'INVALID_STATE_TRANSITION',
      message: '任务状态不允许该操作',
      retryable: false,
      status: 409
    })
  })

  it('unwraps Electron IPC errors and preserves the collector browser next step', async () => {
    api.mockRejectedValueOnce(
      new Error(
        `Error invoking remote method 'hermes:api': Error: 409: {"code":"COLLECTOR_BROWSER_BUSY","message":"MediaCrawler 专用浏览器仍在运行；请先关闭该窗口，再开始采集。","retryable":true}`
      )
    )
    const client = new DesktopDouyinLeadClient()

    const error = await client.startJob('job-1').catch(value => value)

    expect(error).toBeInstanceOf(DouyinLeadApiError)
    expect(error).toMatchObject({
      code: 'COLLECTOR_BROWSER_BUSY',
      message: 'MediaCrawler 专用浏览器仍在运行；请先关闭该窗口，再开始采集。',
      retryable: true,
      status: 409
    })
  })

  it('does not surface malformed transport bodies or embedded secrets', async () => {
    api.mockRejectedValueOnce(new Error('500: Bearer super-secret upstream response'))
    const client = new DesktopDouyinLeadClient()

    const error = await client.getHealth().catch(value => value)

    expect(error).toBeInstanceOf(DouyinLeadApiError)
    expect(error).toMatchObject({ code: 'COLLECTOR_UNAVAILABLE', retryable: true, status: 500 })
    expect(error.message).not.toContain('super-secret')
    expect(error.message).not.toContain('Bearer')
  })
})

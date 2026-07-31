import {
  type CollectionJob,
  type CollectorServiceStatus,
  DouyinLeadApiError,
  type DouyinLeadConfig,
  type DouyinLeadHealth,
  type LeadDetail,
  type ReplyActionResult
} from '@hermes/shared'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { BrowserRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { DouyinLeadAgentView, resolveHealthRefetchInterval } from './index'

const getHealth = vi.fn()
const getConfig = vi.fn()
const getCollectorService = vi.fn()
const getJob = vi.fn()
const startCollectorService = vi.fn()
const restartCollectorService = vi.fn()
const stopCollectorService = vi.fn()
const openCollectorLogin = vi.fn()
const listJobs = vi.fn()
const listJobResults = vi.fn()
const exportJobResults = vi.fn()
const listLeads = vi.fn()
const updateLeadStatus = vi.fn()
const analyzeJob = vi.fn()
const downloadReportExport = vi.fn()
const listReportExports = vi.fn()
const createReportExport = vi.fn()
const createReportPreview = vi.fn()
const listAnalysisRuns = vi.fn()
const createAnalysisRun = vi.fn()
const listCommentInsights = vi.fn()
const getCommentInsight = vi.fn()
const reviewCommentInsight = vi.fn()
const batchReviewCommentInsights = vi.fn()
const getDemandRadar = vi.fn()
const createResearchProject = vi.fn()
const listResearchProjects = vi.fn()
const regenerateDemandBrief = vi.fn()
const getLead = vi.fn()
const listReplyActions = vi.fn()
const getReplyAction = vi.fn()
const createJob = vi.fn()
const startJob = vi.fn()
const pauseJob = vi.fn()
const cancelJob = vi.fn()
const approveDraft = vi.fn()
const rejectDraft = vi.fn()
const reviseDraft = vi.fn()
const prepareReplyAction = vi.fn()
const requestReplyApproval = vi.fn()
const executeReplyAction = vi.fn()
const verifyReplyAction = vi.fn()
const createLiveSession = vi.fn()
const createMessageRule = vi.fn()
const updateMessageRule = vi.fn()
const listMessageRules = vi.fn()
const listLiveLeads = vi.fn()
const ensureLiveLeadDraft = vi.fn()
const retryProfileLookup = vi.fn()
const prepareDirectMessageAction = vi.fn()
const prepareCommentDirectMessageAction = vi.fn()
const prepareCommentDirectMessageBatch = vi.fn()
const approveDirectMessageAction = vi.fn()
const getDirectMessageAutomationPolicy = vi.fn()
const updateDirectMessageAutomationPolicy = vi.fn()
const claimNextDirectMessageAutomationTask = vi.fn()
const tripDirectMessageAutomationCircuit = vi.fn()
const enqueueLeadProfileLookup = vi.fn()
const enqueueProfileLookup = vi.fn()
const listProfileLookups = vi.fn()
const listLiveEvents = vi.fn()
const listLiveSessions = vi.fn()
const stopLiveSession = vi.fn()
const listBenchmarkAccounts = vi.fn()
const createBenchmarkAccount = vi.fn()
const deleteBenchmarkAccount = vi.fn()
const getBenchmarkAccount = vi.fn()
const setBenchmarkAccountArchived = vi.fn()
const startBenchmarkResearch = vi.fn()
const ensureProfile = vi.fn()
const onLaunchAgent = vi.fn()

const collectorService: CollectorServiceStatus = {
  crawlerState: 'unknown',
  loginBrowserOpen: false,
  loginExpiresAt: null,
  loginMessage: '尚未保存采集登录。',
  loginState: 'not_opened',
  message: '采集服务未启动。',
  origin: 'http://127.0.0.1:18080',
  ownership: 'none',
  pid: null,
  serviceState: 'stopped'
}

const health: DouyinLeadHealth = {
  checks: {
    agentProfile: {
      code: 'AGENT_PROFILE_MISSING',
      message: '抖音获客 Agent profile 将在桌面端首次启动时创建。',
      state: 'degraded'
    },
    collector: {
      code: 'COLLECTOR_UNAVAILABLE',
      message: '尚未配置 MediaCrawler sidecar。',
      state: 'degraded'
    },
    database: { code: 'DATABASE_READY', message: '业务数据库可读写。', state: 'ready' },
    knowledgeBase: { code: 'KNOWLEDGE_READY', message: '知识库中已有可引用内容。', state: 'ready' },
    license: {
      code: 'POC_ONLY',
      message: 'MediaCrawler 当前仅允许内部 POC 小样本。',
      state: 'degraded'
    },
    operatorBrowser: {
      code: 'OPERATOR_BROWSER_UNAVAILABLE',
      message: '等待 Hermes 内置浏览器附加 douyin-operator 登录态。',
      state: 'degraded'
    },
    runner: { code: 'RUNNER_READY', message: '本地 Hermes backend 正在运行。', state: 'ready' }
  },
  collectorService,
  overall: 'degraded',
  version: '0.1.0'
}

const config: DouyinLeadConfig = {
  agentProfileId: 'douyin-lead-agent',
  collectorConfigured: false,
  collectorOrigin: null,
  commercialAuthorizationRef: null,
  commercialUseAuthorized: false,
  operatorProfileId: 'douyin-operator',
  pocLimits: { commentsPerWork: 20, works: 3 }
}

const createdJob: CollectionJob = {
  counts: {
    commentsAccepted: 0,
    commentsDuplicate: 0,
    commentsRejected: 0,
    leadsCreated: 0,
    recordsSeen: 0,
    worksAccepted: 0,
    worksDuplicate: 0
  },
  createdAt: '2026-07-18T08:00:00+08:00',
  cursor: null,
  errorCode: null,
  errorMessage: null,
  externalRunId: null,
  id: 'job-1',
  kind: 'keyword_search',
  query: {
    commentsPerWork: 20,
    excludedKeywords: [],
    keywords: ['木门 装修'],
    language: 'zh-CN',
    poc: true,
    replyTone: 'helpful',
    targetAudience: '',
    worksLimit: 3
  },
  status: 'draft',
  updatedAt: '2026-07-18T08:00:00+08:00',
  workspaceId: 'local-default'
}

const leadDetail: LeadDetail = {
  drafts: [
    {
      createdAt: '2026-07-18T08:05:00Z',
      id: 'draft-1',
      knowledgeRefs: [{ id: 'kb-1', label: '产品说明.md', version: 'sha256:knowledge-v1' }],
      leadId: 'lead-1',
      modelRef: 'fake/model',
      policyFindings: [],
      status: 'needs_review',
      text: '可以先说说您更关注材质、隔音还是预算。',
      textSha256: 'hash-v1',
      updatedAt: '2026-07-18T08:05:00Z'
    }
  ],
  evidence: {
    authorId: 'viewer-hash',
    authorLabel: '准备装修的小林',
    contentItem: {
      authorId: 'creator-hash',
      authorLabel: '木门工厂老周',
      id: 'content-1',
      platformItemId: '7420001',
      publishedAt: '2026-07-18T07:00:00Z',
      title: '全屋木门怎么选',
      url: 'https://www.douyin.com/video/7420001'
    },
    id: 'comment-1',
    platformCommentId: 'comment-platform-1',
    publishedAt: '2026-07-18T08:00:00Z',
    text: '最近在装修，想了解木门报价。'
  },
  lead: {
    createdAt: '2026-07-18T08:01:00Z',
    id: 'lead-1',
    intentLabels: ['explicit_need'],
    intentScore: 84,
    rationale: '用户明确表达装修需求并询问报价。',
    riskLabels: [],
    sourceId: 'comment-1',
    sourceKind: 'comment',
    status: 'qualified',
    updatedAt: '2026-07-18T08:01:00Z',
    workspaceId: 'local-default'
  }
}

const pendingActionResult: ReplyActionResult = {
  action: {
    actionId: 'action-1',
    approvalExpiresAt: null,
    approvalId: null,
    createdAt: '2026-07-18T08:06:00Z',
    draftId: 'draft-1',
    idempotencyKey: 'idempotency-hash',
    replySha256: 'hash-v1',
    runId: 'draft-1',
    snapshotVersion: null,
    status: 'pending_approval',
    targetCommentId: 'comment-platform-1',
    targetFingerprint: 'target-fingerprint',
    targetUrl: 'https://www.douyin.com/video/7420001',
    taskId: 'lead-1',
    updatedAt: '2026-07-18T08:06:00Z',
    verification: null
  },
  auditEvents: [
    {
      action: 'reply_action.prepared',
      actor: 'system',
      createdAt: '2026-07-18T08:06:00Z',
      id: 'audit-1',
      result: 'pending_approval',
      target: 'action-1'
    }
  ]
}

function renderView() {
  const client = {
    analyzeJob,
    listAnalysisRuns,
    createAnalysisRun,
    listCommentInsights,
    getCommentInsight,
    reviewCommentInsight,
    batchReviewCommentInsights,
    getDemandRadar,
    createResearchProject,
    listResearchProjects,
    regenerateDemandBrief,
    createReportExport,
    createReportPreview,
    downloadReportExport,
    listReportExports,
    approveDraft,
    cancelJob,
    createJob,
    createLiveSession,
    createMessageRule,
    updateMessageRule,
    listMessageRules,
    listLiveLeads,
    ensureLiveLeadDraft,
    retryProfileLookup,
    prepareDirectMessageAction,
    prepareCommentDirectMessageAction,
    prepareCommentDirectMessageBatch,
    approveDirectMessageAction,
    getDirectMessageAutomationPolicy,
    updateDirectMessageAutomationPolicy,
    claimNextDirectMessageAutomationTask,
    tripDirectMessageAutomationCircuit,
    enqueueLeadProfileLookup,
    enqueueProfileLookup,
    executeReplyAction,
    getCollectorService,
    getJob,
    getConfig,
    getHealth,
    getLead,
    getReplyAction,
    exportJobResults,
    listJobResults,
    listJobs,
    listLeads,
    updateLeadStatus,
    listLiveEvents,
    listLiveSessions,
    listProfileLookups,
    listReplyActions,
    openCollectorLogin,
    pauseJob,
    prepareReplyAction,
    rejectDraft,
    requestReplyApproval,
    reviseDraft,
    startJob,
    startCollectorService,
    restartCollectorService,
    stopCollectorService,
    stopLiveSession,
    listBenchmarkAccounts,
    createBenchmarkAccount,
    deleteBenchmarkAccount,
    getBenchmarkAccount,
    setBenchmarkAccountArchived,
    startBenchmarkResearch,
    verifyReplyAction
  }

  const queryClient = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } }
  })

  return render(
    <BrowserRouter>
      <QueryClientProvider client={queryClient}>
        <DouyinLeadAgentView
          client={client}
          cwd="/workspaces/hermes"
          ensureProfile={ensureProfile}
          onLaunchAgent={onLaunchAgent}
        />
      </QueryClientProvider>
    </BrowserRouter>
  )
}

function expectReadiness(label: string, value: string) {
  const card = screen.getByText(label).closest('article')

  expect(card).not.toBeNull()
  expect(within(card as HTMLElement).getByText(value)).toBeTruthy()
}

beforeEach(() => {
  window.history.replaceState({}, '', '/douyin-lead-agent')
  getHealth.mockResolvedValue(health)
  getConfig.mockResolvedValue(config)
  getCollectorService.mockResolvedValue(collectorService)
  startCollectorService.mockResolvedValue({
    ...collectorService,
    crawlerState: 'idle',
    ownership: 'owned',
    pid: 1234,
    serviceState: 'ready'
  })
  restartCollectorService.mockResolvedValue({
    ...collectorService,
    crawlerState: 'idle',
    ownership: 'owned',
    pid: 5678,
    serviceState: 'ready'
  })
  stopCollectorService.mockResolvedValue(collectorService)
  openCollectorLogin.mockResolvedValue({ loginState: 'awaiting_user', message: '请扫码登录。' })
  listCommentInsights.mockResolvedValue({ items: [], nextCursor: null })
  listReportExports.mockResolvedValue({ items: [], nextCursor: null })
  createReportPreview.mockResolvedValue({
    analysisRunIds: [],
    canExport: false,
    collectionJobIds: [],
    counts: { comments: 0, duplicates: 0, jobs: 0, leads: 0, unlinked: 0, works: 0 },
    fieldKeys: [],
    includePartialAnalysis: false,
    issues: [],
    requiresPartialConfirmation: false,
    sheetNames: ['任务摘要', '作品', '评论', '需求线索', '字段说明']
  })
  createReportExport.mockResolvedValue(null)
  downloadReportExport.mockResolvedValue(null)
  getCommentInsight.mockResolvedValue(null)
  listAnalysisRuns.mockResolvedValue({ items: [], nextCursor: null })
  createAnalysisRun.mockResolvedValue(null)
  reviewCommentInsight.mockResolvedValue(null)
  batchReviewCommentInsights.mockResolvedValue([])
  getDemandRadar.mockResolvedValue({
    availableComparisons: [],
    comparisonKey: null,
    excludedRuns: [],
    includedRuns: [],
    taxonomyVersion: null,
    topics: []
  })
  createResearchProject.mockRejectedValue(new Error('not configured in workspace test'))
  listResearchProjects.mockResolvedValue({ items: [], nextCursor: null })
  regenerateDemandBrief.mockRejectedValue(new Error('not configured in workspace test'))
  listJobs.mockResolvedValue({ items: [], nextCursor: null })
  listJobResults.mockResolvedValue({ items: [], nextCursor: null })
  enqueueLeadProfileLookup.mockResolvedValue({
    attemptCount: 0,
    claimedAt: null,
    createdAt: '2026-07-18T08:02:00Z',
    douyinId: null,
    failureCode: null,
    failureMessage: null,
    id: 'profile-lookup-1',
    leadId: 'lead-1',
    liveEventId: null,
    nickname: '准备装修的小林',
    profileUrl: null,
    resolvedAt: null,
    roomUrl: 'https://www.douyin.com/video/7420001',
    source: 'task-center-comment',
    sourceUrl: 'https://www.douyin.com/video/7420001',
    status: 'queued',
    updatedAt: '2026-07-18T08:02:00Z'
  })
  exportJobResults.mockResolvedValue({
    base64: 'UEsDBAoAAAAA',
    filename: '抖音采集-测试.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
  })
  listLeads.mockResolvedValue({ items: [], nextCursor: null })
  listReplyActions.mockResolvedValue({ items: [], nextCursor: null })
  getReplyAction.mockRejectedValue(new Error('not configured in workspace test'))
  createJob.mockResolvedValue(createdJob)
  startJob.mockResolvedValue({ ...createdJob, status: 'queued' })
  pauseJob.mockResolvedValue({ ...createdJob, status: 'paused' })
  cancelJob.mockResolvedValue({ ...createdJob, status: 'cancelled' })
  approveDraft.mockResolvedValue({ ...leadDetail.drafts[0], status: 'approved' })
  rejectDraft.mockResolvedValue({ ...leadDetail.drafts[0], status: 'rejected' })
  reviseDraft.mockResolvedValue({ ...leadDetail.drafts[0], id: 'draft-2' })
  prepareReplyAction.mockRejectedValue(new Error('not configured in workspace test'))
  requestReplyApproval.mockRejectedValue(new Error('not configured in workspace test'))
  executeReplyAction.mockRejectedValue(new Error('not configured in workspace test'))
  verifyReplyAction.mockRejectedValue(new Error('not configured in workspace test'))
  createLiveSession.mockRejectedValue(new Error('not configured in workspace test'))
  createMessageRule.mockRejectedValue(new Error('not configured in workspace test'))
  updateMessageRule.mockRejectedValue(new Error('not configured in workspace test'))
  listMessageRules.mockResolvedValue({ items: [], nextCursor: null })
  listLiveLeads.mockResolvedValue({ items: [], nextCursor: null })
  ensureLiveLeadDraft.mockRejectedValue(new Error('not configured in workspace test'))
  retryProfileLookup.mockRejectedValue(new Error('not configured in workspace test'))
  prepareDirectMessageAction.mockRejectedValue(new Error('not configured in workspace test'))
  prepareCommentDirectMessageAction.mockRejectedValue(new Error('not configured in workspace test'))
  prepareCommentDirectMessageBatch.mockRejectedValue(new Error('not configured in workspace test'))
  approveDirectMessageAction.mockRejectedValue(new Error('not configured in workspace test'))
  getDirectMessageAutomationPolicy.mockResolvedValue({
    circuitBreakerOpen: false,
    circuitBreakerReason: null,
    dailyCap: 10,
    dailySent: 0,
    eligibleForAutomatic: false,
    enabledRuleIds: [],
    minimumVerifiedManualSends: 1,
    mode: 'manual',
    remainingDailyCap: 10,
    updatedAt: '2026-07-26T00:00:00Z',
    verifiedManualSends: 0
  })
  listLiveEvents.mockRejectedValue(new Error('not configured in workspace test'))
  listLiveSessions.mockResolvedValue({ items: [], nextCursor: null })
  stopLiveSession.mockRejectedValue(new Error('not configured in workspace test'))
  ensureProfile.mockResolvedValue({ created: true, profileId: 'douyin-lead-agent' })
  onLaunchAgent.mockResolvedValue(true)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

describe('DouyinLeadAgentView', () => {
  it('keeps comment handoff out of the primary navigation until the acquisition workflow needs it', async () => {
    renderView()

    expect((await screen.findByRole('button', { name: '任务中心' })).getAttribute('aria-current')).toBe('page')

    fireEvent.click(screen.getByRole('button', { name: '评论洞察' }))
    expect(await screen.findByRole('heading', { name: '评论洞察' })).toBeTruthy()
    expect(screen.getByText(/页面打开不会启动采集或发送回复/)).toBeTruthy()
    expect(window.location.search).toBe('?view=comments')

    fireEvent.click(screen.getByRole('button', { name: '报告导出' }))
    expect(await screen.findByRole('heading', { name: '报告导出' })).toBeTruthy()
    expect(screen.getByText(/页面打开不会启动采集或发送回复/)).toBeTruthy()
    expect(window.location.search).toBe('?view=reports')

    fireEvent.click(screen.getByRole('button', { name: '需求雷达' }))
    expect(await screen.findByRole('heading', { name: '需求雷达' })).toBeTruthy()
    expect(screen.getByText(/可验证的市场需求、内容机会与复核线索/)).toBeTruthy()
    expect(window.location.search).toBe('?view=radar')

    expect(screen.queryByRole('button', { name: '回复审核' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '获客流程' }))
    fireEvent.click(await screen.findByRole('button', { name: '查看承接条件' }))
    expect(await screen.findByRole('heading', { name: '评论线索承接' })).toBeTruthy()
    expect(screen.getByText('尚未启用评论线索承接')).toBeTruthy()
    expect(window.location.search).toBe('?view=replies')
  })

  it('opens demand radar read-only without provisioning a profile or starting external work', async () => {
    window.history.replaceState({}, '', '/douyin-lead-agent?view=radar')

    renderView()

    expect(await screen.findByRole('heading', { name: '需求雷达' })).toBeTruthy()
    expect(await screen.findByText('还没有可比较的完整分析批次')).toBeTruthy()
    expect(getDemandRadar).toHaveBeenCalledWith({ comparisonKey: undefined, includePartial: false, limit: 8, researchProjectId: undefined })
    expect(ensureProfile).not.toHaveBeenCalled()
    expect(getHealth).not.toHaveBeenCalled()
    expect(getConfig).not.toHaveBeenCalled()
    expect(listJobs).not.toHaveBeenCalled()
    expect(listLeads).not.toHaveBeenCalled()
    expect(listReplyActions).not.toHaveBeenCalled()
    expect(startCollectorService).not.toHaveBeenCalled()
    expect(openCollectorLogin).not.toHaveBeenCalled()
    expect(startJob).not.toHaveBeenCalled()
    expect(createLiveSession).not.toHaveBeenCalled()
    expect(executeReplyAction).not.toHaveBeenCalled()
  })

  it('keeps comment handoff disabled until self-account comment ownership is available', async () => {
    window.history.replaceState({}, '', '/douyin-lead-agent?view=replies')
    listLeads.mockResolvedValue({ items: [], nextCursor: null })
    listReplyActions.mockResolvedValue({ items: [], nextCursor: null })

    renderView()

    expect(await screen.findByRole('heading', { name: '评论线索承接' })).toBeTruthy()
    expect(await screen.findByText('尚未启用评论线索承接')).toBeTruthy()
    expect(listLeads).not.toHaveBeenCalled()
    expect(listReplyActions).not.toHaveBeenCalled()
    expect(startCollectorService).not.toHaveBeenCalled()
    expect(openCollectorLogin).not.toHaveBeenCalled()
    expect(executeReplyAction).not.toHaveBeenCalled()
    expect(verifyReplyAction).not.toHaveBeenCalled()
  })

  it('opens report export without starting collector services', async () => {
    listJobs.mockResolvedValue({ items: [], nextCursor: null })
    listReportExports.mockResolvedValue({ items: [], nextCursor: null })

    renderView()
    fireEvent.click(screen.getByRole('button', { name: '报告导出' }))

    expect(await screen.findByRole('heading', { name: '报告导出' })).toBeTruthy()
    expect(screen.getByText(/先预检任务与分析状态/)).toBeTruthy()
    expect(screen.queryByText('该模块将在后续单元接入真实数据')).toBeNull()
    expect(startCollectorService).not.toHaveBeenCalled()
    expect(openCollectorLogin).not.toHaveBeenCalled()
    expect(startJob).not.toHaveBeenCalled()
  })

  it('opens comment insights without starting collector services', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      id: 'job-completed',
      status: 'completed'
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listCommentInsights.mockResolvedValue({ items: [], nextCursor: null })

    renderView()

    fireEvent.click(screen.getByRole('button', { name: '评论洞察' }))

    expect(await screen.findByRole('heading', { name: '评论洞察' })).toBeTruthy()
    expect(screen.getByText(/页面打开不会启动采集或发送回复/)).toBeTruthy()
    expect(screen.queryByText('该模块将在后续单元接入真实数据')).toBeNull()
    expect(startCollectorService).not.toHaveBeenCalled()
    expect(openCollectorLogin).not.toHaveBeenCalled()
    expect(startJob).not.toHaveBeenCalled()
  })
  it('opens benchmark accounts without starting collector services', async () => {
    listBenchmarkAccounts.mockResolvedValue({ items: [], nextCursor: null })

    renderView()
    fireEvent.click(screen.getByRole('button', { name: '对标账号' }))

    expect(await screen.findByRole('heading', { name: '研究账号' })).toBeTruthy()
    expect(screen.queryByText('该模块将在后续单元接入真实数据')).toBeNull()
    expect(startCollectorService).not.toHaveBeenCalled()
    expect(openCollectorLogin).not.toHaveBeenCalled()
    expect(startJob).not.toHaveBeenCalled()
  })
  it('keeps checking health while the operator browser login is not ready', () => {
    expect(resolveHealthRefetchInterval(health)).toBe(2_000)
    expect(
      resolveHealthRefetchInterval({
        ...health,
        collectorService: { ...health.collectorService, crawlerState: 'running' }
      })
    ).toBe(1_000)
    expect(
      resolveHealthRefetchInterval({
        ...health,
        checks: {
          ...health.checks,
          operatorBrowser: {
            code: 'OPERATOR_BROWSER_READY',
            message: 'Hermes 内置浏览器已连接抖音，且未检测到登录提示。',
            state: 'ready'
          }
        }
      })
    ).toBe(10_000)
  })

  it('provisions the isolated local profile and remains externally read-only when the page opens', async () => {
    renderView()

    expect(await screen.findByText('MediaCrawler')).toBeTruthy()
    expect(screen.getByText('批量线索采集')).toBeTruthy()
    expect(screen.getByText('实时互动与回复')).toBeTruthy()
    expectReadiness('MediaCrawler', '未连接')
    expectReadiness('抖音登录态', '未连接')
    expectReadiness('回复知识库', '已就绪')
    expectReadiness('使用范围', '仅 POC')
    expect(screen.getByText(/最多 3 个作品，每个作品 20 条评论/)).toBeTruthy()
    expect(screen.getByText('还没有采集任务')).toBeTruthy()
    expect(screen.getAllByText('未连接').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('采集服务状态')).toBeTruthy()
    expect(screen.getByText('采集账号登录状态')).toBeTruthy()
    expect(screen.getByText('操作浏览器状态')).toBeTruthy()
    expect(screen.getByText('采集任务状态')).toBeTruthy()
    expect(screen.getByText(/采集完成不等于线索\/分析完成/)).toBeTruthy()

    expect(getHealth).toHaveBeenCalledTimes(1)
    expect(getConfig).toHaveBeenCalledTimes(1)
    expect(listJobs).toHaveBeenCalledWith({ limit: 20 })
    expect(listLeads).not.toHaveBeenCalled()
    expect(listReplyActions).not.toHaveBeenCalled()
    expect(startJob).not.toHaveBeenCalled()
    expect(getCollectorService).not.toHaveBeenCalled()
    expect(startCollectorService).not.toHaveBeenCalled()
    expect(restartCollectorService).not.toHaveBeenCalled()
    expect(stopCollectorService).not.toHaveBeenCalled()
    expect(openCollectorLogin).not.toHaveBeenCalled()
    expect(ensureProfile).toHaveBeenCalledOnce()
    expect(ensureProfile).toHaveBeenCalledWith()
    expect(onLaunchAgent).not.toHaveBeenCalled()
  })

  it('renders ready idle as available rather than disconnected', async () => {
    getHealth.mockResolvedValueOnce({
      ...health,
      collectorService: {
        ...collectorService,
        crawlerState: 'idle',
        ownership: 'external',
        serviceState: 'ready',
        message: '服务已就绪，当前空闲。'
      }
    })

    renderView()

    expect((await screen.findAllByText('已就绪 / 当前空闲')).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('外部运行')).toBeTruthy()
  })

  it('offers a safe cleanup button for a registered sidecar left by the previous Hermes process', async () => {
    getHealth.mockResolvedValueOnce({
      ...health,
      collectorService: {
        ...collectorService,
        crawlerState: 'idle',
        ownership: 'external',
        serviceState: 'ready',
        message: '检测到上一 Hermes 进程留下的 Sidecar；当前按外部服务保护。'
      }
    })

    renderView()

    expect(await screen.findByText('检测到上次退出后残留的采集服务')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '清理残留服务' }))
    await waitFor(() => expect(stopCollectorService).toHaveBeenCalledOnce())
  })

  it('shows that a saved collector login survives desktop restarts', async () => {
    getHealth.mockResolvedValueOnce({
      ...health,
      collectorService: {
        ...collectorService,
        loginExpiresAt: '2026-09-18T04:22:50+00:00',
        loginMessage: '登录档案已在 Hermes 中长期保存，关闭并重新打开后会继续复用。',
        loginState: 'saved'
      }
    })

    renderView()

    expect((await screen.findAllByText('登录已保存 / 待任务验证')).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/关闭并重新打开后会继续复用/)).toBeTruthy()
    expect(screen.getByText(/当前凭据有效期参考/)).toBeTruthy()
  })

  it('shows the exact next step while the dedicated login browser is still open', async () => {
    getHealth.mockResolvedValueOnce({
      ...health,
      collectorService: {
        ...collectorService,
        loginBrowserOpen: true,
        loginMessage: '登录档案已在 Hermes 中长期保存，关闭并重新打开后会继续复用。',
        loginState: 'saved'
      } as CollectorServiceStatus
    })

    renderView()

    expect(await screen.findByText('下一步：完全退出 Google Chrome for Testing')).toBeTruthy()
    expect(screen.getByText(/只关闭标签页不够.*登录态会保留.*再点击“开始采集”/)).toBeTruthy()
  })

  it('turns a busy collector browser failure into an actionable prompt', async () => {
    listJobs.mockResolvedValueOnce({ items: [createdJob], nextCursor: null })
    startJob.mockRejectedValueOnce(
      new DouyinLeadApiError(
        {
          code: 'COLLECTOR_BROWSER_BUSY',
          message: 'MediaCrawler 专用浏览器仍在运行；请先关闭该窗口，再开始采集。',
          retryable: true
        },
        409
      )
    )

    renderView()
    fireEvent.click(await screen.findByRole('button', { name: '开始采集' }))

    expect(await screen.findByText('请先退出采集登录浏览器')).toBeTruthy()
    expect(screen.getByText(/完全退出 Google Chrome for Testing/)).toBeTruthy()
    expect(screen.getByRole('button', { name: '我已退出，重新检查' })).toBeTruthy()
    expect(screen.queryByText('工作台数据加载失败')).toBeNull()
  })

  it('renders an empty-result failure as completed without data and reveals the reason on demand', async () => {
    const emptyResultJob: CollectionJob = {
      ...createdJob,
      errorCode: 'COLLECTOR_EMPTY_RESULT',
      errorMessage: 'MediaCrawler 未返回可导入的公开作品或评论，请检查关键词、登录态或平台页面。',
      id: 'job-empty-result',
      status: 'failed'
    }

    listJobs.mockResolvedValueOnce({ items: [emptyResultJob], nextCursor: null })

    renderView()

    expect(await screen.findByText('采集完成但无数据')).toBeTruthy()
    expect(screen.queryByText('采集失败')).toBeNull()
    expect(screen.queryByText(emptyResultJob.errorMessage as string)).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: '查看原因' }))

    expect(screen.getByText(emptyResultJob.errorMessage as string)).toBeTruthy()
  })

  it('starts the sidecar and opens the collection login only after explicit clicks', async () => {
    getConfig.mockResolvedValue({ ...config, collectorConfigured: true })
    renderView()

    const startButton = await screen.findByRole('button', { name: '启动采集服务' })
    await waitFor(() => expect((startButton as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(startButton)
    await waitFor(() => expect(startCollectorService).toHaveBeenCalledOnce())
    expect(startJob).not.toHaveBeenCalled()

    const loginButton = screen.getByRole('button', { name: '扫码登录并保存' })
    await waitFor(() => expect((loginButton as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(loginButton)
    await waitFor(() => expect(openCollectorLogin).toHaveBeenCalledOnce())
    expect(onLaunchAgent).not.toHaveBeenCalled()
    expect(screen.getByText(/本页不依赖.*企业获客.*Docker/)).toBeTruthy()
  })

  it('opens the operator browser with a login-only prompt', async () => {
    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '打开操作浏览器' }))

    await waitFor(() =>
      expect(onLaunchAgent).toHaveBeenCalledWith({
        cwd: '/workspaces/hermes',
        preserveWorkspace: true,
        profileId: 'douyin-lead-agent',
        prompt: expect.stringMatching(/douyin\.com.*扫码登录.*不要采集.*不要.*发送/)
      })
    )
    expect(openCollectorLogin).not.toHaveBeenCalled()
    expect(startJob).not.toHaveBeenCalled()
  })

  it('refreshes read-only state only after the operator asks', async () => {
    renderView()
    await screen.findByText('MediaCrawler')

    fireEvent.click(screen.getByRole('button', { name: '刷新状态' }))

    await waitFor(() => expect(getHealth).toHaveBeenCalledTimes(2))
    expect(getConfig).toHaveBeenCalledTimes(2)
    expect(listJobs).toHaveBeenCalledTimes(2)
    expect(startJob).not.toHaveBeenCalled()
  })

  it('stops before workspace reads when isolated profile provisioning fails', async () => {
    ensureProfile.mockRejectedValueOnce(new Error('专用 profile 初始化失败'))

    renderView()

    expect(await screen.findByText('专用 profile 初始化失败')).toBeTruthy()
    expect(getHealth).not.toHaveBeenCalled()
    expect(getConfig).not.toHaveBeenCalled()
    expect(listJobs).not.toHaveBeenCalled()
    expect(listLeads).not.toHaveBeenCalled()
    expect(onLaunchAgent).not.toHaveBeenCalled()
  })

  it('creates the dedicated profile and opens Agent only after an explicit click', async () => {
    renderView()
    await screen.findByText('MediaCrawler')

    fireEvent.click(screen.getByRole('button', { name: '打开 Agent' }))

    await waitFor(() => expect(ensureProfile).toHaveBeenCalledTimes(1))
    expect(onLaunchAgent).toHaveBeenCalledWith({
      cwd: '/workspaces/hermes',
      profileId: 'douyin-lead-agent',
      prompt: expect.stringMatching(/douyin-lead:douyin-lead-analysis.*只做分析和草稿/)
    })
    expect(startJob).not.toHaveBeenCalled()
  })

  it('creates a bounded POC draft and refreshes workspace queries', async () => {
    renderView()
    await screen.findByText('MediaCrawler')

    fireEvent.change(screen.getByLabelText('搜索关键词'), { target: { value: '木门 装修' } })
    fireEvent.click(screen.getByRole('button', { name: '创建采集任务' }))

    await waitFor(() => expect(createJob).toHaveBeenCalledTimes(1))
    expect(createJob).toHaveBeenCalledWith({
      kind: 'keyword_search',
      query: expect.objectContaining({ commentsPerWork: 20, poc: true, worksLimit: 3 })
    })
    await waitFor(() => expect(listJobs.mock.calls.length).toBeGreaterThan(1))
    expect(listLeads).not.toHaveBeenCalled()
    expect(startJob).not.toHaveBeenCalled()
  })

  it('shows real completed-job comments and exports that job as Excel', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: {
        ...createdJob.counts,
        commentsAccepted: 0,
        recordsSeen: 2,
        worksAccepted: 0
      },
      id: 'job-completed',
      status: 'completed'
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockResolvedValue({
      items: [leadDetail.evidence],
      nextCursor: null
    })

    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    expect(await screen.findByText('最近在装修，想了解木门报价。')).toBeTruthy()
    expect(screen.getByText('准备装修的小林')).toBeTruthy()
    expect(screen.getByRole('button', { name: '评论 1' })).toBeTruthy()
    expect(listJobResults).toHaveBeenCalledWith('job-completed', 'comments', { limit: 500 })

    fireEvent.click(screen.getByRole('button', { name: '导出 Excel' }))
    await waitFor(() => expect(exportJobResults).toHaveBeenCalledWith('job-completed'))
    expect(anchorClick).toHaveBeenCalledOnce()
  })

  it('starts analysis for comments already collected in a completed job', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      id: 'job-completed',
      status: 'completed'
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockResolvedValue({ items: [], nextCursor: null })
    analyzeJob.mockResolvedValue(completedJob)

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    fireEvent.click(screen.getByRole('button', { name: '分析已有评论' }))

    await waitFor(() => expect(analyzeJob).toHaveBeenCalledWith('job-completed'))
  })

  it('lets the operator confirm or dismiss AI-scored high-value comments', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: { ...createdJob.counts, commentsAccepted: 1, leadsCreated: 1 },
      id: 'job-completed',
      status: 'completed'
    }

    const candidate = {
      ...leadDetail,
      lead: { ...leadDetail.lead, status: 'candidate' as const },
      profileLookup: null
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockImplementation(async (_jobId, kind) => ({
      items: kind === 'leads' ? [candidate] : [leadDetail.evidence],
      nextCursor: null
    }))
    updateLeadStatus.mockResolvedValue(candidate.lead)

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    fireEvent.click(screen.getByRole('button', { name: '需求线索 1' }))

    expect(await screen.findByText(/AI 高意向.*意向 84/)).toBeTruthy()
    expect(screen.getByText('用户明确表达装修需求并询问报价。')).toBeTruthy()
    expect(screen.getByText('明确需求')).toBeTruthy()

    fireEvent.click(screen.getByRole('checkbox', { name: '确认高价值用户：准备装修的小林' }))
    await waitFor(() => expect(updateLeadStatus).toHaveBeenCalledWith('lead-1', 'qualified'))

    await waitFor(() => {
      expect((screen.getByRole('button', { name: '排除' }) as HTMLButtonElement).disabled).toBe(false)
    })
  })

  it('keeps an older rule-scored lead labeled as rules when a newer AI run fails', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: { ...createdJob.counts, commentsAccepted: 1, leadsCreated: 1 },
      id: 'job-completed',
      latestAnalysisRun: {
        analyzedCount: 0,
        collectionJobId: 'job-completed',
        comparisonKey: 'rules-v1',
        completedAt: '2026-07-18T08:02:00Z',
        createdAt: '2026-07-18T08:01:00Z',
        eligibleForTrend: false,
        errorCode: 'ANALYSIS_INCOMPLETE',
        errorMessage: '分析批次未能生成任何有效洞察。',
        failedCount: 1,
        id: 'analysis-ai-failed',
        inputCount: 1,
        modelRef: 'fake/llm',
        promptVersion: 'lead-intent-v1',
        startedAt: '2026-07-18T08:01:00Z',
        status: 'failed',
        taxonomyVersion: 'lead-intent-v1',
        triggerKind: 'manual',
        updatedAt: '2026-07-18T08:02:00Z',
        workspaceId: 'local-default'
      },
      status: 'completed'
    }
    const candidate = {
      analysisModelRef: 'deterministic/v1',
      evidence: leadDetail.evidence,
      lead: { ...leadDetail.lead, status: 'candidate' as const },
      profileLookup: null
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockImplementation(async (_jobId, kind) => ({
      items: kind === 'leads' ? [candidate] : [leadDetail.evidence],
      nextCursor: null
    }))

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    expect(await screen.findByText(/AI分析失败/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '需求线索 1' }))

    expect(await screen.findByText(/规则 高意向.*意向 84/)).toBeTruthy()
    expect(screen.queryByText(/AI 高意向/)).toBeNull()
  })

  it('starts a public Douyin ID lookup for a high-intent task-center comment', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: { ...createdJob.counts, commentsAccepted: 1, leadsCreated: 1 },
      id: 'job-completed',
      status: 'completed'
    }

    const candidate = {
      evidence: leadDetail.evidence,
      lead: { ...leadDetail.lead, status: 'candidate' as const },
      profileLookup: null
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockImplementation(async (_jobId, kind) => ({
      items: kind === 'leads' ? [candidate] : [leadDetail.evidence],
      nextCursor: null
    }))
    onLaunchAgent.mockResolvedValue(true)

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    fireEvent.click(screen.getByRole('button', { name: '需求线索 1' }))
    fireEvent.click(await screen.findByRole('button', { name: '获取抖音号' }))

    await waitFor(() => expect(enqueueLeadProfileLookup).toHaveBeenCalledWith('lead-1'))
    await waitFor(() =>
      expect(onLaunchAgent).toHaveBeenCalledWith(
        expect.objectContaining({
          cwd: '/workspaces/hermes',
          presentation: 'window',
          profileId: 'douyin-lead-agent',
          prompt: expect.stringContaining('lookup_id: profile-lookup-1')
        })
      )
    )
  })

  it('uses a Douyin ID collected with the comment without a second lookup', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: { ...createdJob.counts, commentsAccepted: 1, leadsCreated: 1 },
      id: 'job-completed',
      status: 'completed'
    }
    const candidate = {
      evidence: {
        ...leadDetail.evidence,
        authorId: 'official-comment-user-id',
        authorIdKind: 'comment_user_id' as const,
        authorProfileUrl: 'https://www.douyin.com/user/public-profile-123',
        authorVisibleId: 'public_douyin_123',
        likeCount: 23
      },
      lead: { ...leadDetail.lead, status: 'candidate' as const },
      profileLookup: null
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockImplementation(async (_jobId, kind) => ({
      items: kind === 'leads' ? [candidate] : [candidate.evidence],
      nextCursor: null
    }))

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    expect(await screen.findByText('抖音号 public_douyin_123')).toBeTruthy()
    expect(screen.getByText('赞 23')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '需求线索 1' }))

    expect(await screen.findByText('抖音号 public_douyin_123')).toBeTruthy()
    expect(screen.queryByRole('button', { name: '获取抖音号' })).toBeNull()
    expect(enqueueLeadProfileLookup).not.toHaveBeenCalled()
  })

  it('approves an exact comment DM before launching the Hermes Agent', async () => {
    getHealth.mockResolvedValue({
      ...health,
      checks: {
        ...health.checks,
        operatorBrowser: {
          code: 'OPERATOR_BROWSER_READY',
          message: 'Hermes 内置浏览器已连接抖音，且未检测到登录提示。',
          state: 'ready'
        }
      }
    })
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: { ...createdJob.counts, commentsAccepted: 1, leadsCreated: 1 },
      id: 'job-completed',
      status: 'completed'
    }
    const target = {
      evidence: {
        ...leadDetail.evidence,
        authorId: 'official-comment-user-id',
        authorIdKind: 'comment_user_id' as const,
        authorProfileUrl: 'https://www.douyin.com/user/public-profile-123',
        authorVisibleId: 'public_douyin_123'
      },
      lead: { ...leadDetail.lead, status: 'qualified' as const },
      profileLookup: null
    }
    const pendingAction = {
      approvalExpiresAt: null,
      approvalId: null,
      createdAt: '2026-07-26T08:00:00Z',
      dispatchedAt: null,
      draftId: 'draft-comment-dm',
      id: 'dm-comment-1',
      leadId: 'lead-1',
      localDate: '2026-07-26',
      lookupId: 'lookup-comment-1',
      messageRuleId: 'rule-comment-dm',
      messageRuleVersion: 1,
      messageSha256: 'message-hash',
      messageText: '你好，可以按你的预算介绍几个方案。',
      status: 'pending_approval' as const,
      targetDouyinId: 'public_douyin_123',
      targetFingerprint: 'target-hash',
      targetNickname: '准备装修的小林',
      targetProfileUrl: 'https://www.douyin.com/user/public-profile-123',
      updatedAt: '2026-07-26T08:00:00Z',
      verification: null
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockImplementation(async (_jobId, kind) => ({
      items: kind === 'leads' ? [target] : [target.evidence],
      nextCursor: null
    }))
    prepareCommentDirectMessageAction.mockResolvedValue(pendingAction)
    approveDirectMessageAction.mockResolvedValue({
      ...pendingAction,
      approvalExpiresAt: '2026-07-26T08:05:00Z',
      approvalId: 'approval-comment-1',
      status: 'approved'
    })

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    fireEvent.click(screen.getByRole('button', { name: '需求线索 1' }))
    fireEvent.click(await screen.findByRole('button', { name: '指定私信' }))
    fireEvent.change(screen.getByLabelText('要发送的私信原文'), {
      target: { value: '你好，可以按你的预算介绍几个方案。' }
    })
    fireEvent.click(screen.getByRole('button', { name: '确认批准并启动 Agent' }))

    await waitFor(() =>
      expect(prepareCommentDirectMessageAction).toHaveBeenCalledWith('lead-1', {
        messageText: '你好，可以按你的预算介绍几个方案。'
      })
    )
    expect(approveDirectMessageAction).toHaveBeenCalledWith('dm-comment-1', {
      expiresInSeconds: 300
    })
    await waitFor(() =>
      expect(onLaunchAgent).toHaveBeenCalledWith(
        expect.objectContaining({
          cwd: '/workspaces/hermes',
          keepSessionActive: true,
          profileId: 'douyin-lead-agent',
          prompt: expect.stringMatching(
            /douyin-approved-template-dm[\s\S]*douyin-lead:douyin-dm-lead-recommendation[\s\S]*action_id: dm-comment-1[\s\S]*Hermes Desktop 内置浏览器/
          )
        })
      )
    )
    expect(onLaunchAgent.mock.calls.at(-1)?.[0]).not.toHaveProperty('presentation')
  })

  it('uses one template to launch a bounded Hermes batch for every checked lead', async () => {
    getHealth.mockResolvedValue({
      ...health,
      checks: {
        ...health.checks,
        operatorBrowser: {
          code: 'OPERATOR_BROWSER_READY',
          message: 'Hermes 内置浏览器已连接抖音，且未检测到登录提示。',
          state: 'ready'
        }
      }
    })
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: { ...createdJob.counts, commentsAccepted: 1, leadsCreated: 1 },
      id: 'job-completed',
      status: 'completed'
    }
    const target = {
      evidence: {
        ...leadDetail.evidence,
        authorProfileUrl: 'https://www.douyin.com/user/public-profile-123',
        authorVisibleId: 'public_douyin_123'
      },
      lead: { ...leadDetail.lead, status: 'qualified' as const },
      profileLookup: null
    }
    const approvedAction = {
      approvalExpiresAt: '2026-07-26T08:05:00Z',
      approvalId: 'approval-batch-1',
      createdAt: '2026-07-26T08:00:00Z',
      dispatchedAt: null,
      draftId: 'draft-batch-1',
      id: 'dm-batch-1',
      leadId: 'lead-1',
      localDate: '2026-07-26',
      lookupId: 'lookup-batch-1',
      messageRuleId: 'rule-comment-dm',
      messageRuleVersion: 1,
      messageSha256: 'batch-message-hash',
      messageText: '您好，可以给您介绍牙膏价格和购买方式。',
      status: 'approved' as const,
      targetDouyinId: 'public_douyin_123',
      targetFingerprint: 'target-hash',
      targetNickname: '准备装修的小林',
      targetProfileUrl: 'https://www.douyin.com/user/public-profile-123',
      updatedAt: '2026-07-26T08:00:00Z',
      verification: null
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockImplementation(async (_jobId, kind) => ({
      items: kind === 'leads' ? [target] : [target.evidence],
      nextCursor: null
    }))
    prepareCommentDirectMessageBatch.mockResolvedValue({
      actions: [approvedAction],
      alreadyProcessed: [],
      selectedCount: 1
    })

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    fireEvent.click(screen.getByRole('button', { name: '需求线索 1' }))
    expect(await screen.findByText('已勾选高价值用户 1 人')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '统一模板，一键私信' }))
    fireEvent.change(screen.getByLabelText('统一回复模板'), {
      target: { value: '您好，可以给您介绍牙膏价格和购买方式。' }
    })
    fireEvent.click(screen.getByRole('button', { name: '确认并私信已勾选用户' }))

    await waitFor(() =>
      expect(prepareCommentDirectMessageBatch).toHaveBeenCalledWith('job-completed', {
        expiresInSeconds: 900,
        messageText: '您好，可以给您介绍牙膏价格和购买方式。'
      })
    )
    await waitFor(() =>
      expect(onLaunchAgent).toHaveBeenCalledWith(
        expect.objectContaining({
          keepSessionActive: true,
          prompt: expect.stringMatching(
            /douyin-approved-template-dm[\s\S]*douyin-lead:douyin-dm-lead-batch[\s\S]*action_ids: \["dm-batch-1"\][\s\S]*Hermes Desktop 内置浏览器/
          )
        })
      )
    )
    expect(onLaunchAgent.mock.calls.at(-1)?.[0]).not.toHaveProperty('presentation')
  })

  it('does not create or approve a DM while the Desktop operator browser is unavailable', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: { ...createdJob.counts, commentsAccepted: 1, leadsCreated: 1 },
      id: 'job-completed',
      status: 'completed'
    }
    const target = {
      evidence: {
        ...leadDetail.evidence,
        authorProfileUrl: 'https://www.douyin.com/user/public-profile-123',
        authorVisibleId: 'public_douyin_123'
      },
      lead: { ...leadDetail.lead, status: 'qualified' as const },
      profileLookup: null
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockImplementation(async (_jobId, kind) => ({
      items: kind === 'leads' ? [target] : [target.evidence],
      nextCursor: null
    }))

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    fireEvent.click(screen.getByRole('button', { name: '需求线索 1' }))
    fireEvent.click(await screen.findByRole('button', { name: '指定私信' }))
    fireEvent.change(screen.getByLabelText('要发送的私信原文'), {
      target: { value: '你好，可以按你的预算介绍几个方案。' }
    })
    fireEvent.click(screen.getByRole('button', { name: '确认批准并启动 Agent' }))

    expect(await screen.findByText(/尚未创建私信审批/)).toBeTruthy()
    expect(prepareCommentDirectMessageAction).not.toHaveBeenCalled()
    expect(approveDirectMessageAction).not.toHaveBeenCalled()
    expect(onLaunchAgent).not.toHaveBeenCalled()
  })

  it('lets the operator explicitly dismiss an AI-scored comment', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      counts: { ...createdJob.counts, commentsAccepted: 1, leadsCreated: 1 },
      id: 'job-completed',
      status: 'completed'
    }

    const candidate = {
      ...leadDetail,
      lead: { ...leadDetail.lead, status: 'candidate' as const },
      profileLookup: null
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })
    listJobResults.mockImplementation(async (_jobId, kind) => ({
      items: kind === 'leads' ? [candidate] : [leadDetail.evidence],
      nextCursor: null
    }))
    updateLeadStatus.mockResolvedValue({ ...candidate.lead, status: 'dismissed' })

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    fireEvent.click(screen.getByRole('button', { name: '需求线索 1' }))
    fireEvent.click(await screen.findByRole('button', { name: '排除' }))

    await waitFor(() => expect(updateLeadStatus).toHaveBeenCalledWith('lead-1', 'dismissed'))
  })

  it('loads additional result pages from the server cursor', async () => {
    const completedJob: CollectionJob = {
      ...createdJob,
      id: 'job-completed',
      status: 'completed'
    }

    const secondComment = {
      ...leadDetail.evidence,
      id: 'comment-2',
      platformCommentId: 'comment-platform-2',
      text: '这是第二页评论。'
    }

    listJobs.mockResolvedValue({ items: [completedJob], nextCursor: null })

    listJobResults
      .mockResolvedValueOnce({ items: [leadDetail.evidence], nextCursor: 'comment-1' })
      .mockResolvedValueOnce({ items: [secondComment], nextCursor: null })

    renderView()

    fireEvent.click(await screen.findByRole('button', { name: '查看结果' }))
    fireEvent.click(await screen.findByRole('button', { name: '加载更多' }))

    expect(await screen.findByText('这是第二页评论。')).toBeTruthy()
    expect(listJobResults).toHaveBeenNthCalledWith(2, 'job-completed', 'comments', {
      cursor: 'comment-1',
      limit: 500
    })
  })
})

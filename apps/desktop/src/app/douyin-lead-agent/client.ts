import {
  type AnalysisRun,
  type BatchInsightReviewInput,
  type BenchmarkAccount,
  type BenchmarkAccountDetail,
  type CollectionJob,
  type CollectionJobEvent,
  type CollectionJobExport,
  type CollectionJobResultByKind,
  type CollectionJobResultKind,
  type CollectorLoginResult,
  type CollectorServiceStatus,
  type CommentInsightDetail,
  type CommentInsightSummary,
  type CreateAnalysisRunInput,
  type CreateBenchmarkAccountInput,
  type CreateCollectionJobInput,
  type CreateLiveSessionInput,
  type CreateReportExportInput,
  type CreateReportPreviewInput,
  type CreateResearchProjectInput,
  type CursorPage,
  type CursorPagination,
  type DemandRadar,
  type DemandAiBrief,
  type DirectMessageAction,
  type DirectMessageActionResult,
  type DirectMessageAutomationPolicy,
  type DirectMessageAutomationTask,
  type DirectMessageBatchResult,
  DouyinLeadApiError,
  type DouyinLeadClient,
  type DouyinLeadConfig,
  type DouyinLeadErrorPayload,
  type DouyinLeadHealth,
  type EnqueueProfileLookupInput,
  type GenerateDraftInput,
  type GetDemandRadarInput,
  type InsightReviewInput,
  isDouyinLeadErrorCode,
  type Lead,
  type LeadDetail,
  type ListAnalysisRunsInput,
  type ListCommentInsightsInput,
  type ListJobsInput,
  type ListLeadsInput,
  type ListLiveEventsInput,
  type ListReplyActionsInput,
  type LiveEventPage,
  type LiveLead,
  type LiveSession,
  type MessageRule,
  type MessageRuleInput,
  type ResearchProject,
  type PrepareCommentDirectMessageInput,
  type PrepareCommentDirectMessageBatchInput,
  type ProfileLookup,
  type ReplyAction,
  type ReplyActionResult,
  type ReplyDraft,
  type ReportExport,
  type ReportExportDownload,
  type ReportPreview,
  type RequestReplyApprovalInput,
  type ReviseDraftInput,
  type UpdateDirectMessageAutomationPolicyInput,
  type UpdateDouyinLeadConfigInput
} from '@hermes/shared'

import { $activeSessionId } from '@/store/session'

import { DOUYIN_LEAD_PROFILE_ID } from './profile'

const API_PREFIX = '/api/plugins/douyin-lead'

type QueryValue = boolean | number | string | null | undefined

export interface DouyinLeadErrorState {
  code: string | null
  message: string
}

export function douyinLeadErrorState(error: unknown, fallbackMessage: string): DouyinLeadErrorState {
  return {
    code: error instanceof DouyinLeadApiError ? error.code : null,
    message: error instanceof Error ? error.message : fallbackMessage
  }
}

function resourceId(value: string): string {
  return encodeURIComponent(value)
}

function withQuery(path: string, values: Record<string, QueryValue>): string {
  const query = new URLSearchParams()

  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, String(value))
    }
  }

  const suffix = query.toString()

  return `${path}${suffix ? `?${suffix}` : ''}`
}

function structuredError(value: unknown): { payload: DouyinLeadErrorPayload; status: number } | null {
  if (!value || typeof value !== 'object') {
    return null
  }

  const candidate = value as Record<string, unknown>

  if (!isDouyinLeadErrorCode(candidate.code)) {
    return null
  }

  const status = typeof candidate.status === 'number' ? candidate.status : 0

  const message =
    typeof candidate.message === 'string' && candidate.message.length <= 2_000
      ? candidate.message
      : '抖音获客请求失败。'

  return {
    payload: {
      code: candidate.code,
      message,
      retryable: candidate.retryable === true
    },
    status
  }
}

function normalizeApiError(error: unknown): DouyinLeadApiError {
  if (error instanceof DouyinLeadApiError) {
    return error
  }

  const direct = structuredError(error)

  if (direct) {
    return new DouyinLeadApiError(direct.payload, direct.status)
  }

  const rawMessage = error instanceof Error ? error.message : ''

  const transportMessage =
    rawMessage.match(/Error invoking remote method '[^']+': Error: ([\s\S]+)$/)?.[1] ?? rawMessage

  const match = transportMessage.match(/^(\d{3}):\s*([\s\S]*)$/)

  const status = match ? Number(match[1]) : 0

  if (match) {
    try {
      const parsed = structuredError(JSON.parse(match[2]))

      if (parsed) {
        return new DouyinLeadApiError(parsed.payload, status || parsed.status)
      }
    } catch {
      // Never echo an unstructured backend body; it may contain credentials or
      // a raw upstream response.
    }
  }

  return new DouyinLeadApiError(
    {
      code: 'COLLECTOR_UNAVAILABLE',
      message: status ? `抖音获客服务请求失败（HTTP ${status}）。` : 'Hermes Desktop 无法连接抖音获客服务。',
      retryable: status === 0 || status >= 500
    },
    status
  )
}

export class DesktopDouyinLeadClient implements DouyinLeadClient {
  constructor(private readonly getOperatorSessionId: () => null | string = () => $activeSessionId.get()) {
    // Keep this dependency injectable for tests while the default always reads
    // the live runtime session used by the Desktop browser callback registry.
  }

  private operatorSessionId(): string {
    const sessionId = this.getOperatorSessionId()?.trim()

    if (!sessionId) {
      throw new DouyinLeadApiError(
        {
          code: 'OPERATOR_BROWSER_UNAVAILABLE',
          message: '请先打开抖音获客 Agent，并保持该 Desktop 会话处于活动状态。',
          retryable: true
        },
        409
      )
    }

    return sessionId
  }

  private async request<T>(path: string, method?: string, body?: unknown): Promise<T> {
    const bridge = window.hermesDesktop

    if (!bridge?.api) {
      throw normalizeApiError(new Error('Hermes Desktop bridge unavailable'))
    }

    try {
      return await bridge.api<T>({
        ...(body === undefined ? {} : { body }),
        ...(method ? { method } : {}),
        path: `${API_PREFIX}${path}`,
        profile: DOUYIN_LEAD_PROFILE_ID
      })
    } catch (error) {
      throw normalizeApiError(error)
    }
  }

  getHealth(): Promise<DouyinLeadHealth> {
    const operatorSessionId = this.getOperatorSessionId()?.trim()

    return this.request(withQuery('/health', { operatorSessionId: operatorSessionId || undefined }))
  }

  getConfig(): Promise<DouyinLeadConfig> {
    return this.request('/config')
  }

  getCollectorService(): Promise<CollectorServiceStatus> {
    return this.request('/collector/service')
  }

  startCollectorService(): Promise<CollectorServiceStatus> {
    return this.request('/collector/service/start', 'POST')
  }

  restartCollectorService(): Promise<CollectorServiceStatus> {
    return this.request('/collector/service/restart', 'POST')
  }

  stopCollectorService(): Promise<CollectorServiceStatus> {
    return this.request('/collector/service/stop', 'POST')
  }

  openCollectorLogin(): Promise<CollectorLoginResult> {
    return this.request('/collector/login/open', 'POST')
  }

  updateConfig(input: UpdateDouyinLeadConfigInput): Promise<DouyinLeadConfig> {
    return this.request('/config', 'PUT', input)
  }

  createJob(input: CreateCollectionJobInput): Promise<CollectionJob> {
    return this.request('/jobs', 'POST', input)
  }

  listJobs(input: ListJobsInput): Promise<CursorPage<CollectionJob>> {
    return this.request(
      withQuery('/jobs', {
        cursor: input.cursor,
        limit: input.limit,
        status: input.status
      })
    )
  }

  getJob(jobId: string): Promise<CollectionJob> {
    return this.request(`/jobs/${resourceId(jobId)}`)
  }

  listJobEvents(jobId: string, input: CursorPagination): Promise<CursorPage<CollectionJobEvent>> {
    return this.request(
      withQuery(`/jobs/${resourceId(jobId)}/events`, {
        cursor: input.cursor,
        limit: input.limit
      })
    )
  }

  listJobResults<Kind extends CollectionJobResultKind>(
    jobId: string,
    kind: Kind,
    input: CursorPagination
  ): Promise<CursorPage<CollectionJobResultByKind[Kind]>> {
    return this.request(
      withQuery(`/jobs/${resourceId(jobId)}/results`, {
        cursor: input.cursor,
        kind,
        limit: input.limit
      })
    )
  }

  exportJobResults(jobId: string): Promise<CollectionJobExport> {
    return this.request(`/jobs/${resourceId(jobId)}/exports/xlsx`, 'POST')
  }

  createReportPreview(input: CreateReportPreviewInput): Promise<ReportPreview> {
    return this.request('/report-previews', 'POST', input)
  }

  listBenchmarkAccounts(input: { includeArchived?: boolean; limit?: number } = {}): Promise<CursorPage<BenchmarkAccount>> {
    return this.request(withQuery('/benchmark-accounts', { includeArchived: input.includeArchived, limit: input.limit }))
  }

  createBenchmarkAccount(input: CreateBenchmarkAccountInput): Promise<BenchmarkAccount> {
    return this.request('/benchmark-accounts', 'POST', input)
  }

  getBenchmarkAccount(accountId: string): Promise<BenchmarkAccountDetail> {
    return this.request(`/benchmark-accounts/${resourceId(accountId)}`)
  }

  startBenchmarkResearch(accountId: string): Promise<BenchmarkAccountDetail> {
    return this.request(`/benchmark-accounts/${resourceId(accountId)}/runs`, 'POST')
  }

  setBenchmarkAccountArchived(accountId: string, archived: boolean): Promise<BenchmarkAccount> {
    return this.request(withQuery(`/benchmark-accounts/${resourceId(accountId)}/archive`, { archived }), 'POST')
  }

  async deleteBenchmarkAccount(accountId: string): Promise<void> {
    await this.request(`/benchmark-accounts/${resourceId(accountId)}`, 'DELETE')
  }

  createReportExport(input: CreateReportExportInput): Promise<ReportExport> {
    return this.request('/exports/xlsx', 'POST', input)
  }

  listReportExports(input: { limit?: number } = {}): Promise<CursorPage<ReportExport>> {
    return this.request(withQuery('/exports', { limit: input.limit }))
  }

  downloadReportExport(exportId: string): Promise<ReportExportDownload> {
    return this.request(`/exports/${resourceId(exportId)}/download`)
  }

  analyzeJob(jobId: string): Promise<CollectionJob> {
    return this.request(`/jobs/${resourceId(jobId)}/analyze`, 'POST')
  }

  createAnalysisRun(input: CreateAnalysisRunInput): Promise<AnalysisRun> {
    return this.request('/analysis-runs', 'POST', input)
  }

  listAnalysisRuns(input: ListAnalysisRunsInput = {}): Promise<CursorPage<AnalysisRun>> {
    return this.request(
      withQuery('/analysis-runs', {
        collectionJobId: input.collectionJobId,
        limit: input.limit
      })
    )
  }

  listCommentInsights(input: ListCommentInsightsInput): Promise<CursorPage<CommentInsightSummary>> {
    return this.request(
      withQuery('/comment-insights', {
        analysisRunId: input.analysisRunId,
        collectionJobId: input.collectionJobId,
        cursor: input.cursor,
        demandType: input.demandType,
        limit: input.limit,
        minConfidence: input.minConfidence,
        reviewStatus: input.reviewStatus
      })
    )
  }

  getCommentInsight(insightId: string): Promise<CommentInsightDetail> {
    return this.request(`/comment-insights/${resourceId(insightId)}`)
  }

  getDemandRadar(input: GetDemandRadarInput = {}): Promise<DemandRadar> {
    return this.request(
      withQuery('/demand-radar', {
        comparisonKey: input.comparisonKey,
        includePartial: input.includePartial,
        limit: input.limit,
        researchProjectId: input.researchProjectId
      })
    )
  }

  createResearchProject(input: CreateResearchProjectInput): Promise<ResearchProject> {
    return this.request('/research-projects', 'POST', input)
  }

  listResearchProjects(input: { includeArchived?: boolean } = {}): Promise<CursorPage<ResearchProject>> {
    return this.request(withQuery('/research-projects', { includeArchived: input.includeArchived }))
  }

  regenerateDemandBrief(analysisRunId: string): Promise<DemandAiBrief> {
    return this.request(`/demand-radar/briefs/${resourceId(analysisRunId)}`, 'POST')
  }

  reviewCommentInsight(insightId: string, input: InsightReviewInput): Promise<CommentInsightDetail> {
    return this.request(`/comment-insights/${resourceId(insightId)}/reviews`, 'POST', input)
  }

  async batchReviewCommentInsights(input: BatchInsightReviewInput): Promise<CommentInsightDetail[]> {
    const payload = await this.request<{ items: CommentInsightDetail[] }>('/comment-insights/reviews', 'POST', input)

    return payload.items
  }

  startJob(jobId: string): Promise<CollectionJob> {
    return this.request(`/jobs/${resourceId(jobId)}/start`, 'POST')
  }

  pauseJob(jobId: string): Promise<CollectionJob> {
    return this.request(`/jobs/${resourceId(jobId)}/pause`, 'POST')
  }

  cancelJob(jobId: string): Promise<CollectionJob> {
    return this.request(`/jobs/${resourceId(jobId)}/cancel`, 'POST')
  }

  listLeads(input: ListLeadsInput): Promise<CursorPage<Lead>> {
    return this.request(
      withQuery('/leads', {
        cursor: input.cursor,
        limit: input.limit,
        minIntentScore: input.minIntentScore,
        riskLabel: input.riskLabel,
        status: input.status
      })
    )
  }

  updateLeadStatus(leadId: string, status: Lead['status']): Promise<Lead> {
    return this.request(`/leads/${resourceId(leadId)}/status`, 'PATCH', { status })
  }

  getLead(leadId: string): Promise<LeadDetail> {
    return this.request(`/leads/${resourceId(leadId)}`)
  }

  generateDrafts(leadId: string, input: GenerateDraftInput): Promise<ReplyDraft[]> {
    return this.request(`/leads/${resourceId(leadId)}/drafts`, 'POST', input)
  }

  approveDraft(draftId: string): Promise<ReplyDraft> {
    return this.request(`/drafts/${resourceId(draftId)}/approve`, 'POST')
  }

  rejectDraft(draftId: string): Promise<ReplyDraft> {
    return this.request(`/drafts/${resourceId(draftId)}/reject`, 'POST')
  }

  reviseDraft(draftId: string, input: ReviseDraftInput): Promise<ReplyDraft> {
    return this.request(`/drafts/${resourceId(draftId)}/revisions`, 'POST', input)
  }

  prepareReplyAction(draftId: string): Promise<ReplyAction> {
    return this.request(`/drafts/${resourceId(draftId)}/reply-actions`, 'POST')
  }

  async createLiveSession(input: CreateLiveSessionInput): Promise<LiveSession> {
    return this.request('/live-sessions', 'POST', {
      ...input,
      operatorSessionId: this.operatorSessionId()
    })
  }

  createMessageRule(input: MessageRuleInput): Promise<MessageRule> {
    return this.request('/message-rules', 'POST', input)
  }

  updateMessageRule(ruleId: string, input: MessageRuleInput): Promise<MessageRule> {
    return this.request(`/message-rules/${resourceId(ruleId)}`, 'PATCH', input)
  }

  listMessageRules(): Promise<CursorPage<MessageRule>> {
    return this.request('/message-rules')
  }

  listLiveLeads(input: { limit?: number } = {}): Promise<CursorPage<LiveLead>> {
    return this.request(withQuery('/live-leads', { limit: input.limit }))
  }

  getLiveLead(leadId: string): Promise<LiveLead> {
    return this.request(`/live-leads/${resourceId(leadId)}`)
  }

  ensureLiveLeadDraft(leadId: string): Promise<ReplyDraft> {
    return this.request(`/live-leads/${resourceId(leadId)}/drafts/ensure`, 'POST')
  }

  prepareDirectMessageAction(leadId: string): Promise<DirectMessageAction> {
    return this.request(`/live-leads/${resourceId(leadId)}/direct-message-actions`, 'POST')
  }

  prepareCommentDirectMessageAction(
    leadId: string,
    input: PrepareCommentDirectMessageInput
  ): Promise<DirectMessageAction> {
    return this.request(`/leads/${resourceId(leadId)}/direct-message-actions`, 'POST', input)
  }

  prepareCommentDirectMessageBatch(
    jobId: string,
    input: PrepareCommentDirectMessageBatchInput
  ): Promise<DirectMessageBatchResult> {
    return this.request(`/jobs/${resourceId(jobId)}/direct-message-batches`, 'POST', input)
  }

  approveDirectMessageAction(actionId: string, input: RequestReplyApprovalInput): Promise<DirectMessageAction> {
    return this.request(`/direct-message-actions/${resourceId(actionId)}/approve`, 'POST', input)
  }

  getDirectMessageAction(actionId: string): Promise<DirectMessageActionResult> {
    return this.request(`/direct-message-actions/${resourceId(actionId)}`)
  }

  listDirectMessageActions(input: { limit?: number } = {}): Promise<CursorPage<DirectMessageAction>> {
    return this.request(withQuery('/direct-message-actions', { limit: input.limit }))
  }

  getDirectMessageAutomationPolicy(): Promise<DirectMessageAutomationPolicy> {
    return this.request('/direct-message-automation-policy')
  }

  updateDirectMessageAutomationPolicy(
    input: UpdateDirectMessageAutomationPolicyInput
  ): Promise<DirectMessageAutomationPolicy> {
    return this.request('/direct-message-automation-policy', 'PATCH', input)
  }

  claimNextDirectMessageAutomationTask(): Promise<DirectMessageAutomationTask> {
    return this.request('/direct-message-automation-policy/next-task', 'POST')
  }

  tripDirectMessageAutomationCircuit(input: { reason: string }): Promise<DirectMessageAutomationPolicy> {
    return this.request('/direct-message-automation-policy/circuit-break', 'POST', input)
  }

  enqueueProfileLookup(input: EnqueueProfileLookupInput): Promise<ProfileLookup> {
    return this.request('/profile-lookups', 'POST', input)
  }

  enqueueLeadProfileLookup(leadId: string): Promise<ProfileLookup> {
    return this.request(`/leads/${resourceId(leadId)}/profile-lookup`, 'POST')
  }

  listProfileLookups(input: { limit?: number } = {}): Promise<CursorPage<ProfileLookup>> {
    return this.request(withQuery('/profile-lookups', { limit: input.limit }))
  }

  retryProfileLookup(lookupId: string): Promise<ProfileLookup> {
    return this.request(`/profile-lookups/${resourceId(lookupId)}/retry`, 'POST')
  }

  async stopLiveSession(liveSessionId: string): Promise<LiveSession> {
    return this.request(
      withQuery(`/live-sessions/${resourceId(liveSessionId)}/stop`, {
        operatorSessionId: this.operatorSessionId()
      }),
      'POST'
    )
  }

  async listLiveEvents(liveSessionId: string, input: ListLiveEventsInput): Promise<LiveEventPage> {
    return this.request(
      withQuery(`/live-sessions/${resourceId(liveSessionId)}/events`, {
        cursor: input.cursor,
        eventType: input.eventType,
        limit: input.limit,
        operatorSessionId: this.operatorSessionId()
      })
    )
  }

  listLiveSessions(input: { limit?: number } = {}): Promise<CursorPage<LiveSession>> {
    return this.request(withQuery('/live-sessions', { limit: input.limit }))
  }

  listReplyActions(input: ListReplyActionsInput): Promise<CursorPage<ReplyAction>> {
    return this.request(
      withQuery('/reply-actions', {
        cursor: input.cursor,
        limit: input.limit,
        status: input.status
      })
    )
  }

  getReplyAction(actionId: string): Promise<ReplyActionResult> {
    return this.request(`/reply-actions/${resourceId(actionId)}`)
  }

  requestReplyApproval(actionId: string, input: RequestReplyApprovalInput): Promise<ReplyAction> {
    return this.request(`/reply-actions/${resourceId(actionId)}/request-approval`, 'POST', input)
  }

  async executeReplyAction(actionId: string): Promise<ReplyActionResult> {
    return this.request(`/reply-actions/${resourceId(actionId)}/execute`, 'POST', {
      operatorSessionId: this.operatorSessionId()
    })
  }

  async verifyReplyAction(actionId: string): Promise<ReplyActionResult> {
    return this.request(`/reply-actions/${resourceId(actionId)}/verify`, 'POST', {
      operatorSessionId: this.operatorSessionId()
    })
  }
}

export const douyinLeadClient = new DesktopDouyinLeadClient()

import type {
  CollectionJob,
  CollectionJobEvent,
  CollectionJobExport,
  CollectionJobResultByKind,
  CollectionJobResultKind,
  CollectorLoginResult,
  CollectorServiceStatus,
  CreateCollectionJobInput,
  CreateLiveSessionInput,
  CursorPage,
  CursorPagination,
  DouyinLeadConfig,
  DouyinLeadHealth,
  GenerateDraftInput,
  Lead,
  LeadReviewStatus,
  LeadDetail,
  ListJobsInput,
  ListLeadsInput,
  ListLiveEventsInput,
  ListReplyActionsInput,
  LiveEventPage,
  LiveSession,
  ReplyAction,
  ReplyActionResult,
  ReplyDraft,
  RequestReplyApprovalInput,
  ReviseDraftInput,
  UpdateDouyinLeadConfigInput
} from './types'

export interface DouyinLeadClient {
  analyzeJob(jobId: string): Promise<CollectionJob>
  approveDraft(draftId: string): Promise<ReplyDraft>
  cancelJob(jobId: string): Promise<CollectionJob>
  getCollectorService(): Promise<CollectorServiceStatus>
  createJob(input: CreateCollectionJobInput): Promise<CollectionJob>
  createLiveSession(input: CreateLiveSessionInput): Promise<LiveSession>
  executeReplyAction(actionId: string): Promise<ReplyActionResult>
  generateDrafts(leadId: string, input: GenerateDraftInput): Promise<ReplyDraft[]>
  getConfig(): Promise<DouyinLeadConfig>
  getHealth(): Promise<DouyinLeadHealth>
  getJob(jobId: string): Promise<CollectionJob>
  getLead(leadId: string): Promise<LeadDetail>
  getReplyAction(actionId: string): Promise<ReplyActionResult>
  listJobs(input: ListJobsInput): Promise<CursorPage<CollectionJob>>
  listJobEvents(jobId: string, input: CursorPagination): Promise<CursorPage<CollectionJobEvent>>
  listJobResults<Kind extends CollectionJobResultKind>(
    jobId: string,
    kind: Kind,
    input: CursorPagination
  ): Promise<CursorPage<CollectionJobResultByKind[Kind]>>
  listLeads(input: ListLeadsInput): Promise<CursorPage<Lead>>
  updateLeadStatus(leadId: string, status: LeadReviewStatus): Promise<Lead>
  listLiveEvents(liveSessionId: string, input: ListLiveEventsInput): Promise<LiveEventPage>
  listReplyActions(input: ListReplyActionsInput): Promise<CursorPage<ReplyAction>>
  openCollectorLogin(): Promise<CollectorLoginResult>
  pauseJob(jobId: string): Promise<CollectionJob>
  prepareReplyAction(draftId: string): Promise<ReplyAction>
  requestReplyApproval(actionId: string, input: RequestReplyApprovalInput): Promise<ReplyAction>
  rejectDraft(draftId: string): Promise<ReplyDraft>
  reviseDraft(draftId: string, input: ReviseDraftInput): Promise<ReplyDraft>
  startJob(jobId: string): Promise<CollectionJob>
  startCollectorService(): Promise<CollectorServiceStatus>
  stopCollectorService(): Promise<CollectorServiceStatus>
  stopLiveSession(liveSessionId: string): Promise<LiveSession>
  updateConfig(input: UpdateDouyinLeadConfigInput): Promise<DouyinLeadConfig>
  exportJobResults(jobId: string): Promise<CollectionJobExport>
  restartCollectorService(): Promise<CollectorServiceStatus>
  verifyReplyAction(actionId: string): Promise<ReplyActionResult>
}

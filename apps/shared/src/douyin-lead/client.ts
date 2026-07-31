import type {
  AnalysisRun,
  BatchInsightReviewInput,
  BenchmarkAccount,
  BenchmarkAccountDetail,
  CollectionJob,
  CollectionJobEvent,
  CollectionJobExport,
  CreateBenchmarkAccountInput,
  CreateReportExportInput,
  CreateReportPreviewInput,
  CreateResearchProjectInput,
  CollectionJobResultByKind,
  CollectionJobResultKind,
  CollectorLoginResult,
  CollectorServiceStatus,
  CommentInsightDetail,
  CommentInsightSummary,
  CreateAnalysisRunInput,
  CreateCollectionJobInput,
  CreateLiveSessionInput,
  CursorPage,
  CursorPagination,
  DouyinLeadConfig,
  DemandRadar,
  DemandAiBrief,
  DouyinLeadHealth,
  DirectMessageAction,
  DirectMessageActionResult,
  DirectMessageAutomationPolicy,
  DirectMessageAutomationTask,
  DirectMessageBatchResult,
  EnqueueProfileLookupInput,
  GenerateDraftInput,
  GetDemandRadarInput,
  InsightReviewInput,
  Lead,
  LeadReviewStatus,
  LeadDetail,
  ListAnalysisRunsInput,
  ListCommentInsightsInput,
  ListJobsInput,
  ListLeadsInput,
  ListLiveEventsInput,
  ListReplyActionsInput,
  LiveEventPage,
  LiveLead,
  LiveSession,
  MessageRule,
  MessageRuleInput,
  ResearchProject,
  PrepareCommentDirectMessageInput,
  PrepareCommentDirectMessageBatchInput,
  ProfileLookup,
  ReplyAction,
  ReplyActionResult,
  ReplyDraft,
  ReportExport,
  ReportExportDownload,
  ReportPreview,
  RequestReplyApprovalInput,
  ReviseDraftInput,
  UpdateDouyinLeadConfigInput,
  UpdateDirectMessageAutomationPolicyInput,
} from "./types";

export interface DouyinLeadClient {
  analyzeJob(jobId: string): Promise<CollectionJob>;
  createBenchmarkAccount(
    input: CreateBenchmarkAccountInput,
  ): Promise<BenchmarkAccount>;
  deleteBenchmarkAccount(accountId: string): Promise<void>;
  getBenchmarkAccount(accountId: string): Promise<BenchmarkAccountDetail>;
  listBenchmarkAccounts(input?: {
    includeArchived?: boolean;
    limit?: number;
  }): Promise<CursorPage<BenchmarkAccount>>;
  setBenchmarkAccountArchived(accountId: string, archived: boolean): Promise<BenchmarkAccount>;
  startBenchmarkResearch(accountId: string): Promise<BenchmarkAccountDetail>;
  batchReviewCommentInsights(
    input: BatchInsightReviewInput,
  ): Promise<CommentInsightDetail[]>;
  createAnalysisRun(input: CreateAnalysisRunInput): Promise<AnalysisRun>;
  createResearchProject(input: CreateResearchProjectInput): Promise<ResearchProject>;
  getCommentInsight(insightId: string): Promise<CommentInsightDetail>;
  getDemandRadar(input?: GetDemandRadarInput): Promise<DemandRadar>;
  regenerateDemandBrief(analysisRunId: string): Promise<DemandAiBrief>;
  listAnalysisRuns(
    input?: ListAnalysisRunsInput,
  ): Promise<CursorPage<AnalysisRun>>;
  listCommentInsights(
    input: ListCommentInsightsInput,
  ): Promise<CursorPage<CommentInsightSummary>>;
  reviewCommentInsight(
    insightId: string,
    input: InsightReviewInput,
  ): Promise<CommentInsightDetail>;
  approveDraft(draftId: string): Promise<ReplyDraft>;
  cancelJob(jobId: string): Promise<CollectionJob>;
  getCollectorService(): Promise<CollectorServiceStatus>;
  createJob(input: CreateCollectionJobInput): Promise<CollectionJob>;
  createLiveSession(input: CreateLiveSessionInput): Promise<LiveSession>;
  createMessageRule(input: MessageRuleInput): Promise<MessageRule>;
  updateMessageRule(
    ruleId: string,
    input: MessageRuleInput,
  ): Promise<MessageRule>;
  listMessageRules(): Promise<CursorPage<MessageRule>>;
  listResearchProjects(input?: { includeArchived?: boolean }): Promise<CursorPage<ResearchProject>>;
  listLiveLeads(input?: { limit?: number }): Promise<CursorPage<LiveLead>>;
  getLiveLead(leadId: string): Promise<LiveLead>;
  retryProfileLookup(lookupId: string): Promise<ProfileLookup>;
  ensureLiveLeadDraft(leadId: string): Promise<ReplyDraft>;
  prepareDirectMessageAction(leadId: string): Promise<DirectMessageAction>;
  prepareCommentDirectMessageAction(
    leadId: string,
    input: PrepareCommentDirectMessageInput,
  ): Promise<DirectMessageAction>;
  prepareCommentDirectMessageBatch(
    jobId: string,
    input: PrepareCommentDirectMessageBatchInput,
  ): Promise<DirectMessageBatchResult>;
  approveDirectMessageAction(
    actionId: string,
    input: RequestReplyApprovalInput,
  ): Promise<DirectMessageAction>;
  getDirectMessageAction(actionId: string): Promise<DirectMessageActionResult>;
  listDirectMessageActions(input?: {
    limit?: number;
  }): Promise<CursorPage<DirectMessageAction>>;
  getDirectMessageAutomationPolicy(): Promise<DirectMessageAutomationPolicy>;
  updateDirectMessageAutomationPolicy(
    input: UpdateDirectMessageAutomationPolicyInput,
  ): Promise<DirectMessageAutomationPolicy>;
  claimNextDirectMessageAutomationTask(): Promise<DirectMessageAutomationTask>;
  tripDirectMessageAutomationCircuit(input: {
    reason: string;
  }): Promise<DirectMessageAutomationPolicy>;
  enqueueLeadProfileLookup(leadId: string): Promise<ProfileLookup>;
  enqueueProfileLookup(
    input: EnqueueProfileLookupInput,
  ): Promise<ProfileLookup>;
  executeReplyAction(actionId: string): Promise<ReplyActionResult>;
  generateDrafts(
    leadId: string,
    input: GenerateDraftInput,
  ): Promise<ReplyDraft[]>;
  getConfig(): Promise<DouyinLeadConfig>;
  getHealth(): Promise<DouyinLeadHealth>;
  getJob(jobId: string): Promise<CollectionJob>;
  getLead(leadId: string): Promise<LeadDetail>;
  getReplyAction(actionId: string): Promise<ReplyActionResult>;
  listJobs(input: ListJobsInput): Promise<CursorPage<CollectionJob>>;
  listJobEvents(
    jobId: string,
    input: CursorPagination,
  ): Promise<CursorPage<CollectionJobEvent>>;
  listJobResults<Kind extends CollectionJobResultKind>(
    jobId: string,
    kind: Kind,
    input: CursorPagination,
  ): Promise<CursorPage<CollectionJobResultByKind[Kind]>>;
  listLeads(input: ListLeadsInput): Promise<CursorPage<Lead>>;
  updateLeadStatus(leadId: string, status: LeadReviewStatus): Promise<Lead>;
  listLiveEvents(
    liveSessionId: string,
    input: ListLiveEventsInput,
  ): Promise<LiveEventPage>;
  listLiveSessions(input?: {
    limit?: number;
  }): Promise<CursorPage<LiveSession>>;
  listProfileLookups(input?: {
    limit?: number;
  }): Promise<CursorPage<ProfileLookup>>;
  listReplyActions(
    input: ListReplyActionsInput,
  ): Promise<CursorPage<ReplyAction>>;
  openCollectorLogin(): Promise<CollectorLoginResult>;
  pauseJob(jobId: string): Promise<CollectionJob>;
  prepareReplyAction(draftId: string): Promise<ReplyAction>;
  requestReplyApproval(
    actionId: string,
    input: RequestReplyApprovalInput,
  ): Promise<ReplyAction>;
  rejectDraft(draftId: string): Promise<ReplyDraft>;
  reviseDraft(draftId: string, input: ReviseDraftInput): Promise<ReplyDraft>;
  startJob(jobId: string): Promise<CollectionJob>;
  startCollectorService(): Promise<CollectorServiceStatus>;
  stopCollectorService(): Promise<CollectorServiceStatus>;
  stopLiveSession(liveSessionId: string): Promise<LiveSession>;
  updateConfig(input: UpdateDouyinLeadConfigInput): Promise<DouyinLeadConfig>;
  createReportExport(input: CreateReportExportInput): Promise<ReportExport>;
  createReportPreview(input: CreateReportPreviewInput): Promise<ReportPreview>;
  downloadReportExport(exportId: string): Promise<ReportExportDownload>;
  exportJobResults(jobId: string): Promise<CollectionJobExport>;
  listReportExports(input?: {
    limit?: number;
  }): Promise<CursorPage<ReportExport>>;
  restartCollectorService(): Promise<CollectorServiceStatus>;
  verifyReplyAction(actionId: string): Promise<ReplyActionResult>;
}

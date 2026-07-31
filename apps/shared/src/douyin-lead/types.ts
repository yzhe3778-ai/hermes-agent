export type IsoDateTime = string;

export type CollectionJobKind =
  | "keyword_search"
  | "video_comments"
  | "live_room";

export type CollectionJobStatus =
  | "draft"
  | "queued"
  | "running"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";

export type ResearchMode = "collect_and_analyze" | "collect_only";

export type AnalysisRunStatus =
  | "queued"
  | "running"
  | "completed"
  | "partial"
  | "failed"
  | "cancelled";

export type AnalysisTriggerKind = "after_collection" | "manual" | "reanalysis";

export type InsightReviewStatusFilter = "reviewed" | "unreviewed";

export type ReplyDraftStatus =
  | "generated"
  | "needs_review"
  | "approved"
  | "rejected"
  | "superseded";

export type ReplyActionStatus =
  | "pending_approval"
  | "approved"
  | "target_verified"
  | "dispatched"
  | "verified"
  | "verification_failed"
  | "unknown";

export type LiveSessionStatus = "created" | "watching" | "stopped" | "failed";

export type ReadinessState = "blocked" | "degraded" | "ready";

export type CollectorServiceState =
  | "stopped"
  | "starting"
  | "ready"
  | "running"
  | "stopping"
  | "error";

export type CollectorCrawlerState =
  | "idle"
  | "running"
  | "stopping"
  | "error"
  | "unknown";

export type CollectorServiceOwnership = "none" | "owned" | "external";

export type CollectorLoginState =
  | "not_opened"
  | "awaiting_user"
  | "saved"
  | "verified_by_run"
  | "error";

export interface CollectorServiceStatus {
  crawlerState: CollectorCrawlerState;
  loginBrowserOpen: boolean;
  loginExpiresAt: IsoDateTime | null;
  loginMessage: string;
  loginState: CollectorLoginState;
  message: string;
  origin: null | string;
  ownership: CollectorServiceOwnership;
  pid: null | number;
  serviceState: CollectorServiceState;
}

export interface CollectorLoginResult {
  loginState: CollectorLoginState;
  message: string;
}

export interface CursorPage<T> {
  items: T[];
  nextCursor: null | string;
}

export interface CursorPagination {
  cursor?: string;
  limit: number;
}

export interface ReadinessCheck {
  code: string;
  message: string;
  state: ReadinessState;
}

export interface DouyinLeadHealth {
  checks: {
    agentProfile: ReadinessCheck;
    collector: ReadinessCheck;
    database: ReadinessCheck;
    knowledgeBase: ReadinessCheck;
    license: ReadinessCheck;
    operatorBrowser: ReadinessCheck;
    runner: ReadinessCheck;
  };
  collectorService: CollectorServiceStatus;
  overall: ReadinessState;
  version: string;
}

export interface DouyinLeadConfig {
  agentProfileId: string;
  collectorConfigured: boolean;
  collectorOrigin: null | string;
  commercialAuthorizationRef: null | string;
  commercialUseAuthorized: boolean;
  operatorProfileId: string;
  pocLimits: {
    commentsPerWork: number;
    works: number;
  };
}

export interface UpdateDouyinLeadConfigInput {
  collectorBaseUrl?: null | string;
  collectorBrowserPath?: null | string;
  collectorCheckout?: null | string;
  collectorDataDir?: null | string;
  commercialAuthorizationRef?: null | string;
  commercialUseAuthorized?: boolean;
}

export interface KeywordCollectionSpec {
  commentsPerWork: number;
  excludedKeywords: string[];
  keywords: string[];
  language: string;
  poc: boolean;
  replyTone: string;
  researchProjectId?: string;
  researchMode?: ResearchMode;
  targetAudience: string;
  worksLimit: number;
}

export interface VideoCommentCollectionSpec {
  commentsPerWork: number;
  language: string;
  poc: boolean;
  replyTone: string;
  researchProjectId?: string;
  researchMode?: ResearchMode;
  targetAudience: string;
  videoUrl: string;
  worksLimit: 1;
}

export type CollectionQuery =
  | KeywordCollectionSpec
  | VideoCommentCollectionSpec;

export type CreateCollectionJobInput =
  | { kind: "keyword_search"; query: KeywordCollectionSpec }
  | { kind: "video_comments"; query: VideoCommentCollectionSpec };

export interface CollectionJobCounts {
  commentsAccepted: number;
  commentsDuplicate: number;
  commentsRejected: number;
  leadsCreated: number;
  recordsSeen: number;
  worksAccepted: number;
  worksDuplicate: number;
}

export interface AnalysisRun {
  analyzedCount: number;
  collectionJobId: string;
  comparisonKey: string;
  completedAt: null | IsoDateTime;
  createdAt: IsoDateTime;
  eligibleForTrend: boolean;
  errorCode: null | string;
  errorMessage: null | string;
  failedCount: number;
  id: string;
  inputCount: number;
  modelRef: string;
  promptVersion: string;
  startedAt: null | IsoDateTime;
  status: AnalysisRunStatus;
  taxonomyVersion: string;
  triggerKind: AnalysisTriggerKind;
  updatedAt: IsoDateTime;
  workspaceId: string;
}

export interface CollectionJob {
  counts: CollectionJobCounts;
  createdAt: IsoDateTime;
  cursor: null | string;
  errorCode: null | string;
  errorMessage: null | string;
  externalRunId: null | string;
  id: string;
  kind: CollectionJobKind;
  latestAnalysisRun?: AnalysisRun | null;
  query: CollectionQuery;
  status: CollectionJobStatus;
  updatedAt: IsoDateTime;
  workspaceId: string;
}

export interface CollectionJobEvent {
  createdAt: IsoDateTime;
  eventType: string;
  id: string;
  payload: Record<string, unknown>;
  sequence: number;
}

export interface CollectionJobExport {
  base64: string;
  filename: string;
  mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
}

export interface ContentItemEvidence {
  authorId: null | string;
  authorLabel: null | string;
  id: string;
  platformItemId: null | string;
  publishedAt: null | IsoDateTime;
  title: null | string;
  url: string;
}

export interface CommentEvidence {
  authorId: null | string;
  authorIdKind?:
    | null
    | "anonymous_hash"
    | "comment_user_id"
    | "open_id"
    | "visible_douyin_id";
  authorLabel: null | string;
  authorProfileUrl?: null | string;
  authorVisibleId?: null | string;
  contentItem: ContentItemEvidence;
  id: string;
  likeCount?: null | number;
  platformCommentId: null | string;
  publishedAt: null | IsoDateTime;
  text: string;
}

export interface Lead {
  createdAt: IsoDateTime;
  id: string;
  intentLabels: string[];
  intentScore: number;
  rationale: string;
  riskLabels: string[];
  sourceId: string;
  sourceKind: "comment" | "live_event";
  status: "candidate" | "qualified" | "dismissed";
  updatedAt: IsoDateTime;
  workspaceId: string;
}

export type LeadReviewStatus = Lead["status"];

export interface KnowledgeReference {
  id: string;
  label: string;
  version: string;
}

export interface ReplyDraft {
  createdAt: IsoDateTime;
  id: string;
  knowledgeRefs: KnowledgeReference[];
  leadId: string;
  modelRef: string;
  policyFindings: string[];
  status: ReplyDraftStatus;
  text: string;
  textSha256: string;
  updatedAt: IsoDateTime;
}

export interface LeadDetail {
  drafts: ReplyDraft[];
  evidence: CommentEvidence | LiveEvent;
  lead: Lead;
}

export interface CollectionJobLeadResult {
  analysisModelRef?: null | string;
  evidence: CommentEvidence;
  lead: Lead;
  profileLookup: ProfileLookup | null;
}

export interface CollectionJobResultByKind {
  comments: CommentEvidence;
  leads: CollectionJobLeadResult;
  works: ContentItemEvidence;
}

export type CollectionJobResultKind = keyof CollectionJobResultByKind;

export interface LiveEvent {
  authorId: null | string;
  authorLabel: null | string;
  authorProfileUrl?: null | string;
  eventKey: string;
  eventType: "comment" | "enter" | "follow" | "gift" | "system" | "unknown";
  id: string;
  liveSessionId: string;
  matchedKeywords: string[];
  observedAt: IsoDateTime;
  replyable: boolean;
  text: null | string;
}

export interface LiveSession {
  createdAt: IsoDateTime;
  duplicateEventsDropped: number;
  endedAt: null | IsoDateTime;
  eventsAccepted: number;
  id: string;
  keywords: string[];
  lastEventAt: null | IsoDateTime;
  matchedKeywords: string[];
  roomUrl: string;
  startedAt: null | IsoDateTime;
  status: LiveSessionStatus;
  stopReason:
    | null
    | "browser_unavailable"
    | "operator_stop"
    | "page_changed"
    | string;
  workspaceId: string;
}

export interface LiveEventPage extends CursorPage<LiveEvent> {
  session: LiveSession;
}

export interface ReplyAction {
  actionId: string;
  approvalExpiresAt: null | IsoDateTime;
  approvalId: null | string;
  createdAt: IsoDateTime;
  draftId: string;
  idempotencyKey: string;
  replySha256: string;
  runId: string;
  snapshotVersion: null | string;
  status: ReplyActionStatus;
  targetCommentId: null | string;
  targetFingerprint: string;
  targetUrl: string;
  taskId: string;
  updatedAt: IsoDateTime;
  verification: null | Record<string, unknown>;
}

export interface AuditEvent {
  action: string;
  actor: string;
  createdAt: IsoDateTime;
  id: string;
  result: string;
  target: string;
}

export interface ListJobsInput extends CursorPagination {
  status?: CollectionJobStatus;
}

export interface ListLeadsInput extends CursorPagination {
  minIntentScore?: number;
  riskLabel?: string;
  status?: Lead["status"];
}

export interface ListLiveEventsInput extends CursorPagination {
  eventType?: LiveEvent["eventType"];
}

export interface ListReplyActionsInput extends CursorPagination {
  status?: ReplyActionStatus;
}

export interface GenerateDraftInput {
  knowledgeBaseIds: string[];
  language: string;
  tone: string;
}

export interface ReviseDraftInput {
  text: string;
}

export interface CreateLiveSessionInput {
  keywords?: string[];
  roomUrl: string;
}

export interface RequestReplyApprovalInput {
  expiresInSeconds: number;
}

export interface ReplyActionResult {
  action: ReplyAction;
  auditEvents: AuditEvent[];
}

export interface InsightJudgement {
  confidence: number;
  demandType: string;
  evidenceSpans: string[];
  intentLabels: string[];
  intentScore: number;
  isRealDemand: boolean;
  rationale: string;
  reviewNote?: string;
  riskLabels: string[];
}

export interface CommentInsight {
  analysisRunId: string;
  commentId: string;
  confidence: number;
  createdAt: IsoDateTime;
  demandType: string;
  evidenceSpans: string[];
  id: string;
  intentLabels: string[];
  intentScore: number;
  isRealDemand: boolean;
  modelRef: string;
  rationale: string;
  riskLabels: string[];
  workspaceId: string;
}

export interface InsightReview {
  commentInsightId: string;
  createdAt: IsoDateTime;
  id: string;
  next: Record<string, unknown>;
  note: string;
  previous: Record<string, unknown>;
  reviewer: string;
  workspaceId: string;
}

export interface CommentInsightSummary {
  aiInsight: CommentInsight;
  effectiveInsight: InsightJudgement;
  evidence: CommentEvidence;
  id: string;
  reviewed: boolean;
  runId: string;
}

export interface CommentInsightDetail {
  aiInsight: CommentInsight;
  effectiveInsight: InsightJudgement;
  evidence: CommentEvidence;
  id: string;
  lead: Lead | null;
  reviews: InsightReview[];
  runId: string;
}

export interface CreateAnalysisRunInput {
  collectionJobId: string;
  modelRef?: string;
  promptVersion?: string;
  taxonomyVersion?: string;
  triggerKind?: Exclude<AnalysisTriggerKind, "after_collection">;
}

export interface ListAnalysisRunsInput {
  collectionJobId?: string;
  limit?: number;
}

export interface ListCommentInsightsInput extends CursorPagination {
  analysisRunId?: string;
  collectionJobId?: string;
  demandType?: string;
  minConfidence?: number;
  reviewStatus?: InsightReviewStatusFilter;
}

export interface InsightReviewInput {
  demandType?: string;
  isRealDemand?: boolean;
  note?: string;
}

export interface BatchInsightReviewInput extends InsightReviewInput {
  insightIds: string[];
}

export type DemandRadarExclusionReason =
  | "analysis_not_completed"
  | "coverage_incomplete"
  | "partial_analysis"
  | "taxonomy_version_mismatch";

export interface DemandRadarRun {
  analysisRunId: string;
  analyzedCount: number;
  collectionJobId: string;
  coverage: number;
  dataAsOf: IsoDateTime;
  inputCount: number;
  label: string;
  partial: boolean;
  status: AnalysisRunStatus;
}

export interface DemandRadarExcludedRun {
  analysisRunId: string;
  collectionJobId: string;
  coverage: number;
  dataAsOf: IsoDateTime;
  reason: DemandRadarExclusionReason;
  status: AnalysisRunStatus;
}

export interface DemandRadarPoint {
  analysisRunId: string;
  averageConfidence: number;
  collectionJobId: string;
  coverage: number;
  dataAsOf: IsoDateTime;
  partial: boolean;
  supportCount: number;
  supportRate: number;
}

export interface ResearchProject {
  archivedAt: null | IsoDateTime;
  commentsPerWork: number;
  createdAt: IsoDateTime;
  excludedKeywords: string[];
  id: string;
  industry: string;
  keywords: string[];
  name: string;
  sourceKinds: Array<"benchmark" | "keyword_search">;
  targetAudience: string;
  updatedAt: IsoDateTime;
  worksLimit: number;
}

export interface CreateResearchProjectInput {
  commentsPerWork: number;
  excludedKeywords?: string[];
  industry?: string;
  keywords: string[];
  name: string;
  sourceKinds?: Array<"benchmark" | "keyword_search">;
  targetAudience?: string;
  worksLimit: number;
}

export interface DemandRadarQuality {
  analyzedCount: number;
  coverage: number;
  failedCount: number;
  inputCount: number;
  issues: string[];
  level: "directional" | "stable";
  sourceWorkCount: number;
}

export interface DemandRadarOverview {
  dataAsOf: null | IsoDateTime;
  fastestGrowingTopic: null | string;
  includedRunCount: number;
  qualifiedCommentCount: number;
  strongestTopic: null | string;
  topicCount: number;
}

export interface DemandAiBriefClaim {
  evidenceIds: string[];
  statement: string;
}

export interface DemandAiBrief {
  analysisRunId: string;
  createdAt: IsoDateTime;
  errorMessage: null | string;
  id: string;
  modelRef: null | string;
  payload: {
    claims?: DemandAiBriefClaim[];
    contentOpportunity?: string;
    strongestTopic?: string;
    summary?: string;
  };
  promptVersion: string;
  stale: boolean;
  status: "failed" | "generated" | "unavailable";
  updatedAt: IsoDateTime;
}

export interface DemandRadarTopic {
  change: {
    supportCountDelta: null | number;
    supportRateDelta: null | number;
  };
  clusterKey: string;
  contentOpportunity: string;
  decisionStage: string;
  highIntentCount: number;
  latest: DemandRadarPoint;
  latestAt: IsoDateTime;
  name: string;
  representativeEvidence: CommentEvidence[];
  sourceKinds: string[];
  sourceWorkCount: number;
  series: DemandRadarPoint[];
  summary: string;
  urgencyRate: number;
}

export interface DemandRadarComparison {
  comparisonKey: string;
  eligibleRunCount: number;
  label: string;
  latestAt: IsoDateTime;
  taxonomyVersion: string;
}

export interface DemandRadar {
  aiBrief: DemandAiBrief | null;
  availableComparisons: DemandRadarComparison[];
  comparisonKey: null | string;
  excludedRuns: DemandRadarExcludedRun[];
  dataQuality: DemandRadarQuality;
  includedRuns: DemandRadarRun[];
  overview: DemandRadarOverview;
  researchProject: ResearchProject | null;
  researchProjects: ResearchProject[];
  taxonomyVersion: null | string;
  topics: DemandRadarTopic[];
}

export interface GetDemandRadarInput {
  comparisonKey?: string;
  includePartial?: boolean;
  limit?: number;
  researchProjectId?: string;
}

export type ReportExportStatus =
  | "previewed"
  | "queued"
  | "running"
  | "completed"
  | "failed"
  | "cancelled";

export interface ReportPreviewIssue {
  code: string;
  jobId?: null | string;
  level: "error" | "warning" | "info";
  message: string;
}

export interface ReportPreview {
  analysisRunIds: string[];
  canExport: boolean;
  collectionJobIds: string[];
  counts: {
    byJob?: Record<
      string,
      {
        analysisStatus: string;
        comments: number;
        label: string;
        leads: number;
        status: string;
        works: number;
      }
    >;
    comments: number;
    duplicates: number;
    jobs: number;
    leads: number;
    unlinked: number;
    works: number;
  };
  fieldKeys: string[];
  includePartialAnalysis: boolean;
  issues: ReportPreviewIssue[];
  requiresPartialConfirmation: boolean;
  sheetNames: string[];
}

export interface ReportExport {
  analysisRunIds: string[];
  byteSize: null | number;
  collectionJobIds: string[];
  completedAt: null | IsoDateTime;
  counts: Record<string, unknown>;
  createdAt: IsoDateTime;
  errorCode: null | string;
  errorMessage: null | string;
  fieldKeys: string[];
  filename: string;
  id: string;
  includePartialAnalysis: boolean;
  relativePath: null | string;
  sha256: null | string;
  sheetNames: string[];
  status: ReportExportStatus;
  updatedAt: IsoDateTime;
  workspaceId: string;
}

export interface CreateReportPreviewInput {
  collectionJobIds: string[];
  fieldKeys?: string[];
  includePartialAnalysis?: boolean;
}

export interface CreateReportExportInput extends CreateReportPreviewInput {
  confirmEmpty?: boolean;
}

export interface ReportExportDownload {
  base64: string;
  export: ReportExport;
  filename: string;
  mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
}

export type BenchmarkResearchStatus =
  | "ready"
  | "queued"
  | "running"
  | "completed"
  | "partial"
  | "failed"
  | "unsupported";

export type BenchmarkSnapshotStatus =
  | "queued"
  | "running"
  | "completed"
  | "partial"
  | "failed"
  | "unsupported";

export interface BenchmarkSnapshot {
  awemeCount: null | number;
  benchmarkAccountId: string;
  capabilityCode: null | string;
  commentsCollected: number;
  completedAt: null | IsoDateTime;
  coverage: Record<string, unknown>;
  createdAt: IsoDateTime;
  dataAsOf: null | IsoDateTime;
  errorCode: null | string;
  errorMessage: null | string;
  followerCount: null | number;
  followingCount: null | number;
  id: string;
  source: string;
  startedAt: null | IsoDateTime;
  status: BenchmarkSnapshotStatus;
  summary: Record<string, unknown>;
  totalFavorited: null | number;
  updatedAt: IsoDateTime;
  worksCollected: number;
  workspaceId: string;
}

export interface BenchmarkAccount {
  archivedAt: null | IsoDateTime;
  createdAt: IsoDateTime;
  displayName: null | string;
  id: string;
  lastErrorCode: null | string;
  lastErrorMessage: null | string;
  latestSnapshot?: BenchmarkSnapshot | null;
  platform: string;
  platformAccountId: null | string;
  profileUrl: string;
  researchStatus: BenchmarkResearchStatus;
  updatedAt: IsoDateTime;
  workspaceId: string;
}

export interface BenchmarkItemSnapshot {
  benchmarkSnapshotId: string;
  collectCount: null | number;
  coverUrl: null | string;
  commentCount: null | number;
  contentItemId: null | string;
  createdAt: IsoDateTime;
  diggCount: null | number;
  downloadUrl: null | string;
  id: string;
  platformItemId: null | string;
  playCount: null | number;
  publishedAt: null | IsoDateTime;
  shareCount: null | number;
  isViral: boolean;
  viralReason: null | string;
  source: null | string;
  dataAsOf: null | IsoDateTime;
  title: null | string;
  url: null | string;
  workspaceId: string;
}

export interface BenchmarkCapability {
  code: null | string;
  message: string;
  supported: boolean;
}

export interface BenchmarkAccountDetail {
  account: BenchmarkAccount;
  capability: BenchmarkCapability;
  comments: Array<Record<string, unknown>>;
  items: BenchmarkItemSnapshot[];
  latestSnapshot: BenchmarkSnapshot | null;
  representativeComments: Array<Record<string, unknown>>;
  summaryDraft: null | Record<string, unknown>;
}

export interface CreateBenchmarkAccountInput {
  displayName?: string;
  profileUrl: string;
}

export interface ProfileLookup {
  attemptCount: number;
  claimedAt: null | IsoDateTime;
  createdAt: IsoDateTime;
  douyinId: null | string;
  failureCode: null | string;
  failureMessage: null | string;
  id: string;
  leadId: null | string;
  liveEventId: null | string;
  nickname: string;
  profileUrl: null | string;
  resolvedAt: null | IsoDateTime;
  roomUrl: string;
  source: string;
  sourceUrl: string;
  status:
    | "ambiguous"
    | "blocked"
    | "failed"
    | "not_found"
    | "queued"
    | "resolving"
    | "verified";
  updatedAt: IsoDateTime;
}

export interface EnqueueProfileLookupInput {
  nickname: string;
  roomUrl: string;
}

export interface MessageRule {
  createdAt: IsoDateTime;
  enabled: boolean;
  id: string;
  keywords: string[];
  name: string;
  replyTemplate: string;
  updatedAt: IsoDateTime;
  version: number;
}

export interface MessageRuleInput {
  enabled: boolean;
  keywords: string[];
  name: string;
  replyTemplate: string;
}

export interface PrepareCommentDirectMessageInput {
  messageText: string;
}

export interface PrepareCommentDirectMessageBatchInput {
  expiresInSeconds?: number;
  messageText: string;
}

export type DirectMessageActionStatus =
  | "approved"
  | "blocked"
  | "dispatched"
  | "pending_approval"
  | "target_verified"
  | "unknown"
  | "verification_failed"
  | "verified";

export interface DirectMessageAction {
  approvalExpiresAt: IsoDateTime | null;
  approvalId: null | string;
  authorizationKind: "automatic" | "manual";
  createdAt: IsoDateTime;
  dispatchedAt: IsoDateTime | null;
  draftId: string;
  id: string;
  leadId: string;
  localDate: string;
  lookupId: string;
  messageRuleId: string;
  messageRuleVersion: number;
  messageSha256: string;
  messageText: string;
  status: DirectMessageActionStatus;
  targetDouyinId: string;
  targetFingerprint: string;
  targetNickname: string;
  targetProfileUrl: string;
  updatedAt: IsoDateTime;
  verification: null | Record<string, unknown>;
}

export interface DirectMessageActionResult {
  action: DirectMessageAction;
  auditEvents: AuditEvent[];
}

export interface DirectMessageBatchResult {
  actions: DirectMessageAction[];
  alreadyProcessed: DirectMessageAction[];
  selectedCount: number;
}

export interface DirectMessageAutomationPolicy {
  circuitBreakerOpen: boolean;
  circuitBreakerReason: null | string;
  dailyCap: number;
  dailySent: number;
  eligibleForAutomatic: boolean;
  enabledRuleIds: string[];
  minimumVerifiedManualSends: number;
  mode: "automatic" | "manual";
  remainingDailyCap: number;
  updatedAt: IsoDateTime;
  verifiedManualSends: number;
}

export interface UpdateDirectMessageAutomationPolicyInput {
  mode: "automatic" | "manual";
}

export type DirectMessageAutomationTask =
  | { kind: "direct_message"; actionId: string }
  | { kind: "idle"; reason: string }
  | { kind: "profile_lookup"; lookupId: string };

export interface LiveLeadMessageRule {
  id: string;
  name: string;
  version: number;
}

export interface LiveLead {
  authorId: null | string;
  authorLabel: null | string;
  authorProfileUrl?: null | string;
  createdAt: IsoDateTime;
  directMessageActions: DirectMessageAction[];
  drafts: ReplyDraft[];
  id: string;
  intentLabels: string[];
  intentScore: number;
  liveEventId: string;
  liveSessionId: string;
  lookup: null | ProfileLookup;
  matchedKeywords: string[];
  messageRule: LiveLeadMessageRule;
  observedAt: IsoDateTime;
  rationale: string;
  status: Lead["status"];
  text: null | string;
  updatedAt: IsoDateTime;
}

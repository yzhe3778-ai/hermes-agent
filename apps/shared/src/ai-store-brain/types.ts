export type StoreBrainIsoDateTime = string;
export type EntityId = string;

export interface StoreBrainCursorPage<T> {
  items: T[];
  nextCursor: null | string;
}

export interface StoreBrainCursorPagination {
  cursor?: string;
  limit: number;
}

export interface TimeRange {
  from: StoreBrainIsoDateTime;
  to: StoreBrainIsoDateTime;
  timezone: string;
}

export interface EvidenceRef {
  capturedAt: StoreBrainIsoDateTime;
  id: EntityId;
  label: string;
  source:
    | "douyin_life"
    | "public_peer_source"
    | "derived_metric"
    | "operator_input";
}

export type StoreBrainConnectionState =
  | "disconnected"
  | "connecting"
  | "connected"
  | "expired"
  | "risk_control"
  | "error";

export interface StoreBrainAccount {
  displayName: string;
  id: EntityId;
  maskedIdentity: null | string;
}

export interface StoreSummary {
  accountId: EntityId;
  city: null | string;
  id: EntityId;
  name: string;
  status: "active" | "inactive" | "unknown";
}

export interface StoreBrainCapabilitySet {
  canReadBusinessMetrics: boolean;
  canReadProducts: boolean;
  canWriteBenefits: boolean;
  canWriteDescription: boolean;
  canWriteImages: boolean;
  canWritePrice: boolean;
  canWriteTags: boolean;
  canWriteTitle: boolean;
}

export interface StoreBrainConnectionStatus {
  account: null | StoreBrainAccount;
  capabilities: StoreBrainCapabilitySet;
  connectedAt: null | StoreBrainIsoDateTime;
  lastVerifiedAt: null | StoreBrainIsoDateTime;
  selectedStore: null | StoreSummary;
  state: StoreBrainConnectionState;
  statusMessage: string;
}

export interface CookieImportSummary {
  acceptedCount: number;
  domainCount: number;
  earliestExpiryAt: null | StoreBrainIsoDateTime;
  rejectedCount: number;
  sourceFormat: "netscape" | "json";
}

export interface CookieImportPreview extends CookieImportSummary {
  importId: string;
}

export type SyncResource =
  | "account"
  | "stores"
  | "products"
  | "business_metrics";
export type SyncRunStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "partial"
  | "failed"
  | "cancelled";

export interface SyncResourceResult {
  errorCode: null | string;
  errorMessage: null | string;
  recordsRead: number;
  recordsWritten: number;
  resource: SyncResource;
  status: "pending" | "running" | "succeeded" | "failed" | "skipped";
}

export interface SyncRun {
  completedAt: null | StoreBrainIsoDateTime;
  createdAt: StoreBrainIsoDateTime;
  cursor: null | string;
  id: EntityId;
  range: TimeRange;
  resources: SyncResourceResult[];
  startedAt: null | StoreBrainIsoDateTime;
  status: SyncRunStatus;
  storeId: EntityId;
}

export interface StartSyncInput {
  range: TimeRange;
  resources?: SyncResource[];
  storeId: EntityId;
}

export type ProductLifecycleStatus =
  | "active"
  | "inactive"
  | "sold_out"
  | "reviewing"
  | "unknown";

export interface ProductContent {
  benefits: string[];
  coverImageUrl: null | string;
  description: string;
  priceFen: number;
  tags: string[];
  title: string;
}

export interface ProductMetricSnapshot {
  conversionRate: null | number;
  grossMerchandiseValueFen: null | number;
  impressions: null | number;
  orders: null | number;
  range: TimeRange;
  refunds: null | number;
  unitPriceFen: null | number;
  visitors: null | number;
}

export interface ProductSummary {
  content: ProductContent;
  freshnessAt: StoreBrainIsoDateTime;
  id: EntityId;
  metrics: ProductMetricSnapshot;
  platformDisplayedSales: null | number;
  platformProductId: string;
  status: ProductLifecycleStatus;
  storeId: EntityId;
  updatedAt: StoreBrainIsoDateTime;
}

export interface StoreBrainReadProduct {
  content: ProductContent;
  platformDisplayedSales: null | number;
  platformProductId: string;
  status: ProductLifecycleStatus;
  storeId: EntityId;
}

export interface StoreBrainReadMetric extends ProductMetricSnapshot {
  platformProductId: string;
  storeId: EntityId;
}

export type StoreBrainBusinessMetricsState =
  | "available"
  | "not_authorized"
  | "unavailable"
  | "not_requested";

export interface StoreBrainBusinessMetricsStatus {
  errorCode: null | string;
  state: StoreBrainBusinessMetricsState;
}

export interface StoreMetricSnapshot {
  grossMerchandiseValueChangeRate: null | number;
  grossMerchandiseValueFen: null | number;
  orders: null | number;
  ordersChangeRate: null | number;
  platformUpdatedLabel: null | string;
  range: TimeRange;
  refundAmountChangeRate: null | number;
  refundAmountFen: null | number;
  sourceRangeLabel:
    | "today"
    | "yesterday"
    | "last_7_days"
    | "last_30_days"
    | "this_month";
  verifiedAmountChangeRate: null | number;
  verifiedAmountFen: null | number;
  verifiedOrders: null | number;
  verifiedOrdersChangeRate: null | number;
  visitors: null | number;
}

export interface StoreBrainReadStoreMetric extends StoreMetricSnapshot {
  storeId: EntityId;
}

export interface StoreBrainReadSnapshotInput {
  range: TimeRange;
}

export interface StoreBrainReadSnapshot {
  account: StoreBrainAccount;
  businessMetricsStatus?: StoreBrainBusinessMetricsStatus;
  capturedAt: StoreBrainIsoDateTime;
  metrics: StoreBrainReadMetric[];
  products: StoreBrainReadProduct[];
  selectedStoreId: EntityId;
  storeMetrics?: StoreBrainReadStoreMetric[];
  stores: StoreSummary[];
}

export interface ProductVersion {
  capturedAt: StoreBrainIsoDateTime;
  content: ProductContent;
  fingerprint: string;
  id: EntityId;
  productId: EntityId;
}

export interface ListProductsInput extends StoreBrainCursorPagination {
  freshness?: "fresh" | "stale";
  query?: string;
  sort?: "gmv_desc" | "orders_desc" | "updated_desc" | "opportunity_desc";
  status?: ProductLifecycleStatus;
  storeId: EntityId;
}

export interface KpiValue {
  changeRate: null | number;
  completeness: "complete" | "partial" | "unavailable";
  evidenceIds: EntityId[];
  value: null | number;
}

export interface StoreOverview {
  conversionRate?: KpiValue;
  freshnessAt: StoreBrainIsoDateTime;
  grossMerchandiseValueFen: KpiValue;
  orders: KpiValue;
  range: TimeRange;
  refundAmountFen?: KpiValue;
  storeId: EntityId;
  unitPriceFen: KpiValue;
  verifiedAmountFen?: KpiValue;
  verifiedOrders?: KpiValue;
  visitors: KpiValue;
}

export type DiagnosisSeverity = "info" | "opportunity" | "warning" | "critical";
export type DiagnosisDimension =
  | "cover"
  | "title"
  | "description"
  | "tags"
  | "price"
  | "benefits"
  | "funnel";

export interface ProductDiagnosis {
  createdAt: StoreBrainIsoDateTime;
  dimension: DiagnosisDimension;
  evidence: EvidenceRef[];
  id: EntityId;
  opportunityScore: number;
  productId: EntityId;
  rationale: string;
  recommendation: string;
  severity: DiagnosisSeverity;
}

export interface PeerSample {
  capturedAt: StoreBrainIsoDateTime;
  city: null | string;
  distanceMeters: null | number;
  id: EntityId;
  priceKind: PeerPriceKind;
  priceFen: null | number;
  priceMaxFen: null | number;
  priceMinFen: null | number;
  priceUnit: PeerPriceUnit;
  qualityScore: number;
  sourceLabel: string;
  sourcePublishedAt: null | StoreBrainIsoDateTime;
  sourceUrl: string;
  storeName: string;
  summary: string;
  tags: string[];
  title: string;
}

export type PeerPriceKind = "exact" | "starting_from" | "range" | "unknown";
export type PeerPriceUnit = "package" | "per_person" | "per_hour" | "unknown";

export interface CreatePeerSampleInput {
  capturedAt: StoreBrainIsoDateTime;
  city?: string;
  distanceMeters?: number;
  priceKind?: PeerPriceKind;
  priceFen?: number;
  priceMaxFen?: number;
  priceMinFen?: number;
  priceUnit?: PeerPriceUnit;
  productId: EntityId;
  sourceLabel: string;
  sourcePublishedAt?: StoreBrainIsoDateTime;
  sourceUrl: string;
  storeName: string;
  summary: string;
  tags: string[];
  title: string;
}

export interface ListPeerSamplesInput extends StoreBrainCursorPagination {
  category?: string;
  city?: string;
  maxDistanceMeters?: number;
  maxPriceFen?: number;
  minPriceFen?: number;
  productId: EntityId;
  query?: string;
}

export interface PeerGroup {
  createdAt: StoreBrainIsoDateTime;
  id: EntityId;
  name: string;
  productId: EntityId;
  sampleIds: EntityId[];
  updatedAt: StoreBrainIsoDateTime;
}

export interface PeerComparison {
  commonTags: string[];
  createdAt: StoreBrainIsoDateTime;
  gapSummary: string[];
  id: EntityId;
  medianPeerPriceFen: null | number;
  peerGroupId: EntityId;
  productId: EntityId;
  sampleCount: number;
}

export interface SavePeerGroupInput {
  name: string;
  productId: EntityId;
  sampleIds: EntityId[];
}

export type OptimizationField =
  | "cover"
  | "title"
  | "description"
  | "tags"
  | "price"
  | "benefits";
export type OptimizationPlanStatus =
  | "draft"
  | "validating"
  | "needs_revision"
  | "ready_for_approval"
  | "pending_approval"
  | "approved"
  | "executing"
  | "executed"
  | "partially_failed"
  | "rejected"
  | "superseded";

export interface FieldChange {
  field: OptimizationField;
  proposedValue: unknown;
  rationale: string;
  sourceEvidenceIds: EntityId[];
}

export interface OptimizationBaseline {
  capturedAt: StoreBrainIsoDateTime;
  content: ProductContent;
  fingerprint: string;
  productId: EntityId;
}

export interface OptimizationPlan {
  baseline: OptimizationBaseline;
  changes: FieldChange[];
  createdAt: StoreBrainIsoDateTime;
  economics: {
    costFen: null | number;
    minMarginRate: number;
  };
  id: EntityId;
  peerGroupId: null | EntityId;
  productId: EntityId;
  strategy: OptimizationStrategy;
  status: OptimizationPlanStatus;
  updatedAt: StoreBrainIsoDateTime;
  validation: ValidationFinding[];
}

export interface OptimizationStrategy {
  expectedDirection: "decrease" | "increase" | "maintain";
  riskNote: string;
  rollbackPoint: string;
  stopCondition: string;
  suggestedExperimentDays: number;
  targetMetric: "gmv" | "orders" | "conversion_rate" | "unit_price";
}

export interface CreateOptimizationPlanInput {
  costFen?: number;
  diagnosisIds: EntityId[];
  fields: OptimizationField[];
  minMarginRate?: number;
  peerGroupId?: EntityId;
  productId: EntityId;
  strategy?: Partial<OptimizationStrategy>;
}

export interface UpdateOptimizationPlanInput {
  changes: FieldChange[];
  costFen?: null | number;
  expectedUpdatedAt: StoreBrainIsoDateTime;
  minMarginRate?: number;
  strategy?: Partial<OptimizationStrategy>;
}

export interface ValidationFinding {
  code: string;
  field: null | OptimizationField;
  message: string;
  severity: "error" | "warning" | "info";
}

export type GeneratedAssetTaskStatus =
  | "queued"
  | "submitted"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled";

export interface GeneratedAssetTask {
  completedAt: null | StoreBrainIsoDateTime;
  costFen: null | number;
  creditBalanceAfter: null | number;
  creditBalanceBefore: null | number;
  creditsConsumed: null | number;
  createdAt: StoreBrainIsoDateTime;
  id: EntityId;
  modelRef: string;
  outputAssetIds: EntityId[];
  outputs: GeneratedAssetOutput[];
  planId: EntityId;
  provider: "dreamina_cli";
  referenceAssetIds: EntityId[];
  status: GeneratedAssetTaskStatus;
  submitId: null | string;
}

export interface GeneratedAssetOutput {
  byteSize: number;
  height: null | number;
  id: EntityId;
  mimeType: "image/jpeg" | "image/png" | "image/webp";
  width: null | number;
}

export interface GeneratedAssetOutputContent {
  dataUrl: string;
  id: EntityId;
  mimeType: GeneratedAssetOutput["mimeType"];
}

export interface CreateGeneratedAssetTaskInput {
  aspectRatio: string;
  count: number;
  creditConfirmed: boolean;
  modelRef?: string;
  planId: EntityId;
  prompt: string;
  referenceAssetIds: EntityId[];
}

export interface OwnedAsset {
  byteSize: number;
  createdAt: StoreBrainIsoDateTime;
  id: EntityId;
  mimeType: "image/jpeg" | "image/png" | "image/webp";
  originalName: string;
  reviewStatus: "pending" | "approved" | "rejected";
  reviewedAt: null | StoreBrainIsoDateTime;
  sha256: string;
}

export interface ImportOwnedAssetInput {
  contentBase64: string;
  mimeType: OwnedAsset["mimeType"];
  originalName: string;
}

export type ApprovalStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "expired"
  | "consumed";

export interface Approval {
  approvedAt: null | StoreBrainIsoDateTime;
  createdAt: StoreBrainIsoDateTime;
  expiresAt: StoreBrainIsoDateTime;
  id: EntityId;
  planId: EntityId;
  reviewerNote: null | string;
  status: ApprovalStatus;
}

export interface ReviewApprovalInput {
  confirmed?: boolean;
  expectedPlanFingerprint: string;
  note?: string;
}

export interface ScheduleApprovedPlanInput {
  approvalId: EntityId;
  confirmed: boolean;
  executeAt: StoreBrainIsoDateTime;
  expectedPlanFingerprint: string;
  note?: string;
}

export interface ScheduledPlanExecution {
  approvalId: EntityId;
  completedAt: null | StoreBrainIsoDateTime;
  createdAt: StoreBrainIsoDateTime;
  errorCode: null | string;
  executeAt: StoreBrainIsoDateTime;
  executionId: null | EntityId;
  id: EntityId;
  planId: EntityId;
  status: "pending" | "executing" | "succeeded" | "failed" | "cancelled";
}

export type FieldExecutionStatus =
  | "pending"
  | "pending_review"
  | "succeeded"
  | "failed"
  | "skipped"
  | "unknown";

export interface FieldExecutionResult {
  errorCode: null | string;
  field: OptimizationField;
  status: FieldExecutionStatus;
  verifiedAt: null | StoreBrainIsoDateTime;
}

export interface PlanExecution {
  approvalId: EntityId;
  baselineFingerprint: string;
  completedAt: null | StoreBrainIsoDateTime;
  createdAt: StoreBrainIsoDateTime;
  fieldResults: FieldExecutionResult[];
  id: EntityId;
  planId: EntityId;
  rollbackOfExecutionId: null | EntityId;
  status:
    | "queued"
    | "running"
    | "succeeded"
    | "partial"
    | "failed"
    | "verification_unknown";
}

export interface StoreBrainExecutionAuthorization {
  approvalId: EntityId;
  baseline: OptimizationBaseline;
  changes: FieldChange[];
  executionId: EntityId;
  expiresAt: StoreBrainIsoDateTime;
  idempotencyKey: string;
  platformProductId: string;
  token: string;
}

export interface PreparedPlanExecution extends PlanExecution {
  authorization: StoreBrainExecutionAuthorization;
}

export interface StoreBrainPlatformExecutionResult {
  baselineFingerprint: string;
  executionId: EntityId;
  fieldResults: FieldExecutionResult[];
  idempotencyKey: string;
  postWriteContent: ProductContent | null;
  preWriteContent: ProductContent;
}

export interface VerifyExecutionInput {
  authorizationToken: string;
  result: StoreBrainPlatformExecutionResult;
}

export interface PatrolSchedule {
  cronExpression: string;
  cronJobId: null | string;
  enabled: boolean;
  id: EntityId;
  lastRunAt: null | StoreBrainIsoDateTime;
  nextRunAt: null | StoreBrainIsoDateTime;
  storeId: EntityId;
  timezone: string;
}

export interface UpdatePatrolScheduleInput {
  cronExpression: string;
  enabled: boolean;
  timezone: string;
}

export interface PatrolRun {
  completedAt: null | StoreBrainIsoDateTime;
  costFen: number;
  createdAt: StoreBrainIsoDateTime;
  diagnosesCreated: number;
  durationMs: null | number;
  errorCode: null | string;
  errorMessage: null | string;
  id: EntityId;
  modelRef: null | string;
  scheduleId: EntityId;
  steps: Array<{
    completedAt: StoreBrainIsoDateTime;
    detail: string;
    name: string;
    productId?: EntityId;
    startedAt: StoreBrainIsoDateTime;
    status: "succeeded" | "failed";
  }>;
  status: "queued" | "running" | "succeeded" | "partial" | "failed";
  traceId: null | string;
}

export interface PatrolReportPriority {
  dimension: ProductDiagnosis["dimension"];
  evidenceIds: EntityId[];
  opportunityScore: number;
  productId: EntityId;
  productTitle: string;
  recommendation: string;
  severity: ProductDiagnosis["severity"];
}

export interface PatrolReport {
  dataAsOf: StoreBrainIsoDateTime;
  generatedAt: StoreBrainIsoDateTime;
  id: EntityId;
  metricCompleteness: {
    authorizedProductCount: number;
    storeAggregateAvailable?: boolean;
    totalProductCount: number;
  };
  priorities: PatrolReportPriority[];
  range: null | TimeRange;
  runId: EntityId;
  storeId: EntityId;
  summary: {
    activeProducts: number;
    conversionRate: null | number;
    diagnosesCreated: number;
    grossMerchandiseValueFen: null | number;
    orders: null | number;
    refundAmountFen?: null | number;
    refunds: null | number;
    totalProducts: number;
    unitPriceFen: null | number;
    verifiedAmountFen?: null | number;
    verifiedOrders?: null | number;
  };
}

export interface StoreExperiment {
  baseline: Record<string, null | number>;
  baselineRange: null | TimeRange;
  createdAt: StoreBrainIsoDateTime;
  endsAt: null | StoreBrainIsoDateTime;
  id: EntityId;
  metric: "gmv" | "orders" | "conversion_rate" | "unit_price";
  planId: EntityId;
  result: null | {
    decision: "keep" | "rerun" | "rollback";
    interpretation: string;
    note: string;
    observed: Record<string, null | number>;
  };
  startsAt: StoreBrainIsoDateTime;
  status: "draft" | "running" | "completed" | "cancelled";
  strategy: {
    durationDays: number;
    profitGuardRate: number;
    stopCondition: string;
    targetDirection: "decrease" | "increase" | "maintain";
    variables: OptimizationField[];
  };
}

export interface ManualExecutionVerificationInput {
  content: ProductContent;
  platformProductId: string;
}

export interface PendingReviewVerificationInput {
  executionId: EntityId;
  platformProductId: string;
}

export interface ReviewExperimentInput {
  decision: "keep" | "rerun" | "rollback";
  note: string;
}

export interface StoreBrainAuditEvent {
  action: string;
  actorLabel: string;
  correlationId: null | string;
  createdAt: StoreBrainIsoDateTime;
  entityId: EntityId;
  entityType: string;
  id: EntityId;
  outcome: "success" | "failure" | "unknown";
  summary: string;
}

export interface ListAuditEventsInput extends StoreBrainCursorPagination {
  entityId?: EntityId;
  entityType?: string;
  outcome?: StoreBrainAuditEvent["outcome"];
  range?: TimeRange;
}

export interface StoreBrainHealth {
  connection: "ready" | "blocked" | "degraded";
  database: "ready" | "blocked" | "degraded";
  dreamina: "ready" | "blocked" | "degraded";
  overall: "ready" | "blocked" | "degraded";
  version: string;
}

export interface StoreBrainSessionBridge {
  cancelCookieImport(importId: string): Promise<boolean>;
  commitCookieImport(importId: string): Promise<StoreBrainConnectionStatus>;
  disconnect(): Promise<StoreBrainConnectionStatus>;
  executeApprovedPlan(
    authorization: StoreBrainExecutionAuthorization,
  ): Promise<StoreBrainPlatformExecutionResult>;
  verifyPendingReview(
    input: PendingReviewVerificationInput,
  ): Promise<PlanExecution>;
  openLogin(): Promise<StoreBrainConnectionStatus>;
  readSnapshot(
    input?: StoreBrainReadSnapshotInput,
  ): Promise<StoreBrainReadSnapshot>;
  scheduleApprovedPlan(
    input: ScheduleApprovedPlanInput,
  ): Promise<ScheduledPlanExecution>;
  selectCookieFile(): Promise<null | CookieImportPreview>;
  status(): Promise<StoreBrainConnectionStatus>;
  verify(): Promise<StoreBrainConnectionStatus>;
}

import type {
  Approval,
  StoreBrainAuditEvent,
  CreateGeneratedAssetTaskInput,
  CreatePeerSampleInput,
  CreateOptimizationPlanInput,
  EvidenceRef,
  StoreBrainCursorPage,
  StoreBrainCursorPagination,
  EntityId,
  GeneratedAssetOutputContent,
  GeneratedAssetTask,
  ImportOwnedAssetInput,
  ListAuditEventsInput,
  ListPeerSamplesInput,
  ListProductsInput,
  ManualExecutionVerificationInput,
  OptimizationPlan,
  OwnedAsset,
  PatrolReport,
  PatrolRun,
  PatrolSchedule,
  PeerGroup,
  PeerComparison,
  PeerSample,
  PlanExecution,
  PreparedPlanExecution,
  ProductDiagnosis,
  ProductSummary,
  ProductVersion,
  ReviewApprovalInput,
  ReviewExperimentInput,
  ScheduledPlanExecution,
  SavePeerGroupInput,
  StartSyncInput,
  StoreBrainConnectionStatus,
  StoreBrainHealth,
  StoreBrainReadSnapshot,
  StoreExperiment,
  StoreOverview,
  StoreSummary,
  SyncRun,
  TimeRange,
  UpdateOptimizationPlanInput,
  UpdatePatrolScheduleInput,
  VerifyExecutionInput,
} from "./types";

export interface StoreBrainClient {
  approveApproval(
    approvalId: EntityId,
    input: ReviewApprovalInput,
  ): Promise<Approval>;
  completeExperiment(
    experimentId: EntityId,
    input: ReviewExperimentInput,
  ): Promise<StoreExperiment>;
  createAssetTask(
    input: CreateGeneratedAssetTaskInput,
  ): Promise<GeneratedAssetTask>;
  createOptimizationPlan(
    input: CreateOptimizationPlanInput,
  ): Promise<OptimizationPlan>;
  createPeerSample(input: CreatePeerSampleInput): Promise<PeerSample>;
  createRollback(executionId: EntityId): Promise<OptimizationPlan>;
  deletePatrolSchedule(storeId: EntityId): Promise<boolean>;
  executePlan(planId: EntityId): Promise<PreparedPlanExecution>;
  getApproval(approvalId: EntityId): Promise<Approval>;
  getAssetTask(taskId: EntityId): Promise<GeneratedAssetTask>;
  getAssetOutput(
    taskId: EntityId,
    assetId: EntityId,
  ): Promise<GeneratedAssetOutputContent>;
  getConnection(): Promise<StoreBrainConnectionStatus>;
  getExecution(executionId: EntityId): Promise<PlanExecution>;
  getEvidence(evidenceId: EntityId): Promise<EvidenceRef>;
  getHealth(): Promise<StoreBrainHealth>;
  getOptimizationPlan(planId: EntityId): Promise<OptimizationPlan>;
  getPatrolReport(runId: EntityId): Promise<PatrolReport>;
  generatePeerComparison(peerGroupId: EntityId): Promise<PeerComparison>;
  getOverview(storeId: EntityId, range: TimeRange): Promise<StoreOverview>;
  getPatrolSchedule(storeId: EntityId): Promise<null | PatrolSchedule>;
  getProduct(productId: EntityId): Promise<ProductSummary>;
  getSyncRun(syncRunId: EntityId): Promise<SyncRun>;
  listApprovals(
    input: StoreBrainCursorPagination,
  ): Promise<StoreBrainCursorPage<Approval>>;
  listAuditEvents(
    input: ListAuditEventsInput,
  ): Promise<StoreBrainCursorPage<StoreBrainAuditEvent>>;
  listDiagnoses(
    productId: EntityId,
    input: StoreBrainCursorPagination,
  ): Promise<StoreBrainCursorPage<ProductDiagnosis>>;
  listExperiments(
    productId: EntityId,
    input: StoreBrainCursorPagination,
  ): Promise<StoreBrainCursorPage<StoreExperiment>>;
  importOwnedAsset(input: ImportOwnedAssetInput): Promise<OwnedAsset>;
  listOwnedAssets(
    input: StoreBrainCursorPagination,
  ): Promise<StoreBrainCursorPage<OwnedAsset>>;
  listPatrolRuns(
    scheduleId: EntityId,
    input: StoreBrainCursorPagination,
  ): Promise<StoreBrainCursorPage<PatrolRun>>;
  listPeerSamples(
    input: ListPeerSamplesInput,
  ): Promise<StoreBrainCursorPage<PeerSample>>;
  listProducts(
    input: ListProductsInput,
  ): Promise<StoreBrainCursorPage<ProductSummary>>;
  listScheduledExecutions(
    input: StoreBrainCursorPagination,
  ): Promise<StoreBrainCursorPage<ScheduledPlanExecution>>;
  listProductVersions(productId: EntityId): Promise<ProductVersion[]>;
  listStores(): Promise<StoreSummary[]>;
  ingestReadSnapshot(
    syncRunId: EntityId,
    snapshot: StoreBrainReadSnapshot,
  ): Promise<SyncRun>;
  rejectApproval(
    approvalId: EntityId,
    input: ReviewApprovalInput,
  ): Promise<Approval>;
  requestApprovalRevision(
    approvalId: EntityId,
    input: ReviewApprovalInput,
  ): Promise<Approval>;
  reviewOwnedAsset(
    assetId: EntityId,
    decision: "approve" | "reject",
  ): Promise<OwnedAsset>;
  regenerateDiagnoses(
    productId: EntityId,
  ): Promise<StoreBrainCursorPage<ProductDiagnosis>>;
  retryExecution(executionId: EntityId): Promise<OptimizationPlan>;
  requestApproval(planId: EntityId): Promise<Approval>;
  savePeerGroup(input: SavePeerGroupInput): Promise<PeerGroup>;
  selectStore(storeId: EntityId): Promise<StoreBrainConnectionStatus>;
  startExperiment(planId: EntityId): Promise<StoreExperiment>;
  startPatrol(storeId: EntityId): Promise<PatrolRun>;
  startSync(input: StartSyncInput): Promise<SyncRun>;
  updateOptimizationPlan(
    planId: EntityId,
    input: UpdateOptimizationPlanInput,
  ): Promise<OptimizationPlan>;
  updatePatrolSchedule(
    storeId: EntityId,
    input: UpdatePatrolScheduleInput,
  ): Promise<PatrolSchedule>;
  validateOptimizationPlan(planId: EntityId): Promise<OptimizationPlan>;
  verifyExecution(
    executionId: EntityId,
    input: VerifyExecutionInput,
  ): Promise<PlanExecution>;
  verifyManualExecution(
    executionId: EntityId,
    input: ManualExecutionVerificationInput,
  ): Promise<PlanExecution>;
}

import type {
  Approval,
  StoreBrainAuditEvent,
  CreateGeneratedAssetTaskInput,
  CreateOptimizationPlanInput,
  StoreBrainCursorPage,
  StoreBrainCursorPagination,
  EntityId,
  GeneratedAssetTask,
  ListAuditEventsInput,
  ListPeerSamplesInput,
  ListProductsInput,
  OptimizationPlan,
  PatrolRun,
  PatrolSchedule,
  PeerGroup,
  PeerSample,
  PlanExecution,
  ProductDiagnosis,
  ProductSummary,
  ReviewApprovalInput,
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
  UpdatePatrolScheduleInput
} from './types'

export interface StoreBrainClient {
  approveApproval(approvalId: EntityId, input: ReviewApprovalInput): Promise<Approval>
  createAssetTask(input: CreateGeneratedAssetTaskInput): Promise<GeneratedAssetTask>
  createOptimizationPlan(input: CreateOptimizationPlanInput): Promise<OptimizationPlan>
  createRollback(executionId: EntityId): Promise<OptimizationPlan>
  executePlan(planId: EntityId): Promise<PlanExecution>
  getApproval(approvalId: EntityId): Promise<Approval>
  getAssetTask(taskId: EntityId): Promise<GeneratedAssetTask>
  getConnection(): Promise<StoreBrainConnectionStatus>
  getExecution(executionId: EntityId): Promise<PlanExecution>
  getHealth(): Promise<StoreBrainHealth>
  getOptimizationPlan(planId: EntityId): Promise<OptimizationPlan>
  getOverview(storeId: EntityId, range: TimeRange): Promise<StoreOverview>
  getPatrolSchedule(storeId: EntityId): Promise<null | PatrolSchedule>
  getProduct(productId: EntityId): Promise<ProductSummary>
  getSyncRun(syncRunId: EntityId): Promise<SyncRun>
  listApprovals(input: StoreBrainCursorPagination): Promise<StoreBrainCursorPage<Approval>>
  listAuditEvents(input: ListAuditEventsInput): Promise<StoreBrainCursorPage<StoreBrainAuditEvent>>
  listDiagnoses(
    productId: EntityId,
    input: StoreBrainCursorPagination
  ): Promise<StoreBrainCursorPage<ProductDiagnosis>>
  listExperiments(
    productId: EntityId,
    input: StoreBrainCursorPagination
  ): Promise<StoreBrainCursorPage<StoreExperiment>>
  listPatrolRuns(
    scheduleId: EntityId,
    input: StoreBrainCursorPagination
  ): Promise<StoreBrainCursorPage<PatrolRun>>
  listPeerSamples(input: ListPeerSamplesInput): Promise<StoreBrainCursorPage<PeerSample>>
  listProducts(input: ListProductsInput): Promise<StoreBrainCursorPage<ProductSummary>>
  listStores(): Promise<StoreSummary[]>
  ingestReadSnapshot(syncRunId: EntityId, snapshot: StoreBrainReadSnapshot): Promise<SyncRun>
  rejectApproval(approvalId: EntityId, input: ReviewApprovalInput): Promise<Approval>
  requestApproval(planId: EntityId): Promise<Approval>
  savePeerGroup(input: SavePeerGroupInput): Promise<PeerGroup>
  selectStore(storeId: EntityId): Promise<StoreBrainConnectionStatus>
  startExperiment(planId: EntityId): Promise<StoreExperiment>
  startPatrol(storeId: EntityId): Promise<PatrolRun>
  startSync(input: StartSyncInput): Promise<SyncRun>
  updateOptimizationPlan(
    planId: EntityId,
    input: UpdateOptimizationPlanInput
  ): Promise<OptimizationPlan>
  updatePatrolSchedule(storeId: EntityId, input: UpdatePatrolScheduleInput): Promise<PatrolSchedule>
  validateOptimizationPlan(planId: EntityId): Promise<OptimizationPlan>
  verifyExecution(executionId: EntityId): Promise<PlanExecution>
}

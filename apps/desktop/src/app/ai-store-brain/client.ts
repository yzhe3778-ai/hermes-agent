import {
  type Approval,
  type CreateGeneratedAssetTaskInput,
  type CreateOptimizationPlanInput,
  type CreatePeerSampleInput,
  type EntityId,
  type EvidenceRef,
  type GeneratedAssetOutputContent,
  type GeneratedAssetTask,
  type ImportOwnedAssetInput,
  isStoreBrainErrorCode,
  type ListAuditEventsInput,
  type ListPeerSamplesInput,
  type ListProductsInput,
  type ManualExecutionVerificationInput,
  type OptimizationPlan,
  type OwnedAsset,
  type PatrolReport,
  type PatrolRun,
  type PatrolSchedule,
  type PeerComparison,
  type PeerGroup,
  type PeerSample,
  type PlanExecution,
  type PreparedPlanExecution,
  type ProductDiagnosis,
  type ProductSummary,
  type ProductVersion,
  type ReviewApprovalInput,
  type ReviewExperimentInput,
  type SavePeerGroupInput,
  type ScheduledPlanExecution,
  type StartSyncInput,
  StoreBrainApiError,
  type StoreBrainAuditEvent,
  type StoreBrainClient,
  type StoreBrainConnectionStatus,
  type StoreBrainCursorPage,
  type StoreBrainErrorPayload,
  type StoreBrainHealth,
  type StoreBrainReadSnapshot,
  type StoreExperiment,
  type StoreOverview,
  type StoreSummary,
  type SyncRun,
  type TimeRange,
  type UpdateOptimizationPlanInput,
  type UpdatePatrolScheduleInput,
  type VerifyExecutionInput
} from '@hermes/shared'

import { AI_STORE_BRAIN_PROFILE_ID } from './profile'

const API_PREFIX = '/api/plugins/ai-store-brain'

type QueryValue = boolean | number | string | null | undefined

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

function structuredError(value: unknown): { payload: StoreBrainErrorPayload; status: number } | null {
  if (!value || typeof value !== 'object') {
    return null
  }

  const candidate = value as Record<string, unknown>

  if (!isStoreBrainErrorCode(candidate.code)) {
    return null
  }

  return {
    payload: {
      code: candidate.code,
      correlationId: typeof candidate.correlationId === 'string' ? candidate.correlationId.slice(0, 200) : null,
      message:
        typeof candidate.message === 'string' && candidate.message.length <= 2_000
          ? candidate.message
          : 'AI 店脑请求失败。',
      retryable: candidate.retryable === true
    },
    status: typeof candidate.status === 'number' ? candidate.status : 0
  }
}

function normalizeApiError(error: unknown): StoreBrainApiError {
  if (error instanceof StoreBrainApiError) {
    return error
  }

  const direct = structuredError(error)

  if (direct) {
    return new StoreBrainApiError(direct.payload, direct.status)
  }

  const rawMessage = error instanceof Error ? error.message : ''
  const match = rawMessage.match(/^(\d{3}):\s*([\s\S]*)$/)
  const status = match ? Number(match[1]) : 0

  if (match) {
    try {
      const parsed = structuredError(JSON.parse(match[2]))

      if (parsed) {
        return new StoreBrainApiError(parsed.payload, status || parsed.status)
      }
    } catch {
      // Do not echo an unstructured upstream body; it could contain page data.
    }
  }

  return new StoreBrainApiError(
    {
      code: 'AGENT_UNAVAILABLE',
      correlationId: null,
      message: status ? `AI 店脑服务请求失败（HTTP ${status}）。` : 'Hermes Desktop 无法连接 AI 店脑服务。',
      retryable: status === 0 || status >= 500
    },
    status
  )
}

export type StoreBrainM0Client = Pick<
  StoreBrainClient,
  | 'getConnection'
  | 'getEvidence'
  | 'getHealth'
  | 'getOverview'
  | 'getPatrolReport'
  | 'getProduct'
  | 'getSyncRun'
  | 'ingestReadSnapshot'
  | 'listProducts'
  | 'listPeerSamples'
  | 'listDiagnoses'
  | 'listProductVersions'
  | 'listStores'
  | 'selectStore'
  | 'startSync'
  | 'regenerateDiagnoses'
  | 'createPeerSample'
  | 'createAssetTask'
  | 'createOptimizationPlan'
  | 'createRollback'
  | 'executePlan'
  | 'completeExperiment'
  | 'deletePatrolSchedule'
  | 'generatePeerComparison'
  | 'getAssetOutput'
  | 'getAssetTask'
  | 'getOptimizationPlan'
  | 'importOwnedAsset'
  | 'getApproval'
  | 'getExecution'
  | 'listApprovals'
  | 'listAuditEvents'
  | 'listExperiments'
  | 'listOwnedAssets'
  | 'listPatrolRuns'
  | 'listScheduledExecutions'
  | 'approveApproval'
  | 'rejectApproval'
  | 'requestApprovalRevision'
  | 'reviewOwnedAsset'
  | 'retryExecution'
  | 'requestApproval'
  | 'getPatrolSchedule'
  | 'startExperiment'
  | 'startPatrol'
  | 'savePeerGroup'
  | 'updateOptimizationPlan'
  | 'validateOptimizationPlan'
  | 'verifyExecution'
  | 'verifyManualExecution'
  | 'updatePatrolSchedule'
>

export class DesktopStoreBrainClient implements StoreBrainM0Client {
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
        profile: AI_STORE_BRAIN_PROFILE_ID
      })
    } catch (error) {
      throw normalizeApiError(error)
    }
  }

  getHealth(): Promise<StoreBrainHealth> {
    return this.request('/health')
  }

  getConnection(): Promise<StoreBrainConnectionStatus> {
    return this.request('/connection')
  }

  listStores(): Promise<StoreSummary[]> {
    return this.request('/stores')
  }

  selectStore(storeId: EntityId): Promise<StoreBrainConnectionStatus> {
    return this.request(`/stores/${resourceId(storeId)}/select`, 'PUT')
  }

  startSync(input: StartSyncInput): Promise<SyncRun> {
    return this.request('/sync-runs', 'POST', input)
  }

  ingestReadSnapshot(syncRunId: EntityId, snapshot: StoreBrainReadSnapshot): Promise<SyncRun> {
    return this.request(`/sync-runs/${resourceId(syncRunId)}/ingest`, 'POST', snapshot)
  }

  getSyncRun(syncRunId: EntityId): Promise<SyncRun> {
    return this.request(`/sync-runs/${resourceId(syncRunId)}`)
  }

  listProducts(input: ListProductsInput): Promise<StoreBrainCursorPage<ProductSummary>> {
    return this.request(
      withQuery('/products', {
        cursor: input.cursor,
        limit: input.limit,
        query: input.query,
        status: input.status,
        storeId: input.storeId
      })
    )
  }

  getProduct(productId: EntityId): Promise<ProductSummary> {
    return this.request(`/products/${resourceId(productId)}`)
  }

  listProductVersions(productId: EntityId): Promise<ProductVersion[]> {
    return this.request(`/products/${resourceId(productId)}/versions`)
  }

  listDiagnoses(
    productId: EntityId,
    input: { cursor?: string; limit: number }
  ): Promise<StoreBrainCursorPage<ProductDiagnosis>> {
    return this.request(
      withQuery(`/products/${resourceId(productId)}/diagnosis`, {
        cursor: input.cursor,
        limit: input.limit
      })
    )
  }

  regenerateDiagnoses(productId: EntityId): Promise<StoreBrainCursorPage<ProductDiagnosis>> {
    return this.request(`/products/${resourceId(productId)}/diagnoses`, 'POST')
  }

  getEvidence(evidenceId: EntityId): Promise<EvidenceRef> {
    return this.request(`/evidence/${resourceId(evidenceId)}`)
  }

  createPeerSample(input: CreatePeerSampleInput): Promise<PeerSample> {
    return this.request('/peer-samples', 'POST', input)
  }

  listPeerSamples(input: ListPeerSamplesInput): Promise<StoreBrainCursorPage<PeerSample>> {
    return this.request(
      withQuery('/peer-samples', {
        city: input.city,
        cursor: input.cursor,
        limit: input.limit,
        maxDistanceMeters: input.maxDistanceMeters,
        maxPriceFen: input.maxPriceFen,
        minPriceFen: input.minPriceFen,
        productId: input.productId,
        query: input.query
      })
    )
  }

  savePeerGroup(input: SavePeerGroupInput): Promise<PeerGroup> {
    return this.request('/peer-groups', 'POST', input)
  }

  generatePeerComparison(peerGroupId: EntityId): Promise<PeerComparison> {
    return this.request('/analysis/generate', 'POST', { peerGroupId })
  }

  createOptimizationPlan(input: CreateOptimizationPlanInput): Promise<OptimizationPlan> {
    return this.request('/plans', 'POST', input)
  }

  getOptimizationPlan(planId: EntityId): Promise<OptimizationPlan> {
    return this.request(`/plans/${resourceId(planId)}`)
  }

  updateOptimizationPlan(planId: EntityId, input: UpdateOptimizationPlanInput): Promise<OptimizationPlan> {
    return this.request(`/plans/${resourceId(planId)}`, 'PATCH', input)
  }

  validateOptimizationPlan(planId: EntityId): Promise<OptimizationPlan> {
    return this.request(`/plans/${resourceId(planId)}/validate`, 'POST')
  }

  createAssetTask(input: CreateGeneratedAssetTaskInput): Promise<GeneratedAssetTask> {
    return this.request('/assets/dreamina', 'POST', input)
  }

  getAssetTask(taskId: EntityId): Promise<GeneratedAssetTask> {
    return this.request(`/assets/dreamina/${resourceId(taskId)}`)
  }

  getAssetOutput(taskId: EntityId, assetId: EntityId): Promise<GeneratedAssetOutputContent> {
    return this.request(`/assets/dreamina/${resourceId(taskId)}/outputs/${resourceId(assetId)}`)
  }

  importOwnedAsset(input: ImportOwnedAssetInput): Promise<OwnedAsset> {
    return this.request('/assets/owned', 'POST', input)
  }

  listOwnedAssets(input: { cursor?: string; limit: number }): Promise<StoreBrainCursorPage<OwnedAsset>> {
    return this.request(withQuery('/assets/owned', { cursor: input.cursor, limit: input.limit }))
  }

  reviewOwnedAsset(assetId: EntityId, decision: 'approve' | 'reject'): Promise<OwnedAsset> {
    return this.request(`/assets/owned/${resourceId(assetId)}/decision`, 'POST', { decision })
  }

  requestApproval(planId: EntityId): Promise<Approval> {
    return this.request(`/plans/${resourceId(planId)}/submit`, 'POST')
  }

  listApprovals(input: { cursor?: string; limit: number }): Promise<StoreBrainCursorPage<Approval>> {
    return this.request(withQuery('/approvals', { cursor: input.cursor, limit: input.limit }))
  }

  listScheduledExecutions(input: {
    cursor?: string
    limit: number
  }): Promise<StoreBrainCursorPage<ScheduledPlanExecution>> {
    return this.request(withQuery('/scheduled-executions', { cursor: input.cursor, limit: input.limit }))
  }

  getApproval(approvalId: EntityId): Promise<Approval> {
    return this.request(`/approvals/${resourceId(approvalId)}`)
  }

  approveApproval(approvalId: EntityId, input: ReviewApprovalInput): Promise<Approval> {
    return this.request(`/approvals/${resourceId(approvalId)}/decision`, 'POST', { ...input, decision: 'approve' })
  }

  rejectApproval(approvalId: EntityId, input: ReviewApprovalInput): Promise<Approval> {
    return this.request(`/approvals/${resourceId(approvalId)}/decision`, 'POST', { ...input, decision: 'reject' })
  }

  requestApprovalRevision(approvalId: EntityId, input: ReviewApprovalInput): Promise<Approval> {
    return this.request(`/approvals/${resourceId(approvalId)}/decision`, 'POST', {
      ...input,
      decision: 'request_revision'
    })
  }

  executePlan(planId: EntityId): Promise<PreparedPlanExecution> {
    return this.request('/executions', 'POST', { planId })
  }

  getExecution(executionId: EntityId): Promise<PlanExecution> {
    return this.request(`/executions/${resourceId(executionId)}`)
  }

  verifyExecution(executionId: EntityId, input: VerifyExecutionInput): Promise<PlanExecution> {
    return this.request(`/executions/${resourceId(executionId)}/verify`, 'POST', input)
  }

  createRollback(executionId: EntityId): Promise<OptimizationPlan> {
    return this.request(`/executions/${resourceId(executionId)}/rollback`, 'POST')
  }

  retryExecution(executionId: EntityId): Promise<OptimizationPlan> {
    return this.request(`/executions/${resourceId(executionId)}/retry`, 'POST')
  }

  verifyManualExecution(executionId: EntityId, input: ManualExecutionVerificationInput): Promise<PlanExecution> {
    return this.request(`/executions/${resourceId(executionId)}/manual-verify`, 'POST', input)
  }

  getPatrolSchedule(storeId: EntityId): Promise<null | PatrolSchedule> {
    return this.request(`/schedules/${resourceId(storeId)}`)
  }

  updatePatrolSchedule(storeId: EntityId, input: UpdatePatrolScheduleInput): Promise<PatrolSchedule> {
    return this.request(`/schedules/${resourceId(storeId)}`, 'PUT', input)
  }

  deletePatrolSchedule(storeId: EntityId): Promise<boolean> {
    return this.request(`/schedules/${resourceId(storeId)}`, 'DELETE')
  }

  startPatrol(storeId: EntityId): Promise<PatrolRun> {
    return this.request('/runs', 'POST', { storeId })
  }

  listPatrolRuns(
    scheduleId: EntityId,
    input: { cursor?: string; limit: number }
  ): Promise<StoreBrainCursorPage<PatrolRun>> {
    return this.request(withQuery('/runs', { cursor: input.cursor, limit: input.limit, scheduleId }))
  }

  getPatrolReport(runId: EntityId): Promise<PatrolReport> {
    return this.request(`/reports/${resourceId(runId)}`)
  }

  startExperiment(planId: EntityId): Promise<StoreExperiment> {
    return this.request('/experiments', 'POST', { planId })
  }

  completeExperiment(experimentId: EntityId, input: ReviewExperimentInput): Promise<StoreExperiment> {
    return this.request(`/experiments/${resourceId(experimentId)}/complete`, 'POST', input)
  }

  listExperiments(
    productId: EntityId,
    input: { cursor?: string; limit: number }
  ): Promise<StoreBrainCursorPage<StoreExperiment>> {
    return this.request(withQuery('/experiments', { cursor: input.cursor, limit: input.limit, productId }))
  }

  listAuditEvents(input: ListAuditEventsInput): Promise<StoreBrainCursorPage<StoreBrainAuditEvent>> {
    return this.request(
      withQuery('/audit-events', {
        cursor: input.cursor,
        entityId: input.entityId,
        entityType: input.entityType,
        limit: input.limit,
        outcome: input.outcome
      })
    )
  }

  getOverview(storeId: EntityId, range: TimeRange): Promise<StoreOverview> {
    return this.request(
      withQuery('/overview', {
        from: range.from,
        storeId,
        timezone: range.timezone,
        to: range.to
      })
    )
  }
}

export const storeBrainClient = new DesktopStoreBrainClient()

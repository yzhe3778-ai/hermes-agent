import {
  type EntityId,
  isStoreBrainErrorCode,
  type ListProductsInput,
  type ProductSummary,
  type StartSyncInput,
  StoreBrainApiError,
  type StoreBrainClient,
  type StoreBrainConnectionStatus,
  type StoreBrainCursorPage,
  type StoreBrainErrorPayload,
  type StoreBrainHealth,
  type StoreBrainReadSnapshot,
  type StoreOverview,
  type StoreSummary,
  type SyncRun,
  type TimeRange
} from '@hermes/shared'

const API_PREFIX = '/api/plugins/ai-store-brain'
export const AI_STORE_BRAIN_PROFILE_ID = 'ai-store-brain'

type QueryValue = boolean | number | string | null | undefined

function resourceId(value: string): string {
  return encodeURIComponent(value)
}

function withQuery(path: string, values: Record<string, QueryValue>): string {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== '') query.set(key, String(value))
  }
  const suffix = query.toString()
  return `${path}${suffix ? `?${suffix}` : ''}`
}

function structuredError(value: unknown): { payload: StoreBrainErrorPayload; status: number } | null {
  if (!value || typeof value !== 'object') return null
  const candidate = value as Record<string, unknown>
  if (!isStoreBrainErrorCode(candidate.code)) return null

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
  if (error instanceof StoreBrainApiError) return error

  const direct = structuredError(error)
  if (direct) return new StoreBrainApiError(direct.payload, direct.status)

  const rawMessage = error instanceof Error ? error.message : ''
  const match = rawMessage.match(/^(\d{3}):\s*([\s\S]*)$/)
  const status = match ? Number(match[1]) : 0
  if (match) {
    try {
      const parsed = structuredError(JSON.parse(match[2]))
      if (parsed) return new StoreBrainApiError(parsed.payload, status || parsed.status)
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
  | 'getHealth'
  | 'getOverview'
  | 'getProduct'
  | 'getSyncRun'
  | 'ingestReadSnapshot'
  | 'listProducts'
  | 'listStores'
  | 'selectStore'
  | 'startSync'
>

export class DesktopStoreBrainClient implements StoreBrainM0Client {
  private async request<T>(path: string, method?: string, body?: unknown): Promise<T> {
    const bridge = window.hermesDesktop
    if (!bridge?.api) throw normalizeApiError(new Error('Hermes Desktop bridge unavailable'))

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

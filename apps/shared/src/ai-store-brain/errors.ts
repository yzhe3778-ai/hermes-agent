export const STORE_BRAIN_ERROR_CODES = [
  'ACCOUNT_MISMATCH',
  'AGENT_UNAVAILABLE',
  'APPROVAL_EXPIRED',
  'APPROVAL_REQUIRED',
  'BASELINE_CONFLICT',
  'CAPABILITY_NOT_ALLOWED',
  'COOKIE_IMPORT_CANCELLED',
  'COOKIE_FILE_INVALID',
  'COOKIE_SCOPE_INVALID',
  'DATA_NOT_AUTHORIZED',
  'DATA_STALE',
  'DREAMINA_CAPABILITY_UNAVAILABLE',
  'DREAMINA_SUBMISSION_FAILED',
  'EXECUTION_ALREADY_STARTED',
  'EXECUTION_NOT_AUTHORIZED',
  'EXECUTION_VERIFICATION_UNKNOWN',
  'INVALID_REQUEST',
  'INVALID_STATE_TRANSITION',
  'NOT_FOUND',
  'PARTIAL_SYNC',
  'PLATFORM_PAGE_CHANGED',
  'PLATFORM_REVIEW_REQUIRED',
  'PLATFORM_READ_FAILED',
  'PLATFORM_WRITE_FAILED',
  'RISK_CONTROL_DETECTED',
  'SESSION_DISCONNECTED',
  'SESSION_EXPIRED',
  'STORE_NOT_SELECTED',
  'SYNC_ALREADY_RUNNING',
  'SYNC_FAILED',
  'VALIDATION_FAILED'
] as const

export type StoreBrainErrorCode = (typeof STORE_BRAIN_ERROR_CODES)[number]

const STORE_BRAIN_ERROR_CODE_SET: ReadonlySet<string> = new Set(STORE_BRAIN_ERROR_CODES)

export function isStoreBrainErrorCode(value: unknown): value is StoreBrainErrorCode {
  return typeof value === 'string' && STORE_BRAIN_ERROR_CODE_SET.has(value)
}

export interface StoreBrainErrorPayload {
  code: StoreBrainErrorCode
  correlationId: null | string
  message: string
  retryable: boolean
}

export class StoreBrainApiError extends Error {
  readonly code: StoreBrainErrorCode
  readonly correlationId: null | string
  readonly retryable: boolean
  readonly status: number

  constructor(payload: StoreBrainErrorPayload, status: number) {
    super(payload.message)
    this.name = 'StoreBrainApiError'
    this.code = payload.code
    this.correlationId = payload.correlationId
    this.retryable = payload.retryable
    this.status = status
  }
}

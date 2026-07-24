export const DOUYIN_LEAD_ERROR_CODES = [
  "ACTION_ALREADY_DISPATCHED",
  "ANALYSIS_FAILED",
  "ANALYSIS_INCOMPLETE",
  "ANALYSIS_VERSION_MISMATCH",
  "EXPORT_EMPTY",
  "EXPORT_COUNT_MISMATCH",
  "EXPORT_PATH_UNAVAILABLE",
  "EXPORT_FAILED",
  "BENCHMARK_UNSUPPORTED",
  "BENCHMARK_NOT_PUBLIC",
  "COMPARISON_NOT_ELIGIBLE",
  "AGENT_UNAVAILABLE",
  "APPROVAL_REQUIRED",
  "APPROVAL_EXPIRED",
  "COLLECTOR_EMPTY_RESULT",
  "COLLECTOR_MALFORMED_RESPONSE",
  "COLLECTOR_BROWSER_BUSY",
  "COLLECTOR_BROWSER_UNAVAILABLE",
  "COLLECTOR_PROFILE_NOT_ISOLATED",
  "COLLECTOR_RECOVERY_REQUIRED",
  "COLLECTOR_TIMEOUT",
  "COLLECTOR_UNAVAILABLE",
  "COLLECTOR_VERSION_MISMATCH",
  "INVALID_REQUEST",
  "INVALID_STATE_TRANSITION",
  "KNOWLEDGE_NOT_READY",
  "LICENSE_NOT_AUTHORIZED",
  "LIVE_ROOM_NOT_READY",
  "NOT_FOUND",
  "OPERATOR_BROWSER_UNAVAILABLE",
  "RISK_CONTROL_DETECTED",
  "SIDECAR_BUSY",
  "SIDECAR_MANAGED_ORIGIN_REQUIRED",
  "SIDECAR_NOT_OWNED",
  "SIDECAR_PORT_IN_USE",
  "SIDECAR_RUNTIME_MISSING",
  "SIDECAR_START_FAILED",
  "SIDECAR_START_TIMEOUT",
  "TARGET_CHANGED",
  "VERIFICATION_UNKNOWN",
] as const;

export type DouyinLeadErrorCode = (typeof DOUYIN_LEAD_ERROR_CODES)[number];

const ERROR_CODE_SET: ReadonlySet<string> = new Set(DOUYIN_LEAD_ERROR_CODES);

export function isDouyinLeadErrorCode(
  value: unknown,
): value is DouyinLeadErrorCode {
  return typeof value === "string" && ERROR_CODE_SET.has(value);
}

export interface DouyinLeadErrorPayload {
  code: DouyinLeadErrorCode;
  message: string;
  retryable: boolean;
}

export class DouyinLeadApiError extends Error {
  readonly code: DouyinLeadErrorCode;
  readonly retryable: boolean;
  readonly status: number;

  constructor(payload: DouyinLeadErrorPayload, status: number) {
    super(payload.message);
    this.name = "DouyinLeadApiError";
    this.code = payload.code;
    this.retryable = payload.retryable;
    this.status = status;
  }
}

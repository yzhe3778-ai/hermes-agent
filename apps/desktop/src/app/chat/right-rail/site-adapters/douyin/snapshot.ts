import { DOUYIN_ADAPTER_VERSION } from './types'

export const DOUYIN_SNAPSHOT_EXTRA_SELECTORS = [
  '[class*="send-btn"]',
  '[class*="send-button"]',
  '[class*="submit-btn"]',
  '[class*="submit-button"]'
] as const

export const DOUYIN_SEND_CONTROL_PATTERN_SOURCE = '(^|[\\s_-])(send|submit)[_-](btn|button)(?=$|[\\s_-])'

export function douyinAdapterMarker(): string {
  return `const HERMES_DOUYIN_ADAPTER_VERSION = ${JSON.stringify(DOUYIN_ADAPTER_VERSION)}`
}

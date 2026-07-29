export const DOUYIN_ADAPTER_VERSION = 'douyin-live-v1'
export const DOUYIN_EVENT_TIME_BUCKET_MS = 30_000

export const DOUYIN_LIVE_CONTAINER_SELECTORS = [
  '.webcast-chatroom___list',
  '[data-e2e="live-chat-list"]',
  '[data-e2e="live-chatroom"]',
  '[data-e2e="live-room-chat-list"]',
  '[aria-label*="公屏"]'
] as const

export const DOUYIN_LIVE_EVENT_SELECTORS = [
  '.webcast-chatroom___item',
  '[data-e2e="live-chat-message"]',
  '[data-e2e="live-chat-item"]',
  '[data-e2e="live-comment-item"]',
  '[data-e2e="live-enter-item"]',
  '[data-e2e="live-follow-item"]',
  '[data-e2e="live-gift-item"]',
  '[data-e2e="live-system-item"]',
  '[data-message-id]'
] as const

export const DOUYIN_LIVE_USER_SELECTORS = [
  '[data-e2e="live-chat-user-name"]',
  '[data-e2e="live-user-name"]',
  '[data-e2e="message-user-name"]'
] as const

export const DOUYIN_LIVE_TEXT_SELECTORS = [
  '.webcast-chatroom___content-with-emoji-text',
  '[data-e2e="live-chat-message-text"]',
  '[data-e2e="live-comment-text"]',
  '[data-e2e="message-text"]'
] as const

export type DouyinLiveEventKind = 'comment' | 'enter' | 'follow' | 'gift' | 'system' | 'unknown'

export interface DouyinLiveEvent {
  adapterVersion: string
  eventId: string
  kind: DouyinLiveEventKind
  observedAt: number
  replyable: boolean
  sequence: number
  text: string
  userName: string
  authorId?: string
  authorProfileUrl?: string
  sourceId?: string
}

export interface DouyinReplyTargetFingerprint {
  text: string
  authorId?: string
  sourceId?: string
  userName?: string
}

export interface DouyinReplyTargetCandidate {
  authorId: string
  element: Element
  sourceId: string
  text: string
  userName: string
}

export type DouyinReplyTargetResult =
  | { candidate: DouyinReplyTargetCandidate; ok: true }
  | { error: 'ambiguous' | 'changed' | 'not-found'; ok: false }

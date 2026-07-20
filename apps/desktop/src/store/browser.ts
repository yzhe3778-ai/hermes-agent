import { atom, computed } from 'nanostores'

import {
  type DouyinReplyOperationRequest,
  parseDouyinReplyOperationRequest
} from '@/app/chat/right-rail/site-adapters/douyin/reply-target'
import { Codecs, persistentAtom } from '@/lib/persisted'

import { PREVIEW_PANE_ID, RIGHT_RAIL_BROWSER_TAB_ID, selectRightRailTab } from './layout'
import { setPaneOpen } from './panes'
import { $activeSessionId, $selectedStoredSessionId } from './session'

export interface BrowserSessionState {
  partitionScope: BrowserPartitionScope
  title?: string
  updatedAt: number
  url: string
}

export type BrowserPartitionScope = 'gmail' | 'profile'

type StoredBrowserSessionState = Omit<BrowserSessionState, 'partitionScope'> & {
  partitionScope?: BrowserPartitionScope
}

export type BrowserDriveAction = 'act' | 'goBack' | 'goForward' | 'navigate' | 'open' | 'reload' | 'snapshot' | 'watch'

export type BrowserDomActionKind =
  | 'click'
  | 'douyinReply'
  | 'press'
  | 'scroll'
  | 'select'
  | 'setValue'
  | 'type'
  | 'upload'

export interface BrowserElementFingerprint {
  ariaLabel?: string
  hermesRef?: string
  href?: string
  id?: string
  name?: string
  placeholder?: string
  role?: string
  tag?: string
  text?: string
  type?: string
}

export interface BrowserDomActionPayload {
  actionId?: string
  amount?: number
  direction?: 'down' | 'left' | 'right' | 'up'
  expectedUrl?: string
  index?: number
  key?: string
  kind: BrowserDomActionKind
  reply?: DouyinReplyOperationRequest
  selector?: string
  snapshotVersion?: string
  target?: BrowserElementFingerprint
  text?: string
  upload?: BrowserUploadMetadata
  value?: string
}

export interface BrowserUploadMetadata {
  mime: string
  name: string
  size: number
}

export interface BrowserDrivePayload {
  action: BrowserDriveAction
  domAction?: BrowserDomActionPayload
  requestId?: string
  sessionId?: string
  title?: string
  url?: string
  watch?: {
    live: 'poll' | 'start' | 'stop'
    maxEvents?: number
  }
}

export interface BrowserDriveCommand extends BrowserDrivePayload {
  id: number
  sessionId: string
}

type BrowserSessionRegistry = Record<string, BrowserSessionState>

const STORAGE_KEY = 'hermes.desktop.browserRail.v1'
const DEFAULT_BROWSER_URL = 'about:blank'
const DRAFT_BROWSER_SESSION_ID = 'draft'
export const DOUYIN_OPERATOR_HOME_URL = 'https://www.douyin.com/'

const DOUYIN_OPERATOR_HOSTS = new Set(['douyin.com', 'live.douyin.com', 'v.douyin.com', 'www.douyin.com'])

const BROWSER_DRIVE_ACTIONS = new Set<BrowserDriveAction>([
  'act',
  'goBack',
  'goForward',
  'navigate',
  'open',
  'reload',
  'snapshot',
  'watch'
])

const BROWSER_DOM_ACTION_KINDS = new Set<BrowserDomActionKind>([
  'click',
  'douyinReply',
  'press',
  'scroll',
  'select',
  'setValue',
  'type',
  'upload'
])

const DRIVE_KEYS = new Set(['action', 'domAction', 'requestId', 'sessionId', 'title', 'url', 'watch'])

const DOM_ACTION_KEYS = new Set([
  'actionId',
  'amount',
  'direction',
  'expectedUrl',
  'index',
  'key',
  'kind',
  'reply',
  'selector',
  'snapshotVersion',
  'target',
  'text',
  'upload',
  'value'
])

const FINGERPRINT_KEYS = new Set([
  'ariaLabel',
  'hermesRef',
  'href',
  'id',
  'name',
  'placeholder',
  'role',
  'tag',
  'text',
  'type'
])

const UPLOAD_KEYS = new Set(['mime', 'name', 'size'])
const WATCH_KEYS = new Set(['live', 'maxEvents'])

function plainRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

function hasOnlyKeys(record: Record<string, unknown>, allowed: Set<string>): boolean {
  return Object.keys(record).every(key => allowed.has(key))
}

function optionalString(record: Record<string, unknown>, key: string): string | undefined | null {
  const value = record[key]

  return value === undefined ? undefined : typeof value === 'string' ? value : null
}

function parseBrowserElementFingerprint(value: unknown): BrowserElementFingerprint | null {
  const record = plainRecord(value)

  if (!record || !hasOnlyKeys(record, FINGERPRINT_KEYS)) {
    return null
  }

  const fingerprint: BrowserElementFingerprint = {}

  for (const key of FINGERPRINT_KEYS) {
    const parsed = optionalString(record, key)

    if (parsed === null) {
      return null
    }

    if (parsed) {
      fingerprint[key as keyof BrowserElementFingerprint] = parsed
    }
  }

  return Object.keys(fingerprint).length ? fingerprint : null
}

function parseBrowserUploadMetadata(value: unknown): BrowserUploadMetadata | null {
  const record = plainRecord(value)

  if (!record || !hasOnlyKeys(record, UPLOAD_KEYS)) {
    return null
  }

  if (
    typeof record.name !== 'string' ||
    !record.name ||
    typeof record.mime !== 'string' ||
    !record.mime ||
    typeof record.size !== 'number' ||
    !Number.isSafeInteger(record.size) ||
    record.size < 0
  ) {
    return null
  }

  return { mime: record.mime, name: record.name, size: record.size }
}

export function parseBrowserDomAction(value: unknown): BrowserDomActionPayload | null {
  const record = plainRecord(value)

  if (
    !record ||
    !hasOnlyKeys(record, DOM_ACTION_KEYS) ||
    !BROWSER_DOM_ACTION_KINDS.has(record.kind as BrowserDomActionKind)
  ) {
    return null
  }

  const action: BrowserDomActionPayload = { kind: record.kind as BrowserDomActionKind }

  for (const key of ['actionId', 'expectedUrl', 'key', 'selector', 'snapshotVersion', 'text', 'value'] as const) {
    const parsed = optionalString(record, key)

    if (parsed === null) {
      return null
    }

    if (parsed !== undefined) {
      action[key] = parsed
    }
  }

  if (record.amount !== undefined) {
    if (typeof record.amount !== 'number' || !Number.isFinite(record.amount)) {
      return null
    }

    action.amount = record.amount
  }

  if (record.index !== undefined) {
    if (typeof record.index !== 'number' || !Number.isSafeInteger(record.index) || record.index < 0) {
      return null
    }

    action.index = record.index
  }

  if (record.direction !== undefined) {
    if (!['down', 'left', 'right', 'up'].includes(String(record.direction))) {
      return null
    }

    action.direction = record.direction as BrowserDomActionPayload['direction']
  }

  if (record.target !== undefined) {
    const target = parseBrowserElementFingerprint(record.target)

    if (!target) {
      return null
    }

    action.target = target
  }

  if (record.upload !== undefined) {
    const upload = parseBrowserUploadMetadata(record.upload)

    if (!upload) {
      return null
    }

    action.upload = upload
  }

  if (action.kind === 'upload' && !action.upload) {
    return null
  }

  if (record.reply !== undefined) {
    const reply = parseDouyinReplyOperationRequest(record.reply)

    if (!reply || action.kind !== 'douyinReply') {
      return null
    }

    action.reply = reply

    if (!action.actionId || action.actionId !== reply.actionId) {
      return null
    }
  } else if (action.kind === 'douyinReply') {
    return null
  }

  if (action.kind === 'douyinReply' && Object.keys(record).some(key => !['actionId', 'kind', 'reply'].includes(key))) {
    return null
  }

  return action
}

function parseBrowserWatch(value: unknown): BrowserDrivePayload['watch'] | null {
  const record = plainRecord(value)

  if (!record || !hasOnlyKeys(record, WATCH_KEYS) || !['poll', 'start', 'stop'].includes(String(record.live))) {
    return null
  }

  if (
    record.maxEvents !== undefined &&
    (typeof record.maxEvents !== 'number' ||
      !Number.isSafeInteger(record.maxEvents) ||
      record.maxEvents < 1 ||
      record.maxEvents > 100)
  ) {
    return null
  }

  return {
    live: record.live as 'poll' | 'start' | 'stop',
    ...(record.maxEvents === undefined ? {} : { maxEvents: record.maxEvents })
  }
}

export function parseBrowserDrivePayload(value: unknown): BrowserDrivePayload | null {
  const record = plainRecord(value)

  if (!record || !hasOnlyKeys(record, DRIVE_KEYS) || !BROWSER_DRIVE_ACTIONS.has(record.action as BrowserDriveAction)) {
    return null
  }

  const payload: BrowserDrivePayload = { action: record.action as BrowserDriveAction }

  for (const key of ['requestId', 'sessionId', 'title', 'url'] as const) {
    const parsed = optionalString(record, key)

    if (parsed === null) {
      return null
    }

    if (parsed !== undefined) {
      payload[key] = parsed
    }
  }

  if (record.domAction !== undefined) {
    const domAction = parseBrowserDomAction(record.domAction)

    if (!domAction || payload.action !== 'act') {
      return null
    }

    payload.domAction = domAction
  } else if (payload.action === 'act') {
    return null
  }

  if (record.watch !== undefined) {
    const watch = parseBrowserWatch(record.watch)

    if (!watch || payload.action !== 'watch') {
      return null
    }

    payload.watch = watch
  } else if (payload.action === 'watch') {
    return null
  }

  return payload
}

function isBrowserSessionState(value: unknown): value is StoredBrowserSessionState {
  if (!value || typeof value !== 'object') {
    return false
  }

  const r = value as Record<string, unknown>

  return (
    typeof r.url === 'string' &&
    r.url.length > 0 &&
    typeof r.updatedAt === 'number' &&
    Number.isFinite(r.updatedAt) &&
    (r.partitionScope === undefined || r.partitionScope === 'gmail' || r.partitionScope === 'profile') &&
    (r.title === undefined || typeof r.title === 'string')
  )
}

function browserPartitionScopeForUrl(url: string, currentScope: BrowserPartitionScope): BrowserPartitionScope {
  try {
    const host = new URL(normalizeBrowserUrl(url)).hostname.toLowerCase()

    if (host === 'mail.google.com') {
      return 'gmail'
    }

    if (host === 'accounts.google.com') {
      return currentScope
    }
  } catch {
    return 'profile'
  }

  return 'profile'
}

export function sanitizeBrowserSessionRegistry(value: unknown): BrowserSessionRegistry {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return {}
  }

  const out: BrowserSessionRegistry = {}

  for (const [sessionId, state] of Object.entries(value as Record<string, unknown>)) {
    if (sessionId && isBrowserSessionState(state)) {
      const partitionScope = browserPartitionScopeForUrl(
        state.url,
        state.partitionScope === 'gmail' ? 'gmail' : 'profile'
      )

      out[sessionId] = {
        partitionScope,
        title: state.title,
        updatedAt: state.updatedAt,
        url: state.url
      }
    }
  }

  return out
}

export const $browserSessionRegistry = persistentAtom<BrowserSessionRegistry>(
  STORAGE_KEY,
  {},
  Codecs.json(sanitizeBrowserSessionRegistry)
)

export const $browserSessionId = computed(
  [$activeSessionId, $selectedStoredSessionId],
  (activeSessionId, selectedStoredSessionId) => activeSessionId || selectedStoredSessionId || DRAFT_BROWSER_SESSION_ID
)

export const $browserCurrentState = computed(
  [$browserSessionRegistry, $browserSessionId],
  (registry, sessionId) => registry[sessionId] ?? { partitionScope: 'profile', updatedAt: 0, url: DEFAULT_BROWSER_URL }
)

export const $browserCurrentSessionHasBrowser = computed(
  [$browserSessionRegistry, $browserSessionId],
  (registry, sessionId) => Boolean(registry[sessionId])
)

export const $browserCurrentUrl = computed($browserCurrentState, state => state.url)
export const $browserCurrentTitle = computed($browserCurrentState, state => state.title || '')
export const $browserDriveCommand = atom<BrowserDriveCommand | null>(null)

let nextBrowserDriveCommandId = 0

export function normalizeBrowserUrl(input: string): string {
  const raw = input.trim()

  if (!raw) {
    return DEFAULT_BROWSER_URL
  }

  if (raw === 'about:blank') {
    return raw
  }

  const withScheme = /^[a-zA-Z][a-zA-Z\d+.-]*:/.test(raw) ? raw : `https://${raw}`

  try {
    const parsed = new URL(withScheme)

    if (!['http:', 'https:', 'about:'].includes(parsed.protocol)) {
      return DEFAULT_BROWSER_URL
    }

    if (parsed.protocol === 'about:' && parsed.pathname !== 'blank') {
      return DEFAULT_BROWSER_URL
    }

    return parsed.toString()
  } catch {
    return DEFAULT_BROWSER_URL
  }
}

function browserSessionKey(sessionId: string | null | undefined): string {
  return sessionId?.trim() || DRAFT_BROWSER_SESSION_ID
}

export function hasBrowserSession(sessionId: string | null | undefined): boolean {
  return Boolean($browserSessionRegistry.get()[browserSessionKey(sessionId)])
}

export function hasCurrentBrowserSession(): boolean {
  return hasBrowserSession($browserSessionId.get())
}

export function ensureBrowserSessionState(sessionId: string | null | undefined): BrowserSessionState {
  const key = browserSessionKey(sessionId)
  const current = $browserSessionRegistry.get()
  const existing = current[key]

  if (existing) {
    return existing
  }

  const next: BrowserSessionState = { partitionScope: 'profile', updatedAt: Date.now(), url: DEFAULT_BROWSER_URL }
  $browserSessionRegistry.set({ ...current, [key]: next })

  return next
}

function isDouyinOperatorUrl(url: string): boolean {
  try {
    return DOUYIN_OPERATOR_HOSTS.has(new URL(url).hostname.toLowerCase())
  } catch {
    return false
  }
}

/**
 * Attach the profile-wide persistent Douyin partition to the current live
 * Desktop session. Runtime session ids change when a chat is recreated or
 * resumed, while the Electron partition (and therefore cookies) intentionally
 * stays stable. Reusing the latest supported Douyin URL makes that hand-off
 * invisible without accidentally restoring the separate Douyin Life console.
 */
export function ensureDouyinOperatorBrowserSession(
  sessionId: string | null | undefined
): BrowserSessionState {
  const key = browserSessionKey(sessionId)
  const current = $browserSessionRegistry.get()
  const existing = current[key]

  if (existing) {
    return existing
  }

  const previous = Object.values(current).reduce<BrowserSessionState | undefined>((latest, state) => {
    if (!isDouyinOperatorUrl(state.url) || (latest && latest.updatedAt >= state.updatedAt)) {
      return latest
    }

    return state
  }, undefined)

  return setBrowserSessionState(key, {
    ...(previous?.title ? { title: previous.title } : {}),
    url: previous?.url ?? DOUYIN_OPERATOR_HOME_URL
  })
}

export function setBrowserSessionState(
  sessionId: string | null | undefined,
  next: Partial<Pick<BrowserSessionState, 'partitionScope' | 'title' | 'url'>>
): BrowserSessionState {
  const key = browserSessionKey(sessionId)
  const current = $browserSessionRegistry.get()
  const previous = current[key] ?? { partitionScope: 'profile' as const, updatedAt: 0, url: DEFAULT_BROWSER_URL }
  const url = next.url !== undefined ? normalizeBrowserUrl(next.url) : previous.url
  const title = next.title !== undefined ? next.title : previous.title

  const partitionScope =
    next.url !== undefined
      ? browserPartitionScopeForUrl(url, next.partitionScope ?? previous.partitionScope)
      : next.partitionScope ?? previous.partitionScope

  const nextState = {
    partitionScope,
    title,
    updatedAt: Date.now(),
    url
  }

  $browserSessionRegistry.set({
    ...current,
    [key]: nextState
  })

  return nextState
}

export function setCurrentBrowserState(
  next: Partial<Pick<BrowserSessionState, 'partitionScope' | 'title' | 'url'>>
) {
  setBrowserSessionState($browserSessionId.get(), next)
}

export function showBrowserRailForSession(sessionId: string | null | undefined): boolean {
  if (!hasBrowserSession(sessionId)) {
    return false
  }

  setPaneOpen(PREVIEW_PANE_ID, true)
  selectRightRailTab(RIGHT_RAIL_BROWSER_TAB_ID)

  return true
}

export function openBrowserRail(url?: string, sessionId: string | null | undefined = $browserSessionId.get()) {
  if (url !== undefined) {
    setBrowserSessionState(sessionId, { url })
  } else {
    ensureBrowserSessionState(sessionId)
  }

  setPaneOpen(PREVIEW_PANE_ID, true)
  selectRightRailTab(RIGHT_RAIL_BROWSER_TAB_ID)
}

export function driveBrowser(input: BrowserDrivePayload | unknown): boolean {
  const payload = parseBrowserDrivePayload(input)

  if (!payload) {
    return false
  }

  const sessionId = browserSessionKey(payload.sessionId || $browserSessionId.get())

  const command: BrowserDriveCommand = {
    ...payload,
    id: ++nextBrowserDriveCommandId,
    sessionId
  }

  if (payload.action === 'open') {
    openBrowserRail(payload.url, sessionId)
  } else if (payload.action === 'navigate') {
    if (payload.url !== undefined) {
      setBrowserSessionState(sessionId, { title: payload.title, url: payload.url })
    }

    openBrowserRail(payload.url, sessionId)
  } else {
    openBrowserRail(undefined, sessionId)
  }

  $browserDriveCommand.set(command)

  return true
}

export function closeBrowserRailForSession(sessionId: string | null | undefined): boolean {
  const key = browserSessionKey(sessionId)
  const current = $browserSessionRegistry.get()

  if (!current[key]) {
    return false
  }

  const { [key]: _closed, ...next } = current
  $browserSessionRegistry.set(next)

  if ($browserDriveCommand.get()?.sessionId === key) {
    $browserDriveCommand.set(null)
  }

  return true
}

export function closeCurrentBrowserSession(): boolean {
  return closeBrowserRailForSession($browserSessionId.get())
}

export function resetBrowserRegistryForTests() {
  $browserSessionRegistry.set({})
  $browserDriveCommand.set(null)
  nextBrowserDriveCommandId = 0
}

// Wire incoming drive commands from the Electron main process (via preload
// hermesDesktop.browser and 'hermes:browser:drive' channel).
// This is the key piece for "built-in browser" control by the agent / backend.
if (typeof window !== 'undefined') {
  window.hermesDesktop?.browser?.onDrive?.(payload => driveBrowser(payload))
}

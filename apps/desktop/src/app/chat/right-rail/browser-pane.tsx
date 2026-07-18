import { useStore } from '@nanostores/react'
import { type FormEvent, useCallback, useEffect, useRef, useState } from 'react'

import type { SetTitlebarToolGroup, TitlebarTool } from '@/app/shell/titlebar-controls'
import { Codicon } from '@/components/ui/codicon'
import { Tip } from '@/components/ui/tooltip'
import { Bug } from '@/lib/icons'
import { persistStringRecord, storedStringRecord } from '@/lib/storage'
import { cn } from '@/lib/utils'
import {
  $browserCurrentState,
  $browserDriveCommand,
  $browserSessionId,
  type BrowserDomActionPayload,
  normalizeBrowserUrl,
  setBrowserSessionState
} from '@/store/browser'
import { $activeGatewayProfile, normalizeProfileKey } from '@/store/profile'

import { compactUrl } from './preview-console'
import { PreviewEmptyState } from './preview-file'

const AGENT_ACTION_LABELS = {
  act: 'Act',
  goBack: 'Back',
  goForward: 'Forward',
  navigate: 'Navigate',
  open: 'Open',
  reload: 'Reload',
  snapshot: 'Snapshot',
  watch: 'Watch'
}

type BrowserWebview = HTMLElement & {
  canGoBack?: () => boolean
  canGoForward?: () => boolean
  closeDevTools?: () => void
  executeJavaScript?: (code: string, userGesture?: boolean) => Promise<unknown>
  getTitle?: () => string
  getURL?: () => string
  goBack?: () => void
  goForward?: () => void
  insertText?: (text: string) => Promise<void> | void
  isDevToolsOpened?: () => boolean
  loadURL?: (url: string) => void
  openDevTools?: () => void
  reload?: () => void
  sendInputEvent?: (event: { keyCode: string; type: 'keyDown' | 'keyUp' }) => void
  stop?: () => void
}

interface BrowserExecutableAction extends BrowserDomActionPayload {
  nativeKey?: boolean
  nativeText?: boolean
}

interface BrowserSnapshotElement {
  ariaLabel?: string
  hermesRef?: string
  href?: string
  id?: string
  index: number
  name?: string
  placeholder?: string
  role?: string
  tag: string
  text?: string
  type?: string
  value?: string
  visible?: boolean
}

interface BrowserSnapshotHeading {
  level: number
  text: string
}

interface BrowserSnapshotTable {
  caption?: string
  headers: string[]
  rows: string[][]
}

interface BrowserSnapshot {
  capturedAt: number
  elements: BrowserSnapshotElement[]
  headings: BrowserSnapshotHeading[]
  ok: boolean
  sessionId: string
  snapshotVersion?: string
  tables: BrowserSnapshotTable[]
  text: string
  title: string
  url: string
  error?: string
}

interface BrowserActionTarget {
  ariaLabel?: string
  hermesRef?: string
  id?: string
  index?: number
  name?: string
  role?: string
  tag?: string
  text?: string
  value?: string
}

interface BrowserActionResult {
  action: BrowserDomActionPayload['kind']
  actionId?: string
  capturedAt: number
  dispatched: boolean
  ok: boolean
  sessionId: string
  snapshotVersion?: string
  target?: BrowserActionTarget
  title?: string
  url?: string
  error?: string
}

interface BrowserWatchRequest {
  live: 'poll' | 'start' | 'stop'
  maxEvents?: number
}

interface BrowserWatchResult {
  dropped: number
  events: Array<{ eventId: string; kind: string; observedAt: number; sequence: number; text: string; userName: string }>
  ok: boolean
  sessionId: string
  status: string
  url: string
  roomId?: string
  error?: string
}

interface BrowserPaneProps {
  setTitlebarToolGroup?: SetTitlebarToolGroup
}

interface BrowserLoadErrorState {
  code?: number
  description: string
  url: string
}

const TITLEBAR_GROUP_ID = 'browser'
const BROWSER_PARTITION_PREFIX = 'persist:hermes-browser'
const BROWSER_PARTITION_PROFILE_SEEDS_STORAGE_KEY = 'hermes.desktop.browserPartitionProfileSeeds.v2'
const LEGACY_BROWSER_PARTITION_SEED = '__legacy_global__'

function browserPartition(profileId: string, sessionId: string): string {
  const profileKey = normalizeProfileKey(profileId)
  const seeds = storedStringRecord(BROWSER_PARTITION_PROFILE_SEEDS_STORAGE_KEY)
  const existingSeed = seeds[profileKey]
  const promoteDraftSeed = existingSeed === 'draft' && sessionId !== 'draft'
  const legacyPartitionClaimed = Object.values(seeds).includes(LEGACY_BROWSER_PARTITION_SEED)

  const seed = existingSeed
    ? promoteDraftSeed
      ? sessionId
      : existingSeed
    : legacyPartitionClaimed
      ? sessionId
      : LEGACY_BROWSER_PARTITION_SEED

  if (!existingSeed || promoteDraftSeed) {
    persistStringRecord(BROWSER_PARTITION_PROFILE_SEEDS_STORAGE_KEY, { ...seeds, [profileKey]: seed })
  }

  return seed === LEGACY_BROWSER_PARTITION_SEED
    ? BROWSER_PARTITION_PREFIX
    : `${BROWSER_PARTITION_PREFIX}-${encodeURIComponent(seed)}`
}

export const BROWSER_SNAPSHOT_SCRIPT = String.raw`(() => {
  const MAX_TEXT = 200000
  const MAX_ELEMENTS = 500
  const MAX_POINTER_SCAN = 1500
  const MAX_TABLES = 30
  const MAX_ROWS = 80
  const MAX_CELL_TEXT = 500

  const clean = value => String(value || '').replace(/\s+/g, ' ').trim()
  const clip = (value, max = 4000) => clean(value).slice(0, max)
  const elementClass = element => {
    const className = element.className
    if (typeof className === 'string') return className
    return typeof className?.baseVal === 'string' ? className.baseVal : ''
  }
  const controlIntent = element => {
    const hint = clean([
      element.id,
      elementClass(element),
      element.getAttribute('data-e2e'),
      element.getAttribute('data-testid')
    ].join(' ')).toLowerCase()
    return /(^|[\s_-])(send|submit)[_-](btn|button)(?=$|[\s_-])/.test(hint) ? '发送' : ''
  }
  const snapshotId = globalThis.crypto?.randomUUID?.() || (Date.now().toString(36) + Math.random().toString(36).slice(2))
  const isContentEditable = element =>
    element instanceof HTMLElement &&
    element.hasAttribute('contenteditable') &&
    element.getAttribute('contenteditable') !== 'false'
  const isVisible = element => {
    const style = window.getComputedStyle(element)
    const rect = element.getBoundingClientRect()

    return style.visibility !== 'hidden' && style.display !== 'none' && rect.width > 0 && rect.height > 0
  }
  const elementPath = element => {
    const parts = []
    let current = element
    while (current instanceof Element && current !== document.body && parts.length < 5) {
      const parent = current.parentElement
      const index = parent ? Array.prototype.indexOf.call(parent.children, current) + 1 : 1
      parts.unshift(current.tagName.toLowerCase() + ':nth-child(' + index + ')')
      current = parent
    }
    return parts.join('>')
  }
  const elementLabel = element =>
    element.getAttribute('aria-label') ||
    element.getAttribute('title') ||
    element.getAttribute('data-e2e') ||
    element.getAttribute('data-testid') ||
    (isContentEditable(element) ? element.getAttribute('data-placeholder') : '') ||
    element.querySelector('[aria-label]')?.getAttribute('aria-label') ||
    controlIntent(element) ||
    'dom:' + elementPath(element)
  const elementText = element => {
    if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
      return element.placeholder || element.getAttribute('aria-label') || ''
    }

    return (
      element.innerText ||
      element.textContent ||
      elementLabel(element) ||
      element.getAttribute('data-placeholder') ||
      ''
    )
  }

  const headings = Array.from(document.querySelectorAll('h1,h2,h3,h4,h5,h6'))
    .filter(isVisible)
    .slice(0, 100)
    .map(element => ({
      level: Number(element.tagName.slice(1)),
      text: clip(element.innerText || element.textContent || '', 1000)
    }))
    .filter(item => item.text)

  const semanticElements = Array.from(
    document.querySelectorAll('a,button,input,textarea,select,[role],[contenteditable]:not([contenteditable="false"]),summary,label,[tabindex],[data-e2e],[data-testid],[class*="send-btn"],[class*="send-button"],[class*="submit-btn"],[class*="submit-button"]')
  )
  // Computed-style inspection forces layout and becomes prohibitively slow on
  // DOM-heavy apps such as Douyin Live. Semantic controls are collected above;
  // this bounded pass is only a fallback for pointer-driven cards.
  const pointerElements = Array.from(document.querySelectorAll('div,span,svg'))
    .slice(0, MAX_POINTER_SCAN)
    .filter(element => {
      const parentIsPointer = element.parentElement && window.getComputedStyle(element.parentElement).cursor === 'pointer'
      if (window.getComputedStyle(element).cursor !== 'pointer' && !parentIsPointer) return false
      return Boolean(clean(elementText(element))) || element instanceof SVGElement || Boolean(element.querySelector('svg'))
    })
  const elements = Array.from(new Set([...semanticElements, ...pointerElements]))
    .slice(0, MAX_ELEMENTS)
    .map((element, index) => {
      const hermesRef = snapshotId + ':' + index
      element.setAttribute('data-hermes-browser-ref', hermesRef)

      return {
        ariaLabel: clip(elementLabel(element), 1000) || undefined,
        hermesRef,
        href: element instanceof HTMLAnchorElement ? element.href || undefined : undefined,
        id: element.id || undefined,
        index,
        name: element.getAttribute('name') || undefined,
        placeholder: element.getAttribute('placeholder') || element.getAttribute('data-placeholder') || undefined,
        role: element.getAttribute('role') || (controlIntent(element) ? 'button' : isContentEditable(element) ? 'textbox' : undefined),
        tag: element.tagName.toLowerCase(),
        text: clip(elementText(element), 2000) || undefined,
        type: element.getAttribute('type') || undefined,
        visible: isVisible(element)
      }
    })
    .filter(item => item.visible || item.text || item.ariaLabel || item.placeholder)

  const tables = Array.from(document.querySelectorAll('table'))
    .filter(isVisible)
    .slice(0, MAX_TABLES)
    .map(table => {
      const headers = Array.from(table.querySelectorAll('th'))
        .slice(0, 40)
        .map(cell => clip(cell.innerText || cell.textContent || '', MAX_CELL_TEXT))
      const rows = Array.from(table.querySelectorAll('tr'))
        .slice(0, MAX_ROWS)
        .map(row =>
          Array.from(row.querySelectorAll('th,td'))
            .slice(0, 40)
            .map(cell => clip(cell.innerText || cell.textContent || '', MAX_CELL_TEXT))
        )
        .filter(row => row.some(Boolean))

      return {
        caption: clip(table.querySelector('caption')?.innerText || '', 1000) || undefined,
        headers,
        rows
      }
    })

  return {
    capturedAt: Date.now(),
    elements,
    headings,
    ok: true,
    snapshotVersion: snapshotId,
    tables,
    text: (document.body?.innerText || document.documentElement?.innerText || '').slice(0, MAX_TEXT),
    title: document.title || '',
    url: location.href
  }
})()`

export function browserLiveWatchScript(request: { live: 'poll' | 'start' | 'stop'; maxEvents?: number }): string {
  return `(() => {
  const request = ${JSON.stringify(request)}
  const CONTAINER_SELECTOR = [
    '[data-e2e="live-chat-list"]',
    '[data-e2e="live-chatroom"]',
    '[data-e2e="live-room-chat-list"]',
    '[aria-label*="公屏"]'
  ].join(',')
  const EVENT_SELECTOR = [
    '[data-e2e="live-chat-message"]',
    '[data-e2e="live-chat-item"]',
    '[data-e2e="live-comment-item"]',
    '[data-message-id]'
  ].join(',')
  const USER_SELECTOR = [
    '[data-e2e="live-chat-user-name"]',
    '[data-e2e="live-user-name"]',
    '[data-e2e="message-user-name"]'
  ].join(',')
  const TEXT_SELECTOR = [
    '[data-e2e="live-chat-message-text"]',
    '[data-e2e="live-comment-text"]',
    '[data-e2e="message-text"]'
  ].join(',')
  const clean = value => String(value || '').replace(/\\s+/g, ' ').trim()
  const clip = (value, max) => clean(value).slice(0, max)
  const hash = value => {
    let result = 2166136261
    for (let index = 0; index < value.length; index += 1) {
      result ^= value.charCodeAt(index)
      result = Math.imul(result, 16777619)
    }
    return (result >>> 0).toString(36)
  }
  const roomId = () => location.pathname.split('/').filter(Boolean)[0] || undefined
  const eventKind = (element, text) => {
    const marker = clean(element.getAttribute('data-e2e')).toLowerCase()
    if (marker.includes('gift') || /送出|礼物/.test(text)) return 'gift'
    if (marker.includes('follow') || text.includes('关注了主播')) return 'follow'
    if (marker.includes('enter') || text.includes('进入直播间')) return 'enter'
    if (marker.includes('system')) return 'system'
    if (marker.includes('comment') || marker.includes('chat-message')) return 'comment'
    return 'unknown'
  }
  const parseEvent = element => {
    const rawUserName = clean(element.querySelector(USER_SELECTOR)?.textContent)
    const explicitText = clean(element.querySelector(TEXT_SELECTOR)?.textContent)
    const wholeText = clean(element.textContent)
    const rawText =
      explicitText || (rawUserName && wholeText.startsWith(rawUserName) ? clean(wholeText.slice(rawUserName.length)) : wholeText)
    if (!rawText) return null
    const kind = eventKind(element, rawText)
    const sourceId = element.getAttribute('data-message-id') || element.id || ''
    const fingerprint = [sourceId, kind, rawUserName, rawText].join('|')
    return {
      eventId: 'douyin-' + hash(fingerprint),
      kind,
      text: clip(rawText, 2000),
      userName: clip(rawUserName, 200)
    }
  }
  const eventElements = root => {
    const elements = []
    if (root instanceof Element && root.matches(EVENT_SELECTOR)) elements.push(root)
    if (root instanceof Element || root instanceof DocumentFragment) elements.push(...root.querySelectorAll(EVENT_SELECTOR))
    return Array.from(new Set(elements))
  }
  const response = (state, extra = {}) => ({
    dropped: state?.dropped || 0,
    events: [],
    ok: true,
    roomId: roomId(),
    status: state?.status || 'stopped',
    url: location.href,
    ...extra
  })
  const previous = globalThis.__hermesLiveWatch

  if (request.live === 'start') {
    previous?.observer?.disconnect?.()
    const container = document.querySelector(CONTAINER_SELECTOR)
    if (!container) {
      globalThis.__hermesLiveWatch = undefined
      return response(undefined, { error: 'Douyin live event container was not found', ok: false, status: 'no-container' })
    }
    const state = {
      dropped: 0,
      nextSequence: 1,
      observer: null,
      queue: [],
      seen: new Set(),
      startedAt: Date.now(),
      status: 'watching',
      url: location.href
    }
    const remember = eventId => {
      state.seen.add(eventId)
      if (state.seen.size > 2000) state.seen.delete(state.seen.values().next().value)
    }
    for (const element of eventElements(container)) {
      const event = parseEvent(element)
      if (event) remember(event.eventId)
    }
    const enqueue = element => {
      const event = parseEvent(element)
      if (!event || state.seen.has(event.eventId)) return
      remember(event.eventId)
      state.queue.push({ ...event, observedAt: Date.now(), sequence: state.nextSequence++ })
      if (state.queue.length > 500) {
        state.queue.shift()
        state.dropped += 1
      }
    }
    state.observer = new MutationObserver(records => {
      for (const record of records) {
        if (record.type === 'characterData') {
          const element = record.target.parentElement?.closest(EVENT_SELECTOR)
          if (element && container.contains(element)) enqueue(element)
          continue
        }
        for (const node of record.addedNodes) {
          for (const element of eventElements(node)) enqueue(element)
        }
      }
    })
    state.observer.observe(container, { characterData: true, childList: true, subtree: true })
    globalThis.__hermesLiveWatch = state
    return response(state)
  }

  if (request.live === 'stop') {
    previous?.observer?.disconnect?.()
    if (previous) {
      previous.queue.length = 0
      previous.seen.clear()
      previous.status = 'stopped'
    }
    globalThis.__hermesLiveWatch = undefined
    return response(undefined)
  }

  if (!previous) return response(undefined, { error: 'Live watcher is not running', ok: false })
  if (previous.url !== location.href) {
    previous.observer?.disconnect?.()
    previous.queue.length = 0
    previous.seen.clear()
    previous.status = 'url-changed'
    return response(previous, { error: 'Page URL changed; start a new live watcher', ok: false, status: 'url-changed' })
  }
  const maxEvents = Math.min(100, Math.max(1, Number(request.maxEvents) || 50))
  return response(previous, { events: previous.queue.splice(0, maxEvents) })
})()`
}

export function browserActionScript(action: BrowserExecutableAction): string {
  return `(async () => {
  const action = ${JSON.stringify(action)}
  const TARGET_SELECTOR = '[data-hermes-browser-ref],a,button,input,textarea,select,[role],[contenteditable]:not([contenteditable="false"]),summary,label,[tabindex],[data-e2e],[data-testid],[class*="send-btn"],[class*="send-button"],[class*="submit-btn"],[class*="submit-button"]'
  const clean = value => String(value || '').replace(/\\s+/g, ' ').trim()
  const clip = (value, max = 2000) => clean(value).slice(0, max)
  const elementClass = element => {
    const className = element.className
    if (typeof className === 'string') return className
    return typeof className?.baseVal === 'string' ? className.baseVal : ''
  }
  const controlIntent = element => {
    const hint = clean([
      element.id,
      elementClass(element),
      element.getAttribute('data-e2e'),
      element.getAttribute('data-testid')
    ].join(' ')).toLowerCase()
    return /(^|[\\s_-])(send|submit)[_-](btn|button)(?=$|[\\s_-])/.test(hint) ? '发送' : ''
  }
  const isContentEditable = element =>
    element instanceof HTMLElement &&
    element.hasAttribute('contenteditable') &&
    element.getAttribute('contenteditable') !== 'false'
  const elementPath = element => {
    const parts = []
    let current = element
    while (current instanceof Element && current !== document.body && parts.length < 5) {
      const parent = current.parentElement
      const index = parent ? Array.prototype.indexOf.call(parent.children, current) + 1 : 1
      parts.unshift(current.tagName.toLowerCase() + ':nth-child(' + index + ')')
      current = parent
    }
    return parts.join('>')
  }
  const elementLabel = element =>
    element.getAttribute('aria-label') ||
    element.getAttribute('title') ||
    element.getAttribute('data-e2e') ||
    element.getAttribute('data-testid') ||
    (isContentEditable(element) ? element.getAttribute('data-placeholder') : '') ||
    element.querySelector('[aria-label]')?.getAttribute('aria-label') ||
    controlIntent(element) ||
    'dom:' + elementPath(element)
  const elementText = element => {
    if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
      return element.placeholder || element.getAttribute('aria-label') || ''
    }

    return (
      element.innerText ||
      element.textContent ||
      elementLabel(element) ||
      element.getAttribute('data-placeholder') ||
      ''
    )
  }
  const targetInfo = (element, index) => ({
    ariaLabel: elementLabel(element) || undefined,
    hermesRef: element.getAttribute('data-hermes-browser-ref') || undefined,
    href: element instanceof HTMLAnchorElement ? element.href || undefined : undefined,
    id: element.id || undefined,
    index,
    name: element.getAttribute('name') || undefined,
    placeholder: element.getAttribute('placeholder') || element.getAttribute('data-placeholder') || undefined,
    role: element.getAttribute('role') || (controlIntent(element) ? 'button' : isContentEditable(element) ? 'textbox' : undefined),
    tag: element.tagName?.toLowerCase?.() || undefined,
    text: clip(elementText(element)),
    type: element.getAttribute('type') || undefined
  })
  const resolveTarget = () => {
    if (action.target && typeof action.target === 'object') {
      const fingerprint = Object.entries(action.target).filter(([, value]) => typeof value === 'string' && value)
      if (!fingerprint.length) return { element: null, error: 'Target fingerprint is empty', index: -1 }
      const elements = Array.from(document.querySelectorAll(TARGET_SELECTOR))
      const matches = elements
        .map((element, index) => ({ element, index, info: targetInfo(element, index) }))
        .filter(candidate => fingerprint.every(([key, value]) => candidate.info[key] === value))
      if (matches.length === 0) return { element: null, error: 'Target fingerprint was not found on the current page', index: -1 }
      if (matches.length > 1) return { element: null, error: 'Target fingerprint is ambiguous on the current page', index: -1 }
      return matches[0]
    }

    if (typeof action.selector === 'string' && action.selector.trim()) {
      const element = document.querySelector(action.selector)
      const index = Array.from(document.querySelectorAll(TARGET_SELECTOR)).indexOf(element)
      return { element, index }
    }

    if (Number.isInteger(action.index)) {
      const elements = Array.from(document.querySelectorAll(TARGET_SELECTOR))
      return { element: elements[action.index], index: action.index }
    }

    return { element: document.activeElement, index: -1 }
  }
  const emitInput = element => {
    element.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText' }))
    element.dispatchEvent(new Event('change', { bubbles: true }))
  }
  const setTextValue = (element, value) => {
    if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
      const proto = element instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype
      const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set
      setter ? setter.call(element, value) : (element.value = value)
      emitInput(element)
      return true
    }

    if (isContentEditable(element)) {
      element.textContent = value
      emitInput(element)
      return true
    }

    return false
  }
  const uploadLocalFile = async (value, resolvedElement) => {
    const fileInput = resolvedElement instanceof HTMLInputElement && resolvedElement.type === 'file'
      ? resolvedElement
      : document.querySelector('input[type="file"]')
    if (!(fileInput instanceof HTMLInputElement)) return { error: 'Page has no file input' }
    const source = String(value || '').trim()
    const name = String(action.upload?.name || '').trim()
    if (!source.startsWith('data:') || !name || name.includes('/') || name.includes('\\\\')) return { error: 'Local upload payload is invalid' }
    const response = await fetch(source)
    if (!response.ok) return { error: 'Unable to decode local file' }
    const blob = await response.blob()
    const mime = String(action.upload?.mime || blob.type || 'application/octet-stream')
    const file = new File([blob], name, { type: mime })
    const transfer = new DataTransfer()
    transfer.items.add(file)
    fileInput.files = transfer.files
    emitInput(fileInput)
    return {}
  }
  const keyEvent = (type, key) => {
    const keyCode = key === 'Enter' ? 13 : key.length === 1 ? key.toUpperCase().charCodeAt(0) : 0
    return new KeyboardEvent(type, {
      bubbles: true,
      cancelable: true,
      code: key === 'Enter' ? 'Enter' : key,
      key,
      keyCode,
      which: keyCode
    })
  }
  const dispatchClick = element => {
    const mouseOptions = { bubbles: true, button: 0, buttons: 1, cancelable: true }
    if (typeof PointerEvent === 'function') {
      element.dispatchEvent(new PointerEvent('pointerdown', mouseOptions))
    }
    element.dispatchEvent(new MouseEvent('mousedown', mouseOptions))
    if (typeof PointerEvent === 'function') {
      element.dispatchEvent(new PointerEvent('pointerup', { ...mouseOptions, buttons: 0 }))
    }
    element.dispatchEvent(new MouseEvent('mouseup', { ...mouseOptions, buttons: 0 }))
    if (typeof element.click === 'function') {
      element.click()
    } else {
      element.dispatchEvent(new MouseEvent('click', { ...mouseOptions, buttons: 0 }))
    }
  }
  const finish = (ok, target, extra = {}) => ({
    action: action.kind,
    actionId: action.actionId,
    capturedAt: Date.now(),
    dispatched: ok && !action.nativeKey && !action.nativeText,
    ok,
    snapshotVersion: action.snapshotVersion,
    target,
    title: document.title || '',
    url: location.href,
    ...extra
  })

  if (typeof action.expectedUrl === 'string' && action.expectedUrl && location.href !== action.expectedUrl) {
    return finish(false, undefined, { error: 'Page URL changed after the snapshot; take a new browser_snapshot before acting' })
  }

  if (
    typeof action.snapshotVersion === 'string' &&
    action.snapshotVersion &&
    action.target?.hermesRef &&
    !String(action.target.hermesRef).startsWith(action.snapshotVersion + ':')
  ) {
    return finish(false, undefined, { error: 'Target does not belong to the current browser snapshot' })
  }

  const { element, error, index } = resolveTarget()
  if (error) return finish(false, undefined, { error })
  if (!element) return finish(false, undefined, { error: 'Target element not found' })

  element.scrollIntoView?.({ block: 'center', inline: 'center' })
  element.focus?.()
  const target = targetInfo(element, index)

  if (action.kind === 'click') {
    dispatchClick(element)
    return finish(true, target)
  }

  if (action.kind === 'type' || action.kind === 'setValue') {
    const next = String(action.text ?? action.value ?? '')
    if (action.nativeText) {
      if (!isContentEditable(element)) {
        return finish(false, target, { error: 'Native text target is not contenteditable' })
      }
      const selection = window.getSelection()
      const range = document.createRange()
      range.selectNodeContents(element)
      selection?.removeAllRanges()
      selection?.addRange(range)
      return finish(true, target)
    }
    if (element instanceof HTMLSelectElement) {
      const option = Array.from(element.options).find(item => item.value === next || clean(item.textContent) === clean(next))
      if (!option) return finish(false, target, { error: 'Select option was not found' })
      element.value = option.value
      emitInput(element)
      return finish(true, targetInfo(element, index))
    }
    if (!setTextValue(element, next)) {
      return finish(false, target, { error: 'Target is not editable' })
    }
    return finish(true, targetInfo(element, index))
  }


  if (action.kind === 'upload') {
    const uploaded = await uploadLocalFile(String(action.text || ''), element)
    if (uploaded.error) return finish(false, target, { error: uploaded.error })
    return finish(true, target)
  }

  if (action.kind === 'select') {
    if (!(element instanceof HTMLSelectElement)) return finish(false, target, { error: 'Target is not a select element' })
    element.value = String(action.value ?? '')
    emitInput(element)
    return finish(true, targetInfo(element, index))
  }

  if (action.kind === 'press') {
    const key = String(action.key || 'Enter')
    if (!action.nativeKey) {
      element.dispatchEvent(keyEvent('keydown', key))
      element.dispatchEvent(keyEvent('keyup', key))
      if (key === 'Enter' && element instanceof HTMLInputElement) element.form?.requestSubmit?.()
    }
    return finish(true, target)
  }

  if (action.kind === 'scroll') {
    const amount = Number.isFinite(action.amount) ? Number(action.amount) : 600
    const direction = action.direction || 'down'
    const delta = {
      down: [0, amount],
      left: [-amount, 0],
      right: [amount, 0],
      up: [0, -amount]
    }[direction] || [0, amount]
    const scrollTarget = element === document.body || element === document.documentElement ? window : element
    if (scrollTarget === window) window.scrollBy({ left: delta[0], top: delta[1], behavior: 'instant' })
    else scrollTarget.scrollBy?.({ left: delta[0], top: delta[1], behavior: 'instant' })
    return finish(true, target)
  }

  return finish(false, target, { error: 'Unsupported browser action' })
})()`
}

function BrowserLoadError({ error, onRetry }: { error: BrowserLoadErrorState; onRetry: () => void }) {
  return (
    <PreviewEmptyState
      body={
        <>
          <div className="font-mono text-[0.6875rem] text-muted-foreground/90">{compactUrl(error.url)}</div>
          <div className="mt-1 text-[0.6875rem] text-muted-foreground/70">
            {error.description}
            {error.code ? ` (${error.code})` : ''}
          </div>
        </>
      }
      primaryAction={{ label: 'Try again', onClick: onRetry }}
      title="Page failed to load"
    />
  )
}

function navigateWebview(webview: BrowserWebview | null, url: string) {
  if (!webview) {
    return
  }

  if (webview.loadURL) {
    webview.loadURL(url)
  } else {
    webview.setAttribute('src', url)
  }
}

function emptyBrowserSnapshot(sessionId: string, error: string): BrowserSnapshot {
  return {
    capturedAt: Date.now(),
    elements: [],
    error,
    headings: [],
    ok: false,
    sessionId,
    tables: [],
    text: '',
    title: '',
    url: ''
  }
}

function normalizeBrowserSnapshot(raw: unknown, sessionId: string): BrowserSnapshot {
  if (!raw || typeof raw !== 'object') {
    return emptyBrowserSnapshot(sessionId, 'Snapshot returned no data')
  }

  const record = raw as Partial<BrowserSnapshot>

  return {
    capturedAt: typeof record.capturedAt === 'number' ? record.capturedAt : Date.now(),
    elements: Array.isArray(record.elements) ? record.elements : [],
    headings: Array.isArray(record.headings) ? record.headings : [],
    ok: record.ok !== false,
    sessionId,
    ...(typeof record.snapshotVersion === 'string' ? { snapshotVersion: record.snapshotVersion } : {}),
    tables: Array.isArray(record.tables) ? record.tables : [],
    text: typeof record.text === 'string' ? record.text : '',
    title: typeof record.title === 'string' ? record.title : '',
    url: typeof record.url === 'string' ? record.url : '',
    ...(typeof record.error === 'string' ? { error: record.error } : {})
  }
}

function emptyBrowserActionResult(
  action: BrowserDomActionPayload,
  sessionId: string,
  error: string
): BrowserActionResult {
  return {
    action: action.kind,
    ...(action.actionId ? { actionId: action.actionId } : {}),
    capturedAt: Date.now(),
    dispatched: false,
    error,
    ok: false,
    sessionId,
    ...(action.snapshotVersion ? { snapshotVersion: action.snapshotVersion } : {})
  }
}

function normalizeBrowserActionResult(
  raw: unknown,
  action: BrowserDomActionPayload,
  sessionId: string
): BrowserActionResult {
  if (!raw || typeof raw !== 'object') {
    return emptyBrowserActionResult(action, sessionId, 'Action returned no data')
  }

  const record = raw as Partial<BrowserActionResult>

  return {
    action: action.kind,
    ...(action.actionId ? { actionId: action.actionId } : {}),
    capturedAt: typeof record.capturedAt === 'number' ? record.capturedAt : Date.now(),
    dispatched: typeof record.dispatched === 'boolean' ? record.dispatched : record.ok === true,
    ok: record.ok === true,
    sessionId,
    ...(action.snapshotVersion ? { snapshotVersion: action.snapshotVersion } : {}),
    ...(record.target && typeof record.target === 'object' ? { target: record.target } : {}),
    ...(typeof record.title === 'string' ? { title: record.title } : {}),
    ...(typeof record.url === 'string' ? { url: record.url } : {}),
    ...(typeof record.error === 'string' ? { error: record.error } : {})
  }
}

export function BrowserPane({ setTitlebarToolGroup }: BrowserPaneProps) {
  const sessionId = useStore($browserSessionId)
  const activeGatewayProfile = useStore($activeGatewayProfile)
  const browserState = useStore($browserCurrentState)
  const driveCommand = useStore($browserDriveCommand)
  const webviewRef = useRef<BrowserWebview | null>(null)
  const hostRef = useRef<HTMLDivElement | null>(null)
  const lastHandledDriveCommandIdRef = useRef(0)
  const lastRequestedUrlRef = useRef(browserState.url)
  const [addressValue, setAddressValue] = useState(browserState.url)
  const [canGoBack, setCanGoBack] = useState(false)
  const [canGoForward, setCanGoForward] = useState(false)
  const [currentUrl, setCurrentUrl] = useState(browserState.url)
  const [devtoolsOpen, setDevtoolsOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<BrowserLoadErrorState | null>(null)

  const publishBrowserState = useCallback(
    (patch: { canGoBack?: boolean; canGoForward?: boolean; loading?: boolean; title?: string; url?: string }) => {
      void window.hermesDesktop?.browser?.updateState?.({ ...patch, sessionId })
    },
    [sessionId]
  )

  const updateNavigationState = useCallback(() => {
    const webview = webviewRef.current
    const nextCanGoBack = Boolean(webview?.canGoBack?.())
    const nextCanGoForward = Boolean(webview?.canGoForward?.())

    setCanGoBack(nextCanGoBack)
    setCanGoForward(nextCanGoForward)
    publishBrowserState({ canGoBack: nextCanGoBack, canGoForward: nextCanGoForward })

    return { canGoBack: nextCanGoBack, canGoForward: nextCanGoForward }
  }, [publishBrowserState])

  const navigateTo = useCallback(
    (rawUrl: string) => {
      const url = normalizeBrowserUrl(rawUrl)

      lastRequestedUrlRef.current = url
      setAddressValue(url)
      setCurrentUrl(url)
      setLoadError(null)
      setBrowserSessionState(sessionId, { url })
      publishBrowserState({ loading: true, url })
      navigateWebview(webviewRef.current, url)
    },
    [publishBrowserState, sessionId]
  )

  const reload = useCallback(() => {
    setLoadError(null)
    publishBrowserState({ loading: true })
    webviewRef.current?.reload?.()
  }, [publishBrowserState])

  const completeSnapshotRequest = useCallback(
    async (requestId?: string) => {
      const webview = webviewRef.current
      let snapshot: BrowserSnapshot

      try {
        if (!webview?.executeJavaScript) {
          snapshot = emptyBrowserSnapshot(sessionId, 'Browser webview snapshot API is unavailable')
        } else {
          snapshot = normalizeBrowserSnapshot(
            await webview.executeJavaScript(BROWSER_SNAPSHOT_SCRIPT, false),
            sessionId
          )
        }
      } catch (error) {
        snapshot = emptyBrowserSnapshot(sessionId, error instanceof Error ? error.message : String(error))
      }

      void window.hermesDesktop?.browser?.completeSnapshot?.({ requestId, sessionId, snapshot })
    },
    [sessionId]
  )

  const completeActionRequest = useCallback(
    async (domAction: BrowserDomActionPayload | undefined, requestId?: string) => {
      const action = domAction?.kind ? domAction : ({ kind: 'click' } satisfies BrowserDomActionPayload)
      const webview = webviewRef.current
      let result = emptyBrowserActionResult(action, sessionId, 'Browser action did not run')

      try {
        if (!domAction?.kind) {
          result = emptyBrowserActionResult(action, sessionId, 'Browser action payload is missing')
        } else if (!webview?.executeJavaScript) {
          result = emptyBrowserActionResult(action, sessionId, 'Browser webview action API is unavailable')
        } else {
          const isSubmittingKey =
            action.kind === 'press' && ['enter', 'return'].includes(String(action.key || '').toLowerCase())

          const hasCurrentTarget = Boolean(
            action.actionId &&
            action.expectedUrl &&
            action.snapshotVersion &&
            action.target?.hermesRef &&
            action.target.hermesRef.startsWith(`${action.snapshotVersion}:`)
          )

          const requiresCurrentTarget =
            ['click', 'select', 'setValue', 'type', 'upload'].includes(action.kind) || isSubmittingKey

          if (requiresCurrentTarget && !hasCurrentTarget) {
            throw new Error('Browser write target is not bound to the current snapshot')
          }

          if (
            action.kind === 'upload' &&
            (!action.upload?.name || !action.upload.mime || !Number.isSafeInteger(action.upload.size))
          ) {
            throw new Error('Browser upload metadata is invalid')
          }

          let executableAction: BrowserExecutableAction = action
          const useNativeKey = action.kind === 'press' && typeof webview.sendInputEvent === 'function'

          const useNativeText =
            action.kind === 'type' &&
            action.target?.role === 'textbox' &&
            action.target?.tag !== 'input' &&
            action.target?.tag !== 'textarea' &&
            typeof webview.insertText === 'function'

          const localPath = String(action.text || '')

          if (action.kind === 'upload') {
            if (!localPath.startsWith('/')) {
              throw new Error('Browser upload requires an absolute local file path')
            }

            const dataUrl = await window.hermesDesktop?.readFileDataUrl?.(localPath)

            if (!dataUrl) {
              throw new Error('Unable to read local upload file')
            }

            executableAction = { ...action, text: dataUrl }
          }

          if (useNativeKey) {
            executableAction = { ...executableAction, nativeKey: true }
          }

          if (useNativeText) {
            executableAction = { ...executableAction, nativeText: true }
          }

          result = normalizeBrowserActionResult(
            await webview.executeJavaScript(browserActionScript(executableAction), true),
            action,
            sessionId
          )

          if (result.ok && useNativeKey) {
            const key = String(action.key || 'Enter')
            webview.sendInputEvent?.({ keyCode: key, type: 'keyDown' })
            result = { ...result, dispatched: true }
            webview.sendInputEvent?.({ keyCode: key, type: 'keyUp' })
          }

          if (result.ok && useNativeText) {
            result = { ...result, dispatched: true }
            await webview.insertText?.(String(action.text ?? action.value ?? ''))
          }
        }
      } catch (error) {
        result = {
          ...emptyBrowserActionResult(action, sessionId, error instanceof Error ? error.message : String(error)),
          dispatched: result.dispatched
        }
      }

      void window.hermesDesktop?.browser?.completeAction?.({ requestId, result, sessionId })
    },
    [sessionId]
  )

  const completeWatchRequest = useCallback(
    async (watch: BrowserWatchRequest | undefined, requestId?: string) => {
      const webview = webviewRef.current
      let result: BrowserWatchResult

      try {
        if (!watch?.live) {
          throw new Error('Browser live watch payload is missing')
        }

        if (!webview?.executeJavaScript) {
          throw new Error('Browser webview live watch API is unavailable')
        }

        const raw = await webview.executeJavaScript(browserLiveWatchScript(watch), false)

        if (!raw || typeof raw !== 'object') {
          throw new Error('Browser live watch returned no data')
        }

        result = { ...(raw as Omit<BrowserWatchResult, 'sessionId'>), sessionId }
      } catch (error) {
        result = {
          dropped: 0,
          events: [],
          error: error instanceof Error ? error.message : String(error),
          ok: false,
          sessionId,
          status: 'error',
          url: webview?.getURL?.() || currentUrl
        }
      }

      void window.hermesDesktop?.browser?.completeWatch?.({ requestId, result, sessionId })
    },
    [currentUrl, sessionId]
  )

  const toggleDevTools = useCallback(() => {
    const webview = webviewRef.current

    if (!webview?.openDevTools) {
      return
    }

    if (webview.isDevToolsOpened?.()) {
      webview.closeDevTools?.()
      setDevtoolsOpen(false)

      return
    }

    webview.openDevTools()
    setDevtoolsOpen(true)
  }, [])

  useEffect(() => {
    if (!setTitlebarToolGroup) {
      return
    }

    const tools: TitlebarTool[] = [
      {
        active: devtoolsOpen,
        icon: <Bug />,
        id: `${TITLEBAR_GROUP_ID}-devtools`,
        label: devtoolsOpen ? 'Hide browser DevTools' : 'Open browser DevTools',
        onSelect: toggleDevTools
      }
    ]

    setTitlebarToolGroup(TITLEBAR_GROUP_ID, tools)

    return () => setTitlebarToolGroup(TITLEBAR_GROUP_ID, [])
  }, [devtoolsOpen, setTitlebarToolGroup, toggleDevTools])

  useEffect(() => {
    setAddressValue(browserState.url)
    setCurrentUrl(browserState.url)
    setLoadError(null)

    const webviewUrl = webviewRef.current?.getURL?.()

    if (webviewUrl !== browserState.url && lastRequestedUrlRef.current !== browserState.url) {
      lastRequestedUrlRef.current = browserState.url
      navigateWebview(webviewRef.current, browserState.url)
    }
  }, [browserState.url, sessionId])

  useEffect(() => {
    const host = hostRef.current

    if (!host) {
      return
    }

    host.replaceChildren()
    const initialUrl = $browserCurrentState.get().url
    const webview = document.createElement('webview') as BrowserWebview
    webview.className = 'flex h-full w-full flex-1 bg-white dark:bg-black'
    webview.setAttribute('partition', browserPartition(activeGatewayProfile, sessionId))
    webview.setAttribute('src', initialUrl)
    webview.setAttribute('webpreferences', 'contextIsolation=yes,nodeIntegration=no,sandbox=yes')

    const onNavigate = (event: Event) => {
      const detail = event as Event & { url?: string }
      const url = normalizeBrowserUrl(detail.url || webview.getURL?.() || initialUrl)

      lastRequestedUrlRef.current = url
      setLoadError(null)
      setCurrentUrl(url)
      setAddressValue(url)
      setBrowserSessionState(sessionId, { title: webview.getTitle?.() || undefined, url })
      const navState = updateNavigationState()
      publishBrowserState({ ...navState, loading: false, title: webview.getTitle?.() || undefined, url })
    }

    const onTitle = (event: Event) => {
      const detail = event as Event & { title?: string }
      const title = detail.title || webview.getTitle?.() || ''

      if (title) {
        setBrowserSessionState(sessionId, { title })
        publishBrowserState({ title })
      }
    }

    const onFail = (event: Event) => {
      const detail = event as Event & {
        errorCode?: number
        errorDescription?: string
        validatedURL?: string
      }

      if (detail.errorCode === -3) {
        return
      }

      const url = detail.validatedURL || webview.getURL?.() || lastRequestedUrlRef.current

      setLoadError({
        code: detail.errorCode,
        description: detail.errorDescription || 'The embedded browser could not load this page.',
        url
      })
      setLoading(false)
      const navState = updateNavigationState()
      publishBrowserState({ ...navState, loading: false, url })
    }

    const onStart = () => {
      setLoading(true)
      setLoadError(null)
      publishBrowserState({ loading: true, url: webview.getURL?.() || lastRequestedUrlRef.current })
    }

    const onStop = () => {
      setLoading(false)
      const navState = updateNavigationState()
      publishBrowserState({
        ...navState,
        loading: false,
        title: webview.getTitle?.() || undefined,
        url: webview.getURL?.()
      })
    }

    webview.addEventListener('did-fail-load', onFail)
    webview.addEventListener('did-navigate', onNavigate)
    webview.addEventListener('did-navigate-in-page', onNavigate)
    webview.addEventListener('did-start-loading', onStart)
    webview.addEventListener('did-stop-loading', onStop)
    webview.addEventListener('page-title-updated', onTitle)
    host.appendChild(webview)
    webviewRef.current = webview

    return () => {
      webview.removeEventListener('did-fail-load', onFail)
      webview.removeEventListener('did-navigate', onNavigate)
      webview.removeEventListener('did-navigate-in-page', onNavigate)
      webview.removeEventListener('did-start-loading', onStart)
      webview.removeEventListener('did-stop-loading', onStop)
      webview.removeEventListener('page-title-updated', onTitle)
      webview.remove()
      webviewRef.current = null
    }
  }, [activeGatewayProfile, publishBrowserState, sessionId, updateNavigationState])

  // Listen for drive commands from the store. open/navigate are primarily
  // handled by the persisted URL state; reload/back/forward must touch the
  // live <webview> instance directly.
  useEffect(() => {
    if (
      !driveCommand ||
      driveCommand.sessionId !== sessionId ||
      driveCommand.id === lastHandledDriveCommandIdRef.current
    ) {
      return
    }

    lastHandledDriveCommandIdRef.current = driveCommand.id

    if (driveCommand.action === 'snapshot') {
      void completeSnapshotRequest(driveCommand.requestId)

      return
    }

    if (driveCommand.action === 'act') {
      void completeActionRequest(driveCommand.domAction, driveCommand.requestId)

      return
    }

    if (driveCommand.action === 'watch') {
      void completeWatchRequest(driveCommand.watch, driveCommand.requestId)

      return
    }

    const webview = webviewRef.current

    if (!webview) {
      return
    }

    if (driveCommand.action === 'reload') {
      reload()
    } else if (driveCommand.action === 'goBack') {
      webview.goBack?.()
    } else if (driveCommand.action === 'goForward') {
      webview.goForward?.()
    }
  }, [completeActionRequest, completeSnapshotRequest, completeWatchRequest, driveCommand, reload, sessionId])

  const activeDriveCommand = driveCommand?.sessionId === sessionId ? driveCommand : null
  const agentActionLabel = activeDriveCommand ? AGENT_ACTION_LABELS[activeDriveCommand.action] : null

  const submitAddress = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    navigateTo(addressValue)
  }

  const openExternal = () => {
    if (currentUrl && currentUrl !== 'about:blank') {
      void window.hermesDesktop?.openExternal(currentUrl)
    }
  }

  return (
    <aside className="relative flex h-full w-full min-w-0 flex-col overflow-hidden bg-(--ui-editor-surface-background) text-(--ui-text-tertiary)">
      <div className="flex h-(--titlebar-height) shrink-0 items-center gap-1 border-b border-(--ui-stroke-tertiary) bg-(--ui-sidebar-surface-background) px-2 [-webkit-app-region:no-drag]">
        <Tip label="Back">
          <button
            aria-label="Back"
            className="grid size-7 shrink-0 place-items-center rounded-md text-(--ui-text-tertiary) transition-colors hover:bg-(--chrome-action-hover) hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
            disabled={!canGoBack}
            onClick={() => webviewRef.current?.goBack?.()}
            type="button"
          >
            <Codicon name="arrow-left" size="1rem" />
          </button>
        </Tip>
        <Tip label="Forward">
          <button
            aria-label="Forward"
            className="grid size-7 shrink-0 place-items-center rounded-md text-(--ui-text-tertiary) transition-colors hover:bg-(--chrome-action-hover) hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
            disabled={!canGoForward}
            onClick={() => webviewRef.current?.goForward?.()}
            type="button"
          >
            <Codicon name="arrow-right" size="1rem" />
          </button>
        </Tip>
        <Tip label={loading ? 'Stop loading' : 'Reload'}>
          <button
            aria-label={loading ? 'Stop loading' : 'Reload'}
            className="grid size-7 shrink-0 place-items-center rounded-md text-(--ui-text-tertiary) transition-colors hover:bg-(--chrome-action-hover) hover:text-foreground"
            onClick={() => (loading ? webviewRef.current?.stop?.() : reload())}
            type="button"
          >
            <Codicon name={loading ? 'debug-stop' : 'refresh'} size="1rem" />
          </button>
        </Tip>
        <form className="min-w-0 flex-1" onSubmit={submitAddress}>
          <input
            aria-label="Browser address"
            className={cn(
              'h-8 w-full rounded-md border border-(--ui-stroke-tertiary) bg-(--ui-editor-surface-background) px-2.5 font-mono text-xs text-foreground outline-none transition-colors',
              'focus:border-(--ui-stroke-primary) focus:ring-2 focus:ring-sidebar-ring/35'
            )}
            onChange={event => setAddressValue(event.target.value)}
            spellCheck={false}
            value={addressValue}
          />
        </form>
        {agentActionLabel && (
          <div
            aria-label="Browser agent status"
            className="hidden shrink-0 items-center rounded-full border border-(--ui-stroke-tertiary) bg-(--ui-editor-surface-background) px-2 py-0.5 text-[0.625rem] font-medium text-(--ui-text-secondary) sm:flex"
          >
            Agent: {agentActionLabel}
          </div>
        )}
        <Tip label="Open in system browser">
          <button
            aria-label="Open in system browser"
            className="grid size-7 shrink-0 place-items-center rounded-md text-(--ui-text-tertiary) transition-colors hover:bg-(--chrome-action-hover) hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
            disabled={!currentUrl || currentUrl === 'about:blank'}
            onClick={openExternal}
            type="button"
          >
            <Codicon name="link-external" size="1rem" />
          </button>
        </Tip>
      </div>

      <div className="relative min-h-0 flex-1 overflow-hidden bg-white dark:bg-black">
        <div className={cn('absolute inset-0 flex', loadError && 'pointer-events-none opacity-0')} ref={hostRef} />
        {loadError && <BrowserLoadError error={loadError} onRetry={reload} />}
      </div>
    </aside>
  )
}

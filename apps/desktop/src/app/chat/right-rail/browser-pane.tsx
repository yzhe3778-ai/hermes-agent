import { useStore } from '@nanostores/react'
import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react'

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

import { BROWSER_SNAPSHOT_SCRIPT, browserActionScript, browserLiveWatchScript } from './browser-pane-scripts'
import { compactUrl } from './preview-console'
import { PreviewEmptyState } from './preview-file'
import { douyinReplyScript, type DouyinReplyVerification } from './site-adapters/douyin/reply-target'

export { BROWSER_SNAPSHOT_SCRIPT, browserActionScript, browserLiveWatchScript } from './browser-pane-scripts'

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
  adapterVersion?: string
  capturedAt: number
  dispatched: boolean
  ok: boolean
  sessionId: string
  snapshotVersion?: string
  steps?: string[]
  target?: BrowserActionTarget
  targetFingerprint?: string
  targetVerified?: boolean
  title?: string
  url?: string
  verification?: DouyinReplyVerification | null
  errorCode?: string
  finalUrl?: string
  inputVerified?: boolean
  riskCode?: string | null
  error?: string
}

interface BrowserWatchRequest {
  live: 'poll' | 'start' | 'stop'
  maxEvents?: number
}

interface BrowserWatchResult {
  adapterVersion?: string
  dropped: number
  events: Array<{
    eventId: string
    kind: string
    observedAt: number
    replyable: boolean
    sequence: number
    text: string
    userName: string
    authorId?: string
    authorProfileUrl?: string
    sourceId?: string
  }>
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
const DOUYIN_LEAD_PROFILE_ID = 'douyin-lead-agent'
const DOUYIN_OPERATOR_PARTITION = `${BROWSER_PARTITION_PREFIX}-douyin-operator`
const AI_STORE_BRAIN_PROFILE_ID = 'ai-store-brain'
const AI_STORE_BRAIN_PARTITION = `${BROWSER_PARTITION_PREFIX}-ai-store-brain`
const GMAIL_SHARED_PARTITION = `${BROWSER_PARTITION_PREFIX}-gmail`
const GMAIL_URL = 'https://mail.google.com/'

const BROWSER_PARTITION_PROFILE_SEEDS_STORAGE_KEY = 'hermes.desktop.browserPartitionProfileSeeds.v2'
const LEGACY_BROWSER_PARTITION_SEED = '__legacy_global__'

interface BrowserPartitionResolution {
  partition: string
  nextProfileSeeds?: Record<string, string>
}

function resolveProfileBrowserPartition(profileId: string, sessionId: string): BrowserPartitionResolution {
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

  return {
    partition:
      seed === LEGACY_BROWSER_PARTITION_SEED
        ? BROWSER_PARTITION_PREFIX
        : `${BROWSER_PARTITION_PREFIX}-${encodeURIComponent(seed)}`,
    ...(!existingSeed || promoteDraftSeed ? { nextProfileSeeds: { ...seeds, [profileKey]: seed } } : {})
  }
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

function webviewIsReady(
  webview: BrowserWebview | null,
  domReady: boolean,
): webview is BrowserWebview {
  return Boolean(webview?.isConnected && domReady)
}

function readWebviewUrl(webview: BrowserWebview | null, fallback: string, domReady: boolean) {
  if (webviewIsReady(webview, domReady) && webview?.getURL) {
    return webview.getURL() || fallback
  }

  return webview?.getAttribute('src') || fallback
}

function readWebviewTitle(webview: BrowserWebview | null, domReady: boolean) {
  return webviewIsReady(webview, domReady) ? webview?.getTitle?.() || undefined : undefined
}

function navigateWebview(webview: BrowserWebview | null, url: string, domReady: boolean) {
  if (!webview) {
    return
  }

  if (webviewIsReady(webview, domReady) && webview.loadURL) {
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
    ...(typeof record.adapterVersion === 'string' ? { adapterVersion: record.adapterVersion } : {}),
    capturedAt: typeof record.capturedAt === 'number' ? record.capturedAt : Date.now(),
    dispatched: typeof record.dispatched === 'boolean' ? record.dispatched : record.ok === true,
    ok: record.ok === true,
    sessionId,
    ...(typeof record.snapshotVersion === 'string'
      ? { snapshotVersion: record.snapshotVersion }
      : action.snapshotVersion
        ? { snapshotVersion: action.snapshotVersion }
        : {}),
    ...(Array.isArray(record.steps) && record.steps.every(step => typeof step === 'string')
      ? { steps: record.steps }
      : {}),
    ...(record.target && typeof record.target === 'object' ? { target: record.target } : {}),
    ...(typeof record.title === 'string' ? { title: record.title } : {}),
    ...(typeof record.url === 'string'
      ? { url: record.url }
      : typeof record.finalUrl === 'string'
        ? { url: record.finalUrl }
        : {}),
    ...(typeof record.errorCode === 'string' ? { errorCode: record.errorCode } : {}),
    ...(typeof record.finalUrl === 'string' ? { finalUrl: record.finalUrl } : {}),
    ...(typeof record.inputVerified === 'boolean' ? { inputVerified: record.inputVerified } : {}),
    ...(typeof record.riskCode === 'string' || record.riskCode === null ? { riskCode: record.riskCode } : {}),
    ...(typeof record.targetFingerprint === 'string' ? { targetFingerprint: record.targetFingerprint } : {}),
    ...(typeof record.targetVerified === 'boolean' ? { targetVerified: record.targetVerified } : {}),
    ...(record.verification === null || (record.verification && typeof record.verification === 'object')
      ? { verification: record.verification }
      : {}),
    ...(typeof record.error === 'string' ? { error: record.error } : {})
  }
}

export function BrowserPane({ setTitlebarToolGroup }: BrowserPaneProps) {
  const sessionId = useStore($browserSessionId)
  const activeGatewayProfile = useStore($activeGatewayProfile)
  const browserState = useStore($browserCurrentState)
  const driveCommand = useStore($browserDriveCommand)
  const webviewRef = useRef<BrowserWebview | null>(null)
  const webviewPartitionRef = useRef<string | null>(null)
  const webviewDomReadyRef = useRef(false)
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

  const profilePartitionResolution = useMemo(
    () => resolveProfileBrowserPartition(activeGatewayProfile, sessionId),
    [activeGatewayProfile, sessionId]
  )

  const partition =
    browserState.partitionScope === 'gmail'
      ? GMAIL_SHARED_PARTITION
      : normalizeProfileKey(activeGatewayProfile) === DOUYIN_LEAD_PROFILE_ID
        ? DOUYIN_OPERATOR_PARTITION
        : normalizeProfileKey(activeGatewayProfile) === AI_STORE_BRAIN_PROFILE_ID
          ? AI_STORE_BRAIN_PARTITION
          : profilePartitionResolution.partition

  const sharedGmailBrowser = partition === GMAIL_SHARED_PARTITION
  const nextProfileSeeds = profilePartitionResolution.nextProfileSeeds

  useEffect(() => {
    if (nextProfileSeeds) {
      persistStringRecord(BROWSER_PARTITION_PROFILE_SEEDS_STORAGE_KEY, nextProfileSeeds)
    }
  }, [nextProfileSeeds])

  const publishBrowserState = useCallback(
    (patch: { canGoBack?: boolean; canGoForward?: boolean; loading?: boolean; title?: string; url?: string }) => {
      void window.hermesDesktop?.browser?.updateState?.({ ...patch, sessionId })
    },
    [sessionId]
  )

  const updateNavigationState = useCallback(() => {
    const webview = webviewRef.current
    const ready = webviewIsReady(webview, webviewDomReadyRef.current)
    const nextCanGoBack = Boolean(ready && webview?.canGoBack?.())
    const nextCanGoForward = Boolean(ready && webview?.canGoForward?.())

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
      const nextState = setBrowserSessionState(sessionId, { url })
      publishBrowserState({ loading: true, url })

      const targetPartition =
        nextState.partitionScope === 'gmail'
          ? GMAIL_SHARED_PARTITION
          : normalizeProfileKey(activeGatewayProfile) === DOUYIN_LEAD_PROFILE_ID
            ? DOUYIN_OPERATOR_PARTITION
            : normalizeProfileKey(activeGatewayProfile) === AI_STORE_BRAIN_PROFILE_ID
              ? AI_STORE_BRAIN_PARTITION
              : profilePartitionResolution.partition

      if (webviewPartitionRef.current === targetPartition) {
        navigateWebview(webviewRef.current, url, webviewDomReadyRef.current)
      }
    },
    [activeGatewayProfile, profilePartitionResolution.partition, publishBrowserState, sessionId]
  )

  const reload = useCallback(() => {
    setLoadError(null)
    publishBrowserState({ loading: true })
    const webview = webviewRef.current

    if (webviewIsReady(webview, webviewDomReadyRef.current)) {
      webview?.reload?.()
    }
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
        } else if (action.kind === 'douyinReply') {
          if (!action.reply || action.actionId !== action.reply.actionId) {
            throw new Error('Douyin reply action binding is invalid')
          }

          result = normalizeBrowserActionResult(
            await webview.executeJavaScript(douyinReplyScript(action.reply), true),
            action,
            sessionId
          )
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
          url: readWebviewUrl(webview, currentUrl, webviewDomReadyRef.current)
        }
      }

      void window.hermesDesktop?.browser?.completeWatch?.({ requestId, result, sessionId })
    },
    [currentUrl, sessionId]
  )

  const toggleDevTools = useCallback(() => {
    const webview = webviewRef.current

    if (!webviewIsReady(webview, webviewDomReadyRef.current) || !webview?.openDevTools) {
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

    if (webviewPartitionRef.current !== partition) {
      return
    }

    const webview = webviewRef.current
    const webviewUrl = readWebviewUrl(webview, browserState.url, webviewDomReadyRef.current)

    if (webviewUrl !== browserState.url && lastRequestedUrlRef.current !== browserState.url) {
      lastRequestedUrlRef.current = browserState.url
      navigateWebview(webview, browserState.url, webviewDomReadyRef.current)
    }
  }, [browserState.url, partition, sessionId])

  useEffect(() => {
    const host = hostRef.current

    if (!host) {
      return
    }

    host.replaceChildren()
    webviewDomReadyRef.current = false
    const initialUrl = $browserCurrentState.get().url
    const webview = document.createElement('webview') as BrowserWebview
    webview.className = 'flex h-full w-full flex-1 bg-white dark:bg-black'
    webview.setAttribute('partition', partition)
    webview.setAttribute('webpreferences', 'contextIsolation=yes,nodeIntegration=no,sandbox=yes')
    webviewPartitionRef.current = partition

    const onNavigate = (event: Event) => {
      const detail = event as Event & { isMainFrame?: boolean; url?: string }

      if (detail.isMainFrame === false) {
        return
      }

      const url = normalizeBrowserUrl(
        detail.url || readWebviewUrl(webview, initialUrl, webviewDomReadyRef.current)
      )

      const title = readWebviewTitle(webview, webviewDomReadyRef.current)

      lastRequestedUrlRef.current = url
      setLoadError(null)
      setCurrentUrl(url)
      setAddressValue(url)
      setBrowserSessionState(sessionId, { title, url })
      const navState = updateNavigationState()
      publishBrowserState({ ...navState, loading: false, title, url })
    }

    const onTitle = (event: Event) => {
      const detail = event as Event & { title?: string }
      const title = detail.title || readWebviewTitle(webview, webviewDomReadyRef.current) || ''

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

      const url =
        detail.validatedURL || readWebviewUrl(webview, lastRequestedUrlRef.current, webviewDomReadyRef.current)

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
      publishBrowserState({
        loading: true,
        url: readWebviewUrl(webview, lastRequestedUrlRef.current, webviewDomReadyRef.current)
      })
    }

    const onStop = () => {
      setLoading(false)
      const navState = updateNavigationState()
      publishBrowserState({
        ...navState,
        loading: false,
        title: readWebviewTitle(webview, webviewDomReadyRef.current),
        url: readWebviewUrl(webview, lastRequestedUrlRef.current, webviewDomReadyRef.current)
      })
    }

    const onDomReady = () => {
      webviewDomReadyRef.current = true
      updateNavigationState()
    }

    webview.addEventListener('dom-ready', onDomReady)
    webview.addEventListener('did-fail-load', onFail)
    webview.addEventListener('did-navigate', onNavigate)
    webview.addEventListener('did-navigate-in-page', onNavigate)
    webview.addEventListener('did-start-loading', onStart)
    webview.addEventListener('did-stop-loading', onStop)
    webview.addEventListener('page-title-updated', onTitle)
    host.appendChild(webview)
    webviewRef.current = webview
    // Electron upgrades <webview> into a guest only after it is connected.
    // Assigning src before append can leave the guest parked at about:blank.
    webview.setAttribute('src', initialUrl)

    return () => {
      webviewDomReadyRef.current = false
      webview.removeEventListener('dom-ready', onDomReady)
      webview.removeEventListener('did-fail-load', onFail)
      webview.removeEventListener('did-navigate', onNavigate)
      webview.removeEventListener('did-navigate-in-page', onNavigate)
      webview.removeEventListener('did-start-loading', onStart)
      webview.removeEventListener('did-stop-loading', onStop)
      webview.removeEventListener('page-title-updated', onTitle)
      webview.remove()
      webviewRef.current = null
      webviewPartitionRef.current = null
    }
  }, [partition, publishBrowserState, sessionId, updateNavigationState])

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

    if (!webviewIsReady(webview, webviewDomReadyRef.current)) {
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
        {sharedGmailBrowser && (
          <div
            aria-label="Shared Gmail browser"
            className="hidden shrink-0 items-center rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[0.625rem] font-medium text-emerald-700 sm:flex dark:text-emerald-300"
          >
            Gmail 共享
          </div>
        )}
        <Tip label="Open shared Gmail browser">
          <button
            aria-label="Open shared Gmail browser"
            aria-pressed={sharedGmailBrowser}
            className={cn(
              'grid size-7 shrink-0 place-items-center rounded-md text-(--ui-text-tertiary) transition-colors hover:bg-(--chrome-action-hover) hover:text-foreground',
              sharedGmailBrowser && 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
            )}
            onClick={() => navigateTo(GMAIL_URL)}
            type="button"
          >
            <Codicon name="mail" size="1rem" />
          </button>
        </Tip>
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

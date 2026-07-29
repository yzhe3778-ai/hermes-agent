import {
  DOUYIN_ADAPTER_VERSION,
  DOUYIN_EVENT_TIME_BUCKET_MS,
  DOUYIN_LIVE_CONTAINER_SELECTORS,
  DOUYIN_LIVE_EVENT_SELECTORS,
  DOUYIN_LIVE_TEXT_SELECTORS,
  DOUYIN_LIVE_USER_SELECTORS,
  type DouyinLiveEvent,
  type DouyinLiveEventKind
} from './types'

export interface DouyinLiveWatchRequest {
  live: 'poll' | 'start' | 'stop'
  maxEvents?: number
}

export interface DouyinLiveWatchResult {
  adapterVersion: string
  dropped: number
  events: DouyinLiveEvent[]
  ok: boolean
  status: string
  url: string
  roomId?: string
  error?: string
}

interface RuntimeConfig {
  adapterVersion: string
  containerSelector: string
  eventSelector: string
  textSelector: string
  timeBucketMs: number
  userSelector: string
}

interface RuntimeEvent {
  adapterVersion: string
  eventId: string
  kind: DouyinLiveEventKind
  replyable: boolean
  text: string
  userName: string
  authorId?: string
  authorProfileUrl?: string
  sourceId?: string
}

interface RuntimeState {
  dropped: number
  nextSequence: number
  observer: MutationObserver | null
  queue: DouyinLiveEvent[]
  seen: Set<string>
  startedAt: number
  status: string
  url: string
}

function douyinLiveWatchRuntime(request: DouyinLiveWatchRequest, config: RuntimeConfig): DouyinLiveWatchResult {
  const clean = (value: unknown) =>
    String(value || '')
      .normalize('NFKC')
      .replace(/\s+/g, ' ')
      .trim()

  const clip = (value: unknown, max: number) => clean(value).slice(0, max)

  const hash = (value: string) => {
    let result = 2166136261

    for (let index = 0; index < value.length; index += 1) {
      result ^= value.charCodeAt(index)
      result = Math.imul(result, 16777619)
    }

    return (result >>> 0).toString(36)
  }

  const roomId = () => location.pathname.split('/').filter(Boolean)[0] || undefined

  const publicProfileUrl = (element: Element, userElement: Element | null) => {
    const candidates = [
      userElement?.closest('a[href]')?.getAttribute('href'),
      userElement?.querySelector('a[href]')?.getAttribute('href'),
      element.querySelector('a[href*="/user/"]')?.getAttribute('href')
    ]

    for (const candidate of candidates) {
      if (!candidate) continue

      try {
        const parsed = new URL(candidate, location.href)
        const host = parsed.hostname.toLowerCase().replace(/\.$/, '')

        if (
          parsed.protocol === 'https:' &&
          (host === 'douyin.com' || host.endsWith('.douyin.com')) &&
          parsed.pathname.startsWith('/user/') &&
          !parsed.username &&
          !parsed.password
        ) {
          return `https://${host}${parsed.pathname.replace(/\/$/, '')}`
        }
      } catch {
        // Ignore malformed or non-public anchors from the live-chat DOM.
      }
    }

    return undefined
  }

  const eventKind = (element: Element, text: string): DouyinLiveEventKind => {
    const marker = clean(`${element.getAttribute('data-e2e') || ''} ${element.className || ''}`).toLowerCase()

    if (marker.includes('gift') || /送出|礼物|钻石|支付|充值|打赏/.test(text)) {return 'gift'}

    if (marker.includes('follow') || text.includes('关注了主播')) {return 'follow'}

    if (marker.includes('enter') || /^(?:进入直播间|来了)$/.test(text)) {return 'enter'}

    if (marker.includes('system') || text.includes('抖音严禁未成年人直播')) {return 'system'}

    if (
      marker.includes('comment') ||
      marker.includes('chat-message') ||
      marker.includes('webcast-chatroom___item')
    ) {return 'comment'}

    return 'unknown'
  }

  const stableEventId = ({
    authorId,
    kind,
    observedAt,
    sourceId,
    text,
    userName
  }: {
    authorId: string
    kind: DouyinLiveEventKind
    observedAt: number
    sourceId: string
    text: string
    userName: string
  }) => {
    const room = roomId() || 'unknown-room'

    const identity = sourceId
      ? ['platform', room, kind, sourceId, authorId || clean(userName).toLowerCase(), clean(text).toLowerCase()]
      : [
          'fallback',
          room,
          kind,
          authorId || clean(userName).toLowerCase(),
          clean(text).toLowerCase(),
          Math.floor(observedAt / config.timeBucketMs)
        ]

    return `douyin-${hash(identity.join('|'))}`
  }

  const parseEvent = (element: Element, observedAt: number): RuntimeEvent | null => {
    const userElement = element.querySelector(config.userSelector)

    const explicitText = clean(
      Array.from(element.querySelectorAll(config.textSelector))
        .map(textElement => textElement.textContent || '')
        .join('')
    )

    const wholeText = clean(element.textContent)

    let rawUserName = clean(userElement?.textContent)

    if (!rawUserName && explicitText && wholeText.endsWith(explicitText)) {
      rawUserName = clean(wholeText.slice(0, -explicitText.length).replace(/[：:]\s*$/, ''))
    }

    let rawText =
      explicitText ||
      (rawUserName && wholeText.startsWith(rawUserName) ? clean(wholeText.slice(rawUserName.length)) : wholeText)

    if (!rawUserName && !explicitText) {
      const entry = wholeText.match(/^(.+?)\s*(进入直播间|来了)$/)

      if (entry) {
        rawUserName = clean(entry[1])
        rawText = clean(entry[2])
      }
    }

    if (!rawText) {return null}

    const kind = eventKind(element, rawText)

    const sourceId = clean(
      element.getAttribute('data-message-id') ||
        element.getAttribute('data-log-id') ||
        element.getAttribute('data-id') ||
        element.id
    )

    const authorId = clean(
      element.getAttribute('data-user-id') ||
        element.getAttribute('data-uid') ||
        userElement?.getAttribute('data-user-id') ||
        userElement?.getAttribute('data-uid')
    )
    const authorProfileUrl = publicProfileUrl(element, userElement)

    return {
      adapterVersion: config.adapterVersion,
      eventId: stableEventId({ authorId, kind, observedAt, sourceId, text: rawText, userName: rawUserName }),
      kind,
      replyable: kind === 'comment',
      text: clip(rawText, 2_000),
      userName: clip(rawUserName, 200),
      ...(authorId ? { authorId } : {}),
      ...(authorProfileUrl ? { authorProfileUrl } : {}),
      ...(sourceId ? { sourceId } : {})
    }
  }

  const eventElements = (root: Node) => {
    const elements: Element[] = []

    if (root instanceof Element && root.matches(config.eventSelector)) {elements.push(root)}

    if (root instanceof Element || root instanceof DocumentFragment) {
      elements.push(...root.querySelectorAll(config.eventSelector))
    }

    return Array.from(new Set(elements))
  }

  const response = (state?: RuntimeState, extra: Partial<DouyinLiveWatchResult> = {}): DouyinLiveWatchResult => ({
    adapterVersion: config.adapterVersion,
    dropped: state?.dropped || 0,
    events: [],
    ok: true,
    roomId: roomId(),
    status: state?.status || 'stopped',
    url: location.href,
    ...extra
  })

  const runtimeGlobal = globalThis as typeof globalThis & { __hermesLiveWatch?: RuntimeState }
  const previous = runtimeGlobal.__hermesLiveWatch

  if (request.live === 'start') {
    previous?.observer?.disconnect?.()
    const container = document.querySelector(config.containerSelector)

    if (!container) {
      runtimeGlobal.__hermesLiveWatch = undefined

      return response(undefined, {
        error: 'Douyin live event container was not found',
        ok: false,
        status: 'no-container'
      })
    }

    const state: RuntimeState = {
      dropped: 0,
      nextSequence: 1,
      observer: null,
      queue: [],
      seen: new Set(),
      startedAt: Date.now(),
      status: 'watching',
      url: location.href
    }

    const remember = (eventId: string) => {
      state.seen.add(eventId)
      const oldestEventId = state.seen.values().next().value

      if (state.seen.size > 2_000 && oldestEventId) {state.seen.delete(oldestEventId)}
    }

    for (const element of eventElements(container)) {
      const event = parseEvent(element, state.startedAt)

      if (event) {remember(event.eventId)}
    }

    const enqueue = (element: Element) => {
      const observedAt = Date.now()
      const event = parseEvent(element, observedAt)

      if (!event || state.seen.has(event.eventId)) {return}

      remember(event.eventId)
      state.queue.push({ ...event, observedAt, sequence: state.nextSequence++ })

      if (state.queue.length > 500) {
        state.queue.shift()
        state.dropped += 1
      }
    }

    state.observer = new MutationObserver(records => {
      for (const record of records) {
        if (record.type === 'characterData') {
          const element = record.target.parentElement?.closest(config.eventSelector)

          if (element && container.contains(element)) {enqueue(element)}

          continue
        }

        for (const node of record.addedNodes) {
          for (const element of eventElements(node)) {enqueue(element)}
        }
      }
    })
    state.observer.observe(container, { characterData: true, childList: true, subtree: true })
    runtimeGlobal.__hermesLiveWatch = state

    return response(state)
  }

  if (request.live === 'stop') {
    previous?.observer?.disconnect?.()

    if (previous) {
      previous.queue.length = 0
      previous.seen.clear()
      previous.status = 'stopped'
    }

    runtimeGlobal.__hermesLiveWatch = undefined

    return response(undefined)
  }

  if (!previous) {return response(undefined, { error: 'Live watcher is not running', ok: false })}

  if (previous.url !== location.href) {
    previous.observer?.disconnect?.()
    previous.queue.length = 0
    previous.seen.clear()
    previous.status = 'url-changed'
    runtimeGlobal.__hermesLiveWatch = undefined

    return response(previous, {
      error: 'Page URL changed; start a new live watcher',
      ok: false,
      status: 'url-changed'
    })
  }

  const maxEvents = Math.min(100, Math.max(1, Number(request.maxEvents) || 50))

  return response(previous, { events: previous.queue.splice(0, maxEvents) })
}

export function browserLiveWatchScript(request: DouyinLiveWatchRequest): string {
  const config: RuntimeConfig = {
    adapterVersion: DOUYIN_ADAPTER_VERSION,
    containerSelector: DOUYIN_LIVE_CONTAINER_SELECTORS.join(','),
    eventSelector: DOUYIN_LIVE_EVENT_SELECTORS.join(','),
    textSelector: DOUYIN_LIVE_TEXT_SELECTORS.join(','),
    timeBucketMs: DOUYIN_EVENT_TIME_BUCKET_MS,
    userSelector: DOUYIN_LIVE_USER_SELECTORS.join(',')
  }

  return `(${douyinLiveWatchRuntime.toString()})(${JSON.stringify(request)}, ${JSON.stringify(config)})`
}

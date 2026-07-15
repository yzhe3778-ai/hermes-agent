import type { BrowserDomActionPayload } from '@/store/browser'

export const BROWSER_SNAPSHOT_SCRIPT = String.raw`(() => {
  const MAX_TEXT = 200000
  const MAX_ELEMENTS = 500
  const MAX_TABLES = 30
  const MAX_ROWS = 80
  const MAX_CELL_TEXT = 500

  const clean = value => String(value || '').replace(/\s+/g, ' ').trim()
  const clip = (value, max = 4000) => clean(value).slice(0, max)
  const snapshotId = globalThis.crypto?.randomUUID?.() || (Date.now().toString(36) + Math.random().toString(36).slice(2))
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
    element.querySelector('[aria-label]')?.getAttribute('aria-label') ||
    'dom:' + elementPath(element)
  const elementText = element => {
    if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
      return element.placeholder || element.getAttribute('aria-label') || ''
    }

    return element.innerText || element.textContent || elementLabel(element) || element.getAttribute('data-placeholder') || ''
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
    document.querySelectorAll('a,button,input,textarea,select,[role],[contenteditable]:not([contenteditable="false"]),summary,label,[tabindex],[data-e2e],[data-testid]')
  )
  const pointerElements = Array.from(document.querySelectorAll('div,span,svg'))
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
        role: element.getAttribute('role') || undefined,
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

export function browserActionScript(action: BrowserDomActionPayload): string {
  return `(async () => {
  const action = ${JSON.stringify(action)}
  const TARGET_SELECTOR = '[data-hermes-browser-ref],a,button,input,textarea,select,[role],[contenteditable]:not([contenteditable="false"]),summary,label,[tabindex],[data-e2e],[data-testid]'
  const clean = value => String(value || '').replace(/\\s+/g, ' ').trim()
  const clip = (value, max = 2000) => clean(value).slice(0, max)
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
    element.querySelector('[aria-label]')?.getAttribute('aria-label') ||
    'dom:' + elementPath(element)
  const elementText = element => {
    if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
      return element.placeholder || element.getAttribute('aria-label') || ''
    }

    return element.innerText || element.textContent || elementLabel(element) || element.getAttribute('data-placeholder') || ''
  }
  const targetInfo = (element, index) => ({
    ariaLabel: elementLabel(element) || undefined,
    hermesRef: element.getAttribute('data-hermes-browser-ref') || undefined,
    href: element instanceof HTMLAnchorElement ? element.href || undefined : undefined,
    id: element.id || undefined,
    index,
    name: element.getAttribute('name') || undefined,
    placeholder: element.getAttribute('placeholder') || element.getAttribute('data-placeholder') || undefined,
    role: element.getAttribute('role') || undefined,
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

    if (
      element instanceof HTMLElement &&
      element.hasAttribute('contenteditable') &&
      element.getAttribute('contenteditable') !== 'false'
    ) {
      element.textContent = value
      emitInput(element)
      return true
    }

    return false
  }
  const uploadLocalFile = async value => {
    const fileInput = document.querySelector('input[type="file"]')
    if (!(fileInput instanceof HTMLInputElement)) return { error: 'Page has no file input' }
    const source = String(value || '').trim()
    const path = String(action.value || '').trim()
    if (!source.startsWith('data:') || !path.startsWith('/')) return { error: 'Local upload payload is invalid' }
    const response = await fetch(source)
    if (!response.ok) return { error: 'Unable to decode local file' }
    const blob = await response.blob()
    const mime = blob.type || 'application/octet-stream'
    const name = path.split('/').filter(Boolean).pop() || 'upload'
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
    capturedAt: Date.now(),
    ok,
    target,
    title: document.title || '',
    url: location.href,
    ...extra
  })

  if (typeof action.expectedUrl === 'string' && action.expectedUrl && location.href !== action.expectedUrl) {
    return finish(false, undefined, { error: 'Page URL changed after the snapshot; take a new browser_snapshot before acting' })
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
    if (element instanceof HTMLSelectElement) {
      const option = Array.from(element.options).find(item => item.value === next || clean(item.textContent) === clean(next))
      if (!option) return finish(false, target, { error: 'Select option was not found' })
      element.value = option.value
      emitInput(element)
      return finish(true, targetInfo(element, index))
    }
    if (!setTextValue(element, next)) {
      const label = clean(elementText(element)).toLowerCase()
      if (element instanceof HTMLButtonElement && (label.includes('上传') || label.includes('upload'))) {
        const uploaded = await uploadLocalFile(next)
        if (uploaded.error) return finish(false, target, { error: uploaded.error })
        return finish(true, target)
      }
      return finish(false, target, { error: 'Target is not editable' })
    }
    return finish(true, targetInfo(element, index))
  }

  if (action.kind === 'select') {
    if (!(element instanceof HTMLSelectElement)) return finish(false, target, { error: 'Target is not a select element' })
    element.value = String(action.value ?? '')
    emitInput(element)
    return finish(true, targetInfo(element, index))
  }

  if (action.kind === 'press') {
    const key = String(action.key || 'Enter')
    element.dispatchEvent(keyEvent('keydown', key))
    element.dispatchEvent(keyEvent('keyup', key))
    if (key === 'Enter' && element instanceof HTMLInputElement) element.form?.requestSubmit?.()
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
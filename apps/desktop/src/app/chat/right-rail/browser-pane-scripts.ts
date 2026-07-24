import type { BrowserDomActionPayload } from '@/store/browser'

import { browserLiveWatchScript } from './site-adapters/douyin/live-events'
import {
  DOUYIN_SEND_CONTROL_PATTERN_SOURCE,
  DOUYIN_SNAPSHOT_EXTRA_SELECTORS,
  douyinAdapterMarker
} from './site-adapters/douyin/snapshot'

export { browserLiveWatchScript }

interface BrowserExecutableAction extends BrowserDomActionPayload {
  nativeKey?: boolean
  nativeText?: boolean
}

const GENERIC_TARGET_SELECTORS = [
  '[data-hermes-browser-ref]',
  'a',
  'button',
  'input',
  'textarea',
  'select',
  '[role]',
  '[contenteditable]:not([contenteditable="false"])',
  'summary',
  'label',
  '[tabindex]',
  '[data-e2e]',
  '[data-testid]'
]

const TARGET_SELECTOR = [...GENERIC_TARGET_SELECTORS, ...DOUYIN_SNAPSHOT_EXTRA_SELECTORS].join(',')

export const BROWSER_SNAPSHOT_SCRIPT = String.raw`(() => {
  ${douyinAdapterMarker()}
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
    return new RegExp(${JSON.stringify(DOUYIN_SEND_CONTROL_PATTERN_SOURCE)}).test(hint) ? '发送' : ''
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
  const MAX_SHADOW_DEPTH = 6
  const MAX_SHADOW_SCAN = 4000
  const queryAllDeep = (selector, root = document, depth = 0, out = [], budget = { n: MAX_SHADOW_SCAN }) => {
    if (!root || !root.querySelectorAll || budget.n <= 0) return out
    root.querySelectorAll(selector).forEach(element => out.push(element))
    if (depth >= MAX_SHADOW_DEPTH) return out
    const all = root.querySelectorAll('*')
    for (let i = 0; i < all.length && budget.n > 0; i += 1) {
      budget.n -= 1
      const shadow = all[i].shadowRoot
      if (shadow) queryAllDeep(selector, shadow, depth + 1, out, budget)
    }
    return out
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

  const semanticElements = queryAllDeep(${JSON.stringify(TARGET_SELECTOR.replace('[data-hermes-browser-ref],', ''))})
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

export function browserActionScript(action: BrowserExecutableAction): string {
  return `(async () => {
  const action = ${JSON.stringify(action)}
  ${douyinAdapterMarker()}
  const TARGET_SELECTOR = ${JSON.stringify(TARGET_SELECTOR)}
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
    return new RegExp(${JSON.stringify(DOUYIN_SEND_CONTROL_PATTERN_SOURCE)}).test(hint) ? '发送' : ''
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

    return element.innerText || element.textContent || elementLabel(element) || element.getAttribute('data-placeholder') || ''
  }
  const MAX_SHADOW_DEPTH = 6
  const MAX_SHADOW_SCAN = 4000
  const queryAllDeep = (selector, root = document, depth = 0, out = [], budget = { n: MAX_SHADOW_SCAN }) => {
    if (!root || !root.querySelectorAll || budget.n <= 0) return out
    root.querySelectorAll(selector).forEach(element => out.push(element))
    if (depth >= MAX_SHADOW_DEPTH) return out
    const all = root.querySelectorAll('*')
    for (let i = 0; i < all.length && budget.n > 0; i += 1) {
      budget.n -= 1
      const shadow = all[i].shadowRoot
      if (shadow) queryAllDeep(selector, shadow, depth + 1, out, budget)
    }
    return out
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
      const elements = queryAllDeep(TARGET_SELECTOR)
      const matches = elements
        .map((element, index) => ({ element, index, info: targetInfo(element, index) }))
        .filter(candidate => fingerprint.every(([key, value]) => candidate.info[key] === value))
      if (matches.length === 0) return { element: null, error: 'Target fingerprint was not found on the current page', index: -1 }
      if (matches.length > 1) return { element: null, error: 'Target fingerprint is ambiguous on the current page', index: -1 }
      return matches[0]
    }

    if (typeof action.selector === 'string' && action.selector.trim()) {
      const element = document.querySelector(action.selector)
      const index = queryAllDeep(TARGET_SELECTOR).indexOf(element)
      return { element, index }
    }

    if (Number.isInteger(action.index)) {
      const elements = queryAllDeep(TARGET_SELECTOR)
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

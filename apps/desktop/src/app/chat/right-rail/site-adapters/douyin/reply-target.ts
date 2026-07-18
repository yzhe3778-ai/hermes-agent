import {
  DOUYIN_ADAPTER_VERSION,
  DOUYIN_LIVE_EVENT_SELECTORS,
  DOUYIN_LIVE_TEXT_SELECTORS,
  DOUYIN_LIVE_USER_SELECTORS,
  type DouyinReplyTargetCandidate,
  type DouyinReplyTargetFingerprint,
  type DouyinReplyTargetResult
} from './types'

function clean(value: unknown): string {
  return String(value || '')
    .normalize('NFKC')
    .replace(/\s+/g, ' ')
    .trim()
}

function candidateFromElement(element: Element): DouyinReplyTargetCandidate {
  const userSelector = DOUYIN_LIVE_USER_SELECTORS.join(',')
  const textSelector = DOUYIN_LIVE_TEXT_SELECTORS.join(',')
  const userElement = element.querySelector(userSelector)
  const userName = clean(userElement?.textContent)
  const explicitText = clean(element.querySelector(textSelector)?.textContent)
  const wholeText = clean(element.textContent)

  const text =
    explicitText || (userName && wholeText.startsWith(userName) ? clean(wholeText.slice(userName.length)) : wholeText)

  return {
    authorId: clean(
      element.getAttribute('data-user-id') ||
        element.getAttribute('data-uid') ||
        userElement?.getAttribute('data-user-id') ||
        userElement?.getAttribute('data-uid')
    ),
    element,
    sourceId: clean(
      element.getAttribute('data-message-id') ||
        element.getAttribute('data-log-id') ||
        element.getAttribute('data-id') ||
        element.id
    ),
    text,
    userName
  }
}

function exactCandidateMatch(
  candidate: DouyinReplyTargetCandidate,
  fingerprint: DouyinReplyTargetFingerprint
): boolean {
  return (
    candidate.text === clean(fingerprint.text) &&
    (!fingerprint.userName || candidate.userName === clean(fingerprint.userName)) &&
    (!fingerprint.authorId || candidate.authorId === clean(fingerprint.authorId))
  )
}

export function findDouyinReplyTarget(
  root: ParentNode,
  fingerprint: DouyinReplyTargetFingerprint
): DouyinReplyTargetResult {
  const candidates = Array.from(root.querySelectorAll(DOUYIN_LIVE_EVENT_SELECTORS.join(','))).map(candidateFromElement)

  if (fingerprint.sourceId) {
    const sourceMatches = candidates.filter(candidate => candidate.sourceId === clean(fingerprint.sourceId))

    if (sourceMatches.length === 0) {
      return { error: 'not-found', ok: false }
    }

    if (sourceMatches.length > 1) {
      return { error: 'ambiguous', ok: false }
    }

    if (!exactCandidateMatch(sourceMatches[0], fingerprint)) {
      return { error: 'changed', ok: false }
    }

    return { candidate: sourceMatches[0], ok: true }
  }

  const matches = candidates.filter(candidate => exactCandidateMatch(candidate, fingerprint))

  if (matches.length === 0) {
    return { error: 'not-found', ok: false }
  }

  if (matches.length > 1) {
    return { error: 'ambiguous', ok: false }
  }

  return { candidate: matches[0], ok: true }
}

export type DouyinReplyOperationMode = 'dispatch' | 'inspect' | 'verify'
export type DouyinReplyVerificationOutcome = 'unknown' | 'verification_failed' | 'verified'

export interface DouyinReplyOperationRequest {
  actionId: string
  expectedUrl: string
  mode: DouyinReplyOperationMode
  replySha256: string
  targetCommentId: string
  targetFingerprint: string
  targetTextSha256: string
  replyText?: string
  snapshotVersion?: string
  targetAuthorId?: string
}

export interface DouyinReplyVerification {
  outcome: DouyinReplyVerificationOutcome
  targetFingerprint: string
}

export interface DouyinReplyOperationResult {
  action: 'douyinReply'
  actionId: string
  adapterVersion: string
  capturedAt: number
  dispatched: boolean
  finalUrl: string
  inputVerified: boolean
  ok: true
  riskCode: null | string
  snapshotVersion: string
  steps: string[]
  targetFingerprint: string
  targetVerified: boolean
  verification: DouyinReplyVerification | null
  error?: string
  errorCode?: string
}

export interface DouyinReplyExecutionEnvironment {
  currentUrl?: string
  root?: ParentNode
  wait?: (milliseconds: number) => Promise<void>
}

interface DouyinReplyRuntimeConfig {
  adapterVersion: string
  inputSelectors: string[]
  sendSelectors: string[]
  targetSelectors: string[]
  textSelectors: string[]
  userSelectors: string[]
}

const DOUYIN_REPLY_RUNTIME_CONFIG: DouyinReplyRuntimeConfig = {
  adapterVersion: DOUYIN_ADAPTER_VERSION,
  inputSelectors: [
    '[data-e2e="comment-input"] textarea',
    '[data-e2e="comment-input"] [contenteditable]:not([contenteditable="false"])',
    'textarea[placeholder*="评论"]',
    'textarea[placeholder*="互动"]',
    '[contenteditable]:not([contenteditable="false"])[data-placeholder*="评论"]',
    '[contenteditable]:not([contenteditable="false"])[data-placeholder*="互动"]',
    '[contenteditable]:not([contenteditable="false"])[aria-label*="评论"]'
  ],
  sendSelectors: [
    '[data-e2e="comment-submit"]',
    '[data-e2e="send-button"]',
    'button[class*="send-btn"]',
    'button[class*="send-button"]',
    '[class*="send-btn"]',
    '[class*="send-button"]'
  ],
  targetSelectors: [
    ...DOUYIN_LIVE_EVENT_SELECTORS,
    '[data-e2e="comment-item"]',
    '[data-e2e="comment-list-item"]',
    '[data-e2e="comment-item-container"]',
    '[data-comment-id]'
  ],
  textSelectors: [...DOUYIN_LIVE_TEXT_SELECTORS, '[data-e2e="comment-content"]', '[data-e2e="comment-text"]'],
  userSelectors: [...DOUYIN_LIVE_USER_SELECTORS, '[data-e2e="comment-user-name"]', '[data-e2e="user-name"]']
}

const DOUYIN_REPLY_REQUEST_KEYS = new Set([
  'actionId',
  'expectedUrl',
  'mode',
  'replySha256',
  'replyText',
  'snapshotVersion',
  'targetAuthorId',
  'targetCommentId',
  'targetFingerprint',
  'targetTextSha256'
])

function canonicalDouyinUrl(value: string): string | null {
  try {
    const parsed = new URL(value)

    if (
      parsed.protocol !== 'https:' ||
      !['live.douyin.com', 'www.douyin.com'].includes(parsed.hostname.toLowerCase()) ||
      (parsed.port && parsed.port !== '443') ||
      parsed.username ||
      parsed.password ||
      parsed.search ||
      parsed.hash ||
      !parsed.pathname.replace(/\/+$/, '')
    ) {
      return null
    }

    return `https://${parsed.hostname.toLowerCase()}${parsed.pathname.replace(/\/+$/, '') || '/'}`
  } catch {
    return null
  }
}

export function parseDouyinReplyOperationRequest(value: unknown): DouyinReplyOperationRequest | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return null
  }

  const record = value as Record<string, unknown>

  if (Object.keys(record).some(key => !DOUYIN_REPLY_REQUEST_KEYS.has(key))) {
    return null
  }

  const mode = record.mode
  const required = [
    record.actionId,
    record.expectedUrl,
    record.replySha256,
    record.targetCommentId,
    record.targetFingerprint,
    record.targetTextSha256
  ]

  if (
    !['dispatch', 'inspect', 'verify'].includes(String(mode)) ||
    required.some(item => typeof item !== 'string' || !item || item.length > 8_000) ||
    !canonicalDouyinUrl(String(record.expectedUrl)) ||
    ![record.replySha256, record.targetFingerprint, record.targetTextSha256].every(
      item => typeof item === 'string' && /^[a-f0-9]{64}$/.test(item)
    ) ||
    (record.replyText !== undefined && (typeof record.replyText !== 'string' || record.replyText.length > 2_000)) ||
    (record.snapshotVersion !== undefined &&
      (typeof record.snapshotVersion !== 'string' || !record.snapshotVersion || record.snapshotVersion.length > 500)) ||
    (record.targetAuthorId !== undefined &&
      (typeof record.targetAuthorId !== 'string' || record.targetAuthorId.length > 500))
  ) {
    return null
  }

  if (mode !== 'inspect' && (typeof record.replyText !== 'string' || !record.replyText)) {
    return null
  }

  if (mode === 'inspect' && (record.replyText !== undefined || record.snapshotVersion !== undefined)) {
    return null
  }

  if (mode === 'verify' && record.snapshotVersion !== undefined) {
    return null
  }

  if (mode === 'dispatch' && (typeof record.snapshotVersion !== 'string' || !record.snapshotVersion)) {
    return null
  }

  return {
    actionId: String(record.actionId),
    expectedUrl: String(record.expectedUrl),
    mode: mode as DouyinReplyOperationMode,
    replySha256: String(record.replySha256),
    targetCommentId: String(record.targetCommentId),
    targetFingerprint: String(record.targetFingerprint),
    targetTextSha256: String(record.targetTextSha256),
    ...(typeof record.replyText === 'string' ? { replyText: record.replyText } : {}),
    ...(typeof record.snapshotVersion === 'string' ? { snapshotVersion: record.snapshotVersion } : {}),
    ...(typeof record.targetAuthorId === 'string' ? { targetAuthorId: record.targetAuthorId } : {})
  }
}

export async function executeDouyinReplyOperation(
  request: DouyinReplyOperationRequest,
  environment: DouyinReplyExecutionEnvironment = {},
  config: DouyinReplyRuntimeConfig = DOUYIN_REPLY_RUNTIME_CONFIG
): Promise<DouyinReplyOperationResult> {
  const cleanText = (value: unknown) =>
    String(value || '')
      .normalize('NFKC')
      .replace(/\s+/g, ' ')
      .trim()

  const sha256 = (value: string) => {
    const constants = [
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98,
      0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
      0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8,
      0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
      0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819,
      0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
      0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
      0xc67178f2
    ]
    const initial = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]
    const bytes = new TextEncoder().encode(value)
    const paddedLength = Math.ceil((bytes.length + 9) / 64) * 64
    const padded = new Uint8Array(paddedLength)
    padded.set(bytes)
    padded[bytes.length] = 0x80
    const view = new DataView(padded.buffer)
    const bitLength = bytes.length * 8
    view.setUint32(paddedLength - 8, Math.floor(bitLength / 0x100000000))
    view.setUint32(paddedLength - 4, bitLength >>> 0)
    const hashes = [...initial]
    const rotate = (value: number, amount: number) => (value >>> amount) | (value << (32 - amount))

    for (let offset = 0; offset < paddedLength; offset += 64) {
      const words = new Uint32Array(64)
      for (let index = 0; index < 16; index += 1) {
        words[index] = view.getUint32(offset + index * 4)
      }
      for (let index = 16; index < 64; index += 1) {
        const previous15 = words[index - 15]
        const previous2 = words[index - 2]
        const sigma0 = rotate(previous15, 7) ^ rotate(previous15, 18) ^ (previous15 >>> 3)
        const sigma1 = rotate(previous2, 17) ^ rotate(previous2, 19) ^ (previous2 >>> 10)
        words[index] = (words[index - 16] + sigma0 + words[index - 7] + sigma1) >>> 0
      }
      let [a, b, c, d, e, f, g, h] = hashes
      for (let index = 0; index < 64; index += 1) {
        const sum1 = rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25)
        const choice = (e & f) ^ (~e & g)
        const first = (h + sum1 + choice + constants[index] + words[index]) >>> 0
        const sum0 = rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22)
        const majority = (a & b) ^ (a & c) ^ (b & c)
        const second = (sum0 + majority) >>> 0
        ;[a, b, c, d, e, f, g, h] = [(first + second) >>> 0, a, b, c, (d + first) >>> 0, e, f, g]
      }
      for (let index = 0; index < 8; index += 1) {
        hashes[index] = (hashes[index] + [a, b, c, d, e, f, g, h][index]) >>> 0
      }
    }

    return hashes.map(value => value.toString(16).padStart(8, '0')).join('')
  }

  const root = environment.root || globalThis.document
  const documentRoot = root instanceof Document ? root : root.ownerDocument || globalThis.document
  const currentUrl = environment.currentUrl || globalThis.location?.href || ''
  const canonicalUrl = (value: string) => {
    try {
      const parsed = new URL(value)
      if (
        parsed.protocol !== 'https:' ||
        !['live.douyin.com', 'www.douyin.com'].includes(parsed.hostname.toLowerCase()) ||
        (parsed.port && parsed.port !== '443') ||
        parsed.username ||
        parsed.password ||
        parsed.search ||
        parsed.hash
      ) {
        return ''
      }
      const path = parsed.pathname.replace(/\/+$/, '')
      return path ? `https://${parsed.hostname.toLowerCase()}${path}` : ''
    } catch {
      return ''
    }
  }
  const snapshotId = () =>
    globalThis.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`
  const steps: string[] = ['fresh_snapshot']
  let snapshotVersion = snapshotId()
  const expectedUrl = canonicalUrl(request.expectedUrl)
  const finalUrl = canonicalUrl(currentUrl)
  const response = (extra: Partial<DouyinReplyOperationResult> = {}): DouyinReplyOperationResult => ({
    action: 'douyinReply',
    actionId: request.actionId,
    adapterVersion: config.adapterVersion,
    capturedAt: Date.now(),
    dispatched: false,
    finalUrl: finalUrl || currentUrl,
    inputVerified: false,
    ok: true,
    riskCode: null,
    snapshotVersion,
    steps: [...steps],
    targetFingerprint: '',
    targetVerified: false,
    verification: null,
    ...extra
  })
  const queryUnique = (selectors: string[]) =>
    Array.from(new Set(selectors.flatMap(selector => Array.from(root.querySelectorAll(selector)))))
  const riskCode = () => {
    const pageText = cleanText(documentRoot.body?.innerText || documentRoot.body?.textContent).slice(0, 100_000)

    if (
      root.querySelector(
        '[class*="captcha"], [data-e2e*="captcha"], iframe[src*="captcha"], .captcha_verify_container'
      ) ||
      /请完成.{0,8}(验证码|安全验证)|滑块验证/.test(pageText)
    ) {
      return 'CAPTCHA_DETECTED'
    }
    if (
      root.querySelector('[class*="login-modal"], [data-e2e*="login-dialog"], [data-e2e="login-panel"]') ||
      /扫码登录后继续|登录后(?:才能|可).{0,12}(评论|互动|回复)/.test(pageText)
    ) {
      return 'LOGIN_REQUIRED'
    }
    if (/账号.{0,12}(功能受限|被限制|已封禁|异常)|评论功能.{0,8}(受限|关闭)/.test(pageText)) {
      return 'ACCOUNT_RESTRICTED'
    }
    if (/操作太频繁|请求过于频繁|请稍后再试/.test(pageText)) {
      return 'RATE_LIMITED'
    }
    return null
  }
  const candidate = (element: Element) => {
    const userElement = element.querySelector(config.userSelectors.join(','))
    const userName = cleanText(userElement?.textContent)
    const explicitText = cleanText(element.querySelector(config.textSelectors.join(','))?.textContent)
    const wholeText = cleanText(element.textContent)
    return {
      authorId: cleanText(
        element.getAttribute('data-user-id') ||
          element.getAttribute('data-uid') ||
          userElement?.getAttribute('data-user-id') ||
          userElement?.getAttribute('data-uid')
      ),
      element,
      sourceId: cleanText(
        element.getAttribute('data-message-id') ||
          element.getAttribute('data-comment-id') ||
          element.getAttribute('data-log-id') ||
          element.getAttribute('data-id') ||
          element.id
      ),
      text:
        explicitText ||
        (userName && wholeText.startsWith(userName) ? cleanText(wholeText.slice(userName.length)) : wholeText)
    }
  }
  const resolveTarget = () => {
    const elements = queryUnique(config.targetSelectors)
    if (!elements.length) {
      return { errorCode: 'UNSUPPORTED_LAYOUT' as const, match: null }
    }
    const matches = elements.map(candidate).filter(item => {
      if (sha256(item.text) !== request.targetTextSha256) {
        return false
      }
      if (request.targetAuthorId && item.authorId !== request.targetAuthorId) {
        return false
      }
      return request.targetCommentId.startsWith('fallback:') || item.sourceId === request.targetCommentId
    })
    if (matches.length !== 1) {
      return { errorCode: 'TARGET_CHANGED' as const, match: null }
    }
    return { errorCode: null, match: matches[0] }
  }
  const computeTargetFingerprint = () =>
    sha256(
      JSON.stringify({
        author_id: request.targetAuthorId || '',
        comment_id: request.targetCommentId,
        comment_text_sha256: request.targetTextSha256,
        target_url: expectedUrl
      })
    )
  const replyMatchCount = () =>
    queryUnique(config.targetSelectors)
      .map(candidate)
      .filter(item => sha256(item.text) === request.replySha256).length
  const runtimeGlobal = globalThis as typeof globalThis & {
    __hermesDouyinReplyActions?: Record<
      string,
      {
        baselineReplyMatches: number
        dispatched: boolean
        snapshotVersion: string
        targetFingerprint: string
        url: string
      }
    >
  }
  const states = (runtimeGlobal.__hermesDouyinReplyActions ||= {})
  const previous = states[request.actionId]
  const currentRisk = riskCode()

  if (currentRisk) {
    return response({ riskCode: currentRisk })
  }
  if (!expectedUrl || !finalUrl || expectedUrl !== finalUrl) {
    return response({ error: 'The Douyin page URL changed', errorCode: 'TARGET_CHANGED' })
  }
  if (request.mode === 'dispatch' && previous?.dispatched) {
    return response({
      dispatched: true,
      error: 'This reply action was already dispatched',
      errorCode: 'ACTION_ALREADY_DISPATCHED',
      targetFingerprint: previous.targetFingerprint,
      targetVerified: true,
      verification: { outcome: 'unknown', targetFingerprint: previous.targetFingerprint }
    })
  }
  if (
    request.mode === 'dispatch' &&
    (!previous ||
      previous.snapshotVersion !== request.snapshotVersion ||
      previous.targetFingerprint !== request.targetFingerprint ||
      previous.url !== finalUrl)
  ) {
    return response({ error: 'The inspected reply target is stale', errorCode: 'TARGET_CHANGED' })
  }

  const resolved = resolveTarget()
  if (!resolved.match) {
    return response({
      error: 'The approved comment target could not be resolved uniquely',
      errorCode: resolved.errorCode
    })
  }
  steps.push('target_resolved')
  const fingerprint = computeTargetFingerprint()
  if (fingerprint !== request.targetFingerprint) {
    return response({ error: 'The approved target fingerprint changed', errorCode: 'TARGET_CHANGED' })
  }
  steps.push('target_verified')

  if (request.mode === 'inspect') {
    states[request.actionId] = {
      baselineReplyMatches: 0,
      dispatched: false,
      snapshotVersion,
      targetFingerprint: fingerprint,
      url: finalUrl
    }
    return response({ targetFingerprint: fingerprint, targetVerified: true })
  }

  const normalizedReply = cleanText(request.replyText)
  if (!normalizedReply || sha256(normalizedReply) !== request.replySha256) {
    return response({
      error: 'The approved reply text changed',
      errorCode: 'TARGET_CHANGED',
      targetFingerprint: fingerprint,
      targetVerified: true
    })
  }

  if (request.mode === 'verify') {
    steps.push('verification_snapshot')
    const outcome: DouyinReplyVerificationOutcome =
      previous?.dispatched && replyMatchCount() > previous.baselineReplyMatches ? 'verified' : 'unknown'
    return response({
      dispatched: Boolean(previous?.dispatched),
      targetFingerprint: fingerprint,
      targetVerified: true,
      verification: { outcome, targetFingerprint: fingerprint }
    })
  }

  const inputs = queryUnique(config.inputSelectors).filter(element => !element.hasAttribute('disabled'))
  const sends = queryUnique(config.sendSelectors).filter(element => !element.hasAttribute('disabled'))
  if (inputs.length !== 1 || sends.length !== 1) {
    return response({
      error: 'The Douyin reply composer layout is unsupported or ambiguous',
      errorCode: 'UNSUPPORTED_LAYOUT',
      targetFingerprint: fingerprint,
      targetVerified: true
    })
  }
  const input = inputs[0]
  const send = sends[0]
  const emitInput = () => {
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.dispatchEvent(new Event('change', { bubbles: true }))
  }
  input.scrollIntoView?.({ block: 'center', inline: 'center' })
  ;(input as HTMLElement).focus?.()
  if (input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) {
    const prototype = input instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype
    const setter = Object.getOwnPropertyDescriptor(prototype, 'value')?.set
    setter ? setter.call(input, normalizedReply) : (input.value = normalizedReply)
  } else if (input instanceof HTMLElement && input.getAttribute('contenteditable') !== 'false') {
    const selection = globalThis.getSelection?.()
    const range = documentRoot.createRange()
    range.selectNodeContents(input)
    selection?.removeAllRanges()
    selection?.addRange(range)
    const inserted = documentRoot.execCommand?.('insertText', false, normalizedReply)
    if (!inserted) {
      input.textContent = normalizedReply
    }
  } else {
    return response({
      error: 'The Douyin reply input is not editable',
      errorCode: 'UNSUPPORTED_LAYOUT',
      targetFingerprint: fingerprint,
      targetVerified: true
    })
  }
  emitInput()
  steps.push('input_set')
  const readBack =
    input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement ? input.value : input.textContent
  const inputVerified = cleanText(readBack) === normalizedReply
  steps.push('input_read_back')
  if (!inputVerified) {
    return response({
      error: 'The Douyin reply input did not retain the approved text',
      errorCode: 'INPUT_MISMATCH',
      targetFingerprint: fingerprint,
      targetVerified: true
    })
  }

  const immediateRisk = riskCode()
  if (immediateRisk) {
    return response({
      inputVerified: true,
      riskCode: immediateRisk,
      targetFingerprint: fingerprint,
      targetVerified: true
    })
  }
  if (canonicalUrl(environment.currentUrl || globalThis.location?.href || '') !== expectedUrl) {
    return response({
      error: 'The Douyin page changed before dispatch',
      errorCode: 'TARGET_CHANGED',
      inputVerified: true,
      targetFingerprint: fingerprint,
      targetVerified: true
    })
  }

  const baselineReplyMatches = replyMatchCount()
  states[request.actionId] = {
    baselineReplyMatches,
    dispatched: true,
    snapshotVersion,
    targetFingerprint: fingerprint,
    url: finalUrl
  }
  steps.push('dispatch_marked')
  try {
    const mouseOptions = { bubbles: true, button: 0, buttons: 1, cancelable: true }
    if (typeof PointerEvent === 'function') {
      send.dispatchEvent(new PointerEvent('pointerdown', mouseOptions))
    }
    send.dispatchEvent(new MouseEvent('mousedown', mouseOptions))
    if (typeof PointerEvent === 'function') {
      send.dispatchEvent(new PointerEvent('pointerup', { ...mouseOptions, buttons: 0 }))
    }
    send.dispatchEvent(new MouseEvent('mouseup', { ...mouseOptions, buttons: 0 }))
    if (send instanceof HTMLElement && typeof send.click === 'function') {
      send.click()
    } else {
      send.dispatchEvent(new MouseEvent('click', { ...mouseOptions, buttons: 0 }))
    }
    steps.push('send_dispatched')
  } catch (error) {
    return response({
      dispatched: true,
      error: error instanceof Error ? error.message : String(error),
      errorCode: 'POST_DISPATCH_UNKNOWN',
      inputVerified: true,
      targetFingerprint: fingerprint,
      targetVerified: true,
      verification: { outcome: 'unknown', targetFingerprint: fingerprint }
    })
  }

  await (environment.wait ? environment.wait(250) : new Promise<void>(resolve => globalThis.setTimeout(resolve, 250)))
  snapshotVersion = snapshotId()
  steps.push('verification_snapshot')
  const outcome: DouyinReplyVerificationOutcome = replyMatchCount() > baselineReplyMatches ? 'verified' : 'unknown'
  return response({
    dispatched: true,
    inputVerified: true,
    targetFingerprint: fingerprint,
    targetVerified: true,
    verification: { outcome, targetFingerprint: fingerprint }
  })
}

export function douyinReplyScript(request: DouyinReplyOperationRequest, testCurrentUrl?: string): string {
  const environment = testCurrentUrl ? { currentUrl: testCurrentUrl } : {}
  return `(${executeDouyinReplyOperation.toString()})(${JSON.stringify(request)}, ${JSON.stringify(environment)}, ${JSON.stringify(DOUYIN_REPLY_RUNTIME_CONFIG)})`
}

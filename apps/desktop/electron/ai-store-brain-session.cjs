const crypto = require('node:crypto')
const fs = require('node:fs')

const AI_STORE_BRAIN_PARTITION = 'persist:hermes-browser-ai-store-brain'
const AI_STORE_BRAIN_LOGIN_URL = 'https://life.douyin.com/p/login'
const AI_STORE_BRAIN_VERIFY_URL = 'https://life.douyin.com/p/goods-list'
const AI_STORE_BRAIN_HOME_URL = 'https://life.douyin.com/p/home'
const COOKIE_FILE_MAX_BYTES = 2 * 1024 * 1024
const PENDING_IMPORT_TTL_MS = 5 * 60 * 1000

const ALLOWED_COOKIE_DOMAINS = new Set(['douyin.com', '.douyin.com', 'life.douyin.com', '.life.douyin.com'])

const EMPTY_CAPABILITIES = Object.freeze({
  canReadBusinessMetrics: false,
  canReadProducts: false,
  canWriteBenefits: false,
  canWriteDescription: false,
  canWriteImages: false,
  canWritePrice: false,
  canWriteTags: false,
  canWriteTitle: false
})

const READ_CAPABILITIES = Object.freeze({
  ...EMPTY_CAPABILITIES,
  canReadBusinessMetrics: false,
  canReadProducts: true
})

const AI_STORE_BRAIN_PAGE_PROBE = `(() => {
  const url = String(location.href || '')
  const title = String(document.title || '').slice(0, 160)
  const text = String(document.body?.innerText || '').slice(0, 6000)
  const requiresLogin = /\\/p\\/login(?:[/?#]|$)/i.test(url) || /登录抖音来客|扫码登录|验证码登录/.test(text)
  const riskControl = /验证码|安全验证|访问频繁|操作频繁|风险验证|请完成验证/.test(title + '\\n' + text)
  const systemError = /系统错误|系统异常|页面加载失败|网络异常|服务异常|请稍后重试/.test(title + '\\n' + text)
  return { requiresLogin, riskControl, systemError, title, url }
})()`

const AI_STORE_BRAIN_READ_SNAPSHOT = `(() => {
  const capturedAt = new Date().toISOString()
  const currentUrl = new URL(location.href)
  const compact = value => String(value || '').trim().replace(/\\s+/g, ' ').slice(0, 500)
  const leafTexts = root => Array.from(root?.querySelectorAll('*') || [])
    .filter(element => element.children.length === 0)
    .map(element => compact(element.innerText || element.textContent))
    .filter(Boolean)
  const tables = Array.from(document.querySelectorAll('main table.lifep-htmlTable'))
  const productTable = tables.find(table => table.querySelectorAll('tbody tr td').length > 0)
  const rows = Array.from(productTable?.querySelectorAll('tbody tr') || []).slice(0, 100)
  const products = []
  let selectedStore = null

  for (const row of rows) {
    const cells = Array.from(row.querySelectorAll('td'))
    if (cells.length < 8) continue

    const infoText = compact(cells[1]?.innerText)
    const productId = infoText.match(/ID[：:]\\s*(\\d{8,30})/)?.[1] || ''
    if (!productId) continue

    const candidates = leafTexts(cells[1]).filter(text =>
      !/^ID[：:]/.test(text) && text !== '团购' && !/^\\+\\d+$/.test(text) && text !== 'image'
    )
    const title = compact(candidates[0] || infoText.replace(/ID[：:][\\s\\S]*$/, ''))
    const description = compact(candidates.find(text => text !== title) || '')
    const priceText = compact(cells[2]?.innerText)
    const priceMatch = priceText.match(/￥\\s*(\\d+(?:\\.\\d{1,2})?)/)
    const merchantText = compact(cells[7]?.innerText)
    const storeId = merchantText.match(/ID[：:]\\s*(\\d{8,30})/)?.[1] || currentUrl.searchParams.get('groupid') || ''
    const storeName = compact(merchantText.replace(/ID[：:][\\s\\S]*$/, '')) || '抖音来客门店'
    if (!storeId) continue

    if (!selectedStore) {
      selectedStore = { accountId: currentUrl.searchParams.get('groupid') || storeId, city: null, id: storeId, name: storeName, status: 'active' }
    }

    const soldText = compact(cells[5]?.innerText)
    products.push({
      content: {
        benefits: [],
        coverImageUrl: null,
        description,
        priceFen: priceMatch ? Math.round(Number(priceMatch[1]) * 100) : 0,
        tags: [],
        title
      },
      platformDisplayedSales: /^\\d+$/.test(soldText) ? Number(soldText) : null,
      platformProductId: productId,
      status: compact(cells[3]?.innerText).includes('售卖中') ? 'active' : 'unknown',
      storeId
    })
  }

  if (!selectedStore) return { adapterVersion: 'life-goods-dom-v1', errorCode: 'NO_PRODUCT_ROWS' }
  const account = {
    displayName: selectedStore.name,
    id: currentUrl.searchParams.get('groupid') || selectedStore.accountId,
    maskedIdentity: null
  }
  selectedStore.accountId = account.id
  return {
    account,
    adapterVersion: 'life-goods-dom-v1',
    capturedAt,
    metrics: [],
    products,
    selectedStoreId: selectedStore.id,
    stores: [selectedStore]
  }
})()`

const AI_STORE_BRAIN_HOME_RANGE_MARKER = 'life-home-range-select-v1'
const AI_STORE_BRAIN_HOME_METRICS_MARKER = 'life-home-metrics-dom-v1'
const HOME_RANGE_LABELS = Object.freeze({
  last_30_days: '近30天',
  last_7_days: '近7天',
  this_month: '本月',
  today: '今天',
  yesterday: '昨天'
})

function selectHomeRangeScript(rangeKey) {
  const label = HOME_RANGE_LABELS[rangeKey]
  if (!label) throw storeBrainError('INVALID_REQUEST', '经营数据区间不受支持。')
  return `(() => {
    const marker = ${JSON.stringify(AI_STORE_BRAIN_HOME_RANGE_MARKER)}
    const label = ${JSON.stringify(label)}
    const compact = value => String(value || '').trim().replace(/\\s+/g, ' ')
    const buttons = Array.from(document.querySelectorAll('button')).filter(button =>
      compact(button.innerText || button.textContent) === label && button.getClientRects().length > 0
    )
    if (buttons.length !== 1) return { marker, ok: false, reason: 'RANGE_ACTION_NOT_UNIQUE' }
    buttons[0].click()
    return { marker, ok: true }
  })()`
}

const AI_STORE_BRAIN_READ_HOME_METRICS = `(() => {
  const adapterVersion = ${JSON.stringify(AI_STORE_BRAIN_HOME_METRICS_MARKER)}
  const capturedAt = new Date().toISOString()
  const compact = value => String(value || '').trim().replace(/\\s+/g, ' ').slice(0, 240)
  const visible = element => Boolean(element && element.getClientRects().length > 0)
  const leaves = Array.from(document.querySelectorAll('*')).filter(element =>
    element.children.length === 0 && visible(element)
  )
  const metricText = label => {
    const labels = leaves.filter(element => compact(element.innerText || element.textContent) === label)
    for (const leaf of labels) {
      let node = leaf.parentElement
      for (let depth = 0; node && depth < 5; depth += 1, node = node.parentElement) {
        const text = compact(node.innerText || node.textContent)
        if (visible(node) && text.startsWith(label) && text.length <= 120 && /[¥￥%\\d]/.test(text.slice(label.length))) {
          return text
        }
      }
    }
    return ''
  }
  const amountFen = text => {
    const match = text.match(/[¥￥]\\s*([\\d,]+(?:\\.\\d{1,2})?)/)
    return match ? Math.round(Number(match[1].replace(/,/g, '')) * 100) : null
  }
  const count = (text, label) => {
    const match = text.slice(label.length).match(/([\\d,]+)/)
    return match ? Number(match[1].replace(/,/g, '')) : null
  }
  const changeRate = text => {
    const match = text.match(/([+-]?[\\d,]+(?:\\.\\d+)?)\\s*%/)
    return match ? Number(match[1].replace(/,/g, '')) / 100 : null
  }
  const gmvText = metricText('成交金额')
  const ordersText = metricText('成交券数')
  const verifiedAmountText = metricText('核销金额')
  const verifiedOrdersText = metricText('核销券数')
  const refundText = metricText('退款金额')
  const visitorsText = metricText('商品访问人数')
  const activeRange = Array.from(document.querySelectorAll('li[data-tab-id]')).find(element =>
    visible(element) && /active/i.test(String(element.className || ''))
  )
  const rangeLabel = compact(activeRange?.innerText || activeRange?.textContent)
  const updateElement = leaves.find(element => /体验数据.*更新/.test(compact(element.innerText || element.textContent)))
  if (!gmvText || !ordersText || !verifiedAmountText || !verifiedOrdersText || !refundText) {
    return { adapterVersion, errorCode: 'HOME_METRICS_NOT_READY' }
  }
  return {
    adapterVersion,
    capturedAt,
    grossMerchandiseValueChangeRate: changeRate(gmvText),
    grossMerchandiseValueFen: amountFen(gmvText),
    orders: count(ordersText, '成交券数'),
    ordersChangeRate: changeRate(ordersText),
    platformUpdatedLabel: updateElement ? compact(updateElement.innerText || updateElement.textContent) : null,
    rangeLabel,
    refundAmountChangeRate: changeRate(refundText),
    refundAmountFen: amountFen(refundText),
    verifiedAmountChangeRate: changeRate(verifiedAmountText),
    verifiedAmountFen: amountFen(verifiedAmountText),
    verifiedOrders: count(verifiedOrdersText, '核销券数'),
    verifiedOrdersChangeRate: changeRate(verifiedOrdersText),
    visitors: visitorsText ? count(visitorsText, '商品访问人数') : null
  }
})()`

const AI_STORE_BRAIN_OPEN_TITLE_EDITOR_MARKER = 'store-brain-title-editor-open-v1'
const AI_STORE_BRAIN_PREPARE_TITLE_FORM_MARKER = 'store-brain-title-form-prepare-v1'
const AI_STORE_BRAIN_WRITE_TITLE_MARKER = 'store-brain-title-write-v1'

function canonicalJson(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(',')}]`
  if (value && typeof value === 'object') {
    return `{${Object.keys(value)
      .sort()
      .map(key => `${JSON.stringify(key)}:${canonicalJson(value[key])}`)
      .join(',')}}`
  }
  return JSON.stringify(value)
}

function contentFingerprint(content) {
  return crypto.createHash('sha256').update(canonicalJson(content)).digest('hex')
}

function sanitizeExecutionAuthorization(value, nowMs) {
  if (!value || typeof value !== 'object') {
    throw storeBrainError('APPROVAL_REQUIRED', '执行授权格式不正确。')
  }
  const token = String(value.token || '')
  const expiresAtMs = Date.parse(String(value.expiresAt || ''))
  const executionId = String(value.executionId || '')
  const approvalId = String(value.approvalId || '')
  const idempotencyKey = String(value.idempotencyKey || '')
  const platformProductId = String(value.platformProductId || '')
  if (
    !/^[A-Za-z0-9_-]{32,200}$/.test(token) ||
    !/^[A-Za-z0-9_-]{8,200}$/.test(executionId) ||
    !/^[A-Za-z0-9_-]{8,200}$/.test(approvalId) ||
    !/^[a-f0-9]{64}$/.test(idempotencyKey) ||
    !/^[A-Za-z0-9_-]{3,200}$/.test(platformProductId) ||
    !Number.isFinite(expiresAtMs) ||
    expiresAtMs <= nowMs ||
    expiresAtMs > nowMs + 10 * 60 * 1000
  ) {
    throw storeBrainError('APPROVAL_REQUIRED', '执行授权无效或已过期。')
  }
  const baseline = value.baseline
  const baselineContent = baseline?.content
  if (
    !baselineContent ||
    typeof baselineContent.title !== 'string' ||
    !Number.isSafeInteger(baselineContent.priceFen) ||
    !Array.isArray(baselineContent.tags) ||
    !Array.isArray(baselineContent.benefits)
  ) {
    throw storeBrainError('INVALID_REQUEST', '执行基线内容不完整。')
  }
  const fingerprint = String(baseline.fingerprint || '')
  if (fingerprint !== contentFingerprint(baselineContent)) {
    throw storeBrainError('BASELINE_CONFLICT', '执行基线摘要与内容不匹配。')
  }
  const changes = Array.isArray(value.changes) ? value.changes : []
  if (
    changes.length !== 1 ||
    changes[0]?.field !== 'title' ||
    typeof changes[0]?.proposedValue !== 'string' ||
    !changes[0].proposedValue.trim() ||
    changes[0].proposedValue.trim().length > 60
  ) {
    throw storeBrainError('CAPABILITY_NOT_ALLOWED', '真实写入当前只开放单个低风险标题字段。')
  }
  return {
    approvalId,
    baseline: { content: baselineContent, fingerprint },
    changes: [{ field: 'title', proposedValue: changes[0].proposedValue.trim() }],
    executionId,
    expiresAt: new Date(expiresAtMs).toISOString(),
    idempotencyKey,
    platformProductId,
    token
  }
}

function openTitleEditorScript(platformProductId) {
  return `(() => {
    const marker = ${JSON.stringify(AI_STORE_BRAIN_OPEN_TITLE_EDITOR_MARKER)}
    const productId = ${JSON.stringify(platformProductId)}
    const rows = Array.from(document.querySelectorAll('tbody tr')).filter(row =>
      String(row.innerText || '').includes(productId)
    )
    if (rows.length !== 1) return { marker, ok: false, reason: 'PRODUCT_ROW_NOT_UNIQUE' }
    const stableAction = rows[0].querySelector('[id="' + CSS.escape(productId + '_edit') + '"]')
    const buttons = Array.from(rows[0].querySelectorAll('button, a')).filter(element =>
      /^(编辑|修改)$/.test(String(element.innerText || element.textContent || '').trim())
    )
    const action = stableAction || (buttons.length === 1 ? buttons[0] : null)
    if (!action || (!stableAction && buttons.length !== 1)) {
      return { marker, ok: false, reason: 'EDIT_ACTION_NOT_UNIQUE' }
    }
    action.click()
    return { marker, ok: true }
  })()`
}

function prepareTitleFormScript() {
  return `(() => {
    const marker = ${JSON.stringify(AI_STORE_BRAIN_PREPARE_TITLE_FORM_MARKER)}
    const titleInputs = Array.from(document.querySelectorAll('input')).filter(input => {
      const context = String(input.closest('label, [class*=form], [class*=item]')?.innerText || '')
      const hint = String(input.getAttribute('placeholder') || '')
      return /商品名称|商品标题|团购名称/.test(context + ' ' + hint)
    })
    if (titleInputs.length === 1) return { marker, ok: true, ready: true }
    if (titleInputs.length > 1) return { marker, ok: false, reason: 'TITLE_INPUT_NOT_UNIQUE' }

    const enabledButtons = Array.from(document.querySelectorAll('button')).filter(button => !button.disabled)
    const acknowledged = enabledButtons.filter(button =>
      /^确认已知悉$/.test(String(button.innerText || button.textContent || '').trim())
    )
    if (acknowledged.length === 1) {
      acknowledged[0].click()
      return { marker, ok: true, ready: false, step: 'category_notice_acknowledged' }
    }
    const nextButtons = enabledButtons.filter(button =>
      /^下一步$/.test(String(button.innerText || button.textContent || '').trim())
    )
    if (nextButtons.length === 1) {
      nextButtons[0].click()
      return { marker, ok: true, ready: false, step: 'details_requested' }
    }
    return { marker, ok: true, ready: false, step: 'waiting' }
  })()`
}

function writeTitleScript(title, options = {}) {
  return `(() => {
    const marker = ${JSON.stringify(AI_STORE_BRAIN_WRITE_TITLE_MARKER)}
    const title = ${JSON.stringify(title)}
    const submitForReview = ${JSON.stringify(options.submitForReview === true)}
    const candidates = Array.from(document.querySelectorAll('input')).filter(input => {
      const context = String(input.closest('label, [class*=form], [class*=item]')?.innerText || '')
      const hint = String(input.getAttribute('placeholder') || '')
      return /商品名称|商品标题|团购名称/.test(context + ' ' + hint)
    })
    if (candidates.length !== 1) return { marker, ok: false, reason: 'TITLE_INPUT_NOT_UNIQUE' }
    const input = candidates[0]
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set
    if (!setter) return { marker, ok: false, reason: 'TITLE_INPUT_UNSUPPORTED' }
    const buttons = Array.from(document.querySelectorAll('button')).filter(button =>
      /^(保存|提交|确认提交)$/.test(String(button.innerText || button.textContent || '').trim()) && !button.disabled
    )
    const reviewButtons = Array.from(document.querySelectorAll('button')).filter(button =>
      /^提交审核$/.test(String(button.innerText || button.textContent || '').trim()) && !button.disabled
    )
    let action = null
    let reviewSubmitted = false
    if (buttons.length === 1) {
      action = buttons[0]
    } else if (reviewButtons.length === 1) {
      if (!submitForReview) return { marker, ok: false, reason: 'TITLE_REVIEW_REQUIRED' }
      action = reviewButtons[0]
      reviewSubmitted = true
    } else {
      return { marker, ok: false, reason: 'SAVE_ACTION_NOT_UNIQUE' }
    }
    setter.call(input, title)
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.dispatchEvent(new Event('change', { bubbles: true }))
    input.blur()
    action.click()
    return { marker, ok: true, reviewSubmitted }
  })()`
}

function storeBrainError(code, message) {
  const error = new Error(message)
  error.code = code
  return error
}

const STORE_BRAIN_API_PREFIX = '/api/plugins/ai-store-brain'
const STORE_BRAIN_RENDERER_BLOCKED_WRITES = [
  /^\/api\/plugins\/ai-store-brain\/approvals\/[^/]+\/schedule$/,
  /^\/api\/plugins\/ai-store-brain\/executions$/,
  /^\/api\/plugins\/ai-store-brain\/executions\/[^/]+\/(?:authorize|manual-verify|review-verify|verify)$/,
  /^\/api\/plugins\/ai-store-brain\/scheduled-executions\/claim$/,
  /^\/api\/plugins\/ai-store-brain\/scheduled-executions\/[^/]+\/complete$/,
  /^\/api\/plugins\/ai-store-brain\/sync-runs$/,
  /^\/api\/plugins\/ai-store-brain\/sync-runs\/[^/]+\/ingest$/
]

function containsExecutionSecret(value, parentKey = '', seen = new WeakSet()) {
  if (!value || typeof value !== 'object') return false
  if (seen.has(value)) return false
  seen.add(value)
  for (const [key, nested] of Object.entries(value)) {
    const normalizedKey = key.toLowerCase()
    if (normalizedKey === 'authorizationtoken' || (normalizedKey === 'token' && parentKey === 'authorization')) {
      return true
    }
    if (containsExecutionSecret(nested, normalizedKey, seen)) return true
  }
  return false
}

function storeBrainRendererRequestPath(request) {
  const rawPath = String(request?.path || '')
  let pathname = rawPath.split(/[?#]/, 1)[0]
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(pathname)) {
    try {
      pathname = new URL(pathname).pathname
    } catch {
      // Keep the raw path so malformed absolute URLs fail closed below.
    }
  }

  // URL parsers and HTTP servers normalize dot segments, encoded separators,
  // backslashes and repeated slashes before routing. Apply the same rules here
  // so a Renderer cannot disguise a protected endpoint from the IPC firewall.
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const decoded = decodeURIComponent(pathname)
      if (decoded === pathname) break
      pathname = decoded
    } catch {
      break
    }
  }
  const segments = []
  for (const segment of pathname.replaceAll('\\', '/').split('/')) {
    if (!segment || segment === '.') continue
    if (segment === '..') {
      segments.pop()
      continue
    }
    segments.push(segment)
  }
  return `/${segments.join('/')}`
}

function assertStoreBrainRendererApiRequestAllowed(request) {
  const pathname = storeBrainRendererRequestPath(request)
  if (!pathname.startsWith(`${STORE_BRAIN_API_PREFIX}/`)) return true
  const method = String(request?.method || 'GET').trim().toUpperCase()
  if (
    containsExecutionSecret(request?.body) ||
    (method === 'POST' && STORE_BRAIN_RENDERER_BLOCKED_WRITES.some(pattern => pattern.test(pathname)))
  ) {
    throw storeBrainError('APPROVAL_REQUIRED', '授权同步、执行授权与线上验真只允许由 Electron 主进程处理。')
  }
  return true
}

function assertStoreBrainRendererApiResponseAllowed(request, response) {
  const pathname = storeBrainRendererRequestPath(request)
  if (pathname.startsWith(`${STORE_BRAIN_API_PREFIX}/`) && containsExecutionSecret(response)) {
    throw storeBrainError('APPROVAL_REQUIRED', 'AI 店脑服务返回了不应进入页面进程的执行授权。')
  }
  return response
}

function disconnectedStatus(message = '尚未连接抖音来客') {
  return {
    account: null,
    capabilities: EMPTY_CAPABILITIES,
    connectedAt: null,
    lastVerifiedAt: null,
    selectedStore: null,
    state: 'disconnected',
    statusMessage: message
  }
}

function connectingStatus(message = '等待在专用窗口完成登录') {
  return {
    ...disconnectedStatus(message),
    state: 'connecting'
  }
}

function normalizedCookieDomain(value) {
  const domain = String(value || '')
    .trim()
    .toLowerCase()

  return ALLOWED_COOKIE_DOMAINS.has(domain) ? domain : null
}

function cookieUrl(domain, cookiePath, secure) {
  const host = domain.startsWith('.') ? domain.slice(1) : domain
  const path = String(cookiePath || '/').startsWith('/') ? String(cookiePath || '/') : '/'
  return `${secure === false ? 'http' : 'https'}://${host}${path}`
}

function normalizeSameSite(value) {
  const normalized = String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[- ]/g, '_')

  if (normalized === 'none' || normalized === 'no_restriction') return 'no_restriction'
  if (normalized === 'lax') return 'lax'
  if (normalized === 'strict') return 'strict'
  return 'unspecified'
}

function normalizeExpiration(value) {
  if (value === null || value === undefined || value === '' || value === 0 || value === '0') {
    return null
  }

  if (typeof value === 'string' && !/^\d+(?:\.\d+)?$/.test(value.trim())) {
    const parsed = Date.parse(value)
    return Number.isFinite(parsed) ? Math.floor(parsed / 1000) : null
  }

  const parsed = Number(value)
  if (!Number.isFinite(parsed) || parsed <= 0) return null

  return parsed > 10_000_000_000 ? Math.floor(parsed / 1000) : Math.floor(parsed)
}

function normalizeCookieRecord(raw, nowSeconds) {
  const domain = normalizedCookieDomain(raw?.domain)
  const name = typeof raw?.name === 'string' ? raw.name.trim() : ''
  const value = typeof raw?.value === 'string' ? raw.value : ''
  const expirationDate = normalizeExpiration(raw?.expirationDate ?? raw?.expires ?? raw?.expiry)

  if (!domain || !name || typeof raw?.value !== 'string') {
    return null
  }

  if (expirationDate !== null && expirationDate <= nowSeconds) {
    return null
  }

  const secure = raw?.secure !== false
  const path = typeof raw?.path === 'string' && raw.path.startsWith('/') ? raw.path : '/'

  return {
    cookie: {
      domain,
      ...(expirationDate === null ? {} : { expirationDate }),
      httpOnly: raw?.httpOnly === true,
      name,
      path,
      sameSite: normalizeSameSite(raw?.sameSite),
      secure,
      url: cookieUrl(domain, path, secure),
      value
    },
    domain,
    expirationDate
  }
}

function parseNetscapeCookies(text) {
  const records = []

  for (const rawLine of text.split(/\r?\n/)) {
    let line = rawLine.trim()
    let httpOnly = false

    if (!line || (line.startsWith('#') && !line.startsWith('#HttpOnly_'))) {
      continue
    }

    if (line.startsWith('#HttpOnly_')) {
      httpOnly = true
      line = line.slice('#HttpOnly_'.length)
    }

    const columns = line.split('\t')
    if (columns.length < 7) {
      records.push(null)
      continue
    }

    const [domain, , path, secure, expirationDate, name, ...valueParts] = columns
    records.push({
      domain,
      expirationDate,
      httpOnly,
      name,
      path,
      secure: String(secure).toUpperCase() === 'TRUE',
      value: valueParts.join('\t')
    })
  }

  return records
}

function parseJsonCookies(text) {
  let parsed
  try {
    parsed = JSON.parse(text)
  } catch {
    throw storeBrainError('COOKIE_FILE_INVALID', 'Cookie JSON 无法解析。')
  }

  const records = Array.isArray(parsed) ? parsed : Array.isArray(parsed?.cookies) ? parsed.cookies : null
  if (!records) {
    throw storeBrainError('COOKIE_FILE_INVALID', 'Cookie JSON 必须是数组或包含 cookies 数组。')
  }

  return records
}

function parseCookieFile(text, options = {}) {
  if (typeof text !== 'string' || !text.trim()) {
    throw storeBrainError('COOKIE_FILE_INVALID', 'Cookie 文件为空。')
  }

  const sourceFormat = text.trimStart().startsWith('[') || text.trimStart().startsWith('{') ? 'json' : 'netscape'
  const rawRecords = sourceFormat === 'json' ? parseJsonCookies(text) : parseNetscapeCookies(text)
  const nowSeconds = Math.floor(Number(options.nowMs ?? Date.now()) / 1000)
  const cookies = []
  const domains = new Set()
  let rejectedCount = 0
  let earliestExpiry = null

  for (const rawRecord of rawRecords) {
    const normalized = normalizeCookieRecord(rawRecord, nowSeconds)
    if (!normalized) {
      rejectedCount += 1
      continue
    }

    cookies.push(normalized.cookie)
    domains.add(normalized.domain)
    if (normalized.expirationDate !== null && (earliestExpiry === null || normalized.expirationDate < earliestExpiry)) {
      earliestExpiry = normalized.expirationDate
    }
  }

  if (cookies.length === 0) {
    throw storeBrainError('COOKIE_SCOPE_INVALID', '文件中没有可导入的抖音来客 Cookie。')
  }

  return {
    cookies,
    summary: {
      acceptedCount: cookies.length,
      domainCount: domains.size,
      earliestExpiryAt: earliestExpiry === null ? null : new Date(earliestExpiry * 1000).toISOString(),
      rejectedCount,
      sourceFormat
    }
  }
}

function isAllowedDouyinNavigation(value) {
  let parsed
  try {
    parsed = new URL(String(value || ''))
  } catch {
    return false
  }

  if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return false

  const host = parsed.hostname.toLowerCase()
  return host === 'douyin.com' || host.endsWith('.douyin.com')
}

function sanitizeReadSnapshotInput(value) {
  if (value === undefined || value === null) return null
  const range = value?.range
  const timezone = String(range?.timezone || '')
  const fromMs = Date.parse(String(range?.from || ''))
  const toMs = Date.parse(String(range?.to || ''))
  const durationMs = toMs - fromMs
  if (
    timezone !== 'Asia/Shanghai' ||
    !Number.isFinite(fromMs) ||
    !Number.isFinite(toMs) ||
    durationMs <= 0 ||
    durationMs > 31 * 24 * 60 * 60 * 1_000
  ) {
    throw storeBrainError('INVALID_REQUEST', '经营数据区间必须是 Asia/Shanghai 下不超过 31 天的有效时间范围。')
  }
  const durationDays = durationMs / (24 * 60 * 60 * 1_000)
  const rangeKey = durationDays <= 1.5 ? 'today' : durationDays <= 8 ? 'last_7_days' : 'last_30_days'
  return {
    range: {
      from: new Date(fromMs).toISOString(),
      timezone,
      to: new Date(toMs).toISOString()
    },
    rangeKey
  }
}

function sanitizeHomeMetric(value, request, storeId) {
  if (
    !value ||
    typeof value !== 'object' ||
    value.errorCode ||
    value.adapterVersion !== AI_STORE_BRAIN_HOME_METRICS_MARKER ||
    String(value.rangeLabel || '') !== HOME_RANGE_LABELS[request.rangeKey]
  ) {
    throw storeBrainError('PLATFORM_READ_FAILED', '抖音来客经营数据尚未加载完成。')
  }

  const nullableInteger = raw =>
    Number.isSafeInteger(raw) && raw >= 0 ? raw : raw === null || raw === undefined ? null : undefined
  const nullableRate = raw =>
    typeof raw === 'number' && Number.isFinite(raw) ? raw : raw === null || raw === undefined ? null : undefined
  const metric = {
    grossMerchandiseValueChangeRate: nullableRate(value.grossMerchandiseValueChangeRate),
    grossMerchandiseValueFen: nullableInteger(value.grossMerchandiseValueFen),
    orders: nullableInteger(value.orders),
    ordersChangeRate: nullableRate(value.ordersChangeRate),
    platformUpdatedLabel:
      typeof value.platformUpdatedLabel === 'string' ? value.platformUpdatedLabel.slice(0, 120) : null,
    range: request.range,
    refundAmountChangeRate: nullableRate(value.refundAmountChangeRate),
    refundAmountFen: nullableInteger(value.refundAmountFen),
    sourceRangeLabel: request.rangeKey,
    storeId,
    verifiedAmountChangeRate: nullableRate(value.verifiedAmountChangeRate),
    verifiedAmountFen: nullableInteger(value.verifiedAmountFen),
    verifiedOrders: nullableInteger(value.verifiedOrders),
    verifiedOrdersChangeRate: nullableRate(value.verifiedOrdersChangeRate),
    visitors: nullableInteger(value.visitors)
  }
  if (Object.values(metric).some(item => item === undefined)) {
    throw storeBrainError('PLATFORM_READ_FAILED', '抖音来客经营数据格式异常。')
  }
  return metric
}

function sanitizeReadSnapshot(value) {
  if (!value || typeof value !== 'object' || value.errorCode) {
    throw storeBrainError('PLATFORM_READ_FAILED', '抖音来客商品表格尚未加载完成。')
  }

  const capturedAt = typeof value.capturedAt === 'string' ? value.capturedAt : ''
  const selectedStoreId = String(value.selectedStoreId || '')
  const accountId = String(value.account?.id || '')
  const displayName = String(value.account?.displayName || '')
    .trim()
    .slice(0, 120)
  if (!capturedAt || !selectedStoreId || !accountId || !displayName) {
    throw storeBrainError('PLATFORM_READ_FAILED', '抖音来客账号或门店信息不完整。')
  }

  const stores = Array.isArray(value.stores)
    ? value.stores.slice(0, 100).flatMap(store => {
        const id = String(store?.id || '')
        const name = String(store?.name || '')
          .trim()
          .slice(0, 120)
        if (!id || !name) return []
        return [
          {
            accountId,
            city: typeof store.city === 'string' ? store.city.slice(0, 80) : null,
            id,
            name,
            status: store.status === 'inactive' ? 'inactive' : store.status === 'active' ? 'active' : 'unknown'
          }
        ]
      })
    : []

  const storeIds = new Set(stores.map(store => store.id))
  if (!storeIds.has(selectedStoreId)) {
    throw storeBrainError('PLATFORM_READ_FAILED', '当前门店不在读取结果中。')
  }

  const products = Array.isArray(value.products)
    ? value.products.slice(0, 100).flatMap(product => {
        const platformProductId = String(product?.platformProductId || '')
        const storeId = String(product?.storeId || '')
        const title = String(product?.content?.title || '')
          .trim()
          .slice(0, 240)
        const priceFen = Number(product?.content?.priceFen)
        if (!platformProductId || !storeIds.has(storeId) || !title || !Number.isSafeInteger(priceFen) || priceFen < 0) {
          return []
        }
        return [
          {
            content: {
              benefits: [],
              coverImageUrl: null,
              description: String(product?.content?.description || '').slice(0, 2_000),
              priceFen,
              tags: [],
              title
            },
            platformDisplayedSales:
              Number.isSafeInteger(product?.platformDisplayedSales) && product.platformDisplayedSales >= 0
                ? product.platformDisplayedSales
                : null,
            platformProductId,
            status: product.status === 'active' ? 'active' : 'unknown',
            storeId
          }
        ]
      })
    : []

  if (products.length === 0) {
    throw storeBrainError('PLATFORM_READ_FAILED', '没有读到可识别的已上架商品。')
  }

  return {
    account: { displayName, id: accountId, maskedIdentity: null },
    businessMetricsStatus: { errorCode: null, state: 'not_requested' },
    capturedAt,
    metrics: [],
    products,
    selectedStoreId,
    storeMetrics: [],
    stores
  }
}

function createAiStoreBrainSessionManager(dependencies) {
  const {
    BrowserWindow,
    dialog,
    getParentWindow = () => null,
    installSessionPermissionPolicy = () => undefined,
    now = () => Date.now(),
    readFile = filePath => fs.promises.readFile(filePath, 'utf8'),
    randomUUID = () => crypto.randomUUID(),
    sleep = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds)),
    session
  } = dependencies || {}

  if (!BrowserWindow || !dialog?.showOpenDialog || !session?.fromPartition) {
    throw new TypeError('BrowserWindow, dialog and session dependencies are required')
  }

  let loginWindow = null
  let currentStatus = disconnectedStatus()
  let recoveryAttempted = false
  const pendingImports = new Map()
  const executionResults = new Map()
  const usedAuthorizationDigests = new Set()

  function targetSession() {
    const target = session.fromPartition(AI_STORE_BRAIN_PARTITION)
    installSessionPermissionPolicy(target, { blockDownloads: true })
    return target
  }

  function setStatus(status) {
    currentStatus = Object.freeze({ ...status })
    return currentStatus
  }

  function cleanExpiredImports() {
    const currentTime = now()
    for (const [importId, pending] of pendingImports.entries()) {
      if (pending.expiresAt <= currentTime) pendingImports.delete(importId)
    }
  }

  async function inspectWindow(win) {
    if (!win || win.isDestroyed?.()) return currentStatus

    let probe
    try {
      probe = await win.webContents.executeJavaScript(AI_STORE_BRAIN_PAGE_PROBE, false)
    } catch {
      return setStatus({
        ...disconnectedStatus('无法验证抖音来客页面，请重试。'),
        state: 'error'
      })
    }

    const verifiedAt = new Date(now()).toISOString()
    if (probe?.riskControl) {
      return setStatus({
        ...disconnectedStatus('检测到验证码或平台风控，已停止自动操作。'),
        lastVerifiedAt: verifiedAt,
        state: 'risk_control'
      })
    }

    if (probe?.systemError) {
      return setStatus({
        ...disconnectedStatus('抖音来客页面返回系统错误，未确认登录有效。'),
        lastVerifiedAt: verifiedAt,
        state: 'error'
      })
    }

    if (probe?.requiresLogin || !isAllowedDouyinNavigation(probe?.url)) {
      return setStatus({
        ...disconnectedStatus('抖音来客登录尚未完成或已失效。'),
        lastVerifiedAt: verifiedAt,
        state: 'expired'
      })
    }

    const connectedAt = currentStatus.connectedAt || verifiedAt
    return setStatus({
      account: null,
      capabilities: READ_CAPABILITIES,
      connectedAt,
      lastVerifiedAt: verifiedAt,
      selectedStore: null,
      state: 'connected',
      statusMessage: '登录已验证，首次同步后确认账号和门店。'
    })
  }

  function createLoginWindow({ show = true } = {}) {
    if (loginWindow && !loginWindow.isDestroyed?.()) {
      if (show) {
        loginWindow.show?.()
        loginWindow.focus?.()
      }
      return loginWindow
    }

    const parent = getParentWindow()
    loginWindow = new BrowserWindow({
      ...(parent && !parent.isDestroyed?.() ? { parent } : {}),
      backgroundColor: '#ffffff',
      height: 840,
      show: false,
      title: 'AI 店脑 · 登录抖音来客',
      webPreferences: {
        backgroundThrottling: false,
        contextIsolation: true,
        devTools: false,
        nodeIntegration: false,
        partition: AI_STORE_BRAIN_PARTITION,
        sandbox: true,
        webSecurity: true
      },
      width: 1180
    })

    targetSession()
    loginWindow.removeMenu?.()
    loginWindow.webContents.setWindowOpenHandler?.(() => ({ action: 'deny' }))

    const guardNavigation = (event, url) => {
      const targetUrl = event?.url || url
      if (!isAllowedDouyinNavigation(targetUrl)) event?.preventDefault?.()
    }

    loginWindow.webContents.on?.('will-navigate', guardNavigation)
    loginWindow.webContents.on?.('will-redirect', guardNavigation)
    loginWindow.webContents.on?.('did-finish-load', () => {
      void inspectWindow(loginWindow)
    })
    loginWindow.on?.('closed', () => {
      loginWindow = null
    })
    loginWindow.once?.('ready-to-show', () => {
      if (show && loginWindow && !loginWindow.isDestroyed?.()) loginWindow.show?.()
    })

    return loginWindow
  }

  async function verifyAuthorizedSession({ show = false } = {}) {
    const win = createLoginWindow({ show })
    await win.loadURL(AI_STORE_BRAIN_VERIFY_URL)

    for (let attempt = 0; attempt < 16; attempt += 1) {
      const pageStatus = await inspectWindow(win)
      if (pageStatus.state === 'expired' || pageStatus.state === 'risk_control' || pageStatus.state === 'error') {
        return pageStatus
      }

      try {
        const snapshot = sanitizeReadSnapshot(
          await win.webContents.executeJavaScript(AI_STORE_BRAIN_READ_SNAPSHOT, false)
        )
        const verifiedAt = new Date(now()).toISOString()
        const selectedStore = snapshot.stores.find(store => store.id === snapshot.selectedStoreId) || null
        return setStatus({
          account: snapshot.account,
          capabilities: READ_CAPABILITIES,
          connectedAt: currentStatus.connectedAt || verifiedAt,
          lastVerifiedAt: verifiedAt,
          selectedStore,
          state: 'connected',
          statusMessage: '账号、门店和商品读取权限均已验证。'
        })
      } catch (error) {
        if (error?.code !== 'PLATFORM_READ_FAILED') throw error
      }

      if (attempt < 15) await sleep(500)
    }

    return setStatus({
      ...disconnectedStatus('未能验证账号、门店和授权商品数据，登录可能已失效。'),
      lastVerifiedAt: new Date(now()).toISOString(),
      state: 'expired'
    })
  }

  async function openLogin() {
    recoveryAttempted = true
    setStatus(connectingStatus())
    const win = createLoginWindow({ show: true })
    await win.loadURL(AI_STORE_BRAIN_LOGIN_URL)
    win.show?.()
    win.focus?.()
    return currentStatus
  }

  async function selectCookieFile() {
    cleanExpiredImports()
    const result = await dialog.showOpenDialog(getParentWindow(), {
      filters: [
        { extensions: ['txt'], name: 'Netscape Cookie 文件' },
        { extensions: ['json'], name: 'JSON Cookie 文件' }
      ],
      properties: ['openFile'],
      title: '选择抖音来客 Cookie 文件'
    })

    if (result.canceled || !result.filePaths?.[0]) return null

    const raw = await readFile(result.filePaths[0])
    if (Buffer.byteLength(raw, 'utf8') > COOKIE_FILE_MAX_BYTES) {
      throw storeBrainError('COOKIE_FILE_INVALID', 'Cookie 文件超过 2 MB 限制。')
    }

    const parsed = parseCookieFile(raw, { nowMs: now() })
    const importId = randomUUID()
    pendingImports.set(importId, {
      cookies: parsed.cookies,
      expiresAt: now() + PENDING_IMPORT_TTL_MS
    })

    return { importId, ...parsed.summary }
  }

  async function rollbackCookies(cookies) {
    const cookieStore = targetSession().cookies
    await Promise.allSettled(cookies.map(cookie => cookieStore.remove(cookie.url, cookie.name)))
  }

  async function commitCookieImport(importId) {
    cleanExpiredImports()
    const pending = pendingImports.get(String(importId || ''))
    if (!pending) {
      throw storeBrainError('COOKIE_IMPORT_CANCELLED', 'Cookie 导入已取消或确认已过期。')
    }

    pendingImports.delete(importId)
    recoveryAttempted = true
    if (loginWindow && !loginWindow.isDestroyed?.()) loginWindow.close?.()
    loginWindow = null
    const cookieStore = targetSession().cookies
    try {
      for (const [index, cookie] of pending.cookies.entries()) {
        let lastError = null
        for (let attempt = 0; attempt < 2; attempt += 1) {
          try {
            await cookieStore.remove(cookie.url, cookie.name)
            await cookieStore.set(cookie)
            lastError = null
            break
          } catch (error) {
            lastError = error
            if (attempt === 0) await sleep(250)
          }
        }
        if (lastError) {
          throw storeBrainError(
            'COOKIE_FILE_INVALID',
            `Cookie 第 ${index + 1} 条无法写入（域名 ${cookie.domain}，Secure=${cookie.secure}，SameSite=${cookie.sameSite}）。`
          )
        }
      }
    } catch (error) {
      await rollbackCookies(pending.cookies)
      if (error?.code === 'COOKIE_FILE_INVALID') throw error
      throw storeBrainError('COOKIE_FILE_INVALID', 'Cookie 无法写入 AI 店脑专用分区。')
    }

    const status = await verifyAuthorizedSession({ show: false })
    if (status.state !== 'connected') {
      await rollbackCookies(pending.cookies)
    }
    return status
  }

  function cancelCookieImport(importId) {
    return pendingImports.delete(String(importId || ''))
  }

  async function verify() {
    recoveryAttempted = true
    return verifyAuthorizedSession({ show: false })
  }

  async function status() {
    if (currentStatus.state !== 'disconnected' || recoveryAttempted) return currentStatus

    recoveryAttempted = true
    const cookieStore = targetSession().cookies
    if (typeof cookieStore.get !== 'function') return currentStatus

    let storedCookies
    try {
      storedCookies = await cookieStore.get({ url: AI_STORE_BRAIN_VERIFY_URL })
    } catch {
      return currentStatus
    }

    if (!Array.isArray(storedCookies) || storedCookies.length === 0) return currentStatus
    return verifyAuthorizedSession({ show: false })
  }

  async function readSnapshot(rawInput) {
    const request = sanitizeReadSnapshotInput(rawInput)
    const win = createLoginWindow({ show: false })
    const url = String(win.webContents.getURL?.() || '')
    if (!isAllowedDouyinNavigation(url) || !/\/p\/goods-list(?:[/?#]|$)/.test(url)) {
      await win.loadURL(AI_STORE_BRAIN_VERIFY_URL)
    }

    let lastReadError = null
    let productSnapshot = null
    for (let attempt = 0; attempt < 16; attempt += 1) {
      const status = await inspectWindow(win)
      if (status.state !== 'connected') {
        throw storeBrainError(
          status.state === 'risk_control' ? 'RISK_CONTROL_DETECTED' : 'SESSION_EXPIRED',
          status.statusMessage
        )
      }

      const snapshot = await win.webContents.executeJavaScript(AI_STORE_BRAIN_READ_SNAPSHOT, false)
      try {
        productSnapshot = sanitizeReadSnapshot(snapshot)
        break
      } catch (error) {
        lastReadError = error
        if (error?.code !== 'PLATFORM_READ_FAILED' || attempt === 15) throw error
        await sleep(500)
      }
    }

    if (!productSnapshot) {
      throw lastReadError || storeBrainError('PLATFORM_READ_FAILED', '抖音来客商品表格尚未加载完成。')
    }
    if (!request) return productSnapshot

    const goodsUrl = String(win.webContents.getURL?.() || AI_STORE_BRAIN_VERIFY_URL)
    const homeUrl = new URL(AI_STORE_BRAIN_HOME_URL)
    homeUrl.searchParams.set('groupid', productSnapshot.account.id)
    try {
      await win.loadURL(homeUrl.toString())
      let rangeSelected = false
      for (let attempt = 0; attempt < 16; attempt += 1) {
        const status = await inspectWindow(win)
        if (status.state !== 'connected') {
          throw storeBrainError(
            status.state === 'risk_control' ? 'RISK_CONTROL_DETECTED' : 'SESSION_EXPIRED',
            status.statusMessage
          )
        }
        if (!rangeSelected) {
          const selection = await win.webContents.executeJavaScript(selectHomeRangeScript(request.rangeKey), false)
          if (selection?.marker !== AI_STORE_BRAIN_HOME_RANGE_MARKER || !selection.ok) {
            await sleep(500)
            continue
          }
          rangeSelected = true
          await sleep(2_000)
        }
        const rawMetric = await win.webContents.executeJavaScript(AI_STORE_BRAIN_READ_HOME_METRICS, false)
        try {
          const metric = sanitizeHomeMetric(rawMetric, request, productSnapshot.selectedStoreId)
          return {
            ...productSnapshot,
            businessMetricsStatus: { errorCode: null, state: 'available' },
            storeMetrics: [metric]
          }
        } catch (error) {
          lastReadError = error
          if (error?.code !== 'PLATFORM_READ_FAILED' || attempt === 15) throw error
          await sleep(500)
        }
      }
    } catch (error) {
      if (error?.code === 'RISK_CONTROL_DETECTED' || error?.code === 'SESSION_EXPIRED') throw error
      lastReadError = error
    } finally {
      try {
        await win.loadURL(isAllowedDouyinNavigation(goodsUrl) ? goodsUrl : AI_STORE_BRAIN_VERIFY_URL)
      } catch {
        // Restoring the hidden reader is best-effort after the structured snapshot is complete.
      }
    }

    return {
      ...productSnapshot,
      businessMetricsStatus: { errorCode: 'PLATFORM_READ_FAILED', state: 'unavailable' },
      storeMetrics: []
    }
  }

  async function executeApprovedPlan(rawAuthorization, authorizeExecution, executionOptions = {}) {
    const authorization = sanitizeExecutionAuthorization(rawAuthorization, now())
    if (typeof authorizeExecution !== 'function') {
      throw storeBrainError('APPROVAL_REQUIRED', '缺少主进程一次性授权核销。')
    }
    const tokenDigest = crypto.createHash('sha256').update(authorization.token).digest('hex')
    if (usedAuthorizationDigests.has(tokenDigest)) {
      throw storeBrainError('APPROVAL_REQUIRED', '一次性执行授权已使用。')
    }
    if (executionResults.has(authorization.idempotencyKey)) {
      usedAuthorizationDigests.add(tokenDigest)
      return executionResults.get(authorization.idempotencyKey)
    }

    const status = await verify()
    if (status.state !== 'connected') {
      throw storeBrainError(
        status.state === 'risk_control' ? 'RISK_CONTROL_DETECTED' : 'SESSION_EXPIRED',
        status.statusMessage
      )
    }
    const beforeSnapshot = await readSnapshot()
    const beforeProduct = beforeSnapshot.products.find(
      product => product.platformProductId === authorization.platformProductId
    )
    if (!beforeProduct || contentFingerprint(beforeProduct.content) !== authorization.baseline.fingerprint) {
      throw storeBrainError('BASELINE_CONFLICT', '执行前重读发现线上商品已变化。')
    }

    await authorizeExecution(authorization)
    usedAuthorizationDigests.add(tokenDigest)
    const change = authorization.changes[0]
    const verifiedAt = () => new Date(now()).toISOString()
    const baseResult = {
      baselineFingerprint: authorization.baseline.fingerprint,
      executionId: authorization.executionId,
      idempotencyKey: authorization.idempotencyKey,
      preWriteContent: beforeProduct.content
    }
    const failed = (errorCode, fieldStatus = 'failed') => ({
      ...baseResult,
      fieldResults: [{ errorCode, field: 'title', status: fieldStatus, verifiedAt: verifiedAt() }],
      postWriteContent: null
    })
    const pendingReview = () => ({
      ...baseResult,
      fieldResults: [{ errorCode: null, field: 'title', status: 'pending_review', verifiedAt: verifiedAt() }],
      postWriteContent: null
    })

    let result
    try {
      const win = createLoginWindow({ show: true })
      await win.loadURL(AI_STORE_BRAIN_VERIFY_URL)
      const opened = await win.webContents.executeJavaScript(
        openTitleEditorScript(authorization.platformProductId),
        false
      )
      if (!opened?.ok || opened?.marker !== AI_STORE_BRAIN_OPEN_TITLE_EDITOR_MARKER) {
        result = failed('PLATFORM_PAGE_CHANGED')
      } else {
        let titleFormReady = false
        for (let attempt = 0; attempt < 20; attempt += 1) {
          await sleep(attempt === 0 ? 800 : 500)
          const inspected = await inspectWindow(win)
          if (inspected.state === 'risk_control') {
            result = failed('RISK_CONTROL_DETECTED')
            break
          }
          if (inspected.state !== 'connected') {
            result = failed('SESSION_EXPIRED')
            break
          }
          const prepared = await win.webContents.executeJavaScript(prepareTitleFormScript(), false)
          if (prepared?.marker !== AI_STORE_BRAIN_PREPARE_TITLE_FORM_MARKER || !prepared.ok) {
            result = failed('PLATFORM_PAGE_CHANGED')
            break
          }
          if (prepared.ready) {
            titleFormReady = true
            break
          }
        }
        if (!result && !titleFormReady) {
          result = failed('PLATFORM_PAGE_CHANGED')
        }
        if (!result) {
          let written = await win.webContents.executeJavaScript(writeTitleScript(change.proposedValue), false)
          if (
            written?.marker === AI_STORE_BRAIN_WRITE_TITLE_MARKER &&
            written?.reason === 'TITLE_REVIEW_REQUIRED' &&
            typeof executionOptions.confirmReviewSubmission === 'function'
          ) {
            const confirmed = await executionOptions.confirmReviewSubmission({
              baselineTitle: beforeProduct.content.title,
              platformProductId: authorization.platformProductId,
              proposedTitle: change.proposedValue
            })
            if (confirmed === true) {
              written = await win.webContents.executeJavaScript(
                writeTitleScript(change.proposedValue, { submitForReview: true }),
                false
              )
            }
          }
          if (!written?.ok || written?.marker !== AI_STORE_BRAIN_WRITE_TITLE_MARKER) {
            result = failed(
              written?.marker === AI_STORE_BRAIN_WRITE_TITLE_MARKER && written?.reason === 'TITLE_REVIEW_REQUIRED'
                ? 'PLATFORM_REVIEW_REQUIRED'
                : 'PLATFORM_PAGE_CHANGED'
            )
          } else if (written.reviewSubmitted === true) {
            result = pendingReview()
          } else {
            await sleep(1_500)
            await win.loadURL(AI_STORE_BRAIN_VERIFY_URL)
            let verifiedProduct = null
            for (let attempt = 0; attempt < 12; attempt += 1) {
              try {
                const snapshot = await readSnapshot()
                const candidate = snapshot.products.find(
                  product => product.platformProductId === authorization.platformProductId
                )
                if (candidate?.content?.title === change.proposedValue) {
                  verifiedProduct = candidate
                  break
                }
              } catch (error) {
                if (error?.code === 'RISK_CONTROL_DETECTED') throw error
              }
              await sleep(500)
            }
            result = verifiedProduct
              ? {
                  ...baseResult,
                  fieldResults: [{ errorCode: null, field: 'title', status: 'succeeded', verifiedAt: verifiedAt() }],
                  postWriteContent: verifiedProduct.content
                }
              : failed('EXECUTION_VERIFICATION_UNKNOWN', 'unknown')
          }
        }
      }
    } catch (error) {
      result = failed(
        ['BASELINE_CONFLICT', 'PLATFORM_PAGE_CHANGED', 'RISK_CONTROL_DETECTED', 'SESSION_EXPIRED'].includes(error?.code)
          ? error.code
          : 'PLATFORM_WRITE_FAILED'
      )
    }

    executionResults.set(authorization.idempotencyKey, Object.freeze(result))
    return result
  }

  async function disconnect() {
    recoveryAttempted = true
    pendingImports.clear()
    if (loginWindow && !loginWindow.isDestroyed?.()) loginWindow.close?.()
    loginWindow = null

    const partitionSession = targetSession()
    await partitionSession.clearStorageData?.()
    await partitionSession.clearCache?.()
    return setStatus(disconnectedStatus('已断开并清除 AI 店脑专用登录凭证。'))
  }

  return {
    cancelCookieImport,
    commitCookieImport,
    disconnect,
    executeApprovedPlan,
    openLogin,
    readSnapshot,
    selectCookieFile,
    status,
    verify
  }
}

async function executeAuthorizedPlan(manager, rawAuthorization, callbacks = {}) {
  if (!manager || typeof manager.executeApprovedPlan !== 'function') {
    throw new TypeError('AI 店脑执行器不可用。')
  }
  if (typeof callbacks.authorize !== 'function' || typeof callbacks.verify !== 'function') {
    throw storeBrainError('APPROVAL_REQUIRED', '缺少后端授权或验真回调。')
  }
  let consumedAuthorization = null
  const result = await manager.executeApprovedPlan(
    rawAuthorization,
    async authorization => {
      await callbacks.authorize(authorization)
      consumedAuthorization = authorization
    },
    { confirmReviewSubmission: callbacks.confirmReviewSubmission }
  )
  if (!consumedAuthorization) {
    throw storeBrainError('APPROVAL_REQUIRED', '一次性执行授权未核销。')
  }
  await callbacks.verify(consumedAuthorization, result)
  return result
}

async function executeApprovedPlanById(manager, rawPlanId, callbacks = {}) {
  const planId = String(rawPlanId || '')
  if (!/^[A-Za-z0-9_-]{6,200}$/.test(planId)) {
    throw storeBrainError('INVALID_REQUEST', '优化方案编号无效。')
  }
  if (typeof callbacks.prepare !== 'function' || typeof callbacks.get !== 'function') {
    throw storeBrainError('APPROVAL_REQUIRED', '缺少主进程执行准备或结果读取回调。')
  }
  const prepared = await callbacks.prepare(planId)
  if (!prepared?.authorization || typeof prepared.id !== 'string') {
    throw storeBrainError('APPROVAL_REQUIRED', '后端没有返回可由主进程使用的一次性执行授权。')
  }
  if (prepared.authorization.executionId !== prepared.id) {
    throw storeBrainError('INVALID_REQUEST', '执行授权与执行记录不匹配。')
  }
  await executeAuthorizedPlan(manager, prepared.authorization, callbacks)
  const execution = await callbacks.get(prepared.id)
  if (!execution || typeof execution !== 'object' || containsExecutionSecret(execution)) {
    throw storeBrainError('APPROVAL_REQUIRED', '执行结果包含无效或敏感授权数据。')
  }
  return execution
}

async function syncAuthorizedSnapshotOnce(manager, rawInput, callbacks = {}) {
  if (!manager || typeof manager.readSnapshot !== 'function') {
    throw new TypeError('AI 店脑只读同步适配器不可用。')
  }
  if (typeof callbacks.start !== 'function' || typeof callbacks.ingest !== 'function') {
    throw storeBrainError('INVALID_REQUEST', '缺少主进程同步创建或入库回调。')
  }
  const expectedStoreId = rawInput?.expectedStoreId == null ? null : String(rawInput.expectedStoreId)
  if (expectedStoreId !== null && !/^[A-Za-z0-9_-]{3,200}$/.test(expectedStoreId)) {
    throw storeBrainError('INVALID_REQUEST', '预期门店编号无效。')
  }

  const snapshot = await manager.readSnapshot({ range: rawInput?.range })
  if (!snapshot || typeof snapshot !== 'object' || typeof snapshot.selectedStoreId !== 'string') {
    throw storeBrainError('INVALID_REQUEST', '专用会话没有返回有效的白名单经营快照。')
  }
  if (expectedStoreId !== null && snapshot.selectedStoreId !== expectedStoreId) {
    throw storeBrainError('BASELINE_CONFLICT', '当前登录门店与 AI 店脑工作区不一致。')
  }

  const created = await callbacks.start({
    range: rawInput?.range,
    resources: ['account', 'stores', 'products', 'business_metrics'],
    storeId: snapshot.selectedStoreId
  })
  if (!created || typeof created.id !== 'string' || created.storeId !== snapshot.selectedStoreId) {
    throw storeBrainError('INVALID_REQUEST', '同步任务与当前授权门店不匹配。')
  }
  const completed = await callbacks.ingest(created.id, snapshot)
  if (
    !completed ||
    typeof completed !== 'object' ||
    completed.id !== created.id ||
    completed.storeId !== snapshot.selectedStoreId ||
    containsExecutionSecret(completed)
  ) {
    throw storeBrainError('INVALID_REQUEST', '同步结果无效或包含不应返回页面进程的数据。')
  }
  return completed
}

async function verifyPendingReviewOnce(manager, rawInput, verifyReview) {
  if (
    !manager ||
    typeof manager.verify !== 'function' ||
    typeof manager.readSnapshot !== 'function' ||
    typeof verifyReview !== 'function'
  ) {
    throw new TypeError('AI 店脑平台审核验真回调不完整。')
  }
  const executionId = String(rawInput?.executionId || '')
  const platformProductId = String(rawInput?.platformProductId || '')
  if (!/^[A-Za-z0-9_-]{8,200}$/.test(executionId) || !/^[A-Za-z0-9_-]{3,200}$/.test(platformProductId)) {
    throw storeBrainError('INVALID_REQUEST', '平台审核验真参数无效。')
  }
  const status = await manager.verify()
  if (status.state !== 'connected') {
    throw storeBrainError(
      status.state === 'risk_control' ? 'RISK_CONTROL_DETECTED' : 'SESSION_EXPIRED',
      status.statusMessage
    )
  }
  const snapshot = await manager.readSnapshot()
  const product = snapshot.products.find(item => item.platformProductId === platformProductId)
  if (!product) {
    throw storeBrainError('PLATFORM_READ_FAILED', '当前门店重读结果中没有找到审核商品。')
  }
  return verifyReview({ executionId, platformProductId, content: product.content })
}

async function runScheduledExecutionOnce(manager, callbacks = {}) {
  if (
    typeof callbacks.claim !== 'function' ||
    typeof callbacks.complete !== 'function' ||
    typeof callbacks.authorize !== 'function' ||
    typeof callbacks.verify !== 'function'
  ) {
    throw new TypeError('AI 店脑预约执行回调不完整。')
  }

  const claim = await callbacks.claim()
  if (!claim?.item) {
    return { item: null, nextDueAt: claim?.nextDueAt || null, processed: false }
  }
  if (!claim.preparedExecution?.authorization) {
    return { item: claim.item, nextDueAt: claim.nextDueAt || null, processed: true }
  }

  const prepared = claim.preparedExecution
  try {
    const result = await executeAuthorizedPlan(manager, prepared.authorization, {
      authorize: callbacks.authorize,
      verify: callbacks.verify
    })
    const succeeded =
      Array.isArray(result?.fieldResults) &&
      result.fieldResults.length > 0 &&
      result.fieldResults.every(field => field.status === 'succeeded')
    const errorCode = succeeded
      ? null
      : result?.fieldResults?.find(field => field.status !== 'succeeded')?.errorCode || 'EXECUTION_VERIFICATION_UNKNOWN'
    const completion = await callbacks.complete(claim.item.id, {
      errorCode,
      executionId: prepared.id,
      succeeded
    })
    return {
      item: completion?.item || claim.item,
      nextDueAt: completion?.nextDueAt || null,
      processed: true
    }
  } catch (error) {
    const errorCode =
      typeof error?.code === 'string' && /^[A-Z][A-Z0-9_]{2,80}$/.test(error.code)
        ? error.code
        : 'PLATFORM_WRITE_FAILED'
    const completion = await callbacks.complete(claim.item.id, {
      errorCode,
      executionId: prepared.id,
      succeeded: false
    })
    return {
      item: completion?.item || claim.item,
      nextDueAt: completion?.nextDueAt || null,
      processed: true
    }
  }
}

module.exports = {
  AI_STORE_BRAIN_HOME_METRICS_MARKER,
  AI_STORE_BRAIN_HOME_RANGE_MARKER,
  AI_STORE_BRAIN_HOME_URL,
  AI_STORE_BRAIN_LOGIN_URL,
  AI_STORE_BRAIN_OPEN_TITLE_EDITOR_MARKER,
  AI_STORE_BRAIN_PREPARE_TITLE_FORM_MARKER,
  AI_STORE_BRAIN_PAGE_PROBE,
  AI_STORE_BRAIN_PARTITION,
  AI_STORE_BRAIN_READ_SNAPSHOT,
  AI_STORE_BRAIN_READ_HOME_METRICS,
  AI_STORE_BRAIN_VERIFY_URL,
  AI_STORE_BRAIN_WRITE_TITLE_MARKER,
  ALLOWED_COOKIE_DOMAINS,
  COOKIE_FILE_MAX_BYTES,
  createAiStoreBrainSessionManager,
  contentFingerprint,
  assertStoreBrainRendererApiRequestAllowed,
  assertStoreBrainRendererApiResponseAllowed,
  executeApprovedPlanById,
  executeAuthorizedPlan,
  isAllowedDouyinNavigation,
  parseCookieFile,
  openTitleEditorScript,
  prepareTitleFormScript,
  runScheduledExecutionOnce,
  sanitizeHomeMetric,
  sanitizeExecutionAuthorization,
  sanitizeReadSnapshotInput,
  sanitizeReadSnapshot,
  syncAuthorizedSnapshotOnce,
  verifyPendingReviewOnce,
  writeTitleScript
}

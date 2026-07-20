const crypto = require('node:crypto')
const fs = require('node:fs')

const AI_STORE_BRAIN_PARTITION = 'persist:hermes-browser-ai-store-brain'
const AI_STORE_BRAIN_LOGIN_URL = 'https://life.douyin.com/p/login'
const AI_STORE_BRAIN_VERIFY_URL = 'https://life.douyin.com/p/goods-list'
const COOKIE_FILE_MAX_BYTES = 2 * 1024 * 1024
const PENDING_IMPORT_TTL_MS = 5 * 60 * 1000

const ALLOWED_COOKIE_DOMAINS = new Set(['douyin.com', '.douyin.com', 'life.douyin.com'])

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
  canReadBusinessMetrics: true,
  canReadProducts: true
})

const AI_STORE_BRAIN_PAGE_PROBE = `(() => {
  const url = String(location.href || '')
  const title = String(document.title || '').slice(0, 160)
  const text = String(document.body?.innerText || '').slice(0, 6000)
  const requiresLogin = /\\/p\\/login(?:[/?#]|$)/i.test(url) || /登录抖音来客|扫码登录|验证码登录/.test(text)
  const riskControl = /验证码|安全验证|访问频繁|操作频繁|风险验证|请完成验证/.test(title + '\\n' + text)
  return { requiresLogin, riskControl, title, url }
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

function storeBrainError(code, message) {
  const error = new Error(message)
  error.code = code
  return error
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

    const [domain, _includeSubdomains, path, secure, expirationDate, name, ...valueParts] = columns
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
    if (
      normalized.expirationDate !== null &&
      (earliestExpiry === null || normalized.expirationDate < earliestExpiry)
    ) {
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

function sanitizeReadSnapshot(value) {
  if (!value || typeof value !== 'object' || value.errorCode) {
    throw storeBrainError('PLATFORM_READ_FAILED', '抖音来客商品表格尚未加载完成。')
  }

  const capturedAt = typeof value.capturedAt === 'string' ? value.capturedAt : ''
  const selectedStoreId = String(value.selectedStoreId || '')
  const accountId = String(value.account?.id || '')
  const displayName = String(value.account?.displayName || '').trim().slice(0, 120)
  if (!capturedAt || !selectedStoreId || !accountId || !displayName) {
    throw storeBrainError('PLATFORM_READ_FAILED', '抖音来客账号或门店信息不完整。')
  }

  const stores = Array.isArray(value.stores)
    ? value.stores.slice(0, 100).flatMap(store => {
        const id = String(store?.id || '')
        const name = String(store?.name || '').trim().slice(0, 120)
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
        const title = String(product?.content?.title || '').trim().slice(0, 240)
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
    capturedAt,
    metrics: [],
    products,
    selectedStoreId,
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
    session
  } = dependencies || {}

  if (!BrowserWindow || !dialog?.showOpenDialog || !session?.fromPartition) {
    throw new TypeError('BrowserWindow, dialog and session dependencies are required')
  }

  let loginWindow = null
  let currentStatus = disconnectedStatus()
  let recoveryAttempted = false
  const pendingImports = new Map()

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

  async function loadAndInspect(url, { show = false } = {}) {
    const win = createLoginWindow({ show })
    await win.loadURL(url)
    return inspectWindow(win)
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
    const cookieStore = targetSession().cookies
    try {
      for (const cookie of pending.cookies) await cookieStore.set(cookie)
    } catch {
      await rollbackCookies(pending.cookies)
      throw storeBrainError('COOKIE_FILE_INVALID', 'Cookie 无法写入 AI 店脑专用分区。')
    }

    const status = await loadAndInspect(AI_STORE_BRAIN_VERIFY_URL, { show: false })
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
    return loadAndInspect(AI_STORE_BRAIN_VERIFY_URL, { show: false })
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
    return loadAndInspect(AI_STORE_BRAIN_VERIFY_URL, { show: false })
  }

  async function readSnapshot() {
    const win = createLoginWindow({ show: false })
    const url = String(win.webContents.getURL?.() || '')
    if (!isAllowedDouyinNavigation(url) || !/\/p\/goods-list(?:[/?#]|$)/.test(url)) {
      await win.loadURL(AI_STORE_BRAIN_VERIFY_URL)
    }

    const status = await inspectWindow(win)
    if (status.state !== 'connected') {
      throw storeBrainError(
        status.state === 'risk_control' ? 'RISK_CONTROL_DETECTED' : 'SESSION_EXPIRED',
        status.statusMessage
      )
    }

    const snapshot = await win.webContents.executeJavaScript(AI_STORE_BRAIN_READ_SNAPSHOT, false)
    return sanitizeReadSnapshot(snapshot)
  }

  async function disconnect() {
    recoveryAttempted = true
    pendingImports.clear()
    if (loginWindow && !loginWindow.isDestroyed?.()) loginWindow.close?.()
    loginWindow = null

    const partitionSession = targetSession()
    await partitionSession.clearStorageData?.({
      storages: ['cookies', 'localstorage', 'cachestorage', 'serviceworkers']
    })
    await partitionSession.clearCache?.()
    return setStatus(disconnectedStatus('已断开并清除 AI 店脑专用登录凭证。'))
  }

  return {
    cancelCookieImport,
    commitCookieImport,
    disconnect,
    openLogin,
    readSnapshot,
    selectCookieFile,
    status,
    verify
  }
}

module.exports = {
  AI_STORE_BRAIN_LOGIN_URL,
  AI_STORE_BRAIN_PAGE_PROBE,
  AI_STORE_BRAIN_PARTITION,
  AI_STORE_BRAIN_READ_SNAPSHOT,
  AI_STORE_BRAIN_VERIFY_URL,
  ALLOWED_COOKIE_DOMAINS,
  COOKIE_FILE_MAX_BYTES,
  createAiStoreBrainSessionManager,
  isAllowedDouyinNavigation,
  parseCookieFile,
  sanitizeReadSnapshot
}

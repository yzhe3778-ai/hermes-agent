const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const test = require('node:test')

const {
  AI_STORE_BRAIN_PARTITION,
  AI_STORE_BRAIN_READ_SNAPSHOT,
  createAiStoreBrainSessionManager,
  isAllowedDouyinNavigation,
  parseCookieFile
} = require('./ai-store-brain-session.cjs')

test('Cookie parser accepts supported Douyin scopes without returning values in the summary', () => {
  const parsed = parseCookieFile(
    [
      '# Netscape HTTP Cookie File',
      '.douyin.com\tTRUE\t/\tTRUE\t2000000000\tsessionid\tsecret-value',
      'life.douyin.com\tFALSE\t/\tTRUE\t2000000100\tlife_session\tanother-secret',
      'example.com\tFALSE\t/\tTRUE\t2000000100\tbad\tbad-secret'
    ].join('\n'),
    { nowMs: 1_700_000_000_000 }
  )

  assert.equal(parsed.cookies.length, 2)
  assert.deepEqual(parsed.summary, {
    acceptedCount: 2,
    domainCount: 2,
    earliestExpiryAt: '2033-05-18T03:33:20.000Z',
    rejectedCount: 1,
    sourceFormat: 'netscape'
  })
  assert.equal(JSON.stringify(parsed.summary).includes('secret-value'), false)
})

test('Cookie parser rejects expired, malformed and out-of-scope files', () => {
  assert.throws(
    () =>
      parseCookieFile('[{"domain":"example.com","name":"session","value":"secret"}]', {
        nowMs: 1_700_000_000_000
      }),
    error => error?.code === 'COOKIE_SCOPE_INVALID'
  )
  assert.throws(() => parseCookieFile('{broken json'), error => error?.code === 'COOKIE_FILE_INVALID')
})

test('navigation guard permits only HTTP Douyin-owned destinations', () => {
  assert.equal(isAllowedDouyinNavigation('https://life.douyin.com/p/login'), true)
  assert.equal(isAllowedDouyinNavigation('https://sso.douyin.com/login'), true)
  assert.equal(isAllowedDouyinNavigation('https://evil-douyin.com/'), false)
  assert.equal(isAllowedDouyinNavigation('file:///tmp/cookies.txt'), false)
  assert.equal(isAllowedDouyinNavigation('javascript:alert(1)'), false)
})

function managerFixture(
  probe = { requiresLogin: false, riskControl: false, url: 'https://life.douyin.com/p/goods-list' },
  readSnapshot = {
    account: { displayName: '测试门店', id: 'account-1', maskedIdentity: null },
    capturedAt: '2026-07-20T00:00:00.000Z',
    metrics: [],
    products: [
      {
        content: {
          benefits: [],
          coverImageUrl: null,
          description: '下午茶',
          priceFen: 8800,
          tags: [],
          title: '双人下午茶'
        },
        platformDisplayedSales: 32,
        platformProductId: 'product-1',
        status: 'active',
        storeId: 'store-1'
      }
    ],
    selectedStoreId: 'store-1',
    stores: [{ accountId: 'account-1', city: null, id: 'store-1', name: '测试门店', status: 'active' }]
  },
  options = {}
) {
  const storedCookies = []
  const removedCookies = []
  const targetSession = {
    clearCache: async () => undefined,
    clearStorageData: async options => {
      targetSession.cleared = options
    },
    cookies: {
      get: async () => (options.existingCookieCount ? Array.from({ length: options.existingCookieCount }, () => ({})) : []),
      remove: async (url, name) => removedCookies.push({ name, url }),
      set: async cookie => storedCookies.push(cookie)
    }
  }

  class FakeBrowserWindow extends EventEmitter {
    constructor(options) {
      super()
      this.options = options
      this.webContents = new EventEmitter()
      this.webContents.executeJavaScript = async script =>
        String(script).includes('life-goods-dom-v1') ? readSnapshot : probe
      this.webContents.getURL = () => this.url || ''
      this.webContents.setWindowOpenHandler = handler => {
        this.openHandler = handler
      }
    }

    async loadURL(url) {
      this.url = url
    }

    isDestroyed() {
      return false
    }

    removeMenu() {}
    show() {}
    focus() {}
    close() {
      this.emit('closed')
    }
  }

  const manager = createAiStoreBrainSessionManager({
    BrowserWindow: FakeBrowserWindow,
    dialog: {
      showOpenDialog: async () => ({ canceled: false, filePaths: ['/private/cookies.txt'] })
    },
    installSessionPermissionPolicy: () => undefined,
    now: () => 1_700_000_000_000,
    randomUUID: () => 'import-1',
    readFile: async () => '.douyin.com\tTRUE\t/\tTRUE\t2000000000\tsessionid\tsecret-value',
    session: { fromPartition: partition => (assert.equal(partition, AI_STORE_BRAIN_PARTITION), targetSession) }
  })

  return { manager, removedCookies, storedCookies, targetSession }
}

test('Cookie import requires a preview confirmation and never returns Cookie values', async () => {
  const { manager, storedCookies } = managerFixture()

  const preview = await manager.selectCookieFile()
  assert.equal(preview.importId, 'import-1')
  assert.equal(preview.acceptedCount, 1)
  assert.equal(JSON.stringify(preview).includes('secret-value'), false)
  assert.equal(storedCookies.length, 0)

  const status = await manager.commitCookieImport(preview.importId)
  assert.equal(status.state, 'connected')
  assert.equal(storedCookies.length, 1)
})

test('risk control rolls back imported Cookie records and stops connection', async () => {
  const { manager, removedCookies } = managerFixture({
    requiresLogin: false,
    riskControl: true,
    url: 'https://life.douyin.com/p/goods-list'
  })

  const preview = await manager.selectCookieFile()
  const status = await manager.commitCookieImport(preview.importId)

  assert.equal(status.state, 'risk_control')
  assert.equal(removedCookies.length, 1)
})

test('disconnect clears only the dedicated partition storage', async () => {
  const { manager, targetSession } = managerFixture()

  const status = await manager.disconnect()

  assert.equal(status.state, 'disconnected')
  assert.deepEqual(targetSession.cleared.storages, ['cookies', 'localstorage', 'cachestorage', 'serviceworkers'])
})

test('status restores a persisted dedicated-partition login after app restart without returning Cookie data', async () => {
  const { manager } = managerFixture(undefined, undefined, { existingCookieCount: 1 })

  const status = await manager.status()

  assert.equal(status.state, 'connected')
  assert.equal(status.account, null)
  assert.equal(JSON.stringify(status).toLowerCase().includes('cookie'), false)
})

test('read snapshot returns only allowlisted product fields from the compiled adapter', async () => {
  const { manager } = managerFixture()

  const snapshot = await manager.readSnapshot()

  assert.equal(snapshot.account.displayName, '测试门店')
  assert.equal(snapshot.products[0].content.priceFen, 8800)
  assert.equal(snapshot.products[0].platformDisplayedSales, 32)
  assert.equal(snapshot.products[0].content.coverImageUrl, null)
  assert.equal(JSON.stringify(snapshot).toLowerCase().includes('cookie'), false)
  assert.equal(AI_STORE_BRAIN_READ_SNAPSHOT.includes('localStorage'), false)
  assert.equal(AI_STORE_BRAIN_READ_SNAPSHOT.includes('document.cookie'), false)
})
